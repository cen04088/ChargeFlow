"""우리 단지: 공동주택(H0) 충전소를 주소 단위로 묶어 한 단지로 다룬다."""
from collections import OrderedDict

from django.db.models import Q

from chargeflow.models import PublicStation

MIN_QUERY = 2
MAX_STATIONS_SCANNED = 300


def _clean(q):
    return (q or '').strip()


def stations_for_address(address):
    return list(PublicStation.objects.filter(is_active=True, kind='H0', address=address).order_by('stat_id'))


def _group(stations):
    first = stations[0]
    return {
        'address': first.address,
        'name': min((s.name for s in stations), key=len),
        'latitude': str(first.latitude),
        'longitude': str(first.longitude),
        'stat_ids': [s.stat_id for s in stations],
        'station_count': len(stations),
        'charger_count': sum(s.charger_count for s in stations),
        'slow_count': sum(s.slow_count for s in stations),
    }


def search_complexes(q, limit=20):
    """이름 또는 주소에 q가 들어간 단지 목록. q가 2글자 미만이면 조회하지 않는다."""
    q = _clean(q)
    if len(q) < MIN_QUERY:
        return []
    rows = (PublicStation.objects
            .filter(is_active=True, kind='H0')
            .exclude(address='')
            .filter(Q(name__icontains=q) | Q(address__icontains=q))
            .order_by('address', 'stat_id')[:MAX_STATIONS_SCANNED])
    groups = OrderedDict()
    for st in rows:
        groups.setdefault(st.address, []).append(st)
    return [_group(stations) for stations in list(groups.values())[:limit]]
