"""내 차에 맞는 충전기 판정: 사용자 커넥터 설정과 최소 출력으로 충전기 한 대씩 거른다.

- chgerType 02(AC완속)와 빈 값(정보 없음)은 어떤 커넥터에도 맞는다고 본다.
  국내 차는 AC완속을 모두 꽂을 수 있고, 모르는 것을 빼면 단지 충전기가 모두 사라진다.
- 최소 출력은 급속(50kW 이상) 충전기에만 적용한다. 완속·출력 모름은 늘 센다.
"""
from chargeflow.models import ChargerState
from chargeflow.services.ev_api import CHGER_TYPE_CONNECTORS
from chargeflow.services.nearby import FAST_KW, ID_CHUNK

_ANY_CONNECTOR = {'', '02'}


def matches_car(chger_type, output_kw, connector, min_kw):
    chger_type = (chger_type or '').strip()
    if connector and chger_type not in _ANY_CONNECTOR:
        if connector not in CHGER_TYPE_CONNECTORS.get(chger_type, set()):
            return False
    if min_kw and output_kw is not None and output_kw >= FAST_KW and output_kw < min_kw:
        return False
    return True


def matching_rows(stat_ids, connector, min_kw):
    """{stat_id: [(stat, stat_updated_at), ...]} — nearby.charger_rows_for와 같은 모양, 맞는 충전기만."""
    stat_ids = list(stat_ids)
    found = {sid: [] for sid in stat_ids}
    for i in range(0, len(stat_ids), ID_CHUNK):
        rows = (ChargerState.objects.filter(stat_id__in=stat_ids[i:i + ID_CHUNK])
                .values_list('stat_id', 'stat', 'stat_updated_at', 'chger_type', 'output_kw'))
        for stat_id, stat, updated_at, chger_type, output_kw in rows:
            if matches_car(chger_type, output_kw, connector, min_kw):
                found[stat_id].append((stat, updated_at))
    return found
