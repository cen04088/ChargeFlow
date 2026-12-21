# ChargeFlow — 전기차 충전 도우미

![ChargeFlow 전기차 충전 도우미. 주변 급속충전소 지도, 고속도로 노선 띠, 휴게소 상세 화면](frontend/assets/thumbnail.png)

> **지금 비어 있는 주변 급속충전기를 찾고, 고속도로에서는 휴게소 충전과 IC 밖 우회를 비교하는 앱인토스 미니앱**

**토스 앱인토스(Apps in Toss) 출시** · 개인 기획·개발·운영

일상에서는 주소·장소 또는 내 위치를 기준으로 빈 충전기 수를 확인하고 길찾기를 열 수 있습니다. 고속도로에서는 노선과 방향을 골라 휴게소의 충전 상태를 확인하고, 만석일 때 예상 대기 시간과 주변 IC로 우회하는 데 드는 추가 시간을 비교할 수 있습니다.

## 앱 화면

### 주변 급속충전소

<p align="center">
  <img src="frontend/assets/screenshot-1.png" width="30%" alt="빈 급속충전기 수를 숫자 핀으로 표시한 주변 충전소 지도" />
  <img src="frontend/assets/screenshot-4.png" width="30%" alt="거리, 출력, 확인 시각, 빈 충전기 수가 표시된 검색 결과 목록" />
  <img src="frontend/assets/screenshot-5.png" width="30%" alt="충전 규격과 최소 출력을 선택하는 내 차 충전 설정 시트" />
</p>

### 고속도로 휴게소

<p align="center">
  <img src="frontend/assets/screenshot-2.png" width="30%" alt="가는 순서대로 휴게소와 IC를 표시한 고속도로 노선 띠" />
  <img src="frontend/assets/screenshot-3.png" width="30%" alt="휴게소 충전 상태와 IC 밖 우회 시간을 보여 주는 지도와 하단 시트" />
</p>

## 한눈에 보기

| | |
|---|---|
| **주변 충전** | 전국 50kW 이상 공개 급속충전소를 지도와 가까운 순 목록에서 확인 |
| **고속도로 충전** | 12개 노선의 휴게소와 IC 인근 대체 충전소에서 현재 충전 상태와 우회 추가 시간을 비교 |
| **UI** | 앱인토스 TDS와 블루 테마(`#2463D7`)를 적용하고, 지도에서는 숫자 핀과 하단 시트로 정보를 표시 |
| **운영** | 공공데이터 개발계정 한도(1,000회/일) 안에서 5~10분 주기 증분 폴링으로 전국 상태 갱신 |
| **스택** | Django · DRF · PostgreSQL · React · TypeScript · Vite · TDS · Railway |

---

## 주요 화면

| 화면 | 동작 |
|---|---|
| **주변 충전소** (`/`) | 지도 핀 숫자는 빈 충전기 수입니다. 아래 시트를 펼치면 가까운 순 목록과 충전소 상세를 볼 수 있습니다. 돋보기에서 주소·장소를 검색하거나 시·도를 고를 수 있습니다. |
| **충전 설정** | 홈의 충전 설정 시트에서 DC콤보·DC차데모·AC3상·NACS와 충전 속도(전체·100kW 이상·200kW 이상)를 고릅니다. 최소 출력은 현재 기기에 저장합니다. |
| **고속도로** (`/highways`, `/highway/:code`) | 노선과 방향을 선택하면 휴게소·IC를 가는 순서대로 배치한 노선 띠가 열립니다. 작은 지도를 눌러 지도 보기로 전환할 수 있습니다. 위치가 휴게소에서 20km 이내면 노선을 자동으로 선택할 수 있고, 최근 이동 방향이 확인될 때만 다음 휴게소를 표시합니다. |
| **휴게소 상세** (`/rest-area/:id`) | 지도와 접힌 시트에서 휴게소 충전 상태, 추천 충전소의 빈 대수·우회 추가 시간, 길찾기를 확인합니다. 시트를 펼치면 IC별 대체 충전소와 필터, 데이터가 있는 경우 요일별 혼잡 패턴을 볼 수 있습니다. 즐겨찾기와 공유도 제공합니다. |
| **구간 미리 보기** (`/trip`) | 노선·방향·출발·도착을 고르면 구간 거리, 지날 휴게소, 시속 90km 기준 예상 도착 소요 시간을 보여 줍니다. |

처음에는 주소·장소 검색과 지역 선택을 바로 사용할 수 있습니다. 이전 위치가 있으면 해당 위치의 결과부터 불러오고, 권한 창은 사용자가 내 위치 버튼을 누를 때만 요청합니다. 지도 로딩에 실패하거나 화면 높이가 560px 미만이면 목록형 화면을 사용할 수 있습니다.

GitHub `main`에 병합된 화면 개편은 [주변 충전소 검색](https://github.com/cen04088/ChargeFlow/pull/1), [지도와 하단 시트](https://github.com/cen04088/ChargeFlow/pull/2), [주소 검색과 충전 설정](https://github.com/cen04088/ChargeFlow/pull/3)에서 확인할 수 있습니다. 첫 진입 개선과 로딩 제한은 [현재 작업 브랜치](https://github.com/cen04088/ChargeFlow/tree/feat/nearby-sheet-design) 기준입니다.

---

## 🧰 기술 스택

| 구분 | 사용 기술 |
|---|---|
| Backend | Python, Django 4.2, Django REST Framework, gunicorn, WhiteNoise |
| DB | PostgreSQL (Railway), 로컬은 SQLite |
| Frontend | React 18, TypeScript, Vite, TDS(Toss Design System), `@apps-in-toss/web-framework` |
| 데이터 | 공공데이터포털 한국환경공단 전기자동차 충전소 API, 카카오맵 JavaScript SDK와 장소 검색 |
| 알림 | 앱인토스 메시지 발송 (mTLS) |
| 배포 | Railway (web + cron 서비스) |

---

## 🛠️ 구조

```
chargeflow/
├── config/                         # Django 설정 (CORS: TOSS_APP_NAME 기준 tossmini 도메인)
├── chargeflow/
│   ├── models.py                   # 노선·노드·충전소 / 충전기 상태·혼잡도·혼잡 패턴 / 사용자 설정·즐겨찾기·알림 / 전국 급속충전소(PublicStation)
│   ├── views.py                    # REST API (/api/v1/...)
│   ├── services/
│   │   ├── ev_api.py               # 환경부 충전기 API 클라이언트
│   │   ├── public_catalog.py       # 전국 급속충전소 분류·저장, 갱신 현황 보고
│   │   ├── nearby.py               # 주변 검색(반경 5→10→20→30km), 빈 충전기 판정(24시간 규칙)
│   │   ├── congestion.py           # 혼잡도 계산, 패턴 기록·예측, 대기 추정
│   │   └── toss_notify.py          # 앱인토스 메시지 발송 (mTLS)
│   └── management/commands/
│       ├── poll_charger_status.py  # 충전기 상태 폴링 (크론 또는 상주 실행)
│       ├── sync_public_stations.py # 전국 급속충전소 스캔 (하루 1회 크론)
│       └── build_catalog.py        # 신규 노선 구축 + 충전소 정보 보강 (로컬에서 실행 후 fixture 갱신)
├── frontend/                       # 앱인토스 미니앱 (React + TDS + @apps-in-toss/web-framework)
│   ├── src/pages/                  # 주변 충전소·고속도로·휴게소·구간 미리 보기
│   └── src/components/             # 지도·노선 띠·검색·하단 시트
├── templates/index.html            # Django가 제공하는 기존 웹 화면
└── chargeflow_data.json            # 노선·노드·충전소 fixture (배포 때마다 loaddata)
```

### 충전기 상태 폴링
- 증분: `getChargerStatus(period=주기+1분)`로 최근 상태를 보고한 전국 충전기를 받아 추적 중인 충전소만 반영 (주기당 1회 내외)
- 기준선: 하루 1회 `getChargerInfo(kindDetail=C001)` 1회 + 빠진 휴게소 충전소만 statId로 보충. 실행 간격이 10분을 넘겨 공백이 생기면 C001 1회만 다시 받음
- 호출량: 10분 간격 하루 약 450회, 5분 간격 약 600회 → 공공데이터 개발계정 한도(1,000회/일) 안

### 주변 급속충전소 데이터

- 전국 공개 급속충전소는 `PublicStation`에 저장합니다. 이용 제한 시설, 아파트 단지, 삭제된 충전소, 고속도로 휴게소 충전소는 주변 검색 대상에서 제외합니다.
- `POST /api/v1/stations/nearby/`의 JSON 본문에는 `lat`, `lng`, `connector`와 선택 항목 `min_kw`를 보냅니다. 최소 출력은 숫자 `100` 또는 `200`을 사용합니다. 주변 검색용 좌표는 서버에 저장하지 않습니다.
- 반경은 5 → 10 → 20 → 30km 순으로 넓힙니다. 상태 보고가 24시간을 넘긴 충전기는 빈 대수에서 제외합니다. 목록은 빈 곳을 우선 보여 주고, 빈 곳이 없으면 충전 중인 곳이나 상태 확인이 필요한 곳을 안내합니다. 검색 결과가 비어 있고 수집 정보도 오래되면 `feed_stale`로 구분합니다. 표시 상태는 공공데이터 기준이며 현장과 다를 수 있습니다.
- `sync_public_stations`가 제주를 포함해 지역별 충전소 목록을 스캔합니다. 중간에 실패하거나 일부 지역의 결과가 비정상적으로 적으면 기존 충전소 비활성화를 건너뜁니다. `poll_charger_status`는 등록된 충전기의 상태를 갱신합니다.
- 스캔 옵션은 `--zcodes`(지역 제한), `--report-only`(API 호출 없이 현황 출력), `--api-key`가 있습니다.

### 내 충전소(충전소 즐겨찾기)

- 사용자가 자주 가는 충전소를 최대 **10곳** 담습니다. 공용 충전소는 주변 상세 시트의 별로 바로 담고, 아파트(공동주택, `kind=H0`) 충전기는 지도에 나오지 않으므로 "내 충전소" 화면의 검색으로 담습니다. 아파트는 같은 주소의 충전소 여러 곳을 한 단지로 묶고, 담을 때 저장 동의(`consent: true`)를 받습니다. 빼면 알림 신청도 함께 지웁니다. 사용자 위치 좌표는 저장하지 않습니다.
- 빈 대수와 알림은 **내 차 설정에 맞는 충전기만** 셉니다. 커넥터는 서버의 `UserSetting`, 최소 출력은 앱이 보내는 `min_kw`(서버에 저장하지 않음, 알림 신청 때는 그 값을 신청에 저장)로 거릅니다. AC완속(chgerType `02`)과 종류 모름은 어떤 커넥터에도 맞는다고 보고, 최소 출력은 50kW 이상 충전기에만 적용합니다. 급속/완속 보기 선택은 쓰지 않습니다.
- 주변 지도는 내 충전소를 필터·반경과 상관없이 늘 검은 별 핀으로 그립니다.
- API: `GET /api/v1/me/favorites/?min_kw=`, `POST /api/v1/me/favorites/` `{kind: station|complex, ref, consent?}`, `DELETE /api/v1/me/favorites/<id>/`, `POST·DELETE /api/v1/me/favorites/<id>/notify/` `{min_kw}`, `POST /api/v1/me/favorites/feedback/`, `GET /api/v1/public-stations/<stat_id>/?min_kw=`(필터 없는 공용 충전소 상세), `GET /api/v1/complexes/search/?q=`(2글자 이상).
- 충전 완료 알림: 폴러가 갱신 전후 상태를 비교해 내 차에 맞는 충전기가 **충전중(3) → 충전가능(2)**으로 바뀌면 "충전이 완료된 곳이 있어요"를 보냅니다. 카드 이름 옆 종 버튼으로 곳마다 켜고 끄며, 켜 두면 끌 때까지 유지됩니다. 같은 곳은 3시간 안에 다시 알리지 않고, 한 주기에 사람당 한 건(켠 지 가장 오래된 곳)만 보냅니다. 최소 출력 기준은 앱이 목록을 받을 때 앱 설정으로 맞춥니다. 통신이상·점검 등에서 2로 바뀐 것은 알리지 않습니다. 알림은 토스 앱 사용자만 받을 수 있습니다.
- 폴러는 내 충전소에 담긴 단지를 매 주기 추적합니다. 담기지 않은 공동주택은 상태가 바뀐 충전기만 따로 반영하며, 환경 변수 `APARTMENT_STATUS_SAVE=1`일 때만 저장합니다. 값이 없으면 로그에 갱신 대상 수만 남깁니다(Supabase Disk IO 한도를 확인한 뒤 켭니다).
- 주변 검색에 `restricted: true`를 보내면 공동주택·이용 제한 충전소를 최대 20곳 함께 돌려줍니다. 공동주택(H0)은 비어 있으면 며칠씩 보고가 없어 30일 안의 마지막 상태로 셉니다(그 밖에는 24시간). 빈 곳이 확인되지 않고 모르는 충전기가 남아 있으면 `state: "unknown"`입니다.
- 알림 뒤 앱을 열면 "실제로 자리가 있었나요?"를 묻고 `FavoriteAlertFeedback`에 남깁니다(관리자 화면에서 확인). 이 응답으로 알림 규칙을 다듬습니다.
- 주변 검색은 `speed`(`all`·`fast`·`slow`)로 급속(50kW 이상)·완속을 고릅니다. `speed`를 보내지 않는 이전 앱 버전은 급속만 받습니다. 지도의 빈 곳 핀은 급속이 파랑, 완속이 초록입니다.

---

## 로컬 실행

저장소 루트에서 PowerShell로 Django를 실행합니다. `DATABASE_URL`을 설정하지 않은 로컬 환경은 SQLite를 사용합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py loaddata chargeflow_data.json
.\.venv\Scripts\python.exe manage.py runserver 8000
```

다른 터미널에서 프런트엔드를 실행한 뒤 [로컬 미리보기](http://localhost:5173/)를 엽니다. 이미 `frontend/.env.development.local`이 있다면 파일의 `VITE_API_BASE_URL`을 `http://localhost:8000`으로 설정합니다.

```powershell
cd frontend
if (-not (Test-Path .env.development.local)) {
    'VITE_API_BASE_URL=http://localhost:8000' | Set-Content .env.development.local
}
npm ci
npm run dev
```

Django 환경 변수 이름은 [.env.example](.env.example)을 참고해 서버 프로세스에 설정합니다. 지도와 주소·장소 검색에는 `KAKAO_JS_KEY`와 카카오 디벨로퍼스의 실행 도메인 등록이 필요합니다.

fixture는 고속도로 데이터를 채웁니다. 주변 충전소 목록도 로컬에서 확인하려면 `PUBLIC_DATA_API_KEY`를 설정하고 `manage.py sync_public_stations --zcodes 41`로 경기 지역을 적재합니다. 상태를 갱신하려면 `manage.py poll_charger_status`를 실행합니다.

백엔드 테스트는 저장소 루트에서 `.\.venv\Scripts\python.exe manage.py test chargeflow`로 실행합니다. 프런트엔드 테스트, 빌드, 실기기 디버그 방법은 [프런트엔드 README](frontend/README.md)를 참고하세요.

---

## ☁️ 배포

이전 Railway 구성(참고용):

- `web`: migrate → collectstatic → loaddata → gunicorn
- `chargeflow-cron` 서비스: 크론 `*/10 * * * *`(5분도 가능), 시작 명령 `python manage.py poll_charger_status` (1회 실행·조회 범위 10분)
  (상주 워커를 쓰는 환경이면 `poll_charger_status --loop`)
- `chargeflow-catalog-cron` 서비스: 크론 `0 19 * * *`(UTC, 한국 시각 04시), 시작 명령 `python manage.py sync_public_stations`
  - 첫 배포 뒤 이 명령을 한 번 수동 실행해야 합니다. 안 하면 지도가 비어 있습니다.
  - 호출량: 스캔 약 60회/일 + 폴러 약 450회/일 → 한도(1,000회/일) 안
- 공유 PostgreSQL을 사용하도록 세 서비스에 `DATABASE_URL`을 설정합니다. 데이터 수집 서비스에는 `PUBLIC_DATA_API_KEY`를 설정합니다. web에는 `TOSS_APP_NAME`(CORS)과 지도·주소 검색용 `KAKAO_JS_KEY`를 설정합니다.
- 알림 발송은 `TOSS_MTLS_CERT`·`TOSS_MTLS_KEY`와 콘솔에서 승인된 템플릿 코드가 있을 때만 동작

### 운영 환경 (2026-12 이후, Vercel + Supabase)

Railway는 더 이상 쓰지 않습니다.
- API: Vercel. `main`에 푸시하면 배포되고, API용 환경 변수도 Vercel에 둡니다.
- 폴러: GitHub Actions `poll chargers`. Supabase `pg_cron`이 10분마다 `workflow_dispatch`로 실행합니다(GitHub 토큰은 Supabase Vault). 출력은 Actions 실행 로그에서 봅니다. 알림용 `TOSS_MTLS_CERT`·`TOSS_MTLS_KEY`는 저장소 Secrets에, `APARTMENT_STATUS_SAVE`는 저장소 Variables에 둡니다. Vercel의 `/internal/cron/poll/`은 비상용으로만 남겨 둡니다(무료 CPU 월 4시간을 넘깁니다).
- 전국 동기화: GitHub Actions `sync public stations`(하루 1회). Supabase Disk IO를 아끼려고 바뀐 줄만 저장하며, 실행 로그에 지역별 저장 수가 남습니다.

### 내 충전소 기능 배포 순서

1. 마이그레이션 `0009`~`0014`를 적용합니다(`0009`는 기존 충전소의 급속 대수를 채우고, `0013`·`0014`는 우리 단지 모델을 내 충전소 모델로 바꿉니다 — 배포 전이라 옮길 데이터는 없습니다).
2. GitHub Actions의 `sync public stations`를 한 번 수동 실행해 완속·아파트 충전소를 적재합니다. 그 전에는 완속 필터와 단지 검색 결과가 비어 있습니다.
3. 적재 뒤 `python manage.py sync_public_stations --report-only`의 `db_mb`로 DB 용량을 확인합니다. 완속 충전기까지 담으므로 충전기 행이 크게 늘어납니다.
4. 충전 완료 알림: 콘솔에 알림 동의문 "내 충전소 충전 완료 알림"(조건 발송)과 기능성 메시지 `chargeflow-charge-done`(문구 "{{complexName}}에서 충전이 완료된 곳이 있어요.")이 승인돼 있습니다. 앱은 종을 켤 때 이 코드로 토스 알림 동의 화면을 띄웁니다. 서버에는 `TOSS_MTLS_CERT`·`TOSS_MTLS_KEY`(콘솔 mTLS 인증서)와 `TOSS_TEMPLATE_HOME_CHARGE_DONE=chargeflow-charge-done`을 설정합니다.
5. 개인정보처리방침에 "알림을 위해 즐겨찾기한 충전소(아파트 단지는 주소)를 저장하며, 빼면 즉시 삭제한다"를 추가합니다.

### 노선·충전소 데이터 갱신
`build_catalog`는 로컬에서 실행하고 결과를 fixture로 저장해 배포합니다. 이미 배포된 노선은 `--rebuild` 없이 다시 만들지 않습니다(노드 id가 바뀌면 즐겨찾기가 끊기기 때문).

```bash
python manage.py build_catalog                  # 전국 충전기 스캔(약 60회 호출) 포함
python manage.py dumpdata chargeflow.highway chargeflow.highwaynode chargeflow.chargingstation \
  chargeflow.nodestationmapping chargeflow.highwaynodecharger --indent 2 -o chargeflow_data.json
```
