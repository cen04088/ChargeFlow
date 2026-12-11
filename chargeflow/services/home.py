"""우리 단지: 공동주택(H0) 충전소를 주소 단위로 묶어 한 단지로 다룬다."""
from collections import OrderedDict

from django.db.models import Q

from chargeflow.models import HomeAlertFeedback, HomeAlertSubscription, HomeComplex, PublicStation
from chargeflow.services import home_alerts, toss_notify
from chargeflow.services.nearby import charger_rows_for, station_status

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


def complex_status(complex_, now):
    """단지의 활성 공동주택 충전소에 속한 모든 충전기로 빈 대수를 센다.
    충전소가 없거나 상태가 모두 오래돼 판정할 수 없으면 None."""
    stat_ids = [st.stat_id for st in stations_for_address(complex_.address)]
    if not stat_ids:
        return None
    rows = [row for found in charger_rows_for(stat_ids).values() for row in found]
    status = station_status(rows, now)
    if status is None:
        return None
    # 분모는 상태를 확인한 대수만 — 오래 보고하지 않은 충전기를 '꽉 참'에 섞지 않는다
    judged = status['available'] + status['charging'] + status['offline']
    return {**status, 'total': judged, 'unknown': len(rows) - judged}


def deliverable(user_key):
    """토스 사용자이고, 알림 템플릿이 승인·설정돼 있어야 실제로 받을 수 있다."""
    return (toss_notify.recipient_header(user_key) is not None
            and toss_notify.is_configured('TOSS_TEMPLATE_HOME_CHARGE_DONE'))


def _notify(complex_, now):
    return {'active': home_alerts.is_subscribed(complex_.user_key, now),
            'deliverable': deliverable(complex_.user_key)}


def serialize_home(complex_, now):
    if complex_ is None:
        return {'complex': None}
    stations = stations_for_address(complex_.address)
    first = stations[0] if stations else None
    return {'complex': {
        'address': complex_.address,
        'name': complex_.name,
        'latitude': str(first.latitude) if first else None,
        'longitude': str(first.longitude) if first else None,
        'status': complex_status(complex_, now),
        'notify': _notify(complex_, now),
        'pending_feedback': home_alerts.pending_feedback(complex_.user_key, now),
    }}


def register(user_key, address, now):
    """주소의 공동주택 충전소를 우리 단지로 등록(있으면 덮어씀). 충전소가 없으면 None."""
    stations = stations_for_address(address)
    if not stations:
        return None
    complex_, _ = HomeComplex.objects.update_or_create(
        user_key=user_key,
        defaults={'address': address, 'name': _group(stations)['name'], 'consented_at': now},
    )
    return complex_


def unregister(user_key):
    """등록과 함께 알림 신청·응답 기록까지 지운다."""
    HomeAlertSubscription.objects.filter(user_key=user_key).delete()
    HomeAlertFeedback.objects.filter(user_key=user_key).delete()
    HomeComplex.objects.filter(user_key=user_key).delete()
