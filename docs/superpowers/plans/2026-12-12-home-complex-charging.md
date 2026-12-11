# 우리 단지 집밥 충전 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ChargeFlow에 완속 충전기 지도 표시(급속 파랑·완속 초록, 필터)와 "우리 단지" 등록·현황 카드·충전 완료 알림을 더한다.

**Architecture:** 전국 충전소 카탈로그(`PublicStation`)를 급속 전용에서 "급속·완속·공동주택(H0)"까지 넓히고, 기존 폴러가 그 상태를 그대로 갱신하게 한다. 사용자는 공동주택 충전소를 주소 단위로 묶어 한 단지로 등록하고, 폴러는 갱신 전후 상태를 비교해 "충전중(3)→충전가능(2)"이 생긴 단지의 구독자에게 토스 메시지를 보낸다. 프런트는 기존 위쪽 탭에 "우리 단지"를 더하고, 주변 지도에 속도 필터와 단지 카드를 얹는다.

**Tech Stack:** Django 4.2 + DRF + PostgreSQL(Supabase) · React 18 + TypeScript + Vite + TDS + `@apps-in-toss/web-framework` · Vitest · Django TestCase

**Spec:** `docs/superpowers/specs/2026-12-11-chargeflow-home-charging-design.md`

## Global Constraints

- 알림 문구: **"충전이 완료된 곳이 있어요"** (자리가 비었다고 단정하지 않는다). 문구 자체는 토스 콘솔 템플릿에 넣고, 코드는 템플릿 코드와 변수(`complexName`)만 보낸다.
- 핀 색: 빈 곳 핀만 속도별 — 급속 `var(--brand-primary)` `#2463d7`, 완속 `var(--state-available)` `#0b7a55`. 충전 중(`--state-full`)·이용 불가(`--state-unavailable`) 색은 그대로.
- 급속 기준: 출력 **50kW 이상**(`FAST_KW = 50`). 미만은 완속.
- 상태 신선도: 기존 `PUBLIC_STALE = 24시간` 규칙을 단지 카드에도 쓴다.
- 탭: 기존 위쪽 `ModeTabs`에 "우리 단지"를 더해 **주변 충전소 · 우리 단지 · 고속도로** 세 칸.
- 단지 저장: 사용자 키와 단지(주소·statId 묶음)만 저장한다. 사용자 위치 좌표는 저장하지 않는다. 등록은 동의(`consent: true`)가 있어야 하고, 삭제하면 구독·응답 기록까지 지운다.
- 알림은 토스 사용자(`ait:`/`tsu:` 키)에게만 간다. 웹 쿠키 사용자(`anon_`)는 등록·현황만 가능.
- 공동주택(`kind == 'H0'`)과 이용 제한(`limitYn == 'Y'`) 충전소는 주변 검색 결과에 넣지 않는다(단지 등록에만 쓴다).
- 공공데이터 API 호출 수를 늘리지 않는다(지역 스캔이 이미 모든 출력의 충전기를 받아온다).
- 백엔드 테스트: `python manage.py test chargeflow` / 프런트: `cd frontend && npm test && npm run lint && npx tsc --noEmit -p .`

## Review Focus

1. 단지 충전기 상태가 전부 24시간보다 오래됐을 때 → 카드가 "0대 비어 있음"이 아니라 "상태 확인 필요"를 보여야 한다. (Task 4 테스트)
2. 등록한 단지의 충전소가 카탈로그에서 비활성화됐을 때 → `GET /me/home/`이 500이 아니라 `status: null`로 응답해야 한다. (Task 4 테스트)
3. 한 주기에 같은 단지의 충전기 여러 대가 3→2로 바뀌었을 때 → 구독 하나당 메시지는 한 번만. (Task 5 테스트)
4. 웹 쿠키 사용자가 알림을 신청할 때 → 구독은 만들되 `deliverable: false`를 돌려주고 화면이 "토스 앱에서만 받을 수 있어요"라고 안내해야 한다. (Task 5, Task 9 테스트)
5. 단지 검색어가 1글자이거나 공백뿐일 때 → 전체 스캔 없이 빈 목록. (Task 4 테스트)

---

### Task 1: 카탈로그를 급속·완속·공동주택까지 넓히기

**Files:**
- Modify: `chargeflow/models.py` (`PublicStation`)
- Create: `chargeflow/migrations/0009_station_catalog_speed_kind.py`
- Modify: `chargeflow/services/public_catalog.py`
- Modify: `chargeflow/management/commands/sync_public_stations.py` (`_active_by_region`, 출력 문구)
- Test: `chargeflow/tests.py` (`PublicCatalogTests`)

**Interfaces:**
- Produces:
  - `PublicStation` 새 필드: `kind: CharField(max_length=4, blank=True)`, `limited: BooleanField(default=False)`, `fast_count: PositiveSmallIntegerField(default=0)`, `slow_count: PositiveSmallIntegerField(default=0)`. `charger_count`는 전체 대수, `power_kw`는 최대 출력으로 의미를 바꾼다. 인덱스 `models.Index(fields=['kind', 'address'])` 추가.
  - `public_catalog.is_cataloged(item) -> bool` (기존 `is_public_fast` 대체): 삭제(`delYn == 'Y'`)·휴게소(`kindDetail == 'C001'` 또는 이름에 '휴게소')·좌표 없음만 제외. 출력·`H0`·`limitYn`으로는 제외하지 않는다.
  - `sync_items(items, now) -> set[str]`: 모든 출력의 충전기로 `ChargerState`를 만들고, 충전소 행에 `kind`, `limited`(`limitYn == 'Y'`), `fast_count`, `slow_count`를 채운다. `_fill_slow_outputs`는 필요 없어지므로 지운다.
  - `public_catalog.FAST_KW = 50` 유지.

- [ ] **Step 1: 기존 급속 전용 테스트를 새 규칙으로 바꾸고 실패 테스트 추가**

```python
def test_is_cataloged_rules(self):
    for over in ({}, {'output': '7'}, {'kind': 'H0'}, {'limitYn': 'Y'}):
        self.assertTrue(is_cataloged(_item(**over)), over)
    for over in ({'delYn': 'Y'}, {'kindDetail': 'C001'}, {'statNm': '기흥휴게소(부산)'}, {'lat': '0'}, {'lat': 'abc'}):
        self.assertFalse(is_cataloged(_item(**over)), over)

def test_sync_counts_fast_and_slow(self):
    sync_items([_item(chgerId='01', output='100'), _item(chgerId='02', output='7', chgerType='02')], NOW)
    st = PublicStation.objects.get(stat_id='ME000001')
    self.assertEqual((st.fast_count, st.slow_count, st.charger_count, st.power_kw), (1, 1, 2, 100))
    self.assertEqual(ChargerState.objects.filter(stat_id='ME000001').count(), 2)

def test_sync_stores_apartment_station_as_limited_h0(self):
    sync_items([_item(statId='AP000001', output='7', kind='H0', limitYn='Y', addr='경기 파주시 운정로 1')], NOW)
    st = PublicStation.objects.get(stat_id='AP000001')
    self.assertEqual((st.kind, st.limited, st.slow_count, st.fast_count), ('H0', True, 1, 0))
```

`test_is_public_fast_rules`, `test_sync_creates_station_and_fast_chargers_only`, `test_sync_fills_output_on_existing_slow_row_without_creating_new`는 위 테스트로 대체하며 지운다. import의 `is_public_fast`를 `is_cataloged`로 바꾼다.

- [ ] **Step 2: 실패 확인**

Run: `python manage.py test chargeflow.tests.PublicCatalogTests -v 2`
Expected: FAIL (`ImportError: cannot import name 'is_cataloged'`)

- [ ] **Step 3: 모델 필드 추가, `makemigrations`로 0009 생성, `public_catalog.py`를 위 Interfaces대로 수정**

`sync_public_stations._active_by_region`은 `output_kw__gte=FAST_KW` 조건을 빼고 모든 충전기의 zcode로 지역을 정한다. `freshness_report`는 급속 기준을 유지한다(`output_kw__gte=FAST_KW`). 출력 문구 "급속 충전소 N곳"은 "충전소 N곳"으로.

- [ ] **Step 4: 전체 백엔드 테스트 통과 확인**

Run: `python manage.py test chargeflow`
Expected: PASS (스캔 안전장치 테스트 포함)

- [ ] **Step 5: Commit**

```bash
git add chargeflow/models.py chargeflow/migrations/0009_station_catalog_speed_kind.py chargeflow/services/public_catalog.py chargeflow/management/commands/sync_public_stations.py chargeflow/tests.py
git commit -m "feat(catalog): store slow and apartment chargers in the station catalog"
```

---

### Task 2: 주변 검색에 속도(전체·급속·완속) 조건 추가

**Files:**
- Modify: `chargeflow/services/nearby.py`
- Modify: `chargeflow/views.py` (`NearbyStationsView`)
- Test: `chargeflow/tests.py` (`NearbyServiceTests`, `ApiTests`)

**Interfaces:**
- Consumes: Task 1의 `PublicStation.kind/limited/fast_count/slow_count`, `FAST_KW`
- Produces:
  - `Speed = Literal['all', 'fast', 'slow']`
  - `search_nearby(lat, lng, connector='', now=None, min_kw=0, speed='all') -> dict` — 응답의 각 충전소에 `speed: 'fast' | 'slow'`(`fast_count > 0`이면 `'fast'`) 추가. `speed == 'slow'`이면 `min_kw`를 무시한다.
  - `charger_rows_for(stat_ids, speed) -> dict[str, list[tuple[stat, stat_updated_at]]]` (기존 `_fetch_states`를 속도 인자로 일반화). 급속은 `output_kw >= 50`, 완속은 `output_kw < 50`, 전체는 조건 없음(`output_kw`가 null이면 전체에만 포함).
  - `POST /api/v1/stations/nearby/` 본문에 `speed`(`'all'|'fast'|'slow'`, 그 밖의 값은 `'all'`).
- 후보 조회는 `kind != 'H0'` 그리고 `limited = False`만. `speed == 'fast'`면 `fast_count__gt=0`, `'slow'`면 `slow_count__gt=0`.

- [ ] **Step 1: 실패 테스트**

```python
def test_speed_filter_counts_only_that_speed(self):
    st = PublicStation.objects.create(stat_id='S1', name='혼합', latitude=37.25, longitude=127.07,
                                      power_kw=100, charger_count=2, fast_count=1, slow_count=1)
    ChargerState.objects.create(stat_id='S1', charger_id='01', stat='3', output_kw=100, stat_updated_at=self.now)
    ChargerState.objects.create(stat_id='S1', charger_id='02', stat='2', output_kw=7, stat_updated_at=self.now)
    slow = search_nearby(37.25, 127.07, now=self.now, speed='slow')['stations'][0]
    fast = search_nearby(37.25, 127.07, now=self.now, speed='fast')['stations'][0]
    self.assertEqual((slow['available'], slow['state']), (1, 'available'))
    self.assertEqual((fast['available'], fast['state']), (0, 'full'))
    self.assertEqual(slow['speed'], 'fast')  # 급속이 한 대라도 있으면 급속 충전소로 표시

def test_apartment_and_limited_stations_are_not_in_nearby(self):
    for sid, over in (('H1', {'kind': 'H0'}), ('L1', {'limited': True})):
        PublicStation.objects.create(stat_id=sid, name=sid, latitude=37.25, longitude=127.07,
                                     power_kw=7, charger_count=1, slow_count=1, **over)
        ChargerState.objects.create(stat_id=sid, charger_id='01', stat='2', output_kw=7, stat_updated_at=self.now)
    self.assertEqual(search_nearby(37.25, 127.07, now=self.now, speed='all')['stations'], [])

def test_slow_ignores_min_kw(self):
    PublicStation.objects.create(stat_id='S2', name='완속', latitude=37.25, longitude=127.07,
                                 power_kw=7, charger_count=1, slow_count=1)
    ChargerState.objects.create(stat_id='S2', charger_id='01', stat='2', output_kw=7, stat_updated_at=self.now)
    self.assertEqual(len(search_nearby(37.25, 127.07, now=self.now, min_kw=100, speed='slow')['stations']), 1)
```

`ApiTests`에 `speed: 'bogus'`가 `'all'`로 처리되는 API 테스트 하나. 기존 `test_only_fast_chargers_are_counted`는 `speed='fast'`를 넘기도록 고친다. 기존 테스트의 `PublicStation.objects.create(...)`는 `fast_count`를 채워야 한다(기본 `speed='all'`은 영향 없지만 `'fast'` 테스트는 필요).

- [ ] **Step 2: 실패 확인** — Run: `python manage.py test chargeflow.tests.NearbyServiceTests -v 2` / Expected: FAIL (`unexpected keyword argument 'speed'`)
- [ ] **Step 3: `nearby.py`, `views.py`를 Interfaces대로 수정.** 상태 캐시 키는 `(stat_id, speed)`로 둔다.
- [ ] **Step 4: 통과 확인** — Run: `python manage.py test chargeflow` / Expected: PASS
- [ ] **Step 5: Commit** — `git commit -m "feat(nearby): filter nearby stations by charging speed"`

---

### Task 3: 단지 모델과 단지 검색 API

**Files:**
- Modify: `chargeflow/models.py`
- Create: `chargeflow/migrations/0010_home_complex.py`
- Create: `chargeflow/services/home.py`
- Modify: `chargeflow/views.py`, `chargeflow/urls.py`
- Test: `chargeflow/tests.py` (새 `HomeComplexTests`)

**Interfaces:**
- Consumes: Task 1의 `PublicStation(kind='H0', address, latitude, longitude, charger_count)`
- Produces:
  - 모델 `HomeComplex`: `user_key CharField(128, unique)`, `address CharField(200)`, `name CharField(100)`, `stat_ids CharField(400)`(쉼표 구분), `consented_at DateTimeField`, `created_at auto_now_add`.
  - `home.search_complexes(q: str, limit=20) -> list[dict]` — `q`를 다듬어 2글자 미만이면 `[]`. 활성 `kind='H0'` 충전소 중 `name` 또는 `address`에 `q`가 들어간 것을 **주소별로 묶는다**. 항목: `{address, name, latitude, longitude, stat_ids: list[str], station_count, charger_count}`. `name`은 묶음 안에서 가장 짧은 충전소 이름. 좌표는 묶음 첫 충전소.
  - `home.stations_for_address(address) -> list[PublicStation]` (활성 H0만)
  - `GET /api/v1/complexes/search/?q=` → `{"complexes": [...]}`

- [ ] **Step 1: 실패 테스트**

```python
class HomeComplexTests(TestCase):
    def setUp(self):
        for sid, name in (('AP1', '운정 OO아파트 101동'), ('AP2', '운정 OO아파트')):
            PublicStation.objects.create(stat_id=sid, name=name, address='경기 파주시 운정로 1', kind='H0',
                                         limited=True, latitude=37.71, longitude=126.75,
                                         power_kw=7, charger_count=3, slow_count=3)
        PublicStation.objects.create(stat_id='PB1', name='운정 공영주차장', address='경기 파주시 운정로 9',
                                     latitude=37.71, longitude=126.75, power_kw=7, charger_count=2, slow_count=2)
        self.client = APIClient()

    def test_search_groups_apartment_stations_by_address(self):
        res = self.client.get('/api/v1/complexes/search/', {'q': '운정'}).json()['complexes']
        self.assertEqual(len(res), 1)
        self.assertEqual((res[0]['name'], sorted(res[0]['stat_ids']), res[0]['charger_count']),
                         ('운정 OO아파트', ['AP1', 'AP2'], 6))

    def test_short_or_blank_query_returns_empty(self):
        for q in ('운', '   ', ''):
            with self.assertNumQueries(0):
                self.assertEqual(search_complexes(q), [])
```

- [ ] **Step 2: 실패 확인** — Run: `python manage.py test chargeflow.tests.HomeComplexTests -v 2` / Expected: FAIL
- [ ] **Step 3: 모델·마이그레이션·`home.py`·뷰·URL 추가** (`path('complexes/search/', views.ComplexSearchView.as_view(), name='complex-search')`)
- [ ] **Step 4: 통과 확인** — Run: `python manage.py test chargeflow` / Expected: PASS
- [ ] **Step 5: Commit** — `git commit -m "feat(home): search apartment complexes grouped by address"`

---

### Task 4: 우리 단지 등록·조회·삭제 API와 현황 계산

**Files:**
- Modify: `chargeflow/services/home.py`, `chargeflow/views.py`, `chargeflow/urls.py`
- Test: `chargeflow/tests.py` (`HomeComplexTests`)

**Interfaces:**
- Consumes: Task 3의 `HomeComplex`, `stations_for_address`; `nearby.station_status(rows, now)`
- Produces:
  - `home.complex_status(complex: HomeComplex, now) -> dict | None` — 단지의 활성 statId들에 속한 **모든** `ChargerState`로 `station_status`를 계산한다. 활성 충전소가 하나도 없거나 판정 불가면 `None`.
  - `GET /api/v1/me/home/` → `{"complex": null}` 또는 `{"complex": {address, name, latitude, longitude, status: {available, charging, offline, total, state, checked_at} | null, notify: {active: bool, deliverable: bool}, pending_feedback: {id, notified_at} | null}}` (`notify`, `pending_feedback`은 Task 5·6에서 채우며, 이 Task에서는 `{"active": false, "deliverable": <recipient_header 여부>}`와 `null`)
  - `PUT /api/v1/me/home/` 본문 `{address: str, consent: true}` → 200 + 위와 같은 모양. `consent`가 `true`가 아니면 400 `{"detail": "동의가 필요해요."}`. 그 주소에 활성 H0 충전소가 없으면 404. 이미 있으면 덮어쓴다(`stat_ids`·`consented_at` 갱신).
  - `DELETE /api/v1/me/home/` → 204. 그 사용자의 `HomeComplex`(그리고 Task 5·6의 구독·응답)를 지운다.
  - 뷰는 `UserScopedAPIView`를 쓴다.

- [ ] **Step 1: 실패 테스트** (Task 3 `setUp` 재사용, `now = timezone.now()`)

```python
def test_register_requires_consent(self):
    r = self.client.put('/api/v1/me/home/', {'address': '경기 파주시 운정로 1'}, format='json')
    self.assertEqual(r.status_code, 400)

def test_register_then_status_counts_all_chargers(self):
    ChargerState.objects.create(stat_id='AP1', charger_id='01', stat='2', output_kw=7, stat_updated_at=timezone.now())
    ChargerState.objects.create(stat_id='AP2', charger_id='01', stat='3', output_kw=7, stat_updated_at=timezone.now())
    self.client.put('/api/v1/me/home/', {'address': '경기 파주시 운정로 1', 'consent': True}, format='json')
    c = self.client.get('/api/v1/me/home/').json()['complex']
    self.assertEqual((c['status']['available'], c['status']['charging']), (1, 1))

def test_all_stale_status_is_null(self):
    old = timezone.now() - timedelta(hours=25)
    ChargerState.objects.create(stat_id='AP1', charger_id='01', stat='2', output_kw=7, stat_updated_at=old)
    self.client.put('/api/v1/me/home/', {'address': '경기 파주시 운정로 1', 'consent': True}, format='json')
    self.assertIsNone(self.client.get('/api/v1/me/home/').json()['complex']['status'])

def test_deactivated_stations_give_null_status_not_error(self):
    self.client.put('/api/v1/me/home/', {'address': '경기 파주시 운정로 1', 'consent': True}, format='json')
    PublicStation.objects.filter(kind='H0').update(is_active=False)
    r = self.client.get('/api/v1/me/home/')
    self.assertEqual(r.status_code, 200)
    self.assertIsNone(r.json()['complex']['status'])

def test_delete_removes_registration(self):
    self.client.put('/api/v1/me/home/', {'address': '경기 파주시 운정로 1', 'consent': True}, format='json')
    self.assertEqual(self.client.delete('/api/v1/me/home/').status_code, 204)
    self.assertIsNone(self.client.get('/api/v1/me/home/').json()['complex'])
```

- [ ] **Step 2: 실패 확인** — Run: `python manage.py test chargeflow.tests.HomeComplexTests -v 2` / Expected: FAIL (404)
- [ ] **Step 3: `complex_status`와 `HomeView`(get/put/delete) 구현, `path('me/home/', views.HomeView.as_view(), name='me-home')`**
- [ ] **Step 4: 통과 확인** — Run: `python manage.py test chargeflow` / Expected: PASS
- [ ] **Step 5: Commit** — `git commit -m "feat(home): register, show and delete my apartment complex"`

---

### Task 5: 충전 완료 알림 구독과 폴러 발송

**Files:**
- Modify: `chargeflow/models.py`, Create: `chargeflow/migrations/0011_home_alert.py`
- Create: `chargeflow/services/home_alerts.py`
- Modify: `chargeflow/services/toss_notify.py`
- Modify: `chargeflow/management/commands/poll_charger_status.py` (`run_cycle`)
- Modify: `chargeflow/views.py`, `chargeflow/urls.py`, `chargeflow/services/home.py` (`notify` 채우기, 삭제 시 구독 삭제)
- Test: `chargeflow/tests.py` (새 `HomeAlertTests`)

**Interfaces:**
- Consumes: Task 4의 `HomeComplex`; `toss_notify._send`, `toss_notify.recipient_header`
- Produces:
  - 모델 `HomeAlertSubscription`: `user_key CharField(128, unique)`, `is_active Bool(default=True)`, `subscribed_at DateTimeField(default=timezone.now)`, `notified_at DateTimeField(null=True)`.
  - `home_alerts.HOME_SUBSCRIPTION_TTL = timedelta(hours=12)`
  - `home_alerts.snapshot(now) -> dict[tuple[str, str], str]` — 활성 구독자의 단지 statId들에 속한 `(stat_id, charger_id) -> stat`.
  - `home_alerts.notify_completed(before: dict, now, stdout) -> int` — 만료 구독을 끄고, 활성 구독마다 단지 충전기 중 `before == '3'`이고 지금 `'2'`인 것이 하나라도 있으면 **한 번만** 발송, 구독 종료(`is_active=False`, `notified_at=now`). 보낸 수를 돌려준다.
  - `toss_notify.send_home_charge_done_message(user_key, complex_name) -> bool` — 템플릿 환경 변수 `TOSS_TEMPLATE_HOME_CHARGE_DONE`, 변수 `{"complexName": complex_name}`.
  - `run_cycle`: 첫 `_apply_items` 호출 전에 `before = home_alerts.snapshot(now)`, `_notify_favorites` 뒤에 `home_alerts.notify_completed(before, now, stdout)`.
  - `POST /api/v1/me/home/notify/` → `{"active": true, "deliverable": bool}` (단지 미등록이면 404). `DELETE` → 204.
  - `GET /me/home/`의 `notify.active`는 활성 구독 여부.

- [ ] **Step 1: 실패 테스트** (`Fixture` 상속 — `run_poll` 재사용. `setUp`에서 H0 충전소 `AP1`(충전기 01·02)과 `ait:me`의 `HomeComplex` 생성, `ChargerState` 01·02를 `'3'`으로)

```python
def test_one_message_per_subscription_when_chargers_finish(self):
    HomeAlertSubscription.objects.create(user_key='ait:me')
    with mock.patch.object(poller.home_alerts.toss_notify, 'send_home_charge_done_message', return_value=True) as send:
        self.run_poll(status_items=[item('AP1', '01', '2', '20261003121000'), item('AP1', '02', '2', '20261003121000')])
    send.assert_called_once_with('ait:me', '운정 OO아파트')
    sub = HomeAlertSubscription.objects.get(user_key='ait:me')
    self.assertFalse(sub.is_active)
    self.assertIsNotNone(sub.notified_at)

def test_offline_to_available_does_not_notify(self):
    ChargerState.objects.filter(stat_id='AP1').update(stat='1')
    HomeAlertSubscription.objects.create(user_key='ait:me')
    with mock.patch.object(poller.home_alerts.toss_notify, 'send_home_charge_done_message') as send:
        self.run_poll(status_items=[item('AP1', '01', '2', '20261003121000')])
    send.assert_not_called()

def test_expired_subscription_is_closed_without_message(self):
    HomeAlertSubscription.objects.create(user_key='ait:me', subscribed_at=timezone.now() - timedelta(hours=13))
    with mock.patch.object(poller.home_alerts.toss_notify, 'send_home_charge_done_message') as send:
        self.run_poll(status_items=[item('AP1', '01', '2', '20261003121000')])
    send.assert_not_called()
    self.assertFalse(HomeAlertSubscription.objects.get().is_active)

def test_web_user_can_subscribe_but_is_not_deliverable(self):
    client = APIClient()  # 쿠키 사용자
    client.put('/api/v1/me/home/', {'address': '경기 파주시 운정로 1', 'consent': True}, format='json')
    self.assertEqual(client.post('/api/v1/me/home/notify/').json(), {'active': True, 'deliverable': False})
```

`run_poll`이 H0 충전소를 추적하려면 `AP1`이 `PublicStation`(활성)에 있어야 한다.

- [ ] **Step 2: 실패 확인** — Run: `python manage.py test chargeflow.tests.HomeAlertTests -v 2` / Expected: FAIL
- [ ] **Step 3: Interfaces대로 구현.** `toss_notify.py` 상단 문서 주석에 새 환경 변수를 적는다.
- [ ] **Step 4: 통과 확인** — Run: `python manage.py test chargeflow` / Expected: PASS
- [ ] **Step 5: Commit** — `git commit -m "feat(home): notify subscribers when a complex charger finishes charging"`

---

### Task 6: "실제로 자리가 있었나요?" 응답 기록

**Files:**
- Modify: `chargeflow/models.py`, Create: `chargeflow/migrations/0012_home_alert_feedback.py`
- Modify: `chargeflow/services/home_alerts.py`, `chargeflow/services/home.py`, `chargeflow/views.py`, `chargeflow/urls.py`
- Test: `chargeflow/tests.py` (`HomeAlertTests`)

**Interfaces:**
- Consumes: Task 5의 `notify_completed`
- Produces:
  - 모델 `HomeAlertFeedback`: `user_key CharField(128, db_index)`, `address CharField(200)`, `notified_at DateTimeField`, `had_spot BooleanField(null=True)`, `answered_at DateTimeField(null=True)`.
  - `notify_completed`가 **발송에 성공한** 구독마다 `HomeAlertFeedback`를 하나 만든다.
  - `GET /me/home/`의 `pending_feedback`: `notified_at`이 24시간 이내이고 `answered_at`이 없는 가장 최근 것 `{id, notified_at}`, 없으면 `null`.
  - `POST /api/v1/me/home/feedback/` 본문 `{id: int, had_spot: bool}` → 204. 다른 사용자의 id면 404. 이미 답했으면 그대로 204(덮어쓰지 않음).
  - `DELETE /me/home/`는 그 사용자의 응답 기록도 지운다.

- [ ] **Step 1: 실패 테스트**

```python
def test_sent_alert_creates_pending_feedback_and_answer_clears_it(self):
    HomeAlertSubscription.objects.create(user_key='ait:me')
    with mock.patch.object(poller.home_alerts.toss_notify, 'send_home_charge_done_message', return_value=True):
        self.run_poll(status_items=[item('AP1', '01', '2', '20261003121000')])
    client = APIClient(HTTP_X_ANON_KEY='me')
    pending = client.get('/api/v1/me/home/').json()['complex']['pending_feedback']
    self.assertIsNotNone(pending)
    self.assertEqual(client.post('/api/v1/me/home/feedback/', {'id': pending['id'], 'had_spot': False}, format='json').status_code, 204)
    self.assertIsNone(client.get('/api/v1/me/home/').json()['complex']['pending_feedback'])
    self.assertIs(HomeAlertFeedback.objects.get().had_spot, False)

def test_failed_send_creates_no_feedback(self):
    HomeAlertSubscription.objects.create(user_key='ait:me')
    with mock.patch.object(poller.home_alerts.toss_notify, 'send_home_charge_done_message', return_value=False):
        self.run_poll(status_items=[item('AP1', '01', '2', '20261003121000')])
    self.assertFalse(HomeAlertFeedback.objects.exists())
```

- [ ] **Step 2: 실패 확인** — Run: `python manage.py test chargeflow.tests.HomeAlertTests -v 2` / Expected: FAIL
- [ ] **Step 3: 구현** (`path('me/home/feedback/', ...)`)
- [ ] **Step 4: 통과 확인** — Run: `python manage.py test chargeflow` / Expected: PASS
- [ ] **Step 5: Commit** — `git commit -m "feat(home): record whether a spot was really free after an alert"`

---

### Task 7: 탭 세 칸(주변 충전소 · 우리 단지 · 고속도로)

**Files:**
- Modify: `frontend/src/components/ModeTabs.tsx`
- Modify: `frontend/src/pages/NearbyPage.tsx`, `frontend/src/pages/HighwayPage.tsx` (사용처)
- Modify: `frontend/src/index.css` (`.mode-tabs` 세 칸 너비)
- Modify: `frontend/src/App.tsx` (`/home-complex` 라우트 — 페이지는 Task 9, 이 Task에서는 빈 자리표시 컴포넌트)

**Interfaces:**
- Produces:
  - `type Mode = "nearby" | "home" | "highway"`, 라벨 `home: "우리 단지"`, 아이콘은 집 모양 SVG(20×20, 기존 아이콘과 같은 stroke 2).
  - `ModeTabs({ current, links }: { current: Mode; links: Record<Exclude<Mode, typeof current>, ReactNode> })` — 순서는 항상 주변 충전소 · 우리 단지 · 고속도로. 링크 노드는 지금처럼 화면마다 받아서 그린다(`className="mode-tab press"`).
  - 라우트 `/home-complex`.

- [ ] **Step 1: `ModeTabs` 바꾸고 두 페이지의 사용처를 새 시그니처로 고친다** (우리 단지 링크는 `<Link to="/home-complex" className="mode-tab press">`).
- [ ] **Step 2: 확인** — Run: `cd frontend && npx tsc --noEmit -p . && npm run lint && npm test` / Expected: 오류 없음, 기존 테스트 PASS
- [ ] **Step 3: 실기기 대신 `npm run dev`로 홈·고속도로 화면에서 세 칸 탭이 한 줄에 들어가는지 확인** (화면 높이 560px 미만의 목록형 화면 포함)
- [ ] **Step 4: Commit** — `git commit -m "feat(frontend): add a third tab for my complex"`

---

### Task 8: 지도 속도 필터와 핀 색

**Files:**
- Modify: `frontend/src/api/types.ts`, `frontend/src/api/client.ts`
- Modify: `frontend/src/lib/store.ts` (`useSpeed`)
- Modify: `frontend/src/lib/nearby.ts`, Test: `frontend/src/lib/nearby.test.ts`
- Modify: `frontend/src/components/NearbyMap.tsx`, `frontend/src/components/StationRow.tsx`, `frontend/src/pages/NearbyPage.tsx`, `frontend/src/index.css`

**Interfaces:**
- Consumes: Task 2의 `speed` 요청 값과 응답 필드
- Produces:
  - `type Speed = "all" | "fast" | "slow"`; `NearbyStation.speed: "fast" | "slow"`
  - `api.nearbyStations(lat, lng, connector, minKw = 0, speed: Speed = "all")` — 본문에 `speed`
  - `useSpeed(): [Speed, (s: Speed) => void]` — `localStorage` 키 `"nearby:speed"`, 잘못된 값은 `"all"`
  - `pinClass(s: NearbyStation): string` (`nearby.ts`) — 기존 클래스에 빈 곳이면 `nearby-pin--fast` 또는 `nearby-pin--slow`를 더한다.
  - CSS: `.nearby-pin--available.nearby-pin--fast { --pin-color: var(--brand-primary); }`, `.nearby-pin--available.nearby-pin--slow { --pin-color: var(--state-available); }`
  - 지도 위 칩 줄(전체 / 급속 / 완속)은 기존 지도 위 칩·토글 줄 자리에 두고 `declutterPins`의 `reserved`에 포함한다. 속도를 바꾸면 기존 커넥터·최소 출력 변경과 같은 방식으로 다시 검색한다.
  - "내 차 충전 설정"의 충전 속도(최소 kW) 칩은 `speed === "slow"`일 때 비활성 + "완속에는 적용되지 않아요" 안내.
  - 목록 행(`StationRow`)에 속도 점(파랑/초록)과 "급속"/"완속" 글자.

- [ ] **Step 1: 실패 테스트** (`nearby.test.ts`)

```ts
it("빈 곳 핀은 속도별 클래스를 받는다", () => {
  expect(pinClass(station({ state: "available", speed: "fast" }))).toContain("nearby-pin--fast");
  expect(pinClass(station({ state: "available", speed: "slow" }))).toContain("nearby-pin--slow");
  expect(pinClass(station({ state: "full", speed: "slow" }))).not.toContain("nearby-pin--slow");
});
```

(`station()`은 테스트 파일의 기존 픽스처 헬퍼를 쓰거나, 없으면 같은 파일에 만든다.)

- [ ] **Step 2: 실패 확인** — Run: `cd frontend && npx vitest run src/lib/nearby.test.ts` / Expected: FAIL (`pinClass` 없음)
- [ ] **Step 3: Interfaces대로 구현** (`NearbyMap`의 클래스 조립을 `pinClass`로 옮긴다)
- [ ] **Step 4: 확인** — Run: `cd frontend && npm test && npm run lint && npx tsc --noEmit -p .` / Expected: PASS
- [ ] **Step 5: `npm run dev`로 전체·급속·완속 전환, 핀 색, 설정 시트 비활성 확인**
- [ ] **Step 6: Commit** — `git commit -m "feat(frontend): speed filter and blue/green pins on the nearby map"`

---

### Task 9: 우리 단지 화면(검색·등록·삭제)

**Files:**
- Create: `frontend/src/pages/HomeComplexPage.tsx`
- Create: `frontend/src/lib/home.ts`, Test: `frontend/src/lib/home.test.ts`
- Modify: `frontend/src/api/types.ts`, `frontend/src/api/client.ts`, `frontend/src/App.tsx`

**Interfaces:**
- Consumes: Task 3·4·5·6 API
- Produces:
  - 타입 `ComplexCandidate`, `HomeComplex`, `HomeStatus`, `HomeResponse` (Task 4의 응답 모양 그대로)
  - `api.searchComplexes(q)`, `api.myHome()`, `api.registerHome(address)` (본문 `{address, consent: true}`), `api.deleteHome()`, `api.subscribeHome()`, `api.unsubscribeHome()`, `api.answerHomeFeedback(id, hadSpot)`
  - `lib/home.ts`: `homeCountText(status: HomeStatus | null): string` — `null`이면 `"상태 확인 필요"`, 아니면 `` `${available} / ${total}대 비어 있음` ``; `canSearch(q: string): boolean` — 다듬어서 2글자 이상.
  - 화면: 상단 탭(Task 7, `current="home"`), 검색창(입력 300ms 뒤 검색, `canSearch`가 거짓이면 호출 안 함), 결과 목록(단지 이름·주소·"완속 N대 · 충전소 M곳"), 결과 아래 고정 안내 **"등록한 단지는 알림을 보내기 위해 저장돼요. 언제든 지울 수 있어요."**. 결과를 누르면 등록 → `navigate("/", { state: { center: { lat, lng } } })`. 이미 등록돼 있으면 맨 위에 현재 단지와 "등록 지우기" 버튼(확인 대화상자 뒤 `deleteHome`).

- [ ] **Step 1: 실패 테스트** (`home.test.ts`)

```ts
expect(homeCountText(null)).toBe("상태 확인 필요");
expect(homeCountText({ available: 0, charging: 6, offline: 0, total: 6, state: "full", checked_at: "" })).toBe("0 / 6대 비어 있음");
expect(canSearch(" 운 ")).toBe(false);
expect(canSearch("운정")).toBe(true);
```

- [ ] **Step 2: 실패 확인** — Run: `cd frontend && npx vitest run src/lib/home.test.ts` / Expected: FAIL
- [ ] **Step 3: `home.ts`, API 함수, `HomeComplexPage` 구현** (TDS 컴포넌트와 기존 `PageHeading`·`ErrorState` 재사용, `frontend/docs/design-guide.md` 기준)
- [ ] **Step 4: 확인** — Run: `cd frontend && npm test && npm run lint && npx tsc --noEmit -p .` / Expected: PASS
- [ ] **Step 5: `npm run dev` + 로컬 백엔드로 검색 → 등록 → 홈 이동 → 삭제 흐름 확인**
- [ ] **Step 6: Commit** — `git commit -m "feat(frontend): search, register and delete my complex"`

---

### Task 10: 홈 지도의 단지 카드·단지 핀·알림·응답

**Files:**
- Create: `frontend/src/components/HomeComplexCard.tsx`
- Modify: `frontend/src/pages/NearbyPage.tsx`, `frontend/src/components/NearbyMap.tsx`, `frontend/src/index.css`
- Modify: `frontend/src/lib/home.ts`, Test: `frontend/src/lib/home.test.ts`

**Interfaces:**
- Consumes: Task 9의 API·타입·`homeCountText`
- Produces:
  - `HomeComplexCard({ home, onChange }: { home: HomeComplex; onChange: () => void })` — 지도 위 맨 위: "🏠 {name} · {checked_at 상대 시각}", `homeCountText`, 오른쪽 버튼. 버튼은 `notify.active`면 "알림 신청됨"(누르면 해지), 아니면 "🔔 충전 끝나면 알림". `deliverable`이 거짓이면 버튼 대신 "토스 앱에서만 알림을 받을 수 있어요".
  - `NearbyPage`: 마운트 시 `api.myHome()`. 단지가 있으면 카드 표시, `location.state.center`가 있으면 그 좌표로 검색·지도 중심, 없으면 기존 위치 로직. 카드 높이는 기존 지도 위 가림 영역 계산(`reserved`)에 더한다.
  - `NearbyMap`에 `home?: { latitude: string; longitude: string; available: number | null }` prop — 검은 단지 핀(`.nearby-pin--home`, 배경 `#191f28`, 글자 "🏠 {available ?? '?'}")을 다른 핀보다 위에 그린다.
  - 응답 묻기: `pending_feedback`가 있으면 TDS 대화상자 "충전이 끝났다는 알림을 받았어요. 실제로 자리가 있었나요?" [있었어요] [없었어요] → `answerHomeFeedback`. 닫으면 이번 실행 동안 다시 묻지 않는다.
  - `lib/home.ts`: `notifyButtonState(notify: { active: boolean; deliverable: boolean }): "subscribe" | "subscribed" | "toss-only"`

- [ ] **Step 1: 실패 테스트**

```ts
expect(notifyButtonState({ active: false, deliverable: false })).toBe("toss-only");
expect(notifyButtonState({ active: true, deliverable: true })).toBe("subscribed");
expect(notifyButtonState({ active: false, deliverable: true })).toBe("subscribe");
```

- [ ] **Step 2: 실패 확인** — Run: `cd frontend && npx vitest run src/lib/home.test.ts` / Expected: FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 확인** — Run: `cd frontend && npm test && npm run lint && npx tsc --noEmit -p .` / Expected: PASS
- [ ] **Step 5: `npm run dev`로 확인: 등록 후 단지 중심으로 열림, 카드·검은 핀, 알림 신청/해지, 웹에서 "토스 앱에서만" 안내, 응답 대화상자**
- [ ] **Step 6: Commit** — `git commit -m "feat(frontend): my complex card, home pin, alerts and feedback on the nearby map"`

---

### Task 11: 운영 준비 문서

**Files:**
- Modify: `README.md`, `.env.example`

- [ ] **Step 1: `.env.example`에 `TOSS_TEMPLATE_HOME_CHARGE_DONE=`(설명 주석: 변수 `complexName`, 문구 "충전이 완료된 곳이 있어요") 추가**
- [ ] **Step 2: README에 정리**: 새 기능(우리 단지, 속도 필터) / 배포 순서(마이그레이션 0009~0012 → GitHub Actions `sync stations` 수동 1회 실행으로 완속·H0 적재 → 폴러 확인) / 토스 콘솔에서 새 메시지 템플릿 승인 / 개인정보처리방침에 "알림을 위해 등록한 단지(주소)를 저장하며, 등록을 지우면 즉시 삭제" 추가 / 카탈로그가 커지므로 `sync_public_stations --report-only`의 `db_mb`로 DB 용량 확인
- [ ] **Step 3: Commit** — `git commit -m "docs: deploy notes for my complex and speed filter"`
