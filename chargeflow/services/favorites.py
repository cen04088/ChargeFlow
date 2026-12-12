"""내 충전소: 사용자가 별을 단 공용 충전소·아파트 단지(공동주택 충전소 주소 묶음) 목록.

빈 대수는 내 차 설정(커넥터·최소 출력)에 맞는 충전기만 센다. 급속/완속 보기 선택은 쓰지 않는다.
"""
from collections import OrderedDict
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q

from chargeflow.models import FavoriteAlertFeedback, FavoriteStation, PublicStation
from chargeflow.services import toss_notify
from chargeflow.services.car_match import matching_rows
from chargeflow.services.nearby import _to_dict, station_status

MAX_FAVORITES = 10
MIN_QUERY = 2
MAX_STATIONS_SCANNED = 300
NOTIFY_COOLDOWN = timedelta(hours=3)    # 같은 곳은 이 안에 다시 알리지 않는다
FEEDBACK_WINDOW = timedelta(hours=24)   # 이 안에 받은 알림만 응답을 묻는다
NOTIFY_TEMPLATE = 'TOSS_TEMPLATE_HOME_CHARGE_DONE'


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


def _public_station(stat_id):
    return PublicStation.objects.filter(stat_id=stat_id, is_active=True).exclude(kind='H0').first()


def _snapshot(kind, ref):
    """별 다는 순간 복사해 둘 이름·주소·좌표. 대상이 없으면 None."""
    if kind == FavoriteStation.STATION:
        st = _public_station(ref)
        if st is None:
            return None
        return {'name': st.name, 'address': st.address, 'latitude': st.latitude, 'longitude': st.longitude}
    if kind == FavoriteStation.COMPLEX:
        stations = stations_for_address(ref)
        if not stations:
            return None
        g = _group(stations)
        return {'name': g['name'], 'address': ref,
                'latitude': stations[0].latitude, 'longitude': stations[0].longitude}
    return None


def add(user_key, kind, ref, now):
    """(즐겨찾기, None) 또는 (None, 'not_found' | 'limit'). 이미 있으면 그 행을 그대로 돌려준다."""
    ref = _clean(ref)
    existing = FavoriteStation.objects.filter(user_key=user_key, kind=kind, ref=ref).first()
    if existing:
        return existing, None
    snap = _snapshot(kind, ref)
    if snap is None:
        return None, 'not_found'
    if FavoriteStation.objects.filter(user_key=user_key).count() >= MAX_FAVORITES:
        return None, 'limit'
    try:
        with transaction.atomic():
            fav = FavoriteStation.objects.create(
                user_key=user_key, kind=kind, ref=ref,
                consented_at=now if kind == FavoriteStation.COMPLEX else None, **snap)
    except IntegrityError:  # 같은 별을 동시에 두 번 누름
        return FavoriteStation.objects.get(user_key=user_key, kind=kind, ref=ref), None
    return fav, None


def remove(user_key, fav_id):
    # 알림 응답에도 장소 이름이 남으므로 함께 지운다(빼면 즉시 삭제)
    FavoriteAlertFeedback.objects.filter(user_key=user_key, favorite_id=fav_id).delete()
    deleted, _ = FavoriteStation.objects.filter(user_key=user_key, pk=fav_id).delete()
    return bool(deleted)


def stat_ids_for(fav):
    if fav.kind == FavoriteStation.STATION:
        return [fav.ref] if _public_station(fav.ref) else []
    return [st.stat_id for st in stations_for_address(fav.ref)]


def _count(rows, now):
    """맞는 충전기 rows로 {available, charging, offline, unknown, total, matched}. 판정 불가면 None."""
    if not rows:
        return {'available': 0, 'charging': 0, 'offline': 0, 'unknown': 0, 'total': 0, 'matched': 0}
    status = station_status(rows, now)
    if status is None:
        return None
    # 분모는 상태를 확인한 대수만 — 오래 보고하지 않은 충전기를 '꽉 참'에 섞지 않는다
    judged = status['available'] + status['charging'] + status['offline']
    return {'available': status['available'], 'charging': status['charging'], 'offline': status['offline'],
            'unknown': len(rows) - judged, 'total': judged, 'matched': len(rows)}


def favorite_status(fav, connector, min_kw, now):
    """충전소가 없으면(비활성 등) None. 맞는 충전기가 없으면 matched 0."""
    stat_ids = stat_ids_for(fav)
    if not stat_ids:
        return None
    rows = [row for found in matching_rows(stat_ids, connector, min_kw).values() for row in found]
    return _count(rows, now)


def deliverable(user_key):
    """토스 사용자이고, 알림 템플릿이 승인·설정돼 있어야 실제로 받을 수 있다."""
    return toss_notify.recipient_header(user_key) is not None and toss_notify.is_configured(NOTIFY_TEMPLATE)


def is_subscribed(fav, now):
    # 켜 두면 끌 때까지 유지된다
    return bool(fav.notify_active)


def refresh_notify_min_kw(user_key, min_kw):
    """앱의 최소 출력 설정은 서버에 없으므로, 목록을 받을 때 켜 둔 알림의 기준을 맞춘다."""
    FavoriteStation.objects.filter(user_key=user_key, notify_active=True).exclude(
        notify_min_kw=min_kw).update(notify_min_kw=min_kw)


def _coord(value):
    return None if value is None else str(value)


def serialize_list(user_key, connector, min_kw, now):
    can_deliver = deliverable(user_key)
    items = []
    for fav in FavoriteStation.objects.filter(user_key=user_key):
        items.append({
            'id': fav.pk, 'kind': fav.kind, 'ref': fav.ref, 'name': fav.name, 'address': fav.address,
            'latitude': _coord(fav.latitude), 'longitude': _coord(fav.longitude),
            'status': favorite_status(fav, connector, min_kw, now),
            'notify': {'active': is_subscribed(fav, now), 'deliverable': can_deliver},
        })
    return {'favorites': items, 'pending_feedback': pending_feedback(user_key, now), 'max': MAX_FAVORITES}


def station_detail(stat_id, connector, min_kw, now):
    """필터(반경·속도) 없이 공용 충전소 하나를 주변 검색 결과와 같은 모양으로. H0나 없으면 None."""
    st = _public_station(stat_id)
    if st is None:
        return None
    rows = matching_rows([stat_id], connector, min_kw)[stat_id]
    status = station_status(rows, now) or {
        'available': 0, 'charging': 0, 'offline': 0, 'total': len(rows),
        'state': 'unavailable', 'checked_at': None,
    }
    return _to_dict(0, st, status)


def pending_feedback(user_key, now):
    fb = (FavoriteAlertFeedback.objects
          .filter(user_key=user_key, answered_at__isnull=True, notified_at__gte=now - FEEDBACK_WINDOW)
          .order_by('-notified_at').first())
    return {'id': fb.id, 'notified_at': fb.notified_at.isoformat(), 'name': fb.name} if fb else None


def answer_feedback(user_key, feedback_id, had_spot, now):
    """False: 그 사용자의 기록이 아님. 이미 답한 기록은 덮어쓰지 않는다."""
    fb = FavoriteAlertFeedback.objects.filter(user_key=user_key, pk=feedback_id).first()
    if fb is None:
        return False
    if fb.answered_at is None:
        fb.had_spot, fb.answered_at = had_spot, now
        fb.save(update_fields=['had_spot', 'answered_at'])
    return True
