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


# 상태는 그대로이고 보고 시각만 새로 온 충전기를 다시 저장하는 최소 간격.
# 공용은 폴러가 시각을 갱신하고, 공동주택은 30일 안의 마지막 상태를 쓰므로(nearby.APARTMENT_STALE) 드물게만 쓴다.
REPORT_TIME_GAP = timedelta(hours=1)
APARTMENT_REPORT_TIME_GAP = timedelta(days=7)

STATION_FIELDS = ['name', 'address', 'latitude', 'longitude', 'operator', 'open_hours', 'connectors', 'power_kw',
                  'charger_count', 'fast_count', 'slow_count', 'kind', 'limited', 'is_active']
DETAIL_FIELDS = ['chger_type', 'zcode', 'output_kw']


def _comparable(field, value):
    return round(float(value), 6) if field in ('latitude', 'longitude') else value


def _changed_stations(rows):
    """새 충전소이거나 저장된 값과 다른 충전소만."""
    changed = []
    for batch in _chunks(rows, 500):
        stored = {v[0]: v[1:] for v in PublicStation.objects.filter(
            stat_id__in=[r.stat_id for r in batch]).values_list('stat_id', *STATION_FIELDS)}
        for r in batch:
            old = stored.get(r.stat_id)
            if old is None or any(_comparable(f, o) != _comparable(f, getattr(r, f))
                                  for f, o in zip(STATION_FIELDS, old)):
                changed.append(r)
    return changed


def _changed_chargers(rows, apartments):
    """(상태까지 저장할 줄, 종류·출력만 저장할 줄). 바뀐 것이 없는 줄은 뺀다.
    스캔 도중 폴러가 더 새로운 상태를 저장했다면 그 상태는 되돌리지 않는다."""
    by_station = defaultdict(list)
    for r in rows:
        by_station[r.stat_id].append(r)
    full, details = [], []
    for sids in _chunks(by_station, 500):
        stored = {(v[0], v[1]): v[2:] for v in ChargerState.objects.filter(stat_id__in=sids).values_list(
            'stat_id', 'charger_id', 'stat', 'stat_updated_at', 'charging_since', *DETAIL_FIELDS)}
        for sid in sids:
            gap = APARTMENT_REPORT_TIME_GAP if sid in apartments else REPORT_TIME_GAP
            for r in by_station[sid]:
                old = stored.get((sid, r.charger_id))
                if old is None:
                    full.append(r)
                    continue
                stat, reported, since, *detail = old
                detail_changed = detail != [getattr(r, f) for f in DETAIL_FIELDS]
                new = r.stat_updated_at
                if reported is not None and (new is None or reported > new):
                    if detail_changed:
                        details.append(r)
                elif (detail_changed or stat != r.stat or since != r.charging_since
                      or (new is not None and (reported is None or new - reported >= gap))):
                    full.append(r)
    return full, details


def sync_items(items, now, writes=None):
    """반영한 충전소 stat_id 집합을 돌려준다. 바뀐 줄만 저장해 DB 디스크 사용을 아낀다.
    writes(dict)를 주면 실제로 저장한 줄 수를 stations·chargers에 더한다."""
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

    apartments = {r.stat_id for r in station_rows if r.kind == 'H0'}
    with transaction.atomic():
        station_rows = _changed_stations(station_rows)
        for batch in _chunks(station_rows, BATCH_SIZE):
            PublicStation.objects.bulk_create(
                batch, update_conflicts=True, unique_fields=['stat_id'],
                update_fields=[*STATION_FIELDS, 'updated_at'])
        full, details = _changed_chargers(charger_rows, apartments)
        for batch in _chunks(full, BATCH_SIZE):
            ChargerState.objects.bulk_create(
                batch, update_conflicts=True, unique_fields=['stat_id', 'charger_id'],
                update_fields=['stat', 'stat_updated_at', 'charging_since', *DETAIL_FIELDS, 'synced_at'])
        for batch in _chunks(details, BATCH_SIZE):
            ChargerState.objects.bulk_create(
                batch, update_conflicts=True, unique_fields=['stat_id', 'charger_id'],
                update_fields=[*DETAIL_FIELDS, 'synced_at'])
    if writes is not None:
        writes['stations'] = writes.get('stations', 0) + len(station_rows)
        writes['chargers'] = writes.get('chargers', 0) + len(full) + len(details)
    return set(stations)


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
