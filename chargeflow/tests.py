from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from chargeflow.management.commands import poll_charger_status as poller
from chargeflow.models import (
    ChargerState, ChargerStatusLog, CongestionNotifySubscription, CongestionSample, Highway, HighwayNode,
    HighwayNodeCharger, FavoriteAlertFeedback, FavoriteStation, PollerStatus, PublicStation, StationCongestion, UserRoute,
)
from chargeflow.services import ev_api
from chargeflow.services.congestion import compute_level, record_samples, recompute_all
from chargeflow.services.nearby import PUBLIC_STALE, feed_is_stale, in_korea, search_nearby, station_status
from chargeflow.services.favorites import search_complexes
from chargeflow.services.public_catalog import deactivate_missing, freshness_report, is_cataloged, sync_items


def item(stat_id, charger_id, stat, upd='20261003120000', zcode='41'):
    return {'statId': stat_id, 'chgerId': charger_id, 'stat': stat, 'statUpdDt': upd, 'zcode': zcode}


class Fixture(TestCase):
    def setUp(self):
        hw = Highway.objects.create(code='gyeongbu', name='경부고속도로')

        def node(direction, seq, node_type, name, lat=37.0, lng=127.0):
            return HighwayNode.objects.create(
                highway=hw, node_type=node_type, direction=direction, sequence=seq,
                name=name, latitude=lat, longitude=lng, distance_from_start_km=seq,
            )

        self.ra_down = node('DOWN', 2, 'RA', '기흥휴게소', 37.2, 127.1)
        self.ra_up   = node('UP', 2, 'RA', '기흥휴게소', 37.2, 127.1)
        self.ra_far  = node('DOWN', 3, 'RA', '망향휴게소', 36.8, 127.2)
        # 기흥은 상하행 공용 충전소(ST1), 망향은 단독(ST2)
        for ra in (self.ra_down, self.ra_up):
            HighwayNodeCharger.objects.create(ra_node=ra, stat_id='ST1', stat_name='기흥', charger_cnt=3)
        HighwayNodeCharger.objects.create(ra_node=self.ra_far, stat_id='ST2', stat_name='망향', charger_cnt=2)

    def run_poll(self, baseline_items=(), status_items=(), force_baseline=False, station_items=None):
        """baseline_items: 휴게소 분류 응답, station_items: statId별 개별 조회 응답"""
        station_items = station_items or {}
        with mock.patch.object(poller.ev_api, 'fetch_rest_area_chargers',
                               return_value=list(baseline_items)), \
             mock.patch.object(poller.ev_api, 'fetch_station',
                               side_effect=lambda key, sid: station_items.get(sid, [])) as station, \
             mock.patch.object(poller.ev_api, 'fetch_status_changes',
                               return_value=list(status_items)):
            poller.run_cycle('KEY', StringIO(), force_baseline=force_baseline)
        return station


class ComputeLevelTests(TestCase):
    def test_levels(self):
        self.assertEqual(compute_level(0, 0, 0), 'unknown')
        self.assertEqual(compute_level(0, 0, 2), 'unavailable')
        self.assertEqual(compute_level(0, 3, 0), 'jammed')
        self.assertEqual(compute_level(1, 3, 0), 'busy')      # 1/4
        self.assertEqual(compute_level(1, 1, 0), 'normal')    # 1/2
        self.assertEqual(compute_level(3, 1, 1), 'smooth')    # 3/4, 고장 1대는 비율에서 제외


class PollerTests(Fixture):
    def test_first_run_does_baseline_and_ignores_untracked(self):
        self.run_poll(
            baseline_items=[item('ST1', '01', '2'), item('ST1', '02', '3'), item('XX', '01', '2')],
        )
        self.assertEqual(ChargerState.objects.count(), 2)
        self.assertIsNotNone(PollerStatus.objects.get(key='charger').last_baseline_at)

        # 공용 충전소는 상하행 모두 같은 혼잡도
        down = StationCongestion.objects.get(ra_node=self.ra_down)
        up   = StationCongestion.objects.get(ra_node=self.ra_up)
        self.assertEqual((down.available, down.charging, down.level), (1, 1, 'normal'))
        self.assertEqual(up.level, 'normal')
        self.assertEqual(StationCongestion.objects.get(ra_node=self.ra_far).level, 'unknown')

    def test_public_station_is_updated_but_not_created_or_logged(self):
        PublicStation.objects.create(stat_id='PUB00001', name='공영', latitude=37.25, longitude=127.07,
                                     power_kw=100, charger_count=1)
        ChargerState.objects.create(stat_id='PUB00001', charger_id='01', stat='2', output_kw=100)
        items = [{'statId': 'PUB00001', 'chgerId': '01', 'stat': '3', 'statUpdDt': '20261119120000'},
                 {'statId': 'PUB00001', 'chgerId': '99', 'stat': '2', 'statUpdDt': '20261119120000'}]
        poller._apply_items(items, {'PUB00001'}, timezone.now(), create_for=set(), log_for=set())
        self.assertEqual(ChargerState.objects.get(stat_id='PUB00001', charger_id='01').stat, '3')
        self.assertFalse(ChargerState.objects.filter(charger_id='99').exists())
        self.assertFalse(ChargerStatusLog.objects.filter(stat_id='PUB00001').exists())

    def test_defaults_keep_existing_behaviour(self):
        poller._apply_items([{'statId': 'NEW00001', 'chgerId': '01', 'stat': '2'}], {'NEW00001'}, timezone.now())
        self.assertTrue(ChargerState.objects.filter(stat_id='NEW00001').exists())
        self.assertEqual(ChargerStatusLog.objects.filter(stat_id='NEW00001').count(), 1)

    def test_batching_does_not_change_results(self):
        for cid in ('01', '02', '03'):
            ChargerState.objects.create(stat_id='ST1', charger_id=cid, stat='2')
        with mock.patch.object(poller, 'BULK_BATCH_SIZE', 1):
            poller._apply_items([item('ST1', c, '3') for c in ('01', '02', '03')], {'ST1'}, timezone.now())
        self.assertEqual(list(ChargerState.objects.filter(stat_id='ST1').values_list('stat', flat=True)), ['3'] * 3)

    def test_unchanged_chargers_are_not_rewritten(self):
        item1 = {'statId': 'ST1', 'chgerId': '01', 'stat': '2', 'statUpdDt': '20261119120000', 'zcode': '41'}
        poller._apply_items([item1], {'ST1'}, timezone.now())
        first = ChargerState.objects.get(stat_id='ST1', charger_id='01').synced_at

        # 같은 상태가 다시 오면 UPDATE 쿼리 자체가 없어야 한다
        with mock.patch.object(ChargerState.objects, 'bulk_update') as bulk_update:
            poller._apply_items([item1], {'ST1'}, timezone.now())
        self.assertEqual(bulk_update.call_args.args[0], [])
        self.assertEqual(ChargerState.objects.get(stat_id='ST1', charger_id='01').synced_at, first)

        # 상태가 바뀌면 갱신되고 로그도 남는다
        changed = dict(item1, stat='3', statUpdDt='20261119121000')
        poller._apply_items([changed], {'ST1'}, timezone.now())
        row = ChargerState.objects.get(stat_id='ST1', charger_id='01')
        self.assertEqual(row.stat, '3')
        self.assertEqual(ChargerStatusLog.objects.filter(stat_id='ST1', stat='3').count(), 1)

    def test_heartbeat_only_refreshes_report_time_every_30_minutes(self):
        base = {'statId': 'ST1', 'chgerId': '01', 'stat': '2', 'zcode': '41'}
        poller._apply_items([dict(base, statUpdDt='20261119120000')], {'ST1'}, timezone.now())

        # 상태는 그대로, 보고 시각만 10분 뒤 → 저장하지 않음
        poller._apply_items([dict(base, statUpdDt='20261119121000')], {'ST1'}, timezone.now())
        row = ChargerState.objects.get(stat_id='ST1', charger_id='01')
        self.assertEqual(row.stat_updated_at, ev_api.parse_stat_updated('20261119120000'))

        # 30분 이상 지난 보고는 반영해 '확인 시각'이 너무 낡지 않게 한다
        poller._apply_items([dict(base, statUpdDt='20261119123000')], {'ST1'}, timezone.now())
        row.refresh_from_db()
        self.assertEqual(row.stat_updated_at, ev_api.parse_stat_updated('20261119123000'))
        self.assertEqual(ChargerStatusLog.objects.filter(stat_id='ST1').count(), 1)

    def test_public_heartbeat_is_saved_hourly(self):
        first = ev_api.parse_stat_updated('20261119120000')
        ChargerState.objects.create(stat_id='PUB1', charger_id='01', stat='2', zcode='41', stat_updated_at=first)
        base = {'statId': 'PUB1', 'chgerId': '01', 'stat': '2', 'zcode': '41'}
        for reported, saved in (('20261119124000', first),
                                ('20261119130000', ev_api.parse_stat_updated('20261119130000'))):
            poller._apply_items([dict(base, statUpdDt=reported)], {'PUB1'}, timezone.now(),
                                create_for=set(), log_for=set())
            self.assertEqual(ChargerState.objects.get(stat_id='PUB1').stat_updated_at, saved)

    def test_samples_accumulate_per_rest_area(self):
        now = timezone.now()
        StationCongestion.objects.create(ra_node=self.ra_down, level='jammed', available=0, charging=2)
        StationCongestion.objects.create(ra_node=self.ra_up, level='smooth', available=3, charging=1)
        record_samples(now)
        record_samples(now)
        rows = {s.ra_node_id: (s.samples, s.waiting_samples, s.available_sum) for s in CongestionSample.objects.all()}
        self.assertEqual(rows, {self.ra_down.id: (2, 2, 0.0), self.ra_up.id: (2, 0, 1.5)})

    def test_recompute_query_count_does_not_grow_with_rest_areas(self):
        recompute_all()
        before = StationCongestion.objects.get(ra_node=self.ra_down).updated_at
        with CaptureQueriesContext(connection) as ctx:
            recompute_all()
            record_samples()
        self.assertLess(len(ctx), 14)
        self.assertGreater(StationCongestion.objects.get(ra_node=self.ra_down).updated_at, before)

    def test_apply_items_accepts_generator(self):
        gen = (i for i in [item('ST1', '01', '2')])
        poller._apply_items(gen, {'ST1'}, timezone.now())
        self.assertTrue(ChargerState.objects.filter(stat_id='ST1', charger_id='01').exists())

    def test_run_cycle_tracks_public_stations(self):
        PublicStation.objects.create(stat_id='PUB00001', name='공영', latitude=37.25, longitude=127.07,
                                     power_kw=100, charger_count=1)
        ChargerState.objects.create(stat_id='PUB00001', charger_id='01', stat='2', output_kw=100)
        self.run_poll(
            baseline_items=[item('ST1', '01', '2'), item('ST1', '02', '3')],
            status_items=[item('PUB00001', '01', '3', '20261119120000'),
                          item('PUB00001', '99', '2', '20261119120000'),
                          item('XX', '01', '2')],
        )
        self.assertEqual(ChargerState.objects.get(stat_id='PUB00001', charger_id='01').stat, '3')
        self.assertFalse(ChargerState.objects.filter(stat_id='PUB00001', charger_id='99').exists())
        self.assertFalse(ChargerState.objects.filter(stat_id='XX').exists())
        self.assertFalse(ChargerStatusLog.objects.filter(stat_id='PUB00001').exists())
        # 휴게소 혼잡도는 기존 테스트와 같은 결과
        down = StationCongestion.objects.get(ra_node=self.ra_down)
        self.assertEqual((down.available, down.charging, down.level), (1, 1, 'normal'))
        self.assertEqual(StationCongestion.objects.get(ra_node=self.ra_far).level, 'unknown')

    def test_baseline_fills_missing_stations_by_stat_id(self):
        station = self.run_poll(
            baseline_items=[item('ST1', '01', '2')],
            station_items={'ST2': [item('ST2', '01', '3')]},
        )
        station.assert_called_once_with('KEY', 'ST2')  # 분류에 없는 충전소만 개별 조회
        self.assertEqual(ChargerState.objects.get(stat_id='ST2').stat, '3')

    def test_incremental_update_skips_baseline_and_logs_changes(self):
        self.run_poll(baseline_items=[item('ST1', '01', '2'), item('ST1', '02', '2')])
        with mock.patch.object(poller.ev_api, 'fetch_rest_area_chargers') as info, \
             mock.patch.object(poller.ev_api, 'fetch_status_changes',
                               return_value=[item('ST1', '01', '3', '20261003121000')]):
            poller.run_cycle('KEY', StringIO())
        info.assert_not_called()
        self.assertEqual(ChargerState.objects.get(stat_id='ST1', charger_id='01').stat, '3')
        self.assertEqual(ChargerStatusLog.objects.filter(stat_id='ST1', charger_id='01').count(), 2)

    def test_older_event_does_not_overwrite_newer_state(self):
        self.run_poll(baseline_items=[item('ST1', '01', '3', '20261003121000')])
        self.run_poll(status_items=[item('ST1', '01', '2', '20261003120000')])
        self.assertEqual(ChargerState.objects.get(stat_id='ST1', charger_id='01').stat, '3')

    def test_gap_triggers_light_resync_only(self):
        self.run_poll(baseline_items=[item('ST1', '01', '2')])
        PollerStatus.objects.filter(key='charger').update(
            last_status_at=timezone.now() - timedelta(minutes=11),  # 10분 크론 + 기동 지연
        )
        station = self.run_poll(baseline_items=[item('ST1', '01', '3', '20261003130000')])
        self.assertEqual(ChargerState.objects.get(stat_id='ST1', charger_id='01').stat, '3')
        station.assert_not_called()  # 개별 조회(전체 기준선)는 하루 1회만

    def test_api_error_skips_cycle_unless_outage_is_long(self):
        self.run_poll(baseline_items=[item('ST1', '01', '2')])
        last_ok = PollerStatus.objects.get(key='charger').last_status_at
        err = poller.ev_api.EvApiError('getChargerStatus 요청 실패(3회 시도): HTTP Error 504: Gateway Timeout')

        # 직전 성공이 최근이면 크론을 실패로 끝내지 않는다
        with mock.patch.object(poller.ev_api, 'fetch_status_changes', side_effect=err):
            poller.run_cycle('KEY', StringIO())
        status = PollerStatus.objects.get(key='charger')
        self.assertEqual(status.last_status_at, last_ok)  # 다음 실행이 공백을 보고 다시 맞춘다
        self.assertIn('504', status.last_error)

        # 장애가 1시간을 넘기면 실패로 끝내 알린다
        PollerStatus.objects.filter(key='charger').update(last_status_at=timezone.now() - timedelta(hours=2))
        with mock.patch.object(poller.ev_api, 'fetch_rest_area_chargers', side_effect=err), \
             mock.patch.object(poller.ev_api, 'fetch_status_changes', side_effect=err):
            with self.assertRaises(CommandError):
                poller.run_cycle('KEY', StringIO())

    def test_full_baseline_once_a_day(self):
        self.run_poll(baseline_items=[item('ST1', '01', '2')])
        PollerStatus.objects.filter(key='charger').update(
            last_baseline_at=timezone.now() - timedelta(hours=25),
        )
        station = self.run_poll(baseline_items=[item('ST1', '01', '2')])
        station.assert_called_once_with('KEY', 'ST2')

    def test_cleared_congestion_notifies_and_closes_subscription(self):
        self.run_poll(baseline_items=[item('ST1', '01', '3'), item('ST1', '02', '3')])
        self.assertEqual(StationCongestion.objects.get(ra_node=self.ra_down).level, 'jammed')

        sub = CongestionNotifySubscription.objects.create(user_key='ait:abc', ra_node=self.ra_down)
        web = CongestionNotifySubscription.objects.create(user_key='anon_xyz', ra_node=self.ra_down)
        old = CongestionNotifySubscription.objects.create(
            user_key='ait:old', ra_node=self.ra_far,
            subscribed_at=timezone.now() - timedelta(hours=7),
        )

        with mock.patch.object(poller.toss_notify, 'send_congestion_cleared_message',
                               return_value=True) as send:
            self.run_poll(status_items=[
                item('ST1', '01', '2', '20261003121000'), item('ST1', '02', '2', '20261003121000'),
            ])
        self.assertEqual(StationCongestion.objects.get(ra_node=self.ra_down).level, 'smooth')
        sent_to = sorted(call.args[0] for call in send.call_args_list)
        self.assertEqual(sent_to, ['ait:abc', 'anon_xyz'])  # 발송 가능 여부는 toss_notify가 판단

        for s in (sub, web, old):
            s.refresh_from_db()
            self.assertFalse(s.is_active)
        self.assertIsNotNone(sub.notified_at)
        self.assertIsNone(old.notified_at)  # 만료로 종료


class ApiTests(Fixture):
    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def test_congestion_endpoint_and_staleness(self):
        res = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/congestion/')
        self.assertEqual(res.json()['level'], 'unknown')

        self.run_poll(baseline_items=[item('ST1', '01', '2'), item('ST1', '02', '4')])
        data = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/congestion/').json()
        self.assertEqual((data['level'], data['available'], data['offline']), ('smooth', 1, 1))

        StationCongestion.objects.filter(ra_node=self.ra_down).update(
            updated_at=timezone.now() - timedelta(hours=1),
        )
        data = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/congestion/').json()
        self.assertEqual(data['level'], 'unknown')
        self.assertIsNone(data['available'])

    def test_node_list_includes_congestion_for_rest_areas(self):
        res = self.client.get('/api/v1/highways/gyeongbu/nodes/?direction=DOWN&type=RA')
        nodes = res.json()['nodes']
        self.assertEqual(len(nodes), 2)
        self.assertIn('congestion', nodes[0])

    def test_nearest_includes_congestion(self):
        res = self.client.get('/api/v1/nodes/nearest-ra/?lat=37.2&lng=127.1&limit=2')
        stations = res.json()['stations']
        self.assertEqual(stations[0]['name'], '기흥휴게소')
        self.assertIn('congestion', stations[0])

    def test_anon_key_header_identifies_user(self):
        res = self.client.post('/api/v1/me/routes/', {'ra_node_id': self.ra_down.id},
                               format='json', HTTP_X_ANON_KEY='hash123')
        self.assertEqual(res.status_code, 201)
        self.assertNotIn('cf_uid', res.cookies)
        self.assertTrue(UserRoute.objects.filter(user_key='ait:hash123').exists())

        res = self.client.get('/api/v1/me/routes/', HTTP_X_ANON_KEY='hash123')
        self.assertEqual(res.json()['recent'][0]['ra_node_id'], self.ra_down.id)

    def test_web_key_is_not_a_toss_recipient(self):
        url = f'/api/v1/nodes/{self.ra_down.id}/notify-me/'
        res = self.client.post(url, HTTP_X_ANON_KEY='web-abc')
        self.assertFalse(res.json()['deliverable'])
        self.assertNotIn('cf_uid', res.cookies)
        self.client.post('/api/v1/me/routes/', {'ra_node_id': self.ra_down.id},
                         format='json', HTTP_X_ANON_KEY='web-abc')
        self.assertTrue(UserRoute.objects.filter(user_key='web:web-abc').exists())

    def test_cookie_fallback_for_browser(self):
        res = self.client.post('/api/v1/me/routes/', {'ra_node_id': self.ra_down.id}, format='json')
        self.assertIn('cf_uid', res.cookies)

    def test_notify_subscribe_reports_deliverability(self):
        url = f'/api/v1/nodes/{self.ra_down.id}/notify-me/'
        self.assertTrue(self.client.post(url, HTTP_X_ANON_KEY='h').json()['deliverable'])
        self.assertTrue(self.client.get(url, HTTP_X_ANON_KEY='h').json()['subscribed'])
        self.assertFalse(self.client.post(url).json()['deliverable'])

        self.client.delete(url, HTTP_X_ANON_KEY='h')
        self.assertFalse(self.client.get(url, HTTP_X_ANON_KEY='h').json()['subscribed'])

    def test_bypass_rejects_ic_node(self):
        ic = HighwayNode.objects.create(
            highway=self.ra_down.highway, node_type='IC', direction='DOWN', sequence=1,
            name='신갈JC', latitude=37.1, longitude=127.0, distance_from_start_km=1,
        )
        self.assertEqual(self.client.get(f'/api/v1/nodes/{ic.id}/bypass-stations/').status_code, 400)
        data = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/bypass-stations/').json()
        self.assertIn('congestion', data)


class CorsTests(TestCase):
    @override_settings(CORS_ALLOW_ALL_ORIGINS=False,
                       CORS_ALLOWED_ORIGINS=['https://chargeflow.apps.tossmini.com'])
    def test_preflight_allows_anon_key_header(self):
        res = self.client.options(
            '/api/v1/highways/',
            HTTP_ORIGIN='https://chargeflow.apps.tossmini.com',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='x-anon-key',
        )
        self.assertEqual(res['access-control-allow-origin'], 'https://chargeflow.apps.tossmini.com')
        self.assertIn('x-anon-key', res['access-control-allow-headers'])


class TossNotifyTests(TestCase):
    def test_recipient_header(self):
        from chargeflow.services.toss_notify import recipient_header
        self.assertEqual(recipient_header('ait:abc'), {'x-anon-key': 'abc'})
        self.assertEqual(recipient_header('tsu:123'), {'x-toss-user-key': '123'})
        self.assertIsNone(recipient_header('anon_xyz'))


class ImprovementTests(Fixture):
    """우회 실시간·대기 판단·커넥터 설정·진행 방향·패턴 예측·여행 모드·즐겨찾기 알림"""

    def setUp(self):
        super().setUp()
        from chargeflow.models import ChargingStation, NodeStationMapping
        self.client = APIClient()
        hw = self.ra_down.highway
        # 하행: 1 IC(37.3) → 2 기흥 RA(37.2) → 3 망향 RA(36.8) → 4 IC(36.7)
        self.ic_prev = HighwayNode.objects.create(
            highway=hw, node_type='IC', direction='DOWN', sequence=1, name='수원IC',
            latitude=37.3, longitude=127.1, distance_from_start_km=0,
        )
        self.ic_next = HighwayNode.objects.create(
            highway=hw, node_type='IC', direction='DOWN', sequence=4, name='천안IC',
            latitude=36.7, longitude=127.2, distance_from_start_km=70,
        )
        HighwayNode.objects.filter(pk=self.ra_down.pk).update(prev_ic=self.ic_prev, next_ic=self.ic_next,
                                                             distance_from_start_km=10)
        HighwayNode.objects.filter(pk=self.ra_far.pk).update(distance_from_start_km=60)
        station = ChargingStation.objects.create(
            name='수원 마트', latitude=37.31, longitude=127.11, source_api_id='BY1', connectors='combo',
        )
        NodeStationMapping.objects.create(ic_node=self.ic_prev, station=station, distance_km=2.0,
                                          drive_minutes=5)

    def test_bypass_includes_station_realtime_and_detour(self):
        self.run_poll(baseline_items=[item('ST1', '01', '3')],
                      status_items=[item('BY1', '01', '2', '20200101120000')])  # 오래된 보고
        data = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/bypass-stations/').json()
        st = data['previous_ic']['stations'][0]
        self.assertEqual(st['connectors'], ['combo'])
        self.assertEqual(st['detour_extra_minutes'], 2 * 5 + 4)
        # statUpdDt가 12시간보다 오래되면 실시간 정보로 쓰지 않는다
        self.assertIsNone(st['realtime'])

        from chargeflow.models import ChargerState
        ChargerState.objects.filter(stat_id='BY1').update(stat_updated_at=timezone.now())
        st = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/bypass-stations/').json()['previous_ic']['stations'][0]
        self.assertEqual((st['realtime']['available'], st['realtime']['total']), (1, 1))

    def test_wait_estimate_uses_charging_start(self):
        started = (timezone.now() - timedelta(minutes=30)).astimezone(poller.ev_api.KST)
        self.run_poll(baseline_items=[
            dict(item('ST1', '01', '3'), nowTsdt=started.strftime('%Y%m%d%H%M%S')),
            item('ST1', '02', '3'),
        ])
        decision = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/bypass-stations/').json()['decision']
        self.assertEqual(decision['wait_minutes'], 10)  # 40분 제한 - 30분 경과

    def test_wait_estimate_ignores_stale_sessions(self):
        started = (timezone.now() - timedelta(hours=3)).astimezone(poller.ev_api.KST)
        self.run_poll(baseline_items=[dict(item('ST1', '01', '3'), nowTsdt=started.strftime('%Y%m%d%H%M%S'))])
        decision = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/bypass-stations/').json()['decision']
        self.assertIsNone(decision['wait_minutes'])

    def test_samples_and_prediction(self):
        from chargeflow.models import CongestionSample
        for _ in range(4):
            self.run_poll(baseline_items=[item('ST1', '01', '3')], force_baseline=True)
        self.assertEqual(CongestionSample.objects.get(ra_node=self.ra_down).samples, 4)
        data = self.client.get(f'/api/v1/nodes/{self.ra_down.id}/pattern/').json()
        self.assertEqual(len(data['hours']), 24)
        self.assertEqual(data['prediction'][0]['probability'], 100)  # 지금 만석 + (같은 시간대 패턴 없음)

    def test_nearest_filters_by_heading(self):
        # 남쪽(180°)으로 달리는 중: 하행(서울→남쪽) 휴게소 중 앞쪽만
        res = self.client.get('/api/v1/nodes/nearest-ra/?lat=37.25&lng=127.1&heading=180').json()
        self.assertTrue(res['direction_matched'])
        self.assertEqual([s['id'] for s in res['stations']], [self.ra_down.id, self.ra_far.id])

    def test_trip_lists_rest_areas_between(self):
        url = (f'/api/v1/highways/gyeongbu/trip/?direction=DOWN'
               f'&from={self.ic_prev.id}&to={self.ic_next.id}')
        data = self.client.get(url).json()
        self.assertEqual([s['id'] for s in data['stops']], [self.ra_down.id, self.ra_far.id])
        self.assertEqual(data['stops'][1]['km_from_start'], 60)
        bad = self.client.get(f'/api/v1/highways/gyeongbu/trip/?direction=DOWN&from={self.ic_next.id}&to={self.ic_prev.id}')
        self.assertEqual(bad.status_code, 400)

    def test_settings_roundtrip(self):
        self.assertEqual(self.client.get('/api/v1/me/settings/', HTTP_X_ANON_KEY='h').json()['connector'], '')
        self.client.put('/api/v1/me/settings/', {'connector': 'combo'}, format='json', HTTP_X_ANON_KEY='h')
        self.assertEqual(self.client.get('/api/v1/me/settings/', HTTP_X_ANON_KEY='h').json()['connector'], 'combo')
        bad = self.client.put('/api/v1/me/settings/', {'connector': 'xx'}, format='json', HTTP_X_ANON_KEY='h')
        self.assertEqual(bad.status_code, 400)

    def test_favorite_notify_on_transition_with_throttle(self):
        res = self.client.post(f'/api/v1/me/routes/{self.ra_down.id}/notify/', HTTP_X_ANON_KEY='h').json()
        self.assertTrue(res['is_favorite'] and res['notify_enabled'] and res['deliverable'])

        self.run_poll(baseline_items=[item('ST1', '01', '2')])           # unknown → smooth: 알림 없음
        with mock.patch.object(poller.toss_notify, 'send_favorite_status_message', return_value=True) as send:
            self.run_poll(status_items=[item('ST1', '01', '3', '20261003121000')])  # → jammed
            self.run_poll(status_items=[item('ST1', '01', '2', '20261003122000')])  # → smooth (2시간 안이라 생략)
        # 만석이 된 순간 1회만 — 2시간 안에 다시 풀린 건 알리지 않는다
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.args[2], '만석')


class PublicStationModelTests(TestCase):
    def test_stat_id_is_unique(self):
        PublicStation.objects.create(stat_id='ME000001', name='A', latitude=37.25, longitude=127.07, power_kw=100, charger_count=2)
        with self.assertRaises(IntegrityError):
            PublicStation.objects.create(stat_id='ME000001', name='B', latitude=37.0, longitude=127.0, power_kw=50, charger_count=1)

    def test_charger_state_output_kw_defaults_to_null(self):
        row = ChargerState.objects.create(stat_id='ME000001', charger_id='01', stat='2')
        self.assertIsNone(row.output_kw)


NOW = datetime(2026, 11, 19, 12, 0, tzinfo=ev_api.KST)


def _item(**over):
    base = {
        'statId': 'ME000001', 'chgerId': '01', 'statNm': '영통 공영주차장', 'addr': '경기 수원시',
        'lat': '37.251', 'lng': '127.071', 'output': '100', 'chgerType': '04', 'stat': '2',
        'statUpdDt': '20261119120000', 'busiNm': '환경부', 'useTime': '24시간 이용가능',
        'kind': 'A0', 'kindDetail': 'A001', 'limitYn': 'N', 'delYn': 'N', 'zcode': '41',
    }
    base.update(over)
    return base


class PublicCatalogTests(TestCase):
    def test_is_cataloged_rules(self):
        for over in ({}, {'output': '7'}, {'output': ''}, {'kind': 'H0'}, {'limitYn': 'Y'}):
            self.assertTrue(is_cataloged(_item(**over)), over)
        for over in ({'delYn': 'Y'}, {'kindDetail': 'C001'}, {'statNm': '기흥휴게소(부산)'}, {'lat': '0'}, {'lat': 'abc'}):
            self.assertFalse(is_cataloged(_item(**over)), over)

    def test_sync_counts_fast_and_slow(self):
        seen = sync_items([_item(chgerId='01', output='100'), _item(chgerId='02', output='200', chgerType='01'),
                           _item(chgerId='03', output='7', chgerType='02')], NOW)
        st = PublicStation.objects.get(stat_id='ME000001')
        self.assertEqual(seen, {'ME000001'})
        self.assertEqual((st.fast_count, st.slow_count, st.charger_count, st.power_kw), (2, 1, 3, 200))
        self.assertEqual((st.connectors, st.is_active, st.kind, st.limited), ('combo,chademo', True, 'A0', False))
        self.assertEqual(set(ChargerState.objects.values_list('charger_id', 'output_kw')),
                         {('01', 100), ('02', 200), ('03', 7)})

    def test_sync_stores_apartment_station_as_limited_h0(self):
        sync_items([_item(statId='AP000001', output='7', kind='H0', limitYn='Y', addr='경기 파주시 운정로 1')], NOW)
        st = PublicStation.objects.get(stat_id='AP000001')
        self.assertEqual((st.kind, st.limited, st.slow_count, st.fast_count), ('H0', True, 1, 0))

    def test_sync_is_idempotent_and_updates_status(self):
        sync_items([_item(stat='2')], NOW)
        sync_items([_item(stat='3', statUpdDt='20261119130000', nowTsdt='20261119125000')], NOW)
        self.assertEqual(PublicStation.objects.count(), 1)
        row = ChargerState.objects.get(charger_id='01')
        self.assertEqual(row.stat, '3')
        self.assertIsNotNone(row.charging_since)

    def test_unknown_stat_becomes_9(self):
        sync_items([_item(stat='0')], NOW)
        self.assertEqual(ChargerState.objects.get(charger_id='01').stat, '9')

    def test_sync_keeps_newer_status_but_updates_output(self):
        ChargerState.objects.create(stat_id='ME000001', charger_id='01', stat='3',
                                    stat_updated_at=NOW + timedelta(minutes=5),
                                    charging_since=NOW, output_kw=50, zcode='41')
        sync_items([_item(stat='2', output='200', statUpdDt=fmt(NOW))], NOW)
        row = ChargerState.objects.get(charger_id='01')
        self.assertEqual((row.stat, row.stat_updated_at, row.charging_since), ('3', NOW + timedelta(minutes=5), NOW))
        self.assertEqual(row.output_kw, 200)

    def test_sync_overwrites_older_status(self):
        ChargerState.objects.create(stat_id='ME000001', charger_id='01', stat='3',
                                    stat_updated_at=NOW - timedelta(minutes=5),
                                    charging_since=NOW - timedelta(minutes=30), output_kw=50)
        sync_items([_item(stat='2', output='200', statUpdDt=fmt(NOW))], NOW)
        row = ChargerState.objects.get(charger_id='01')
        self.assertEqual((row.stat, row.stat_updated_at, row.charging_since, row.output_kw), ('2', NOW, None, 200))

    def test_sync_skips_items_missing_ids(self):
        bad1 = _item(chgerId='02')
        del bad1['statId']
        bad2 = _item(chgerId='  ')
        seen = sync_items([_item(chgerId='01'), bad1, bad2, _item(statId='ME000002')], NOW)
        self.assertEqual(seen, {'ME000001', 'ME000002'})
        self.assertEqual(set(ChargerState.objects.values_list('stat_id', 'charger_id')),
                         {('ME000001', '01'), ('ME000002', '01')})

    def test_deactivate_missing(self):
        sync_items([_item(), _item(statId='ME000002')], NOW)
        self.assertEqual(deactivate_missing({'ME000001'}), 1)
        self.assertFalse(PublicStation.objects.get(stat_id='ME000002').is_active)

    def test_deactivate_missing_handles_many_stations_in_chunks(self):
        PublicStation.objects.bulk_create([
            PublicStation(stat_id=f'BULK{i:05d}', name='n', latitude=37.0, longitude=127.0,
                          power_kw=50, charger_count=1)
            for i in range(1200)])
        keep = {f'BULK{i:05d}' for i in range(100)}
        self.assertEqual(deactivate_missing(keep), 1100)
        self.assertEqual(PublicStation.objects.filter(is_active=True).count(), 100)


def fmt(dt):
    return dt.astimezone(ev_api.KST).strftime('%Y%m%d%H%M%S')


class ZcodeConstantTests(TestCase):
    def test_public_zcodes_include_jeju_and_zcodes_unchanged(self):
        self.assertIn('50', ev_api.PUBLIC_ZCODES)
        self.assertEqual(len(ev_api.ZCODES), 17)
        self.assertNotIn('50', ev_api.ZCODES)


class SyncWritesOnlyChangesTests(TestCase):
    """전국 동기화는 바뀐 줄만 저장한다(2026-12-15 DB 디스크 한도 초과로 앱이 멈춘 뒤)."""
    LATER = NOW + timedelta(days=1)

    def sync(self, *items, now=NOW):
        writes = {}
        sync_items(list(items), now, writes)
        return writes['stations'], writes['chargers']

    def at(self, ago):
        return fmt(NOW - ago)

    def test_unchanged_rows_are_not_written_again(self):
        items = [_item(chgerId='01', statUpdDt=self.at(timedelta(hours=2))),
                 _item(chgerId='02', stat='3', statUpdDt=self.at(timedelta(hours=2)),
                       nowTsdt=self.at(timedelta(hours=2)))]
        self.assertEqual(self.sync(*items), (1, 2))
        before = PublicStation.objects.get().updated_at
        self.assertEqual(self.sync(*items, now=self.LATER), (0, 0))
        self.assertEqual(PublicStation.objects.get().updated_at, before)

    def test_only_the_changed_charger_is_written(self):
        old = self.at(timedelta(hours=2))
        self.sync(_item(chgerId='01', stat='3', statUpdDt=old), _item(chgerId='02', stat='3', statUpdDt=old))
        self.assertEqual(self.sync(_item(chgerId='01', stat='2', statUpdDt=self.at(timedelta(hours=1))),
                                   _item(chgerId='02', stat='3', statUpdDt=old)), (0, 1))
        self.assertEqual(dict(ChargerState.objects.values_list('charger_id', 'stat')), {'01': '2', '02': '3'})

    def test_station_change_and_reactivation_are_written(self):
        self.sync(_item())
        self.assertEqual(self.sync(_item(statNm='새 이름')), (1, 0))
        PublicStation.objects.update(is_active=False)
        self.assertEqual(self.sync(_item(statNm='새 이름')), (1, 0))
        self.assertTrue(PublicStation.objects.get().is_active)

    def test_report_time_only_is_written_after_a_gap(self):
        self.sync(_item(statUpdDt=self.at(timedelta(hours=30))))
        self.assertEqual(self.sync(_item(statUpdDt=self.at(timedelta(hours=29, minutes=30)))), (0, 0))
        self.assertEqual(self.sync(_item(statUpdDt=self.at(timedelta(hours=1)))), (0, 1))

    def test_apartment_report_time_is_written_weekly(self):
        apt = dict(kind='H0', output='7')
        self.sync(_item(statUpdDt=self.at(timedelta(days=9)), **apt))
        self.assertEqual(self.sync(_item(statUpdDt=self.at(timedelta(days=3)), **apt)), (0, 0))
        self.assertEqual(self.sync(_item(statUpdDt=self.at(timedelta(days=1)), **apt)), (0, 1))

    def test_newer_polled_state_is_kept_while_details_change(self):
        self.sync(_item(stat='2', output='100', statUpdDt=self.at(timedelta(hours=1))))
        older = dict(stat='3', statUpdDt=self.at(timedelta(hours=3)))
        self.assertEqual(self.sync(_item(output='100', **older)), (0, 0))
        self.assertEqual(self.sync(_item(output='200', **older)), (1, 1))
        row = ChargerState.objects.get()
        self.assertEqual((row.stat, row.output_kw), ('2', 200))


@mock.patch.object(ev_api, 'PUBLIC_ZCODES', ['41', '11'])
@mock.patch.object(ev_api, 'fetch_region_chargers')
class SyncPublicStationsTests(TestCase):
    def setUp(self):
        patcher = mock.patch('chargeflow.management.commands.sync_public_stations.time.sleep')
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    def _old(self):
        PublicStation.objects.create(stat_id='OLD00001', name='옛 충전소', latitude=37.0, longitude=127.0,
                                     power_kw=50, charger_count=1)

    def test_full_scan_deactivates_missing(self, fetch):
        self._old()
        fetch.side_effect = lambda key, z, **kw: [_item(zcode=z, statId=f'ME0000{z}')]
        call_command('sync_public_stations', api_key='k', stdout=StringIO())
        self.assertFalse(PublicStation.objects.get(stat_id='OLD00001').is_active)
        self.assertEqual(PublicStation.objects.filter(is_active=True).count(), 2)

    def test_failed_region_does_not_deactivate(self, fetch):
        self._old()

        def flaky(key, z, **kw):
            if z == '11':
                raise ev_api.EvApiError('504')
            return [_item(zcode=z)]
        fetch.side_effect = flaky
        with self.assertRaises(CommandError) as cm:
            call_command('sync_public_stations', api_key='k', stdout=StringIO())
        self.assertIn('11', str(cm.exception))
        self.assertTrue(PublicStation.objects.get(stat_id='OLD00001').is_active)
        self.assertTrue(PublicStation.objects.filter(stat_id='ME000001').exists())

    def test_always_failing_region_still_applies_others(self, fetch):
        self._old()

        def flaky(key, z, **kw):
            if z == '41':
                raise ev_api.EvApiError('504')
            return [_item(zcode=z, statId='ME000011')]
        fetch.side_effect = flaky
        with self.assertRaises(CommandError) as cm:
            call_command('sync_public_stations', api_key='k', stdout=StringIO())
        self.assertIn('41', str(cm.exception))
        self.assertTrue(PublicStation.objects.filter(stat_id='ME000011').exists())
        self.assertTrue(PublicStation.objects.get(stat_id='OLD00001').is_active)
        self.assertEqual(self.sleep.call_count, 2)  # 41 지역만 3회 시도 -> 대기 2번

    def test_stops_after_consecutive_failed_regions(self, fetch):
        """API에 접속되지 않으면 남은 지역까지 재시도하며 제한 시간을 채우지 않는다."""
        self._old()
        fetch.side_effect = ev_api.EvApiError('timed out')
        with mock.patch.object(ev_api, 'PUBLIC_ZCODES', ['41', '11', '26', '27']):
            with self.assertRaises(CommandError) as cm:
                call_command('sync_public_stations', api_key='k', stdout=StringIO())
        self.assertEqual([c.args[1] for c in fetch.call_args_list], ['41'] * 3 + ['11'] * 3)
        self.assertIn('중단', str(cm.exception))
        self.assertTrue(PublicStation.objects.get(stat_id='OLD00001').is_active)

    def test_separate_failed_regions_do_not_stop_the_scan(self, fetch):
        self._old()

        def flaky(key, z, **kw):
            if z in ('41', '26'):
                raise ev_api.EvApiError('504')
            return [_item(zcode=z, statId=f'ME0000{z}')]
        fetch.side_effect = flaky
        with mock.patch.object(ev_api, 'PUBLIC_ZCODES', ['41', '11', '26', '27']):
            with self.assertRaises(CommandError) as cm:
                call_command('sync_public_stations', api_key='k', stdout=StringIO())
        self.assertNotIn('중단', str(cm.exception))
        self.assertTrue(PublicStation.objects.filter(stat_id='ME000027').exists())
        self.assertTrue(PublicStation.objects.get(stat_id='OLD00001').is_active)

    def test_region_failing_once_is_retried(self, fetch):
        self._old()
        calls = {'41': 0}

        def flaky(key, z, **kw):
            if z == '41':
                calls['41'] += 1
                if calls['41'] == 1:
                    raise ev_api.EvApiError('504')
            return [_item(zcode=z, statId=f'ME0000{z}')]
        fetch.side_effect = flaky
        call_command('sync_public_stations', api_key='k', stdout=StringIO())
        self.assertEqual(self.sleep.call_count, 1)
        self.assertFalse(PublicStation.objects.get(stat_id='OLD00001').is_active)

    def test_guard_blocks_deactivation_on_tiny_scan(self, fetch):
        PublicStation.objects.bulk_create([
            PublicStation(stat_id=f'G{i:05d}', name='n', latitude=37.0, longitude=127.0,
                          power_kw=50, charger_count=1) for i in range(200)])
        fetch.side_effect = lambda key, z, **kw: [_item(zcode=z)] if z == '41' else []
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command('sync_public_stations', api_key='k', stdout=out)
        self.assertEqual(PublicStation.objects.filter(is_active=True, stat_id__startswith='G').count(), 200)
        self.assertIn('안전장치', out.getvalue())

    def _region_stations(self, zcode, count, prefix):
        PublicStation.objects.bulk_create([
            PublicStation(stat_id=f'{prefix}{i:05d}', name='n', latitude=37.0, longitude=127.0,
                          power_kw=100, charger_count=1) for i in range(count)])
        ChargerState.objects.bulk_create([
            ChargerState(stat_id=f'{prefix}{i:05d}', charger_id='01', stat='2', zcode=zcode, output_kw=100)
            for i in range(count)])

    def test_region_vanishing_without_error_blocks_deactivation(self, fetch):
        self._region_stations('41', 60, 'GG')
        self._region_stations('11', 140, 'SE')
        self._old()

        def scan(key, z, **kw):
            if z == '41':
                return []  # 오류 없이 0건
            return [_item(zcode=z, statId=f'SE{i:05d}') for i in range(140)]
        fetch.side_effect = scan
        out = StringIO()
        with self.assertRaises(CommandError) as cm:
            call_command('sync_public_stations', api_key='k', stdout=out)
        self.assertIn('41', str(cm.exception))
        self.assertNotIn('11', str(cm.exception))
        self.assertIn('41', out.getvalue())
        self.assertEqual(PublicStation.objects.filter(is_active=False).count(), 0)

    def test_normal_scan_with_large_regions_deactivates_missing(self, fetch):
        self._region_stations('41', 60, 'GG')
        self._region_stations('11', 60, 'SE')
        fetch.side_effect = lambda key, z, **kw: [
            _item(zcode=z, statId=f'{"GG" if z == "41" else "SE"}{i:05d}') for i in range(60)
            if not (z == '41' and i == 7)]
        call_command('sync_public_stations', api_key='k', stdout=StringIO())
        self.assertEqual(list(PublicStation.objects.filter(is_active=False).values_list('stat_id', flat=True)),
                         ['GG00007'])

    def test_partial_zcodes_never_deactivate(self, fetch):
        self._old()
        fetch.side_effect = lambda key, z, **kw: [_item(zcode=z)]
        call_command('sync_public_stations', api_key='k', zcodes=['41'], stdout=StringIO())
        self.assertTrue(PublicStation.objects.get(stat_id='OLD00001').is_active)

    def test_report_only_does_not_call_api(self, fetch):
        out = StringIO()
        call_command('sync_public_stations', report_only=True, stdout=out)
        fetch.assert_not_called()
        self.assertIn('stations', out.getvalue())

    def test_freshness_report_ratios(self, fetch):
        sync_items([_item(chgerId='01', statUpdDt=fmt(NOW - timedelta(minutes=10))),
                    _item(chgerId='02', statUpdDt=fmt(NOW - timedelta(hours=1))),
                    _item(chgerId='03', statUpdDt=fmt(NOW - timedelta(hours=5))),
                    _item(chgerId='04', statUpdDt=fmt(NOW - timedelta(hours=20)))], NOW)
        r = freshness_report(NOW)
        self.assertEqual((r['stations'], r['chargers']), (1, 4))
        self.assertEqual((r['within_30m'], r['within_2h'], r['within_12h']), (0.25, 0.5, 0.75))

    def test_freshness_report_empty(self, fetch):
        r = freshness_report(NOW)
        self.assertEqual((r['stations'], r['chargers'], r['within_2h']), (0, 0, 0.0))


def _station(stat_id, lat, lng, chargers, connectors='combo', **fields):
    """chargers: (stat, age_minutes, output_kw) 목록."""
    st = PublicStation.objects.create(
        stat_id=stat_id, name=f'충전소 {stat_id}', address='주소', latitude=lat, longitude=lng,
        connectors=connectors, power_kw=100, charger_count=len(chargers),
        fast_count=sum(1 for _, _, kw in chargers if kw is not None and kw >= 50),
        slow_count=sum(1 for _, _, kw in chargers if kw is not None and kw < 50), **fields,
    )
    for i, (stat, age, kw) in enumerate(chargers):
        ChargerState.objects.create(
            stat_id=stat_id, charger_id=f'{i:02}', stat=stat,
            stat_updated_at=NOW - timedelta(minutes=age), output_kw=kw,
        )
    return st


class NearbyServiceTests(TestCase):
    def test_status_counts_and_states(self):
        fresh = NOW - timedelta(minutes=5)
        self.assertEqual(station_status([('2', fresh), ('3', fresh), ('5', fresh)], NOW)['state'], 'available')
        s = station_status([('3', fresh), ('1', fresh)], NOW)
        self.assertEqual((s['available'], s['charging'], s['offline'], s['total'], s['state']), (0, 1, 1, 2, 'full'))
        self.assertEqual(station_status([('4', fresh), ('5', fresh)], NOW)['state'], 'unavailable')

    def test_stale_available_is_not_counted(self):
        fresh, old = NOW - timedelta(minutes=5), NOW - PUBLIC_STALE - timedelta(minutes=1)
        s = station_status([('2', old), ('3', fresh)], NOW)
        self.assertEqual((s['available'], s['state']), (0, 'full'))
        self.assertIsNone(station_status([('2', old), ('2', None)], NOW))
        self.assertIsNone(station_status([], NOW))

    def test_only_fast_chargers_are_counted(self):
        _station('A', 37.2590, 127.07, [('3', 5, 100), ('2', 5, 7), ('2', 5, None)])
        st = search_nearby(37.25, 127.07, now=NOW, speed='fast')['stations'][0]
        self.assertEqual((st['available'], st['total'], st['state']), (0, 1, 'full'))

    def test_all_speed_counts_every_charger(self):
        _station('A', 37.2590, 127.07, [('3', 5, 100), ('2', 5, 7), ('2', 5, None)])
        st = search_nearby(37.25, 127.07, now=NOW)['stations'][0]
        self.assertEqual((st['available'], st['total'], st['state'], st['speed']), (2, 3, 'available', 'fast'))

    def test_speed_filter_counts_only_that_speed(self):
        _station('S1', 37.2590, 127.07, [('3', 5, 100), ('2', 5, 7)])
        slow = search_nearby(37.25, 127.07, now=NOW, speed='slow')['stations'][0]
        fast = search_nearby(37.25, 127.07, now=NOW, speed='fast')['stations'][0]
        self.assertEqual((slow['available'], slow['state']), (1, 'available'))
        self.assertEqual((fast['available'], fast['state']), (0, 'full'))

    def test_speed_field_follows_filter(self):
        _station('M1', 37.2590, 127.07, [('3', 5, 100), ('2', 5, 7)])
        self.assertEqual(search_nearby(37.25, 127.07, now=NOW, speed='slow')['stations'][0]['speed'], 'slow')
        self.assertEqual(search_nearby(37.25, 127.07, now=NOW, speed='fast')['stations'][0]['speed'], 'fast')

    def test_slow_only_station_is_hidden_from_fast_and_marked_slow(self):
        _station('S2', 37.2590, 127.07, [('2', 5, 7)])
        self.assertEqual(search_nearby(37.25, 127.07, now=NOW, speed='fast')['stations'], [])
        self.assertEqual(search_nearby(37.25, 127.07, now=NOW)['stations'][0]['speed'], 'slow')

    def test_restricted_stations_are_hidden_by_default(self):
        _station('H1', 37.2590, 127.07, [('2', 5, 7)], kind='H0')
        _station('L1', 37.2591, 127.07, [('2', 5, 100)], limited=True)
        for speed in ('all', 'fast', 'slow'):
            self.assertEqual(search_nearby(37.25, 127.07, now=NOW, speed=speed)['stations'], [], speed)

    def test_restricted_toggle_adds_them_with_the_same_speed(self):
        _station('H1', 37.2590, 127.07, [('2', 5, 7)], kind='H0')
        _station('L1', 37.2591, 127.07, [('2', 5, 100)], limited=True)
        _station('P1', 37.2592, 127.07, [('2', 5, 7)])

        def got(speed):
            r = search_nearby(37.25, 127.07, now=NOW, speed=speed, restricted=True)['stations']
            return {s['stat_id']: s['restricted'] for s in r}

        self.assertEqual(got('all'), {'H1': True, 'L1': True, 'P1': False})
        self.assertEqual(got('slow'), {'H1': True, 'P1': False})
        self.assertEqual(got('fast'), {'L1': True})

    def test_restricted_station_without_recent_status_is_shown_as_unknown(self):
        _station('H1', 37.2590, 127.07, [('2', 60 * 24 * 31, 7), ('9', 5, 7)], kind='H0')
        _station('P1', 37.2591, 127.07, [('2', 60 * 30, 7)])
        got = search_nearby(37.25, 127.07, now=NOW, restricted=True)['stations']
        self.assertEqual([s['stat_id'] for s in got], ['H1'])  # 공용은 지금처럼 뺀다
        self.assertEqual((got[0]['state'], got[0]['available'], got[0]['total'], got[0]['checked_at']),
                         ('unknown', 0, 2, None))

    def test_apartment_counts_last_reported_state_beyond_a_day(self):
        # 2026-12-15 산내마을1단지: 놀고 있는 충전기는 며칠씩 보고가 없다. 마지막 상태로 세면 네이버 지도(16/24)와 같았다
        _station('H1', 37.2590, 127.07, [('2', 60 * 24 * 8, 7), ('2', 60 * 30, 7), ('3', 60 * 26, 7)], kind='H0')
        _station('P1', 37.2591, 127.07, [('2', 60 * 30, 7), ('3', 5, 7)])
        got = {s['stat_id']: s for s in search_nearby(37.25, 127.07, now=NOW, restricted=True)['stations']}
        self.assertEqual((got['H1']['state'], got['H1']['available'], got['H1']['charging']), ('available', 2, 1))
        self.assertEqual((got['P1']['state'], got['P1']['available']), ('full', 0))  # 공용은 24시간 그대로

    def test_restricted_station_is_not_called_full_while_some_chargers_are_unknown(self):
        _station('H1', 37.2590, 127.07, [('3', 5, 7), ('2', 60 * 24 * 31, 7)], kind='H0')
        _station('H2', 37.2591, 127.07, [('3', 5, 7), ('3', 5, 7)], kind='H0')
        _station('H3', 37.2592, 127.07, [('2', 5, 7), ('2', 60 * 24 * 31, 7)], kind='H0')
        got = {s['stat_id']: s for s in search_nearby(37.25, 127.07, now=NOW, restricted=True)['stations']}
        self.assertEqual({k: s['state'] for k, s in got.items()},
                         {'H1': 'unknown', 'H2': 'full', 'H3': 'available'})
        self.assertEqual((got['H1']['charging'], got['H1']['total']), (1, 2))  # 아는 대수는 그대로 알려 준다

    def test_restricted_stations_do_not_crowd_out_public_ones(self):
        for i in range(25):
            _station(f'H{i:02}', 37.2501 + i * 0.00001, 127.07, [('2', 5, 7)], kind='H0', limited=True)
        _station('PUB', 37.2600, 127.07, [('2', 5, 7)])
        got = search_nearby(37.25, 127.07, now=NOW, restricted=True)['stations']
        self.assertIn('PUB', [s['stat_id'] for s in got])
        self.assertEqual(sum(1 for s in got if s['restricted']), 20)

    def test_restricted_stations_do_not_stop_radius_growth(self):
        for i in range(3):
            _station(f'H{i}', 37.2510 + i * 0.0001, 127.07, [('2', 5, 7)], kind='H0', limited=True)
        _station('FAR', 37.25 + 7 / 111.0, 127.07, [('2', 5, 7)])  # 약 7km(첫 반경 5km 밖)
        ids = [s['stat_id'] for s in search_nearby(37.25, 127.07, now=NOW, restricted=True)['stations']]
        self.assertIn('FAR', ids)

    def test_slow_ignores_min_kw(self):
        _station('S3', 37.2590, 127.07, [('2', 5, 7)])
        self.assertEqual(len(search_nearby(37.25, 127.07, now=NOW, min_kw=100, speed='slow')['stations']), 1)

    def test_min_kw_keeps_only_faster_stations(self):
        slow = _station('SLOW', 37.2590, 127.07, [('2', 5, 50)])
        slow.power_kw = 50
        slow.save()
        fast = _station('FAST', 37.2600, 127.07, [('2', 5, 200)])
        fast.power_kw = 200
        fast.save()

        def ids(**kw):
            return [s['stat_id'] for s in search_nearby(37.25, 127.07, now=NOW, **kw)['stations']]

        self.assertEqual(ids(), ['SLOW', 'FAST'])
        self.assertEqual(ids(min_kw=100), ['FAST'])

    def test_radius_stops_at_first_with_three_available(self):
        for i, km in enumerate((1, 2, 3)):
            _station(f'N{i}', 37.25 + 0.009 * km, 127.07, [('2', 5, 100)])
        _station('FAR', 37.25 + 0.009 * 8, 127.07, [('2', 5, 100)])
        r = search_nearby(37.25, 127.07, now=NOW)
        self.assertEqual(r['radius_km'], 5)
        self.assertEqual([s['stat_id'] for s in r['stations']], ['N0', 'N1', 'N2'])

    def test_radius_expands_when_not_enough(self):
        _station('N0', 37.25 + 0.009 * 1, 127.07, [('2', 5, 100)])
        _station('MID', 37.25 + 0.009 * 8, 127.07, [('2', 5, 100)])
        _station('FAR', 37.25 + 0.009 * 15, 127.07, [('2', 5, 100)])
        self.assertEqual(search_nearby(37.25, 127.07, now=NOW)['radius_km'], 20)

    def test_falls_back_to_30km_with_full_stations(self):
        _station('FULL', 37.25 + 0.009 * 12, 127.07, [('3', 5, 100)])
        r = search_nearby(37.25, 127.07, now=NOW)
        self.assertEqual((r['radius_km'], r['stations'][0]['state']), (30, 'full'))

    def test_excludes_inactive_unknown_and_beyond_30km(self):
        _station('OFF', 37.259, 127.07, [('2', 5, 100)])
        PublicStation.objects.filter(stat_id='OFF').update(is_active=False)
        _station('UNK', 37.259, 127.07, [('9', 5, 100)])
        _station('OUT', 37.25 + 0.009 * 40, 127.07, [('2', 5, 100)])
        self.assertEqual(search_nearby(37.25, 127.07, now=NOW)['stations'], [])

    def test_connector_filter_keeps_matching_and_unknown(self):
        _station('C', 37.259, 127.07, [('2', 5, 100)], connectors='combo')
        _station('D', 37.260, 127.07, [('2', 5, 100)], connectors='chademo')
        _station('E', 37.261, 127.07, [('2', 5, 100)], connectors='')
        ids = [s['stat_id'] for s in search_nearby(37.25, 127.07, connector='combo', now=NOW)['stations']]
        self.assertEqual(ids, ['C', 'E'])

    def test_result_cap_keeps_available_first(self):
        for i in range(25):
            _station(f'F{i:02}', 37.25 + 0.0005 * (i + 1), 127.07, [('3', 5, 100)])
        for i in range(22):
            _station(f'A{i:02}', 37.25 + 0.02 + 0.0005 * i, 127.07, [('2', 5, 100)])
        st = search_nearby(37.25, 127.07, now=NOW)['stations']
        self.assertEqual(len(st), 30)
        self.assertEqual(sum(s['state'] == 'available' for s in st), 20)
        self.assertEqual(st, sorted(st, key=lambda s: s['distance_km']))

    def test_feed_stale_false_with_results_and_no_extra_queries(self):
        _station('A', 37.259, 127.07, [('2', 5, 100)])
        with mock.patch('chargeflow.services.nearby.feed_is_stale') as check:
            r = search_nearby(37.25, 127.07, now=NOW)
        check.assert_not_called()
        self.assertIs(r['feed_stale'], False)
        self.assertEqual(len(r['stations']), 1)

    def _stale_case(self, station_age=None, poller_age=None):
        if station_age is not None:
            _station('FAR', 37.25 + 0.009 * 40, 127.07, [('2', 5, 100)])  # 30km 밖이라 결과는 비어 있다
            PublicStation.objects.update(updated_at=NOW - station_age)
        if poller_age is not None:
            PollerStatus.objects.create(key='charger', last_status_at=NOW - poller_age)
        r = search_nearby(37.25, 127.07, now=NOW)
        self.assertEqual(r['stations'], [])
        return r['feed_stale']

    def test_feed_stale_when_catalog_empty(self):
        self.assertIs(self._stale_case(), True)

    def test_feed_stale_when_scan_old_and_no_poller(self):
        self.assertIs(self._stale_case(station_age=timedelta(days=2)), True)

    def test_feed_not_stale_when_poller_recent(self):
        self.assertIs(self._stale_case(station_age=timedelta(days=2), poller_age=timedelta(minutes=10)), False)

    def test_feed_not_stale_when_scan_recent(self):
        self.assertIs(self._stale_case(station_age=timedelta(hours=1)), False)

    def test_feed_stale_when_only_inactive_stations(self):
        _station('OFF', 37.259, 127.07, [('2', 5, 100)])
        PublicStation.objects.update(is_active=False, updated_at=NOW - timedelta(minutes=5))
        self.assertIs(feed_is_stale(NOW), True)

    def test_in_korea(self):
        self.assertTrue(in_korea(37.5, 127.0))
        self.assertTrue(in_korea(33.4, 126.5))
        for lat, lng in ((0, 0), (35.6, 139.7), (40.0, 127.0)):
            self.assertFalse(in_korea(lat, lng))


@mock.patch('django.utils.timezone.now', return_value=NOW)  # 서비스가 읽는 현재 시각을 NOW로 고정
class NearbyApiTests(TestCase):
    URL = '/api/v1/stations/nearby/'

    def setUp(self):
        self.client = APIClient()

    def test_returns_nearby_stations(self, _now):
        _station('A', 37.259, 127.07, [('2', 5, 100)])
        res = self.client.post(self.URL, {'lat': 37.25, 'lng': 127.07}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(set(res.data), {'radius_km', 'fetched_at', 'stations', 'feed_stale'})
        self.assertEqual(res.data['stations'][0]['stat_id'], 'A')

    def test_rejects_bad_coordinates(self, _now):
        for body in ({}, {'lat': 37.25}, {'lat': 'abc', 'lng': 127.07}, {'lat': 0, 'lng': 0},
                     {'lat': 35.6, 'lng': 139.7}, {'lat': True, 'lng': 127.07}, {'lat': None, 'lng': 127.07}):
            res = self.client.post(self.URL, body, format='json')
            self.assertEqual(res.status_code, 400, body)
            self.assertEqual(res.data, {'detail': '위치를 확인하지 못했어요.'})
        res = self.client.post(self.URL, data='[1, 2]', content_type='application/json')
        self.assertEqual(res.status_code, 400)
        res = self.client.post(self.URL, data='{"lat": 1e999, "lng": 127.07}', content_type='application/json')
        self.assertEqual(res.status_code, 400)

    def test_rejects_huge_integer_coordinates(self, _now):
        huge = '1' + '0' * 400
        for raw in ('{"lat": %s, "lng": 127.07}' % huge, '{"lat": 37.25, "lng": %s}' % huge):
            res = self.client.post(self.URL, data=raw, content_type='application/json')
            self.assertEqual(res.status_code, 400, raw[:30])
            self.assertEqual(res.data, {'detail': '위치를 확인하지 못했어요.'})

    def test_valid_connector_filters(self, _now):
        _station('C', 37.259, 127.07, [('2', 5, 100)], connectors='combo')
        _station('D', 37.260, 127.07, [('2', 5, 100)], connectors='chademo')
        res = self.client.post(self.URL, {'lat': 37.25, 'lng': 127.07, 'connector': 'chademo'}, format='json')
        self.assertEqual([s['stat_id'] for s in res.data['stations']], ['D'])

    def test_unknown_connector_is_ignored(self, _now):
        _station('A', 37.259, 127.07, [('2', 5, 100)], connectors='chademo')
        res = self.client.post(self.URL, {'lat': 37.25, 'lng': 127.07, 'connector': 'zzz'}, format='json')
        self.assertEqual(len(res.data['stations']), 1)

    def test_speed_param_filters_and_unknown_means_all(self, _now):
        _station('F', 37.259, 127.07, [('2', 5, 100)])
        _station('S', 37.260, 127.07, [('2', 5, 7)])
        _station('H', 37.261, 127.07, [('2', 5, 7)], kind='H0')

        def ids(speed):
            res = self.client.post(self.URL, {'lat': 37.25, 'lng': 127.07, 'speed': speed}, format='json')
            return [s['stat_id'] for s in res.data['stations']]

        self.assertEqual(ids('slow'), ['S'])
        self.assertEqual(ids('fast'), ['F'])
        self.assertEqual(ids('bogus'), ['F', 'S'])
        res = self.client.post(self.URL, {'lat': 37.25, 'lng': 127.07, 'speed': 'slow', 'restricted': True},
                               format='json')
        self.assertEqual([s['stat_id'] for s in res.data['stations']], ['S', 'H'])
        res = self.client.post(self.URL, {'lat': 37.25, 'lng': 127.07, 'restricted': 'yes'}, format='json')
        self.assertNotIn('H', [s['stat_id'] for s in res.data['stations']])  # true만 켠다
        res = self.client.post(self.URL, {'lat': 37.25, 'lng': 127.07}, format='json')
        self.assertEqual([s['stat_id'] for s in res.data['stations']], ['F'])  # 이전 앱 버전 호환

    def test_get_is_not_allowed(self, _now):
        self.assertEqual(self.client.get(self.URL + '?lat=37.25&lng=127.07').status_code, 405)

    def test_station_detail_route_still_works(self, _now):
        self.assertEqual(self.client.get('/api/v1/stations/999999/').status_code, 404)


TOSS_CONFIGURED = {'TOSS_MTLS_CERT': 'c', 'TOSS_MTLS_KEY': 'k', 'TOSS_TEMPLATE_HOME_CHARGE_DONE': 't'}


class ComplexSearchTests(TestCase):
    ADDR = '경기 파주시 운정로 1'

    def setUp(self):
        for sid, name in (('AP1', '운정 OO아파트 101동'), ('AP2', '운정 OO아파트')):
            PublicStation.objects.create(stat_id=sid, name=name, address=self.ADDR, kind='H0',
                                         limited=True, latitude=37.71, longitude=126.75,
                                         power_kw=7, charger_count=3, slow_count=3)
        PublicStation.objects.create(stat_id='PB1', name='운정 공영주차장', address='경기 파주시 운정로 9',
                                     latitude=37.71, longitude=126.75, power_kw=7, charger_count=2, slow_count=2)
        self.client = APIClient()

    def test_search_groups_apartment_stations_by_address(self):
        res = self.client.get('/api/v1/complexes/search/', {'q': '운정'}).json()['complexes']
        self.assertEqual(len(res), 1)
        c = res[0]
        self.assertEqual((c['name'], c['address'], sorted(c['stat_ids'])), ('운정 OO아파트', self.ADDR, ['AP1', 'AP2']))
        self.assertEqual((c['station_count'], c['charger_count'], c['slow_count']), (2, 6, 6))

    def test_search_matches_address_and_skips_inactive(self):
        self.assertEqual(len(search_complexes('파주시')), 1)
        PublicStation.objects.filter(kind='H0').update(is_active=False)
        self.assertEqual(search_complexes('운정'), [])

    def test_short_or_blank_query_returns_empty(self):
        for q in ('운', '   ', '', None):
            with self.assertNumQueries(0):
                self.assertEqual(search_complexes(q), [])


class FavoriteModelTests(TestCase):
    def test_unique_per_user_kind_ref(self):
        from chargeflow.models import FavoriteStation
        FavoriteStation.objects.create(user_key='u1', kind='station', ref='PB1', name='a')
        FavoriteStation.objects.create(user_key='u2', kind='station', ref='PB1', name='a')
        with self.assertRaises(IntegrityError):
            FavoriteStation.objects.create(user_key='u1', kind='station', ref='PB1', name='a')

    def test_ordering_is_created_order(self):
        from chargeflow.models import FavoriteStation
        for ref in ('C', 'A', 'B'):
            FavoriteStation.objects.create(user_key='u1', kind='station', ref=ref, name=ref)
        self.assertEqual(list(FavoriteStation.objects.filter(user_key='u1').values_list('ref', flat=True)),
                         ['C', 'A', 'B'])


class CarMatchTests(TestCase):
    def test_matches_car(self):
        from chargeflow.services.car_match import matches_car
        self.assertTrue(matches_car('04', 100, 'combo', 0))
        self.assertFalse(matches_car('01', 100, 'combo', 0))
        self.assertTrue(matches_car('02', 7, 'combo', 0))
        self.assertTrue(matches_car('', None, 'nacs', 0))
        self.assertFalse(matches_car('04', 50, 'combo', 100))
        self.assertTrue(matches_car('04', 200, 'combo', 100))
        self.assertTrue(matches_car('02', 7, '', 200))
        self.assertTrue(matches_car('04', None, '', 100))

    def test_matching_rows_filters_by_connector(self):
        from chargeflow.services.car_match import matching_rows
        now = timezone.now()
        ChargerState.objects.create(stat_id='S1', charger_id='01', stat='2', stat_updated_at=now, chger_type='04', output_kw=100)
        ChargerState.objects.create(stat_id='S1', charger_id='02', stat='3', stat_updated_at=now, chger_type='01', output_kw=100)
        rows = matching_rows(['S1', 'S2'], 'combo', 0)
        self.assertEqual(rows, {'S1': [('2', now)], 'S2': []})
        self.assertEqual(len(matching_rows(['S1'], '', 0)['S1']), 2)


class FavoriteServiceTests(TestCase):
    ADDR = '경기 파주시 운정로 1'

    def setUp(self):
        from chargeflow.services import favorites
        self.fav = favorites
        self.now = timezone.now()
        for sid, name in (('AP1', '운정 OO아파트 101동'), ('AP2', '운정 OO아파트')):
            PublicStation.objects.create(stat_id=sid, name=name, address=self.ADDR, kind='H0', limited=True,
                                         latitude=37.71, longitude=126.75, power_kw=7, charger_count=3, slow_count=3)
        PublicStation.objects.create(stat_id='PB1', name='운정 공영주차장', address='경기 파주시 운정로 9',
                                     latitude=37.72, longitude=126.76, power_kw=100, charger_count=2, fast_count=2)

    def state(self, sid, cid, stat, chger_type='04', kw=100):
        ChargerState.objects.create(stat_id=sid, charger_id=cid, stat=stat, stat_updated_at=self.now,
                                    chger_type=chger_type, output_kw=kw)

    def test_add_station_and_complex(self):
        s, err = self.fav.add('u1', 'station', 'PB1', self.now)
        self.assertIsNone(err)
        self.assertEqual((s.kind, s.name, s.address, float(s.latitude)), ('station', '운정 공영주차장', '경기 파주시 운정로 9', 37.72))
        self.assertIsNone(s.consented_at)
        c, err = self.fav.add('u1', 'complex', self.ADDR, self.now)
        self.assertEqual((c.kind, c.name, c.ref), ('complex', '운정 OO아파트', self.ADDR))
        self.assertEqual(c.consented_at, self.now)

    def test_add_is_idempotent(self):
        a, _ = self.fav.add('u1', 'station', 'PB1', self.now)
        b, err = self.fav.add('u1', 'station', 'PB1', self.now)
        self.assertEqual((a.pk, err), (b.pk, None))
        self.assertEqual(FavoriteStation.objects.count(), 1)

    def test_limit_10(self):
        for i in range(10):
            FavoriteStation.objects.create(user_key='u1', kind='station', ref=f'X{i}', name='x')
        self.assertEqual(self.fav.add('u1', 'station', 'PB1', self.now), (None, 'limit'))
        self.assertIsNone(self.fav.add('u1', 'station', 'X3', self.now)[1])

    def test_station_kind_rejects_h0_inactive_and_unknown(self):
        self.assertEqual(self.fav.add('u1', 'station', 'AP1', self.now), (None, 'not_found'))
        self.assertEqual(self.fav.add('u1', 'station', 'NOPE', self.now), (None, 'not_found'))
        self.assertEqual(self.fav.add('u1', 'complex', '없는 주소', self.now), (None, 'not_found'))
        PublicStation.objects.filter(stat_id='PB1').update(is_active=False)
        self.assertEqual(self.fav.add('u1', 'station', 'PB1', self.now), (None, 'not_found'))
        self.assertEqual(self.fav.add('u1', 'bogus', 'PB1', self.now), (None, 'not_found'))

    def test_status_counts_only_matching_chargers(self):
        self.state('PB1', '01', '2', '04')
        self.state('PB1', '02', '2', '01')
        f, _ = self.fav.add('u1', 'station', 'PB1', self.now)
        st = self.fav.favorite_status(f, 'combo', 0, self.now)
        self.assertEqual((st['available'], st['total'], st['matched']), (1, 1, 1))
        self.assertEqual(self.fav.favorite_status(f, '', 0, self.now)['available'], 2)

    def test_status_no_matching_chargers(self):
        self.state('PB1', '01', '2', '01')
        f, _ = self.fav.add('u1', 'station', 'PB1', self.now)
        st = self.fav.favorite_status(f, 'combo', 0, self.now)
        self.assertEqual(st['matched'], 0)
        self.assertEqual(st['available'], 0)

    def test_complex_status_counts_slow_chargers_for_any_connector(self):
        self.state('AP1', '01', '2', '02', 7)
        self.state('AP2', '01', '3', '02', 7)
        f, _ = self.fav.add('u1', 'complex', self.ADDR, self.now)
        st = self.fav.favorite_status(f, 'combo', 200, self.now)
        self.assertEqual((st['available'], st['charging'], st['matched']), (1, 1, 2))

    def test_inactive_station_keeps_name_with_null_status(self):
        self.state('PB1', '01', '2')
        self.fav.add('u1', 'station', 'PB1', self.now)
        PublicStation.objects.filter(stat_id='PB1').update(is_active=False)
        data = self.fav.serialize_list('u1', '', 0, self.now)
        self.assertEqual(data['max'], 10)
        self.assertEqual([(f['name'], f['status']) for f in data['favorites']], [('운정 공영주차장', None)])

    def test_serialize_list_shape(self):
        self.state('PB1', '01', '2')
        self.fav.add('u1', 'station', 'PB1', self.now)
        f = self.fav.serialize_list('u1', '', 0, self.now)['favorites'][0]
        self.assertEqual(set(f), {'id', 'kind', 'ref', 'name', 'address', 'latitude', 'longitude', 'status', 'notify'})
        self.assertEqual(f['notify'], {'active': False, 'deliverable': False})
        self.assertEqual(f['latitude'], '37.7200000')

    def test_remove_only_own(self):
        f, _ = self.fav.add('u1', 'station', 'PB1', self.now)
        self.assertFalse(self.fav.remove('u2', f.pk))
        self.assertTrue(self.fav.remove('u1', f.pk))
        self.assertFalse(FavoriteStation.objects.exists())

    def test_remove_deletes_alert_feedback(self):
        f, _ = self.fav.add('u1', 'complex', self.ADDR, self.now)
        FavoriteAlertFeedback.objects.create(user_key='u1', favorite=f, name=f.name, notified_at=self.now)
        self.assertTrue(self.fav.remove('u1', f.pk))
        self.assertFalse(FavoriteAlertFeedback.objects.exists())

    def test_station_detail_ignores_filters_and_hides_h0(self):
        self.state('PB1', '01', '2', '01')
        d = self.fav.station_detail('PB1', 'combo', 0, self.now)
        self.assertEqual((d['stat_id'], d['available'], d['state']), ('PB1', 0, 'unavailable'))
        self.assertEqual(self.fav.station_detail('PB1', '', 0, self.now)['available'], 1)
        self.assertIsNone(self.fav.station_detail('AP1', '', 0, self.now))
        self.assertIsNone(self.fav.station_detail('NOPE', '', 0, self.now))


class FavoriteAlertTests(Fixture):
    ADDR = '경기 파주시 운정로 1'
    SEND = 'send_charge_done_message'

    def setUp(self):
        super().setUp()
        from chargeflow.models import UserSetting
        self.UserSetting = UserSetting
        PublicStation.objects.create(stat_id='AP1', name='운정 OO아파트', address=self.ADDR, kind='H0',
                                     limited=True, latitude=37.71, longitude=126.75,
                                     power_kw=7, charger_count=2, slow_count=2)
        PublicStation.objects.create(stat_id='PB1', name='운정 공영주차장', address='경기 파주시 운정로 9',
                                     latitude=37.72, longitude=126.76, power_kw=100, charger_count=2, fast_count=2)
        hour_ago = timezone.now() - timedelta(hours=1)
        for cid in ('01', '02'):
            ChargerState.objects.create(stat_id='AP1', charger_id=cid, stat='3', output_kw=7, chger_type='02',
                                        stat_updated_at=hour_ago)
        ChargerState.objects.create(stat_id='PB1', charger_id='01', stat='3', output_kw=50, chger_type='04',
                                    stat_updated_at=hour_ago)
        ChargerState.objects.create(stat_id='PB1', charger_id='02', stat='3', output_kw=100, chger_type='01',
                                    stat_updated_at=hour_ago)
        now = timezone.now()
        self.home = FavoriteStation.objects.create(user_key='ait:me', kind='complex', ref=self.ADDR, name='운정 OO아파트',
                                                   consented_at=now, created_at=now)
        self.pub = FavoriteStation.objects.create(user_key='ait:me', kind='station', ref='PB1', name='운정 공영주차장')
        # 폴러가 휴게소 기준선부터 맞추게 첫 실행을 미리 해 둔다
        self.run_poll(baseline_items=[item('ST1', '01', '2'), item('ST2', '01', '2')])

    @property
    def upd(self):
        return fmt(timezone.now())

    def subscribe(self, fav, ago=timedelta(0), min_kw=0):
        fav.notify_active, fav.notify_subscribed_at, fav.notify_min_kw = True, timezone.now() - ago, min_kw
        fav.save()

    def patch_send(self, **kw):
        from chargeflow.services import favorite_alerts
        return mock.patch.object(favorite_alerts.toss_notify, self.SEND, **kw)

    def test_sends_when_matching_charger_finishes(self):
        self.subscribe(self.home)
        with self.patch_send(return_value=True) as send:
            self.run_poll(status_items=[item('AP1', '01', '2', self.upd), item('AP1', '02', '2', self.upd)])
        send.assert_called_once_with('ait:me', '운정 OO아파트')
        self.home.refresh_from_db()
        self.assertTrue(self.home.notify_active)  # 켜 두면 계속 받는다
        self.assertIsNotNone(self.home.notified_at)
        fb = FavoriteAlertFeedback.objects.get()
        self.assertEqual((fb.name, fb.favorite_id), ('운정 OO아파트', self.home.pk))

    def test_ignores_non_matching_charger(self):
        self.UserSetting.objects.create(user_key='ait:me', connector='combo')
        self.subscribe(self.pub)
        with self.patch_send(return_value=True) as send:
            self.run_poll(status_items=[item('PB1', '02', '2', self.upd)])  # 01(차데모) 충전기
        send.assert_not_called()
        self.pub.refresh_from_db()
        self.assertTrue(self.pub.notify_active)

    def test_min_kw_from_subscription(self):
        self.subscribe(self.pub, min_kw=100)
        with self.patch_send(return_value=True) as send:
            self.run_poll(status_items=[item('PB1', '01', '2', self.upd)])  # 50kW 급속
        send.assert_not_called()

    def test_one_message_per_user_per_cycle(self):
        self.subscribe(self.pub, ago=timedelta(hours=2))
        self.subscribe(self.home, ago=timedelta(hours=1))
        with self.patch_send(return_value=True) as send:
            self.run_poll(status_items=[item('AP1', '01', '2', self.upd), item('PB1', '01', '2', self.upd)])
        send.assert_called_once_with('ait:me', '운정 공영주차장')
        self.pub.refresh_from_db()
        self.home.refresh_from_db()
        self.assertIsNotNone(self.pub.notified_at)
        self.assertIsNone(self.home.notified_at)

    def test_recently_notified_favorite_is_skipped(self):
        self.subscribe(self.home)
        FavoriteStation.objects.filter(pk=self.home.pk).update(notified_at=timezone.now() - timedelta(hours=1))
        with self.patch_send(return_value=True) as send:
            self.run_poll(status_items=[item('AP1', '01', '2', self.upd)])
        send.assert_not_called()

    def test_notifies_again_after_cooldown(self):
        self.subscribe(self.home)
        FavoriteStation.objects.filter(pk=self.home.pk).update(notified_at=timezone.now() - timedelta(hours=4))
        with self.patch_send(return_value=True) as send:
            self.run_poll(status_items=[item('AP1', '01', '2', self.upd)])
        send.assert_called_once()

    def test_cooling_favorite_yields_to_next_one(self):
        self.subscribe(self.pub, ago=timedelta(hours=2))
        self.subscribe(self.home, ago=timedelta(hours=1))
        FavoriteStation.objects.filter(pk=self.pub.pk).update(notified_at=timezone.now() - timedelta(minutes=30))
        with self.patch_send(return_value=True) as send:
            self.run_poll(status_items=[item('AP1', '01', '2', self.upd), item('PB1', '01', '2', self.upd)])
        send.assert_called_once_with('ait:me', '운정 OO아파트')

    def test_other_status_to_available_is_ignored(self):
        ChargerState.objects.filter(stat_id='AP1').update(stat='1')
        self.subscribe(self.home)
        with self.patch_send() as send:
            self.run_poll(status_items=[item('AP1', '01', '2', self.upd)])
        send.assert_not_called()

    def test_no_change_keeps_subscription(self):
        self.subscribe(self.home)
        with self.patch_send() as send:
            self.run_poll(status_items=[item('AP1', '01', '3', self.upd)])
        send.assert_not_called()
        self.home.refresh_from_db()
        self.assertTrue(self.home.notify_active)

    def test_old_subscription_does_not_expire(self):
        self.subscribe(self.home, ago=timedelta(days=3))
        with self.patch_send(return_value=True) as send:
            self.run_poll(status_items=[item('AP1', '01', '2', self.upd)])
        send.assert_called_once()

    def test_failed_send_closes_without_feedback(self):
        self.subscribe(self.home)
        with self.patch_send(return_value=False):
            self.run_poll(status_items=[item('AP1', '01', '2', self.upd)])
        self.home.refresh_from_db()
        self.assertTrue(self.home.notify_active)
        self.assertIsNotNone(self.home.notified_at)  # 실패해도 매 주기 다시 보내지 않게
        self.assertFalse(FavoriteAlertFeedback.objects.exists())

    def test_poller_tracks_favorite_complex_addresses(self):
        PublicStation.objects.create(stat_id='AP2', name='다른 아파트', address='경기 파주시 다른로 2', kind='H0',
                                     limited=True, latitude=37.7, longitude=126.7,
                                     power_kw=7, charger_count=1, slow_count=1)
        ids = poller._public_ids()
        self.assertIn('AP1', ids)
        self.assertNotIn('AP2', ids)
        self.assertIn('PB1', ids)

    def test_unchanged_public_charger_is_not_rewritten(self):
        row = ChargerState.objects.get(stat_id='AP1', charger_id='01')
        row.stat_updated_at = row.stat_updated_at.replace(microsecond=0)
        row.zcode = '41'
        row.save()
        same = item('AP1', '01', '3', fmt(row.stat_updated_at))
        with mock.patch.object(poller.ChargerState.objects, 'bulk_update',
                               wraps=poller.ChargerState.objects.bulk_update) as bu:
            self.run_poll(status_items=[same])
        updated = [r for call in bu.call_args_list for r in call.args[0]]
        self.assertNotIn(row.pk, [r.pk for r in updated])


class ApartmentPollTests(TestCase):
    """내 충전소에 담기지 않은 아파트(H0)의 상태 갱신."""

    def setUp(self):
        self.now = timezone.now().replace(microsecond=0)
        PublicStation.objects.create(stat_id='AP1', name='아파트', address='주소', kind='H0', limited=True,
                                     latitude=37.7, longitude=126.7, power_kw=7, charger_count=2, slow_count=2)
        PublicStation.objects.create(stat_id='PB1', name='공영', address='주소', latitude=37.7, longitude=126.7,
                                     power_kw=7, charger_count=1, slow_count=1)
        for sid, cid in (('AP1', '01'), ('AP1', '02'), ('PB1', '01')):
            ChargerState.objects.create(stat_id=sid, charger_id=cid, stat='3', output_kw=7,
                                        stat_updated_at=self.now - timedelta(hours=3),
                                        charging_since=self.now - timedelta(hours=3))

    def feed(self, sid, cid, stat, ago=timedelta(minutes=5)):
        at = (self.now - ago).astimezone(poller.ev_api.KST)
        return {'statId': sid, 'chgerId': cid, 'stat': stat, 'statUpdDt': at.strftime('%Y%m%d%H%M%S')}

    def apply(self, *items, save=True, tracked=()):
        return poller._apply_apartments(list(items), set(tracked), self.now, save=save)

    def row(self, sid='AP1', cid='01'):
        return ChargerState.objects.get(stat_id=sid, charger_id=cid)

    def test_changed_state_is_saved_only_for_that_charger(self):
        self.assertEqual(self.apply(self.feed('AP1', '01', '2'), self.feed('PB1', '01', '2')), 1)
        row = self.row()
        self.assertEqual((row.stat, row.charging_since), ('2', None))
        self.assertEqual(row.stat_updated_at, self.now - timedelta(minutes=5))
        self.assertEqual(self.row(cid='02').stat, '3')
        self.assertEqual(self.row('PB1').stat, '3')

    def test_measure_mode_counts_without_saving(self):
        self.assertEqual(self.apply(self.feed('AP1', '01', '2'), save=False), 1)
        self.assertEqual(self.row().stat, '3')

    def test_same_state_is_saved_only_near_staleness(self):
        self.assertEqual(self.apply(self.feed('AP1', '01', '3')), 0)
        ChargerState.objects.filter(charger_id='01').update(stat_updated_at=self.now - timedelta(days=6))
        self.assertEqual(self.apply(self.feed('AP1', '01', '3')), 0)
        ChargerState.objects.filter(charger_id='01').update(stat_updated_at=self.now - timedelta(days=8))
        self.assertEqual(self.apply(self.feed('AP1', '01', '3')), 1)
        self.assertEqual(self.row().stat_updated_at, self.now - timedelta(minutes=5))

    def test_older_event_tracked_and_unknown_chargers_are_ignored(self):
        self.assertEqual(self.apply(self.feed('AP1', '01', '2', ago=timedelta(hours=4))), 0)
        self.assertEqual(self.apply(self.feed('AP1', '01', '2'), tracked={'AP1'}), 0)
        self.assertEqual(self.apply(self.feed('AP1', '99', '2'), self.feed('ZZ', '01', '2')), 0)
        self.assertEqual(ChargerState.objects.count(), 3)

    def test_latest_event_wins_when_a_charger_repeats(self):
        self.apply(self.feed('AP1', '01', '2', ago=timedelta(minutes=1)), self.feed('AP1', '01', '5'))
        self.assertEqual(self.row().stat, '2')


class CronEndpointTests(TestCase):
    URL = '/internal/cron/poll/'

    @mock.patch.dict('os.environ', {'CRON_SECRET': 'test-secret'})
    def test_poll_output_goes_to_the_log(self):
        def fake(name, stdout, stderr):
            stdout.write('아파트 충전기 3대\n')
        with mock.patch('chargeflow.cron_views.call_command', side_effect=fake), \
             self.assertLogs('chargeflow.cron_views', 'INFO') as logs:
            r = self.client.post(self.URL, HTTP_AUTHORIZATION='Bearer test-secret')
        self.assertEqual(r.json(), {'ok': True, 'job': 'poll'})  # 응답에는 싣지 않는다
        self.assertIn('아파트 충전기 3대', logs.output[0])

    @mock.patch.dict('os.environ', {'CRON_SECRET': 'test-secret'})
    def test_wrong_secret_does_not_run(self):
        with mock.patch('chargeflow.cron_views.call_command') as call:
            r = self.client.post(self.URL, HTTP_AUTHORIZATION='Bearer nope')
        self.assertEqual(r.status_code, 403)
        call.assert_not_called()


class ApartmentPollCycleTests(Fixture):
    """폴링 한 주기에서 저장은 APARTMENT_STATUS_SAVE=1일 때만."""

    def check(self, env, expected):
        PublicStation.objects.create(stat_id='AP9', name='아파트', address='주소', kind='H0', latitude=37.7,
                                     longitude=126.7, power_kw=7, charger_count=1, slow_count=1)
        ChargerState.objects.create(stat_id='AP9', charger_id='01', stat='3', output_kw=7,
                                    stat_updated_at=timezone.now() - timedelta(hours=3))
        at = timezone.now().astimezone(poller.ev_api.KST).strftime('%Y%m%d%H%M%S')
        with mock.patch.dict('os.environ', env):
            self.run_poll(status_items=[item('AP9', '01', '2', at)])
        self.assertEqual(ChargerState.objects.get(stat_id='AP9').stat, expected)

    def test_default_only_measures(self):
        self.check({'APARTMENT_STATUS_SAVE': ''}, '3')

    def test_switch_saves(self):
        self.check({'APARTMENT_STATUS_SAVE': '1'}, '2')


class FavoriteApiTests(TestCase):
    ADDR = '경기 파주시 운정로 1'

    def setUp(self):
        PublicStation.objects.create(stat_id='AP1', name='운정 OO아파트', address=self.ADDR, kind='H0', limited=True,
                                     latitude=37.71, longitude=126.75, power_kw=7, charger_count=1, slow_count=1)
        PublicStation.objects.create(stat_id='PB1', name='운정 공영주차장', address='경기 파주시 운정로 9',
                                     latitude=37.72, longitude=126.76, power_kw=100, charger_count=1, fast_count=1)
        ChargerState.objects.create(stat_id='PB1', charger_id='01', stat='2', chger_type='01', output_kw=100,
                                    stat_updated_at=timezone.now())
        self.client = APIClient(HTTP_X_ANON_KEY='me')

    def add(self, **body):
        return self.client.post('/api/v1/me/favorites/', body, format='json')

    def test_add_station_201_then_200(self):
        r = self.add(kind='station', ref='PB1')
        self.assertEqual(r.status_code, 201)
        self.assertEqual([f['ref'] for f in r.json()['favorites']], ['PB1'])
        self.assertEqual(self.add(kind='station', ref='PB1').status_code, 200)
        self.assertEqual(self.add(kind='station', ref='NOPE').status_code, 404)

    def test_add_limit_400(self):
        for i in range(10):
            FavoriteStation.objects.create(user_key='ait:me', kind='station', ref=f'X{i}', name='x')
        r = self.add(kind='station', ref='PB1')
        self.assertEqual((r.status_code, r.json()['code']), (400, 'limit'))

    def test_add_complex_requires_consent(self):
        r = self.add(kind='complex', ref=self.ADDR)
        self.assertEqual((r.status_code, r.json()['code']), (400, 'consent'))
        self.assertEqual(self.add(kind='complex', ref=self.ADDR, consent=True).status_code, 201)

    def test_list_uses_min_kw_and_connector(self):
        from chargeflow.models import UserSetting
        self.add(kind='station', ref='PB1')
        st = self.client.get('/api/v1/me/favorites/').json()['favorites'][0]['status']
        self.assertEqual(st['available'], 1)
        UserSetting.objects.create(user_key='ait:me', connector='combo')
        st = self.client.get('/api/v1/me/favorites/').json()['favorites'][0]['status']
        self.assertEqual(st['matched'], 0)

    def test_delete_other_users_404(self):
        fid = self.add(kind='station', ref='PB1').json()['favorites'][0]['id']
        other = APIClient(HTTP_X_ANON_KEY='other')
        self.assertEqual(other.delete(f'/api/v1/me/favorites/{fid}/').status_code, 404)
        self.assertEqual(self.client.delete(f'/api/v1/me/favorites/{fid}/').status_code, 204)

    @mock.patch.dict('os.environ', {'TOSS_MTLS_CERT': 'c', 'TOSS_MTLS_KEY': 'k', 'TOSS_TEMPLATE_HOME_CHARGE_DONE': 't'})
    def test_notify_subscribe_and_unsubscribe(self):
        fid = self.add(kind='station', ref='PB1').json()['favorites'][0]['id']
        r = self.client.post(f'/api/v1/me/favorites/{fid}/notify/', {'min_kw': 100}, format='json')
        self.assertEqual(r.json(), {'active': True, 'deliverable': True})
        self.assertEqual(FavoriteStation.objects.get().notify_min_kw, 100)
        self.assertEqual(self.client.delete(f'/api/v1/me/favorites/{fid}/notify/').status_code, 204)
        self.assertFalse(FavoriteStation.objects.get().notify_active)

    def test_notify_no_match_400(self):
        from chargeflow.models import UserSetting
        UserSetting.objects.create(user_key='ait:me', connector='combo')
        fid = self.add(kind='station', ref='PB1').json()['favorites'][0]['id']
        r = self.client.post(f'/api/v1/me/favorites/{fid}/notify/', {}, format='json')
        self.assertEqual((r.status_code, r.json()['code']), (400, 'no_match'))

    def test_list_refreshes_notify_min_kw_and_keeps_old_subscription(self):
        fid = self.add(kind='station', ref='PB1').json()['favorites'][0]['id']
        self.client.post(f'/api/v1/me/favorites/{fid}/notify/', {'min_kw': 0}, format='json')
        FavoriteStation.objects.filter(pk=fid).update(notify_subscribed_at=timezone.now() - timedelta(days=2))
        f = self.client.get('/api/v1/me/favorites/?min_kw=200').json()['favorites'][0]
        self.assertTrue(f['notify']['active'])
        self.assertEqual(FavoriteStation.objects.get().notify_min_kw, 200)

    def test_notify_gone_station_400(self):
        fid = self.add(kind='station', ref='PB1').json()['favorites'][0]['id']
        PublicStation.objects.filter(stat_id='PB1').update(is_active=False)
        r = self.client.post(f'/api/v1/me/favorites/{fid}/notify/', {}, format='json')
        self.assertEqual((r.status_code, r.json()['code']), (400, 'gone'))
        self.assertFalse(FavoriteStation.objects.get().notify_active)

    def test_feedback_rules(self):
        fb = FavoriteAlertFeedback.objects.create(user_key='ait:other', name='x', notified_at=timezone.now())
        url = '/api/v1/me/favorites/feedback/'
        self.assertEqual(self.client.post(url, {'id': fb.id, 'had_spot': True}, format='json').status_code, 404)
        self.assertEqual(self.client.post(url, {'id': fb.id, 'had_spot': 'yes'}, format='json').status_code, 400)
        mine = FavoriteAlertFeedback.objects.create(user_key='ait:me', name='운정', notified_at=timezone.now())
        pending = self.client.get('/api/v1/me/favorites/').json()['pending_feedback']
        self.assertEqual((pending['id'], pending['name']), (mine.id, '운정'))
        self.assertEqual(self.client.post(url, {'id': mine.id, 'had_spot': False}, format='json').status_code, 204)
        self.assertIsNone(self.client.get('/api/v1/me/favorites/').json()['pending_feedback'])
        self.client.post(url, {'id': mine.id, 'had_spot': True}, format='json')
        self.assertIs(FavoriteAlertFeedback.objects.get(pk=mine.pk).had_spot, False)

    def test_station_detail_404_for_h0(self):
        self.assertEqual(self.client.get('/api/v1/public-stations/AP1/').status_code, 404)
        d = self.client.get('/api/v1/public-stations/PB1/').json()
        self.assertEqual((d['stat_id'], d['available']), ('PB1', 1))

    def test_station_detail_does_not_create_user(self):
        r = APIClient().get('/api/v1/public-stations/PB1/')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('cf_uid', r.cookies)

    def test_old_home_routes_are_gone(self):
        self.assertEqual(self.client.get('/api/v1/me/home/').status_code, 404)
