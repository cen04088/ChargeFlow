# ChargeFlow — 전기차 충전 도우미

![ChargeFlow 전기차 충전 도우미. 주변 급속충전소 지도, 고속도로 노선 띠, 휴게소 상세 화면](frontend/assets/thumbnail.png)

> **지금 비어 있는 주변 충전기를 찾고, 자주 가는 충전소의 충전 완료 알림을 받고, 고속도로에서는 휴게소 충전과 IC 밖 우회를 비교하는 앱인토스 미니앱**

**토스 앱인토스(Apps in Toss) 출시** · 개인 기획·개발·운영

## 🔗 배포 링크

| 구분 | 주소 | 설명 |
|---|---|---|
| **서비스** | [전기차 충전 도우미 열기](https://tossminiapp.com/s/rofs4ycg) | 토스 앱에서 설치 없이 바로 쓰는 미니앱입니다. |
| **웹 버전** | [cen04088.github.io/ChargeFlow](https://cen04088.github.io/ChargeFlow/) | 토스 앱 없이 브라우저에서 둘러보는 전시용 화면입니다. 2026년 12월 25일에 저장한 실제 데이터를 보여 주며 실시간으로 바뀌지 않습니다. 주변 충전소는 주요 도시와 관광지만 담았습니다. |
| **API 서버** | [chargeflow-api.vercel.app](https://chargeflow-api.vercel.app/api/v1/highways/) | Vercel에 배포한 Django API입니다. 링크를 열면 고속도로 노선 목록(JSON)이 나옵니다. |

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

## 주요 기능

| 기능 | 설명 |
|---|---|
| **주변 충전소** | 전국 공개 충전소의 빈 충전기 수를 지도와 가까운 순 목록으로 표시. 급속·완속, 커넥터, 최소 출력으로 필터 |
| **내 충전소** | 자주 가는 충전소와 아파트 단지를 최대 10곳 저장하고, 충전이 끝난 충전기가 생기면 토스 알림 발송 |
| **고속도로** | 12개 노선의 휴게소를 가는 순서대로 표시하고 충전 상태를 확인 |
| **휴게소 상세** | 예상 대기 시간과 IC 밖 대체 충전소의 우회 추가 시간을 비교하고 길찾기 연결 |

충전 상태는 공공데이터 기준이며 현장과 다를 수 있습니다.

---

## 🧰 기술 스택

| 구분 | 사용 기술 |
|---|---|
| Backend | Python, Django 4.2, Django REST Framework, gunicorn, WhiteNoise |
| DB | PostgreSQL (Supabase), 로컬은 SQLite |
| Frontend | React 18, TypeScript, Vite, TDS(Toss Design System), `@apps-in-toss/web-framework` |
| 데이터 | 공공데이터포털 한국환경공단 전기자동차 충전소 API, 카카오맵 JavaScript SDK와 장소 검색 |
| 알림 | 앱인토스 메시지 발송 (mTLS) |
| 배포 | API는 Vercel, 상태 폴링·전국 동기화는 GitHub Actions, 미니앱은 앱인토스, 웹 버전은 GitHub Pages |

---

## 🛠️ 구조

```
├── config/                  # Django 설정
├── chargeflow/
│   ├── views.py             # REST API (/api/v1/...)
│   ├── services/            # 주변 검색, 혼잡도 계산, 내 충전소, 알림 발송
│   └── management/commands/ # 충전기 상태 폴링, 전국 충전소 동기화, 노선 데이터 구축
├── frontend/                # 앱인토스 미니앱 (React + TDS)
├── .github/workflows/       # 폴링·동기화 정기 실행
└── chargeflow_data.json     # 고속도로 노선·휴게소·충전소 초기 데이터
```

### 충전 데이터 처리

- **상태 갱신:** 10분마다 최근에 바뀐 충전기만 받아 반영합니다. 하루 약 450회 호출로 공공데이터 개발계정 한도(1,000회/일) 안에서 전국 상태를 갱신합니다.
- **빈 충전기 판정:** 마지막 상태 보고가 24시간(아파트는 30일)을 넘긴 충전기는 빈 대수에서 제외합니다.
- **주변 검색:** 빈 곳이 있는 공개 충전소가 3곳 이상 나올 때까지 반경을 5 → 10 → 20 → 30km로 넓힙니다. 사용자의 위치 좌표는 저장하지 않습니다.
- **충전 완료 알림:** 내 차에 맞는 충전기가 충전 중에서 충전 가능으로 바뀔 때만 보내고, 같은 곳은 3시간 안에 다시 알리지 않습니다.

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

환경 변수는 [.env.example](.env.example)을 참고합니다. 지도와 장소 검색에는 `KAKAO_JS_KEY`가, 주변 충전소 데이터에는 `PUBLIC_DATA_API_KEY`가 필요합니다. 경기 지역만 받아 확인하려면 아래 명령을 실행합니다.

```powershell
.\.venv\Scripts\python.exe manage.py sync_public_stations --zcodes 41
```

백엔드 테스트는 `.\.venv\Scripts\python.exe manage.py test chargeflow`로 실행합니다. 프런트엔드 테스트와 빌드는 [프런트엔드 README](frontend/README.md)를 참고하세요.

---

## ☁️ 배포

| 구성 | 환경 | 실행 시점 |
|---|---|---|
| API | Vercel | `main` 푸시 시 자동 배포 |
| DB | Supabase PostgreSQL | - |
| 충전기 상태 폴링 | GitHub Actions | 10분마다 (Supabase `pg_cron`이 실행) |
| 전국 충전소 동기화 | GitHub Actions | 하루 1회 |
| 미니앱 | 앱인토스 | [프런트엔드 README](frontend/README.md#앱인토스-배포) 참고 |

`chargeflow_data.json`은 자동으로 반영되지 않습니다. 노선 데이터를 바꾸면 운영 DB에 `python manage.py loaddata chargeflow_data.json`을 따로 실행합니다.
