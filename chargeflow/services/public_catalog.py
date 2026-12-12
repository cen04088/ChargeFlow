"""
전국 충전소 목록(PublicStation) 반영
====================================================================
공공데이터 충전기 항목(dict)을 받아 충전소(급속·완속·공동주택)와 그 충전기 상태를
upsert하는 순수 서비스. 네트워크 호출은 하지 않는다.
"""
import math
from collections import defaultdict
from datetime import timedelta
from itertools import islice

from django.db import connection, transaction

from chargeflow.models import ChargerState, PublicStation
from chargeflow.services import ev_api

FAST_KW = 50
BATCH_SIZE = 2000
VALID_STATS = {'1', '2', '3', '4', '5', '9'}


def output_kw(item):
    try:
        return int(float(item.get('output') or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _coord(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v != 0 else None


def is_cataloged(item):
    """삭제·고속도로 휴게소(기존 추적 대상)·좌표 없음만 뺀다.
    공동주택(H0)과 이용 제한 충전소도 담는다 — 주변 검색에서 따로 거른다."""
    if item.get('delYn') == 'Y':
        return False
    if item.get('kindDetail') == ev_api.KIND_HIGHWAY_REST_AREA or '휴게소' in (item.get('statNm') or ''):
        return False
    return _coord(item.get('lat')) is not None and _coord(item.get('lng')) is not None


def _chunks(iterable, size):
    it = iter(iterable)
    while chunk := list(islice(it, size)):
        yield chunk


def _ids(item):
    return str(item.get('statId') or '').strip(), str(item.get('chgerId') or '').strip()


def sync_items(items, now):
    # 충전소·충전기 ID가 없는 항목은 건너뛴다 (한 항목 때문에 지역 전체가 실패하지 않게)
    items = [it for it in items if all(_ids(it))]
    stations = defaultdict(dict)  # statId -> {chgerId: item}
    for it in items:
        if is_cataloged(it):
            sid, cid = _ids(it)
            stations[sid][cid] = it

    station_rows, charger_rows = [], []
    for sid, chargers in stations.items():
        rows = list(chargers.values())
        first = rows[0]
        station_rows.append(PublicStation(
            stat_id=sid,
            name=(first.get('statNm') or '').strip()[:100],
            address=(first.get('addr') or '').strip()[:200],
            latitude=round(_coord(first['lat']), 6),
            longitude=round(_coord(first['lng']), 6),
            operator=(first.get('busiNm') or '')[:50],
            open_hours=(first.get('useTime') or '')[:50],
            connectors=ev_api.connectors_for(r.get('chgerType') for r in rows),
            power_kw=max(output_kw(r) for r in rows),
            charger_count=len(rows),
            fast_count=sum(1 for r in rows if output_kw(r) >= FAST_KW),
            slow_count=sum(1 for r in rows if output_kw(r) < FAST_KW),
            kind=(first.get('kind') or '')[:4],
            limited=any(r.get('limitYn') == 'Y' for r in rows),
            is_active=True,
            updated_at=now,
        ))
        for cid, r in chargers.items():
            stat = str(r.get('stat') or '').strip()
            if stat not in VALID_STATS:
                stat = '9'
            charger_rows.append(ChargerState(
                stat_id=sid, charger_id=cid, stat=stat,
                stat_updated_at=ev_api.parse_stat_updated(r.get('statUpdDt')),
                charging_since=ev_api.parse_stat_updated(r.get('nowTsdt')) if stat == '3' else None,
                chger_type=(r.get('chgerType') or '')[:2],
                zcode=(r.get('zcode') or '')[:2],
                output_kw=output_kw(r),
                synced_at=now,
            ))

    with transaction.atomic():
        for batch in _chunks(station_rows, BATCH_SIZE):
            PublicStation.objects.bulk_create(
                batch, update_conflicts=True, unique_fields=['stat_id'],
                update_fields=['name', 'address', 'latitude', 'longitude', 'operator', 'open_hours',
                               'connectors', 'power_kw', 'charger_count', 'fast_count', 'slow_count',
                               'kind', 'limited', 'is_active', 'updated_at'])
        # 스캔 도중 폴러가 더 새로운 상태를 저장했다면 그 상태는 되돌리지 않는다
        newer = _existing_newer(charger_rows)
        fresh = [r for r in charger_rows if (r.stat_id, r.charger_id) not in newer]
        kept = [r for r in charger_rows if (r.stat_id, r.charger_id) in newer]
        for batch in _chunks(fresh, BATCH_SIZE):
            ChargerState.objects.bulk_create(
                batch, update_conflicts=True, unique_fields=['stat_id', 'charger_id'],
                update_fields=['stat', 'stat_updated_at', 'charging_since', 'chger_type',
                               'zcode', 'output_kw', 'synced_at'])
        for batch in _chunks(kept, BATCH_SIZE):
            ChargerState.objects.bulk_create(
                batch, update_conflicts=True, unique_fields=['stat_id', 'charger_id'],
                update_fields=['chger_type', 'zcode', 'output_kw', 'synced_at'])
    return set(stations)


def _existing_newer(charger_rows):
    """이미 저장된 상태 시각이 스캔 항목보다 더 새로운 충전기 키 집합."""
    incoming = {(r.stat_id, r.charger_id): r.stat_updated_at for r in charger_rows}
    newer = set()
    for sids in _chunks({sid for sid, _ in incoming}, 500):
        for sid, cid, existing in ChargerState.objects.filter(stat_id__in=sids).values_list(
                'stat_id', 'charger_id', 'stat_updated_at'):
            key = (sid, cid)
            if key not in incoming or existing is None:
                continue
            new = incoming[key]
            if new is None or existing > new:
                newer.add(key)
    return newer


def deactivate_missing(seen):
    """seen에 없는 활성 충전소를 비활성화한다. 전국 규모에서 NOT IN 파라미터 한도를
    넘지 않도록 파이썬에서 차집합을 구해 500개씩 갱신한다."""
    missing = set(PublicStation.objects.filter(is_active=True).values_list('stat_id', flat=True)) - set(seen)
    count = 0
    for chunk in _chunks(sorted(missing), 500):
        count += PublicStation.objects.filter(stat_id__in=chunk, is_active=True).update(is_active=False)
    return count


def freshness_report(now):
    """활성 충전소 중 급속 충전기의 상태 신선도 (실측 보고용)."""
    active = PublicStation.objects.filter(is_active=True)
    chargers = ChargerState.objects.filter(
        stat_id__in=active.values('stat_id'), output_kw__gte=FAST_KW)
    total = chargers.count()

    def within(delta):
        if not total:
            return 0.0
        return chargers.filter(stat_updated_at__gte=now - delta).count() / total

    db_mb = None
    if connection.vendor == 'postgresql':
        with connection.cursor() as cur:
            cur.execute('SELECT pg_database_size(current_database())')
            db_mb = round(cur.fetchone()[0] / 1024 / 1024, 1)
    return {
        'stations': active.count(),
        'chargers': total,
        'within_30m': within(timedelta(minutes=30)),
        'within_2h': within(timedelta(hours=2)),
        'within_12h': within(timedelta(hours=12)),
        'db_mb': db_mb,
    }
