"""
휴게소 충전기 실시간 상태 폴링 + 혼잡도 계산 + 혼잡 해소 알림
============================================================
실행:
  python manage.py poll_charger_status              # 1회 실행 (Railway 크론 */5 * * * *, 조회 범위 10분)
  python manage.py poll_charger_status --loop        # 상주 워커 (기본 5분 간격)

API 키는 --api-key 또는 환경 변수 PUBLIC_DATA_API_KEY.

동작:
  1) 증분 동기화 — getChargerStatus(period=주기+1분)로 최근 상태를 보고한 전국
     충전기를 받아, 우리가 추적하는 statId(HighwayNodeCharger)만 반영한다.
     전국 급속 충전소(PublicStation)는 이미 있는 ChargerState 줄만 갱신하고
     새로 만들거나 ChargerStatusLog를 남기지 않는다.
     주기당 보통 1회(1만 건 이하) 호출.
  2) 기준선 동기화 — 하루 1회(처음 실행 포함) getChargerInfo(kindDetail=C001,
     고속도로 휴게소) 1회 + 그 분류에 없는 충전소만 statId로 개별 조회해 전체
     상태를 다시 맞춘다. 실행 간격이 조회 범위를 넘겨 공백이 생기면 C001 1회만
     다시 받는다(크론 10분 간격이면 거의 매번).
  3) 혼잡도 재계산 → 혼잡(busy/jammed/unavailable)에서 여유/보통으로 바뀐
     휴게소의 알림 구독자에게 토스 메시지를 보낸다.

호출량: 5분 간격이면 하루 약 600회, 10분 간격이면 약 450회
(증분 피드 2페이지 + 공백 보정 1회 + 전체 기준선 하루 30회 이내).
공공데이터 개발계정 한도(1,000회/일) 안에 들어온다.
"""
import logging
import os
import time
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, connection, transaction
from django.db.models import Q
from django.utils import timezone

from chargeflow.models import (
    ChargerState, ChargerStatusLog, ChargingStation, CongestionNotifySubscription,
    HighwayNodeCharger, FavoriteStation, PollerStatus, PublicStation, StationCongestion, UserRoute,
)
from chargeflow.services import ev_api, favorite_alerts, toss_notify
from chargeflow.services.congestion import record_samples, recompute_all

logger = logging.getLogger(__name__)

BASELINE_MAX_AGE    = timedelta(hours=24)
API_OUTAGE_ALERT    = timedelta(hours=1)  # 공공데이터 API 장애가 이보다 길면 크론을 실패로 끝내 알린다
LOG_RETENTION       = timedelta(hours=2)
SUBSCRIPTION_TTL    = timedelta(hours=6)  # 이동 중 한 번의 충전을 위한 구독이므로 짧게 둔다
BULK_BATCH_SIZE    = 500  # bulk_create/bulk_update 한 쿼리당 행 수 (거대한 쿼리 방지)
HEARTBEAT_REFRESH   = timedelta(minutes=30)  # 상태 변화 없이 보고 시각만 바뀐 충전기를 다시 저장하는 최소 간격
PUBLIC_HEARTBEAT    = timedelta(hours=1)  # 휴게소·우회가 아닌 전국 충전소의 같은 간격 (24시간이 지나야 '정보 없음': nearby.PUBLIC_STALE)
# 담기지 않은 아파트는 상태가 바뀐 것만 저장한다. 같은 상태면 일주일에 한 번만 시각을 새로 쓴다
# (30일이 지나야 '모름'이 된다: nearby.APARTMENT_STALE).
APARTMENT_HEARTBEAT = timedelta(days=7)
VALID_STATS         = {'1', '2', '3', '4', '5', '9'}


def _apply_items(items, tracked, now, *, create_for=None, log_for=None):
    """API 항목 → ChargerState 반영. 남긴 로그 수를 돌려준다.

    create_for: 새 ChargerState 줄을 만들어도 되는 statId (기본: tracked 전체)
    log_for:    ChargerStatusLog를 남기는 statId (기본: tracked 전체)
    둘에 없는 tracked 충전소(전국 급속)는 이미 있는 줄만 갱신한다."""
    items = list(items)
    create_for = tracked if create_for is None else create_for
    log_for    = tracked if log_for is None else log_for
    seen = {str(i.get('statId') or '').strip() for i in items} & set(tracked)
    existing = {
        (s.stat_id, s.charger_id): s
        for s in ChargerState.objects.filter(stat_id__in=seen)
    }
    to_create, logs = [], []
    to_update = {}

    for item in items:
        stat_id = str(item.get('statId') or '').strip()
        if stat_id not in tracked:
            continue
        charger_id = str(item.get('chgerId') or '').strip()
        stat       = str(item.get('stat') or '9').strip()
        if not charger_id:
            continue
        if stat not in VALID_STATS:
            stat = '9'
        updated_at = ev_api.parse_stat_updated(item.get('statUpdDt'))
        # 충전 중일 때만 시작 시각을 둔다 (대기 시간 추정용)
        since      = ev_api.parse_stat_updated(item.get('nowTsdt')) if stat == '3' else None
        zcode      = str(item.get('zcode') or '').strip()[:2]
        chger_type = str(item.get('chgerType') or '').strip()[:2]  # 정보 API에만 있다

        row = existing.get((stat_id, charger_id))
        if row is None:
            if stat_id not in create_for:
                continue
            row = ChargerState(stat_id=stat_id, charger_id=charger_id, stat=stat,
                               stat_updated_at=updated_at, charging_since=since,
                               chger_type=chger_type, zcode=zcode)
            existing[(stat_id, charger_id)] = row
            to_create.append(row)
            if stat_id in log_for:
                logs.append(ChargerStatusLog(stat_id=stat_id, charger_id=charger_id, stat=stat))
            continue

        # 같은 충전기의 더 오래된 이벤트가 늦게 와도 최신 상태를 덮지 않는다
        if row.stat_updated_at and updated_at and updated_at < row.stat_updated_at:
            continue
        new_values = {
            'stat':            stat,
            'stat_updated_at': updated_at or row.stat_updated_at,
            'charging_since':  since,
            'chger_type':      chger_type or row.chger_type,
            'zcode':           row.zcode or zcode,
        }
        # 값이 하나도 안 바뀐 충전기는 다시 쓰지 않는다.
        # 상태는 그대로이고 보고 시각만 새로 온 경우(충전기 주기 보고)는 HEARTBEAT_REFRESH마다,
        # 새 줄을 만들지 않는 전국 충전소는 PUBLIC_HEARTBEAT마다만 반영한다.
        # (매 주기 수만 줄을 통째로 고쳐 쓰면 Supabase 무료의 Disk IO 한도를 넘긴다)
        same_state = all(getattr(row, field) == value for field, value in new_values.items()
                         if field != 'stat_updated_at')
        reported   = new_values['stat_updated_at']
        heartbeat  = HEARTBEAT_REFRESH if stat_id in create_for else PUBLIC_HEARTBEAT
        if same_state and (
            reported == row.stat_updated_at
            or (row.stat_updated_at and reported and reported - row.stat_updated_at < heartbeat)
        ):
            continue
        if row.stat != stat and stat_id in log_for:
            logs.append(ChargerStatusLog(stat_id=stat_id, charger_id=charger_id, stat=stat))
        for field, value in new_values.items():
            setattr(row, field, value)
        row.synced_at = now
        if row.pk:
            to_update[row.pk] = row

    with transaction.atomic():
        ChargerState.objects.bulk_create(to_create, ignore_conflicts=True, batch_size=BULK_BATCH_SIZE)
        ChargerState.objects.bulk_update(
            list(to_update.values()),
            ['stat', 'stat_updated_at', 'charging_since', 'chger_type', 'zcode', 'synced_at'],
            batch_size=BULK_BATCH_SIZE,
        )
        ChargerStatusLog.objects.bulk_create(logs, batch_size=BULK_BATCH_SIZE)
    return len(logs)


def _apply_apartments(items, tracked, now, *, save):
    """내 충전소에 담기지 않은 공동주택(H0)의 상태 반영. 저장할(한) 충전기 수를 돌려준다.

    전국 아파트 충전기는 수가 많아 DB 읽기·쓰기를 아낀다: 이번 피드에 나온 충전소만 확인하고,
    저장된 값과 상태가 다르거나 시각이 APARTMENT_HEARTBEAT보다 오래된 줄만 읽어 고친다.
    save=False면 세기만 한다(쓰기 양을 먼저 재는 용도)."""
    latest = {}  # (stat_id, charger_id) → (보고 시각, 상태, 항목): 같은 충전기가 여러 번 오면 최신만
    for item in items:
        stat_id    = str(item.get('statId') or '').strip()
        charger_id = str(item.get('chgerId') or '').strip()
        updated_at = ev_api.parse_stat_updated(item.get('statUpdDt'))
        if not stat_id or not charger_id or updated_at is None or stat_id in tracked:
            continue
        stat = str(item.get('stat') or '9').strip()
        if stat not in VALID_STATS:
            stat = '9'
        key = (stat_id, charger_id)
        if key not in latest or updated_at > latest[key][0]:
            latest[key] = (updated_at, stat, item)

    feed_ids = sorted({sid for sid, _ in latest})
    apartments = set()
    for i in range(0, len(feed_ids), BULK_BATCH_SIZE):
        apartments |= set(PublicStation.objects.filter(
            is_active=True, kind='H0', stat_id__in=feed_ids[i:i + BULK_BATCH_SIZE],
        ).values_list('stat_id', flat=True))

    ids_by_stat = {}
    for (sid, _), (_, stat, _) in latest.items():
        if sid in apartments:
            ids_by_stat.setdefault(stat, set()).add(sid)

    to_update = []
    for stat, sids in ids_by_stat.items():
        sids = sorted(sids)
        for i in range(0, len(sids), BULK_BATCH_SIZE):
            rows = (ChargerState.objects
                    .filter(stat_id__in=sids[i:i + BULK_BATCH_SIZE])
                    .filter(~Q(stat=stat) | Q(stat_updated_at__isnull=True)
                            | Q(stat_updated_at__lt=now - APARTMENT_HEARTBEAT))
                    .only('id', 'stat_id', 'charger_id', 'stat', 'stat_updated_at'))
            for row in rows:
                found = latest.get((row.stat_id, row.charger_id))
                if found is None or found[1] != stat:
                    continue
                updated_at, _, item = found
                if row.stat_updated_at and updated_at <= row.stat_updated_at:
                    continue
                row.stat            = stat
                row.stat_updated_at = updated_at
                row.charging_since  = ev_api.parse_stat_updated(item.get('nowTsdt')) if stat == '3' else None
                row.synced_at       = now
                to_update.append(row)
    if save:
        ChargerState.objects.bulk_update(
            to_update, ['stat', 'stat_updated_at', 'charging_since', 'synced_at'], batch_size=BULK_BATCH_SIZE)
    return len(to_update)


def _public_ids():
    """전국 충전소(PublicStation) 중 활성 statId. 공동주택(H0)은 내 충전소에 담긴 단지 주소만 추적한다.
    나머지 공동주택은 _apply_apartments가 따로 다룬다."""
    active = PublicStation.objects.filter(is_active=True)
    ids = set(active.exclude(kind='H0').values_list('stat_id', flat=True))
    addresses = set(FavoriteStation.objects.filter(kind=FavoriteStation.COMPLEX).values_list('ref', flat=True))
    if addresses:
        ids |= set(active.filter(kind='H0', address__in=addresses).values_list('stat_id', flat=True))
    return ids


def _tracked_ids():
    """(휴게소 충전소 statId, 우회 충전소 statId) — 우회 충전소는 IC 매핑된 곳만"""
    rest = set(HighwayNodeCharger.objects.values_list('stat_id', flat=True))
    bypass = set(
        ChargingStation.objects
        .filter(ic_mappings__isnull=False)
        .exclude(source_api_id__isnull=True).exclude(source_api_id='')
        .values_list('source_api_id', flat=True)
    )
    return rest, bypass - rest


def _sync_baseline(api_key, rest_ids, tracked, now, create_for=None, log_for=None):
    """휴게소 분류로 한 번에 받고, 빠진 휴게소 충전소만 statId로 보충한다.
    우회 충전소(800여 곳)는 개별 조회하면 한도를 넘으므로 증분 피드와
    build_catalog 명령의 일괄 동기화로 채운다."""
    items = list(ev_api.fetch_rest_area_chargers(api_key))
    seen  = {str(i.get('statId') or '').strip() for i in items}
    missing = sorted(rest_ids - seen)
    for stat_id in missing:
        items.extend(ev_api.fetch_station(api_key, stat_id))
    changed = _apply_items(items, tracked, now, create_for=create_for, log_for=log_for)
    return changed, len(missing)


def _notify_cleared(transitions, now, stdout):
    cleared_ra_ids = [
        ra_id for ra_id, prev, new in transitions
        if prev in StationCongestion.WAITING_LEVELS and new in ('smooth', 'normal')
    ]
    expired = CongestionNotifySubscription.objects.filter(
        is_active=True, subscribed_at__lt=now - SUBSCRIPTION_TTL,
    ).update(is_active=False)

    sent = 0
    if cleared_ra_ids:
        subs = (CongestionNotifySubscription.objects
                .filter(is_active=True, ra_node_id__in=cleared_ra_ids)
                .select_related('ra_node'))
        for sub in subs:
            if toss_notify.send_congestion_cleared_message(sub.user_key, sub.ra_node):
                sent += 1
            # 발송 가능 여부와 무관하게 1회성 구독은 종료한다
            sub.is_active   = False
            sub.notified_at = now
            sub.save(update_fields=['is_active', 'notified_at'])
    if cleared_ra_ids or expired:
        stdout.write(f'  🔔 혼잡 해소 {len(cleared_ra_ids)}곳 / 알림 {sent}건 / 만료 구독 {expired}건')


FAVORITE_NOTIFY_GAP = timedelta(hours=2)  # 같은 휴게소 즐겨찾기 알림 최소 간격


def _notify_favorites(transitions, now, stdout):
    """즐겨찾기에서 알림을 켠 휴게소가 혼잡해지거나 풀리면 알린다."""
    changed = {}
    for ra_id, prev, new in transitions:
        became_waiting = new in StationCongestion.WAITING_LEVELS and prev not in StationCongestion.WAITING_LEVELS
        cleared        = prev in StationCongestion.WAITING_LEVELS and new in ('smooth', 'normal')
        if (became_waiting or cleared) and prev != 'unknown':
            changed[ra_id] = new
    if not changed:
        return

    routes = (UserRoute.objects
              .filter(ra_node_id__in=changed, is_favorite=True, notify_enabled=True)
              .select_related('ra_node'))
    sent = 0
    for route in routes:
        if route.last_notified_at and now - route.last_notified_at < FAVORITE_NOTIFY_GAP:
            continue
        level = changed[route.ra_node_id]
        label = dict(StationCongestion.LEVEL_CHOICES)[level]
        if toss_notify.send_favorite_status_message(route.user_key, route.ra_node, label):
            sent += 1
        route.last_notified_at = now
        route.save(update_fields=['last_notified_at'])
    if sent:
        stdout.write(f'  ⭐ 즐겨찾기 알림 {sent}건')


def _skip_query_stats():
    """이 연결의 쿼리를 pg_stat_statements에 남기지 않는다.

    bulk_update/bulk_create는 행 수마다 모양이 다른 거대한 쿼리를 만들어,
    실행할 때마다 원문(수백 KB)이 pg_stat_tmp/pgss_query_texts.stat에 새로 쌓인다.
    Railway Postgres 볼륨(500MB)을 이 파일이 채우던 문제를 막는다."""
    if connection.vendor != 'postgresql':
        return
    try:
        with connection.cursor() as cur:
            cur.execute("SET pg_stat_statements.track = 'none'")
    except Exception:  # 확장이 없거나 권한이 없으면 그냥 넘어간다
        logger.warning('pg_stat_statements.track 끄기 실패', exc_info=True)


def run_cycle(api_key, stdout, force_baseline=False, interval_sec=300, period=None):
    _skip_query_stats()
    now = timezone.now()
    rest_ids, bypass_ids = _tracked_ids()
    public_ids = _public_ids() - rest_ids - bypass_ids
    tracked = rest_ids | bypass_ids | public_ids
    own_ids = rest_ids | bypass_ids  # 새 줄·로그는 휴게소/우회 충전소만, 전국 급속은 갱신만
    if not rest_ids:
        stdout.write('추적 중인 휴게소 충전소(HighwayNodeCharger)가 없어요. loaddata를 먼저 실행하세요.')
        return

    # 주기보다 1분 넓게 조회해 경계에서 놓치는 변화가 없게 한다 (API 상한 10분)
    period = min(10, max(2, period or interval_sec // 60 + 1))
    status, _ = PollerStatus.objects.get_or_create(key='charger')
    gap = (now - status.last_status_at) if status.last_status_at else None
    # 전체 기준선(휴게소 분류 1회 + 빠진 충전소 개별 조회 ~30회)은 하루 1회.
    # 실행 간격이 조회 범위(최대 10분)를 넘겨 공백이 생기면 휴게소 분류 1회만 다시 받는다.
    # → 10분 간격 크론에서도 하루 호출 수가 한도(1,000회) 안에 머문다.
    need_full = (
        force_baseline
        or status.last_baseline_at is None
        or now - status.last_baseline_at > BASELINE_MAX_AGE
    )
    need_light = not need_full and (gap is None or gap > timedelta(minutes=period) - timedelta(seconds=30))
    fav_before = favorite_alerts.snapshot(now)  # 내 충전소 알림: 갱신 전 상태

    try:
        if need_full:
            changed, extra = _sync_baseline(api_key, rest_ids, tracked, now, create_for=own_ids, log_for=own_ids)
            status.last_baseline_at = now
            stdout.write(f'  📥 전체 기준선 동기화: 개별 조회 {extra}곳, 상태 변화 {changed}건')
        elif need_light:
            changed = _apply_items(list(ev_api.fetch_rest_area_chargers(api_key)), tracked, now,
                                  create_for=own_ids, log_for=own_ids)
            stdout.write(f'  📥 휴게소 상태 다시 맞춤(공백 {gap.total_seconds() / 60:.0f}분): 변화 {changed}건'
                         if gap else f'  📥 휴게소 상태 다시 맞춤: 변화 {changed}건')

        feed = list(ev_api.fetch_status_changes(api_key, period=period))
        changed = _apply_items(feed, tracked, now,
                               create_for=own_ids, log_for=own_ids)
        status.last_status_at = now
        status.last_error     = ''
    except ev_api.EvApiError as e:
        status.last_error = str(e)[:1000]
        status.save()
        # 공공데이터 포털은 504가 몇 분씩 이어지곤 해서, 재시도까지 실패해도 크론을 CRASHED로
        # 끝내지 않고 이번 주기만 건너뛴다. 다음 실행이 공백을 보고 휴게소 상태를 다시 맞춘다.
        if gap is not None and gap < API_OUTAGE_ALERT:
            stdout.write(f'⚠️ 공공데이터 API 오류로 이번 주기 건너뜀 '
                         f'(마지막 성공 {gap.total_seconds() / 60:.0f}분 전): {e}')
            return
        raise CommandError(str(e))
    status.save()

    transitions = recompute_all(now)
    record_samples(now)
    _notify_cleared(transitions, now, stdout)
    _notify_favorites(transitions, now, stdout)
    favorite_alerts.notify_completed(fav_before, now, stdout)

    save = os.getenv('APARTMENT_STATUS_SAVE') == '1'
    count = _apply_apartments(feed, tracked, now, save=save)
    stdout.write(f'  🏢 아파트 충전기 {count}대 ' + ('갱신' if save else '갱신 대상(재기만 함, 저장 안 함)')
                 + f' · 이번 피드 {len(feed)}건')

    ChargerStatusLog.objects.filter(checked_at__lt=now - LOG_RETENTION).delete()

    levels = {}
    for level in StationCongestion.objects.values_list('level', flat=True):
        levels[level] = levels.get(level, 0) + 1
    known_rest   = ChargerState.objects.filter(stat_id__in=rest_ids).count()
    known_bypass = ChargerState.objects.filter(stat_id__in=bypass_ids).values('stat_id').distinct().count()
    stdout.write(
        f'✅ {now.astimezone(ev_api.KST):%H:%M} 증분 변화 {changed}건 · 휴게소 충전기 {known_rest}대 · '
        f'우회 충전소 {known_bypass}/{len(bypass_ids)}곳 상태 보유 · 혼잡도 {levels} · 전국 급속 {len(public_ids)}곳 추적'
    )


class Command(BaseCommand):
    help = '휴게소 충전기 상태 폴링 → 혼잡도 계산 → 혼잡 해소 알림 (전국 급속 충전기는 갱신만, 생성 안 함)'

    def add_arguments(self, parser):
        parser.add_argument('--api-key', default=None, help='미지정 시 PUBLIC_DATA_API_KEY')
        parser.add_argument('--loop', action='store_true', help='상주하며 주기 실행')
        parser.add_argument('--interval', type=int, default=300, help='--loop 주기(초), 기본 300')
        parser.add_argument('--baseline', action='store_true', help='기준선 동기화를 강제로 실행')
        parser.add_argument('--period', type=int, default=None,
                            help='증분 조회 범위(분, 2~10). 크론처럼 실행 간격이 들쭉날쭉하면 10을 권장')

    def handle(self, *args, **options):
        api_key = options['api_key'] or os.getenv('PUBLIC_DATA_API_KEY')
        if not api_key:
            raise CommandError('--api-key 또는 PUBLIC_DATA_API_KEY 환경 변수가 필요해요.')

        if not options['loop']:
            # 크론 1회 실행: 실행 간격이 들쭉날쭉해도 공백이 생기지 않게 최대 범위(10분)를 기본으로
            run_cycle(api_key, self.stdout, force_baseline=options['baseline'],
                      interval_sec=options['interval'], period=options['period'] or 10)
            return

        interval = max(60, options['interval'])
        self.stdout.write(f'⚡ 폴링 워커 시작 ({interval}초 간격)')
        force = options['baseline']
        while True:
            started = time.monotonic()
            close_old_connections()
            try:
                run_cycle(api_key, self.stdout, force_baseline=force, interval_sec=interval,
                          period=options['period'])
                force = False
            except Exception as e:  # 한 주기 실패로 워커가 죽지 않게 한다
                logger.exception('폴링 주기 실패')
                self.stderr.write(f'❌ 폴링 실패: {e}')
            time.sleep(max(5, interval - (time.monotonic() - started)))
