# 내 충전소(충전소 즐겨찾기) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** "우리 집"(단지 1곳)을 공용 충전소·아파트 단지를 최대 10곳 담는 "내 충전소"로 바꾸고, 내 차에 맞는 충전기 기준 빈 대수·충전 완료 알림·지도 별 핀을 제공한다.

**Architecture:** 백엔드는 `HomeComplex`/`HomeAlertSubscription`/`HomeAlertFeedback`를 `FavoriteStation`(즐겨찾기 + 알림 신청 필드)과 `FavoriteAlertFeedback`로 바꾸고, `services/favorites.py`(목록·추가·집계)와 `services/favorite_alerts.py`(폴러 알림)로 나눈다. 프론트는 `/favorites` 화면(카드 목록 + 아파트 검색)과 주변 지도의 별 핀·상세 시트 별 버튼을 붙인다.

**Tech Stack:** Django 4.2 + DRF (Supabase Postgres, 로컬 SQLite), React 18 + TS + Vite + `@toss/tds-mobile`, Kakao Maps, vitest.

**Spec:** `docs/superpowers/specs/2026-12-12-chargeflow-favorite-stations-design.md`

## Global Constraints

- 탭 이름 **"내 충전소"**, 별 아이콘. 화면 문구도 "내 충전소"("내 충전소에 넣었어요", "내 충전소에서 뺐어요", "내 충전소는 10곳까지 둘 수 있어요").
- 한 사람당 최대 **10곳** (`MAX_FAVORITES = 10`).
- 알림 문구: "충전이 완료된 곳이 있어요" — 자리가 비었다고 단정하지 않는다. 템플릿 `TOSS_TEMPLATE_HOME_CHARGE_DONE` 그대로, 변수 `complexName`에 즐겨찾기 이름.
- 알림 신청 유효 12시간(`HOME_SUBSCRIPTION_TTL`), 응답 질문 창 24시간(`FEEDBACK_WINDOW`) — 지금 값 유지.
- 한 폴링 주기에 사람당 알림 최대 1건(신청이 가장 오래된 것), 나머지 신청은 열어 둔다.
- 템플릿 미설정이거나 웹(anon) 사용자는 신청 버튼 대신 "토스 앱에서만 알림을 받을 수 있어요".
- 아파트 단지 추가는 저장 동의 확인을 받고(`consent: true`), 공용 충전소 별은 확인 없이 바로.
- 급속/완속 칩(`speed`)은 즐겨찾기 집계에 쓰지 않는다.
- AGENTS.md 하드 규칙: 글자 15px 이상(11px 이하 금지), 터치 44px 이상, font-weight 400–700, 아이콘은 SVG `currentColor`, 한글 `word-break: keep-all`, TDS 컴포넌트.
- 체크 명령: 백엔드 `.venv/Scripts/python manage.py test chargeflow`, 프론트(`frontend/`) `npx tsc --noEmit -p tsconfig.app.json`, `npm test`, `npm run lint`.

## 계획에서 정한 것 (스펙이 열어 둔 부분)

- **최소 출력(min_kw)은 서버에 저장돼 있지 않다**(프론트 localStorage `nearby:minKw`). 그래서 `GET /me/favorites/?min_kw=`로 카드 집계에 넘기고, 알림 신청 때 `POST .../notify/ {min_kw}`로 받아 `FavoriteStation.notify_min_kw`에 저장한다. 커넥터는 서버 `UserSetting.connector`를 매 폴링마다 읽는다.
- **충전기 맞음 판정:** chgerType `02`(AC완속)와 빈 chgerType(정보 없음)은 어떤 커넥터 설정에도 맞는다고 본다(국내 차는 AC완속을 모두 꽂을 수 있고, 모르는 것을 빼면 단지 충전기가 모두 사라진다). min_kw는 출력 50kW 이상(급속) 충전기에만 적용하고, 완속·출력 모름은 늘 센다.
- 마이그레이션: **0013**에서 새 모델을 더하고(Task 1), Home* 세 모델은 옛 코드를 모두 걷어 낸 뒤 **0014**에서 지운다(Task 5). 로컬 DB에 0010–0012가 이미 적용돼 있어 새로 쓰는 것보다 안전하고, 매 Task 끝에 스위트가 초록으로 남는다.

## Review Focus

1. 설정한 커넥터에 맞는 충전기가 0대인 즐겨찾기 — 카드에 "내 차 설정에 맞는 충전기가 없어요", 알림 버튼 없음, 알림 판정에서도 빠짐.
2. 즐겨찾기한 공용 충전소가 비활성(`is_active=False`)이 됨 — 목록에는 저장된 이름으로 남고 status null("상태 확인 필요"), 500 없음.
3. 같은 충전소를 두 번 별 누름(빠른 연타) — 중복 행 없이 200, 10곳 상한 계산이 틀리지 않음.
4. 같은 주기에 한 사람의 두 즐겨찾기에서 충전 완료 — 1건만 발송, 보낸 신청만 닫히고 다른 신청은 열려 있음.
5. 주변 검색 결과와 즐겨찾기가 같은 충전소 — 핀이 두 개 겹치지 않고 별 핀 하나.

---

### Task 1: 즐겨찾기 모델과 마이그레이션

**Files:**
- Modify: `chargeflow/models.py` (Home* 아래에 새 두 클래스 추가)
- Create: `chargeflow/migrations/0013_favorite_station.py`
- Modify: `chargeflow/admin.py` (새 모델 등록)
- Test: `chargeflow/tests.py` (`FavoriteModelTests`)

**Interfaces:**
- Produces:
  - `FavoriteStation(user_key: str[128, index], kind: 'station'|'complex', ref: str[200], name: str[100], address: str[200, blank], latitude: Decimal|None, longitude: Decimal|None, consented_at: datetime|None, created_at: auto, notify_active: bool=False, notify_subscribed_at: datetime|None, notify_min_kw: int=0, notified_at: datetime|None)`; `Meta.unique_together = ('user_key','kind','ref')`, `ordering = ['created_at','id']`; 상수 `FavoriteStation.STATION = 'station'`, `FavoriteStation.COMPLEX = 'complex'`.
  - `FavoriteAlertFeedback(user_key: str[128, index], favorite: FK FavoriteStation null SET_NULL, name: str[100], notified_at: datetime, had_spot: bool|None, answered_at: datetime|None)`.
  - verbose_name은 "내 충전소", "내 충전소 알림 응답".

- [ ] **Step 1: 실패하는 테스트** — `FavoriteModelTests.test_unique_per_user_kind_ref`: 같은 `(user_key, kind, ref)`로 두 번 `create` → `IntegrityError`; 다른 user_key는 허용. `test_ordering_is_created_order`: 세 개 만들면 `FavoriteStation.objects.filter(user_key=k)`가 만든 순서.
- [ ] **Step 2:** `.venv/Scripts/python manage.py test chargeflow.tests.FavoriteModelTests` → FAIL (ImportError).
- [ ] **Step 3:** 모델 추가, `makemigrations chargeflow -n favorite_station`으로 0013 생성, admin 등록(list_display: user_key, kind, name, notify_active, created_at).
- [ ] **Step 4:** 같은 테스트 PASS, 전체 백엔드 스위트 OK.
- [ ] **Step 5: Commit** `feat(favorites): 내 충전소 모델 (우리 집 모델 대체)`

### Task 2: 내 차에 맞는 충전기 판정

**Files:**
- Create: `chargeflow/services/car_match.py`
- Test: `chargeflow/tests.py` (`CarMatchTests`)

**Interfaces:**
- Consumes: `ev_api.CHGER_TYPE_CONNECTORS`, `nearby.FAST_KW`(50)
- Produces: `matches_car(chger_type: str, output_kw: int|None, connector: str, min_kw: int) -> bool`; `matching_rows(stat_ids: Iterable[str], connector: str, min_kw: int) -> dict[str, list[tuple[stat, stat_updated_at]]]` (모양은 `nearby.charger_rows_for`와 같음).

- [ ] **Step 1: 실패하는 테스트** (`CarMatchTests`):
  - `matches_car('04', 100, 'combo', 0) is True`; `matches_car('01', 100, 'combo', 0) is False`
  - `matches_car('02', 7, 'combo', 0) is True`; `matches_car('', None, 'nacs', 0) is True`
  - `matches_car('04', 50, 'combo', 100) is False`; `matches_car('04', 200, 'combo', 100) is True`
  - `matches_car('02', 7, '', 200) is True` (완속은 min_kw 무시); `matches_car('04', None, '', 100) is True` (출력 모름)
  - `matching_rows`: 한 충전소에 04·01 충전기 → connector='combo'면 04 행만.
- [ ] **Step 2:** `manage.py test chargeflow.tests.CarMatchTests` → FAIL.
- [ ] **Step 3:** 구현. 커넥터 빈 문자열이면 커넥터 조건 없음. 조회는 500개씩 끊는다(`nearby.ID_CHUNK`).
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat(favorites): 내 차에 맞는 충전기 판정`

### Task 3: 즐겨찾기 서비스 (목록·추가·빼기·집계)

**Files:**
- Create: `chargeflow/services/favorites.py` (`services/home.py`의 `search_complexes`, `stations_for_address`, `_group`을 옮겨 온다. home.py 삭제는 Task 5)
- Test: `chargeflow/tests.py` (`FavoriteServiceTests`; 기존 `HomeComplexTests`의 검색 테스트는 이리로 옮김)

**Interfaces:**
- Consumes: Task 1 모델, Task 2 `matching_rows`, `nearby.station_status`
- Produces:
  - `MAX_FAVORITES = 10`
  - `search_complexes(q, limit=20) -> list[dict]` (지금과 같음)
  - `add(user_key, kind, ref, now) -> tuple[FavoriteStation|None, str|None]` — 오류 코드 `'not_found'`(활성 공용 충전소/H0 주소 없음, 공용 kind에 H0 stat_id를 주면 not_found), `'limit'`(이미 10곳, 새로 넣는 경우만). 이미 있으면 그 행을 그대로 돌려준다. complex면 `consented_at=now`.
  - `remove(user_key, fav_id) -> bool` (그 사용자의 것만; 그 즐겨찾기의 응답 기록 favorite은 SET_NULL로 남음)
  - `stat_ids_for(fav) -> list[str]` (station: `[ref]` 활성일 때만; complex: 주소의 활성 H0)
  - `favorite_status(fav, connector, min_kw, now) -> dict|None` — `{available, charging, offline, unknown, total, matched}`; `matched`는 맞는 충전기 수. 맞는 충전기가 0이면 `{..., 'matched': 0}`(나머지 0)로 돌려 프론트가 "맞는 충전기 없음"을 그린다. 충전소가 없거나 상태 판정 불가면 None. total은 지금처럼 판정된 대수.
  - `serialize_list(user_key, connector, min_kw, now) -> dict` — `{'favorites': [{id, kind, ref, name, address, latitude, longitude, status, notify:{active, deliverable}}], 'pending_feedback': {...}|None, 'max': 10}`
  - `station_detail(stat_id, connector, min_kw, now) -> dict|None` — 공용(비 H0) 활성 충전소를 `nearby._to_dict` 모양(NearbyStation)으로, 필터 없이. H0나 없음이면 None.

- [ ] **Step 1: 실패하는 테스트** (`FavoriteServiceTests`):
  - `test_add_station_and_complex`: 공용 stat_id → kind station, 이름·좌표 복사; H0 주소 → kind complex, `consented_at` 채워짐.
  - `test_add_is_idempotent`: 같은 것 두 번 → 행 1개, 두 번째도 오류 없음.
  - `test_limit_10`: 10개 넣은 뒤 11번째 → `(None, 'limit')`; 이미 있는 것 다시 넣기는 `limit` 아님.
  - `test_station_kind_rejects_h0_and_inactive`: H0 stat_id나 비활성 → `'not_found'`.
  - `test_status_counts_only_matching_chargers`: 04(충전가능)·01(충전가능) 충전기, connector='combo' → available 1, matched 1.
  - `test_status_no_matching_chargers`: 01만, connector='combo' → `matched == 0`.
  - `test_inactive_station_keeps_name_with_null_status`: 즐겨찾기 후 `is_active=False` → serialize_list에 이름 남고 status None.
  - `test_remove_only_own`.
  - `test_station_detail_ignores_filters_and_hides_h0`.
- [ ] **Step 2:** FAIL 확인.
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat(favorites): 목록·추가·빼기와 내 차 기준 빈 대수`

### Task 4: 즐겨찾기 충전 완료 알림과 폴러

**Files:**
- Create: `chargeflow/services/favorite_alerts.py` (`home_alerts.py` 대체; 폴러는 이 Task부터 새 모듈만 부른다. home_alerts.py 삭제는 Task 5)
- Modify: `chargeflow/management/commands/poll_charger_status.py:131-138, 261, 294`
- Modify: `chargeflow/services/toss_notify.py:14, 114-117` (`send_charge_done_message(user_key, name)`로 이름 변경, 문서 주석 "내 충전소")
- Test: `chargeflow/tests.py` (`FavoriteAlertTests`, 기존 `HomeAlertTests` 대체)

**Interfaces:**
- Consumes: Task 1 모델, Task 2 `matches_car`, Task 3 `stat_ids_for`, `deliverable` 판정
- Produces:
  - `subscribe(fav, min_kw, now)`, `unsubscribe(fav)`, `is_subscribed(fav, now) -> bool`
  - `snapshot(now) -> dict[(stat_id, charger_id), stat]` — 활성 신청이 있는 즐겨찾기의 충전기 전부(필터는 발송 판정 때)
  - `notify_completed(before, now, stdout) -> int`
  - `pending_feedback(user_key, now) -> {'id','notified_at','name'}|None`, `answer_feedback(user_key, id, had_spot, now) -> bool`
  - `deliverable(user_key) -> bool` (지금 `home.deliverable`과 같음, 이리로 옮김)
  - 폴러 `_public_ids()`: 공동주택은 `FavoriteStation(kind='complex')`의 주소만 추적.

- [ ] **Step 1: 실패하는 테스트** (`FavoriteAlertTests`, 기존 HomeAlertTests의 fixture·`send` mock 방식 재사용):
  - `test_sends_when_matching_charger_finishes`: 신청 후 04 충전기 3→2 → 1건, 신청 닫힘, 응답 기록에 이름.
  - `test_ignores_non_matching_charger`: UserSetting connector='combo', 01 충전기 3→2 → 0건, 신청 열려 있음.
  - `test_min_kw_from_subscription`: notify_min_kw=100, 50kW 급속 3→2 → 0건.
  - `test_one_message_per_user_per_cycle`: 같은 사용자 두 즐겨찾기 모두 완료 → 1건(신청이 오래된 쪽), 다른 신청 `notify_active` True 유지.
  - `test_other_status_to_available_is_ignored` (1→2), `test_expired_subscription_closed` (12시간 초과).
  - `test_poller_tracks_favorite_complex_addresses`: complex 즐겨찾기 주소의 H0만 `_public_ids`에 포함.
- [ ] **Step 2:** FAIL 확인.
- [ ] **Step 3:** 구현. 사용자별로 완료된 즐겨찾기를 모아 `notify_subscribed_at` 오름차순 첫 번째만 보낸다. 발송 실패여도 그 신청은 닫는다(지금 규칙).
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat(favorites): 내 충전소 충전 완료 알림 (주기당 한 건)`

### Task 5: API

**Files:**
- Modify: `chargeflow/views.py:655-722` (Home* 뷰 → Favorite* 뷰), `chargeflow/urls.py:79-87`, `chargeflow/models.py`, `chargeflow/admin.py`
- Create: `chargeflow/migrations/0014_remove_home_complex.py`
- Test: `chargeflow/tests.py` (`FavoriteApiTests`)

**Interfaces:**
- Consumes: Task 3, Task 4 함수들
- Produces (모두 `/api/v1/` 아래, `UserScopedAPIView`):
  - `GET me/favorites/?min_kw=0|100|200` → `serialize_list` (connector는 UserSetting)
  - `POST me/favorites/` `{kind, ref, consent?}` → 201 새로, 200 이미 있음, 400 `{code:'limit'}` / complex인데 `consent !== true`면 400 `{code:'consent'}`, 404 not_found. 응답은 `serialize_list`.
  - `DELETE me/favorites/<int:id>/` → 204 / 404
  - `POST me/favorites/<int:id>/notify/` `{min_kw}` → `{active, deliverable}`; 맞는 충전기 0이면 400 `{code:'no_match'}`. `DELETE` → 204
  - `POST me/favorites/feedback/` `{id, had_spot}` (지금 규칙)
  - `GET stations/<stat_id>/?min_kw=` → NearbyStation 또는 404 (사용자 키 없어도 됨, 키를 새로 만들지 않음 — 커넥터는 키가 있으면 UserSetting)
  - `me/home/*` 경로, `HomeComplex`·`HomeAlertSubscription`·`HomeAlertFeedback` 모델·admin·옛 테스트(`HomeComplexTests`, `HomeAlertTests`)·`services/home.py`·`services/home_alerts.py`를 지우고 `makemigrations -n remove_home_complex`로 0014를 만든다.

- [ ] **Step 1: 실패하는 테스트** — 위 응답 코드마다 하나씩(`test_add_station_201_then_200`, `test_add_limit_400`, `test_add_complex_requires_consent`, `test_delete_other_users_404`, `test_notify_no_match_400`, `test_station_detail_404_for_h0`, `test_station_detail_does_not_create_user`).
- [ ] **Step 2:** FAIL 확인.
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** 전체 백엔드 스위트 `manage.py test chargeflow` → 전부 OK (Home* 흔적 없음: `grep -rn "HomeComplex\|home_alerts\|services.home\b" chargeflow --include=*.py` 결과는 마이그레이션뿐).
- [ ] **Step 5: Commit** `feat(favorites): 내 충전소 API와 필터 없는 충전소 상세`

### Task 6: 프론트 API·타입·순수 함수

**Files:**
- Modify: `frontend/src/api/types.ts:225-252`, `frontend/src/api/client.ts:120-135` (Home* 타입·`myHome` 등은 Task 8 끝에서 지운다)
- Create: `frontend/src/lib/favorites.ts` (`lib/home.ts`의 `canSearch`, `complexCaption`, `notifyButtonState`, `chargerSlots`, `MAX_SLOTS`를 옮기고 import하는 곳 갱신. home.ts는 `homeCountText`·`homePinText`만 남았다가 Task 8 끝에서 삭제)
- Test: `frontend/src/lib/favorites.test.ts` (home.test.ts 대체)

**Interfaces:**
- Produces:
  - `FavoriteStatus { available; charging; offline; unknown; total; matched }`, `Favorite { id; kind: "station"|"complex"; ref; name; address; latitude: string|null; longitude: string|null; status: FavoriteStatus|null; notify: {active; deliverable} }`, `FavoritesResponse { favorites: Favorite[]; pending_feedback: {id; notified_at; name}|null; max: number }`
  - `api.favorites(minKw)`, `api.addFavorite(kind, ref, consent?)`, `api.removeFavorite(id)`, `api.subscribeFavorite(id, minKw)`, `api.unsubscribeFavorite(id)`, `api.answerFavoriteFeedback(id, hadSpot)`, `api.stationDetail(statId, minKw): Promise<NearbyStation>`
  - `favoriteCountText(status: FavoriteStatus|null): string` — null → "상태 확인 필요"; `matched===0` → "내 차 설정에 맞는 충전기가 없어요"; 그 외 지금 `homeCountText`와 같은 문구.
  - `favoritePinText(status): string` — `${available}대` 또는 `""`(matched 0이면 `""`).
  - `favoriteStatIds(list: Favorite[]): Set<string>` — kind station의 ref.
  - `canNotify(f: Favorite): boolean` — status가 있고 matched>0.

- [ ] **Step 1: 실패하는 테스트** — 위 함수마다(빈 대수 문구 4갈래, 핀 글자, stat_id 집합은 complex 제외, canNotify). 옮긴 함수의 기존 테스트도 그대로 옮김.
- [ ] **Step 2:** `npm test` → FAIL.
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** `npm test`, `npx tsc --noEmit -p tsconfig.app.json` 통과.
- [ ] **Step 5: Commit** `feat(favorites): 프론트 API와 표시 함수`

### Task 7: "내 충전소" 화면과 탭

**Files:**
- Create: `frontend/src/pages/FavoritesPage.tsx` (HomeComplexPage 대체, 삭제), `frontend/src/components/FavoriteCard.tsx` (HomeComplexCard 대체, 삭제)
- Modify: `frontend/src/App.tsx:29` (`/favorites` 추가, `/home-complex` → `<Navigate to="/favorites" replace />`), `frontend/src/components/ModeTabs.tsx` (Mode `"favorites"`, 라벨 "내 충전소", 별 SVG 아이콘, `FavoritesTabLink`), 이를 쓰는 페이지들, `frontend/src/index.css`

**Interfaces:**
- Consumes: Task 6 전부, `ChargerSlots`, `useMinPower()` (store.ts)

- [ ] **Step 1:** 카드: 이름(t5 굵게), 주소 한 줄, 큰 빈 대수 + `ChargerSlots`, `favoriteCountText`, 버튼 줄 — 알림(`notifyButtonState`; `canNotify`가 거짓이면 숨김), "지도에서 보기"(`/` 로 `state: {focusFavorite: id}`), "빼기"(글자 버튼 → TDS 확인 다이얼로그 "내 충전소에서 뺄까요?").
- [ ] **Step 2:** 화면: 목록(추가 순서), 비었을 때 안내 "주변에서 충전소를 고르고 별을 눌러 보세요" + 주변으로 버튼, 아래 "아파트 충전기 추가" 검색(지금 HomeComplexPage 검색 흐름; 결과를 누르면 저장 동의 확인 → `addFavorite('complex', address, true)`), 10곳이면 검색 대신 "내 충전소는 10곳까지 둘 수 있어요". 응답 질문은 `pending_feedback`이 있으면 맨 위(이름 포함). 페이지가 보일 때마다 다시 불러온다(지금 우리 집과 같음).
- [ ] **Step 3:** 브라우저 375px에서 확인: 빈 상태, 공용 1곳 + 아파트 1곳, 맞는 충전기 없는 카드, 10곳 상한. `npm test`, tsc, lint 통과.
- [ ] **Step 4: Commit** `feat(favorites): 내 충전소 화면과 탭`

### Task 8: 주변 지도 별 핀과 상세 시트 별 버튼

**Files:**
- Modify: `frontend/src/pages/NearbyPage.tsx` (home 상태 → favorites 목록; 결과 핀에서 즐겨찾기 stat_id 제외; `navState.focusFavorite` 처리), `frontend/src/components/NearbyMap.tsx:48,134-141,555-590` (`home` prop → `favorites: {id, lat, lng, label}[]`, `onFavoriteClick(id)`; 핀은 별 SVG + 글자, 클래스 `nearby-pin--fav`), `frontend/src/components/NearbySheet.tsx` (제목 옆 별 토글 버튼 44px, `favorite: boolean`, `onToggleFavorite()`), `frontend/src/index.css`
- Test: `frontend/src/lib/nearby.test.ts` — `withoutFavorites(stations, ids)` 순수 함수(`lib/nearby.ts`에 추가)

**Interfaces:**
- Consumes: Task 6 `api.favorites`, `api.addFavorite`, `api.removeFavorite`, `api.stationDetail`, `favoriteStatIds`, `favoritePinText`
- Produces: `withoutFavorites(stations: NearbyStation[], favIds: Set<string>): NearbyStation[]`

- [ ] **Step 1: 실패하는 테스트** — `withoutFavorites`가 즐겨찾기 stat_id를 빼고 순서를 지킨다; 빈 집합이면 그대로.
- [ ] **Step 2:** FAIL 확인 → 구현 → PASS.
- [ ] **Step 3:** 지도: 즐겨찾기는 필터와 상관없이 늘 별 핀. 공용 별 핀을 누르면 `api.stationDetail(ref, minKw)`로 시트를 연다; 아파트 별 핀은 `/favorites`로 이동. `focusFavorite`로 들어오면 그 좌표로 지도를 옮기고 공용이면 시트를 연다.
- [ ] **Step 4:** 시트 별 버튼: 즐겨찾기 아니면 `addFavorite('station', stat_id)` → 토스트 "내 충전소에 넣었어요"; 맞으면 `removeFavorite` → "내 충전소에서 뺐어요"; `limit`이면 "내 충전소는 10곳까지 둘 수 있어요". 이후 목록 다시 불러오기. 별 아이콘은 SVG, 켜짐은 채운 별(브랜드색), 꺼짐은 테두리 별, aria-label "내 충전소에 넣기"/"내 충전소에서 빼기".
- [ ] **Step 5:** 옛 프론트 흔적 삭제: `lib/home.ts`, `home.test.ts`, Home* 타입, `api.myHome` 등. `grep -rn "myHome\|HomeComplex\|lib/home" frontend/src` 결과 없음.
- [ ] **Step 6:** 브라우저 375px에서: 별 누르기 → 핀이 별 핀으로 바뀜, 완속 즐겨찾기가 급속 칩일 때도 보임, 별 핀 눌러 시트 열림. `npm test`, tsc, lint 통과.
- [ ] **Step 7: Commit** `feat(favorites): 주변 지도 별 핀과 상세 별 버튼`

### Task 9: 문서

**Files:**
- Modify: `README.md` (우리 단지 절 → 내 충전소: API, 알림 규칙, 배포 순서에 "마이그레이션 0013", "개인정보처리방침의 '우리 단지' 문구를 '즐겨찾기한 충전소'로", 템플릿 문구 "{이름}에서 충전이 완료된 곳이 있어요")

- [ ] **Step 1:** 수정 후 `grep -rn "우리 단지\|우리 집" README.md frontend/src chargeflow --include=*.py --include=*.ts --include=*.tsx --include=*.md` — 마이그레이션·옛 스펙 외에 남은 것 없음.
- [ ] **Step 2:** 백엔드·프론트 전체 체크 통과.
- [ ] **Step 3: Commit** `docs: 내 충전소 배포 안내`
