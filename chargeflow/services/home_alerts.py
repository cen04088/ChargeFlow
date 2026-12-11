"""우리 단지 충전 완료 알림.

폴러가 상태를 갱신하기 전에 snapshot()으로 구독자 단지 충전기 상태를 떠 두고,
갱신 뒤 notify_completed()가 충전중(3) → 충전가능(2)으로 바뀐 충전기가 있는 단지의
구독자에게 "충전이 완료된 곳이 있어요" 메시지를 한 번 보낸다.
통신이상·점검 등(1/4/5/9)에서 2로 바뀐 것은 알리지 않는다.
"""
from datetime import timedelta

from chargeflow.models import ChargerState, HomeAlertSubscription, HomeComplex, PublicStation
from chargeflow.services import toss_notify

HOME_SUBSCRIPTION_TTL = timedelta(hours=12)
_CHARGING, _AVAILABLE = '3', '2'


def _active_subs(now):
    return HomeAlertSubscription.objects.filter(
        is_active=True, subscribed_at__gte=now - HOME_SUBSCRIPTION_TTL)


def _stat_ids_by_address(addresses):
    by_address = {}
    rows = PublicStation.objects.filter(is_active=True, kind='H0', address__in=addresses)
    for address, stat_id in rows.values_list('address', 'stat_id'):
        by_address.setdefault(address, set()).add(stat_id)
    return by_address


def _states(stat_ids):
    return {
        (sid, cid): stat
        for sid, cid, stat in ChargerState.objects.filter(stat_id__in=stat_ids)
        .values_list('stat_id', 'charger_id', 'stat')
    }


def snapshot(now):
    """활성 구독자 단지의 {(stat_id, charger_id): stat}."""
    keys = list(_active_subs(now).values_list('user_key', flat=True))
    if not keys:
        return {}
    addresses = set(HomeComplex.objects.filter(user_key__in=keys).values_list('address', flat=True))
    stat_ids = set().union(*_stat_ids_by_address(addresses).values()) if addresses else set()
    return _states(stat_ids) if stat_ids else {}


def notify_completed(before, now, stdout):
    """보낸 메시지 수를 돌려준다. 발송 성공 여부와 무관하게 해당 구독은 끝낸다."""
    expired = HomeAlertSubscription.objects.filter(
        is_active=True, subscribed_at__lt=now - HOME_SUBSCRIPTION_TTL,
    ).update(is_active=False)

    finished = {key for key, stat in before.items() if stat == _CHARGING}
    sent = 0
    if finished:
        after = _states({sid for sid, _ in finished})
        done = {key for key in finished if after.get(key) == _AVAILABLE}
        done_ids = {sid for sid, _ in done}
        if done_ids:
            subs = list(_active_subs(now))
            complexes = {c.user_key: c for c in HomeComplex.objects.filter(user_key__in=[s.user_key for s in subs])}
            by_address = _stat_ids_by_address({c.address for c in complexes.values()})
            for sub in subs:
                complex_ = complexes.get(sub.user_key)
                if complex_ is None or not (by_address.get(complex_.address, set()) & done_ids):
                    continue
                if toss_notify.send_home_charge_done_message(sub.user_key, complex_.name):
                    sent += 1
                    on_sent(sub, complex_, now)
                sub.is_active = False
                sub.notified_at = now
                sub.save(update_fields=['is_active', 'notified_at'])
    if sent or expired:
        stdout.write(f'  🏠 우리 단지 알림 {sent}건 / 만료 신청 {expired}건')
    return sent


def on_sent(sub, complex_, now):
    """발송에 성공한 뒤의 기록 (응답 묻기는 다음 작업에서)."""


def subscribe(user_key, now):
    sub, _ = HomeAlertSubscription.objects.update_or_create(
        user_key=user_key, defaults={'is_active': True, 'subscribed_at': now, 'notified_at': None})
    return sub


def unsubscribe(user_key):
    HomeAlertSubscription.objects.filter(user_key=user_key).update(is_active=False)


def is_subscribed(user_key, now):
    return _active_subs(now).filter(user_key=user_key).exists()
