"""내 충전소 충전 완료 알림.

폴러가 상태를 갱신하기 전에 snapshot()으로 알림을 신청한 즐겨찾기의 충전기 상태를 떠 두고,
갱신 뒤 notify_completed()가 충전중(3) → 충전가능(2)으로 바뀐 '내 차에 맞는' 충전기가 있는
즐겨찾기의 주인에게 "충전이 완료된 곳이 있어요" 메시지를 보낸다.

- 통신이상·점검 등(1/4/5/9)에서 2로 바뀐 것은 알리지 않는다.
- 커넥터는 매 주기 UserSetting에서, 최소 출력은 신청 때 받은 값(notify_min_kw)으로 거른다.
- 한 주기에 사람당 한 건: 신청이 가장 오래된 즐겨찾기만 보내고 그 신청만 닫는다.
"""
from chargeflow.models import ChargerState, FavoriteAlertFeedback, FavoriteStation, UserSetting
from chargeflow.services import toss_notify
from chargeflow.services.car_match import matches_car
from chargeflow.services.favorites import SUBSCRIPTION_TTL, stat_ids_for

_CHARGING, _AVAILABLE = '3', '2'


def _active(now):
    return FavoriteStation.objects.filter(notify_active=True, notify_subscribed_at__gte=now - SUBSCRIPTION_TTL)


def _states(stat_ids):
    return {
        (sid, cid): (stat, chger_type, output_kw)
        for sid, cid, stat, chger_type, output_kw in ChargerState.objects.filter(stat_id__in=stat_ids)
        .values_list('stat_id', 'charger_id', 'stat', 'chger_type', 'output_kw')
    }


def subscribe(fav, min_kw, now):
    fav.notify_active, fav.notify_subscribed_at, fav.notify_min_kw, fav.notified_at = True, now, min_kw, None
    fav.save(update_fields=['notify_active', 'notify_subscribed_at', 'notify_min_kw', 'notified_at'])


def unsubscribe(fav):
    fav.notify_active = False
    fav.save(update_fields=['notify_active'])


def snapshot(now):
    """활성 신청이 있는 즐겨찾기의 {(stat_id, charger_id): stat}."""
    stat_ids = set()
    for fav in _active(now):
        stat_ids.update(stat_ids_for(fav))
    if not stat_ids:
        return {}
    return {key: stat for key, (stat, _, _) in _states(stat_ids).items()}


def _finished_for(fav, done, connector):
    """이 즐겨찾기에서 충전이 끝난, 내 차에 맞는 충전기가 있나."""
    ids = set(stat_ids_for(fav))
    return any(sid in ids and matches_car(chger_type, kw, connector, fav.notify_min_kw)
               for (sid, _), (chger_type, kw) in done.items())


def notify_completed(before, now, stdout):
    """보낸 메시지 수를 돌려준다. 발송 성공 여부와 무관하게 보낸 신청은 끝낸다."""
    expired = FavoriteStation.objects.filter(
        notify_active=True, notify_subscribed_at__lt=now - SUBSCRIPTION_TTL,
    ).update(notify_active=False)

    finished = [key for key, stat in before.items() if stat == _CHARGING]
    sent = 0
    if finished:
        after = _states({sid for sid, _ in finished})
        done = {key: (after[key][1], after[key][2]) for key in finished
                if key in after and after[key][0] == _AVAILABLE}
        if done:
            subs = list(_active(now).order_by('notify_subscribed_at', 'id'))
            connectors = dict(UserSetting.objects.filter(user_key__in={f.user_key for f in subs})
                              .values_list('user_key', 'connector'))
            notified_users = set()
            for fav in subs:
                if fav.user_key in notified_users:
                    continue
                if not _finished_for(fav, done, connectors.get(fav.user_key, '')):
                    continue
                notified_users.add(fav.user_key)
                if toss_notify.send_charge_done_message(fav.user_key, fav.name):
                    sent += 1
                    FavoriteAlertFeedback.objects.create(user_key=fav.user_key, favorite=fav,
                                                         name=fav.name, notified_at=now)
                fav.notify_active, fav.notified_at = False, now
                fav.save(update_fields=['notify_active', 'notified_at'])
    if sent or expired:
        stdout.write(f'  ⭐ 내 충전소 알림 {sent}건 / 만료 신청 {expired}건')
    return sent
