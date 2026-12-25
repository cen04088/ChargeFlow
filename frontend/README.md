# ChargeFlow 프런트엔드

React·TypeScript·Vite와 앱인토스 TDS로 만든 전기차 충전 미니앱입니다. 백엔드와 충전소 데이터 준비는 [저장소 README](../README.md#로컬-실행)를 참고하세요.

- **서비스:** [전기차 충전 도우미](https://tossminiapp.com/s/rofs4ycg) (토스 앱에서 열림)
- **배포 API:** [https://chargeflow-api.vercel.app](https://chargeflow-api.vercel.app/api/v1/highways/)

## 로컬 미리보기

이 디렉터리에서 `npm ci`를 실행한 뒤 `.env.development.local`에 아래 값을 설정합니다.

```dotenv
VITE_API_BASE_URL=http://localhost:8000
```

```sh
npm run dev
```

기본 주소는 [http://localhost:5173/](http://localhost:5173/)입니다. 브라우저 개발 모드에서는 앱인토스 DevTools가 SDK를 모의 실행합니다. `TOSS_APP_NAME`을 설정한 로컬 서버에서 기본 포트 외의 주소를 사용한다면, Django의 `CORS_EXTRA_ORIGINS`에 미리보기 주소를 추가하세요.

지도와 주소·장소 검색은 `GET /api/v1/config/`에서 받은 카카오 JavaScript 키를 사용합니다. Django에 `KAKAO_JS_KEY`를 설정하고 카카오 디벨로퍼스에 로컬·앱인토스 실행 도메인을 등록해야 합니다. 키가 없거나 지도 SDK를 불러오지 못하면 지역 선택과 목록으로 충전소를 탐색할 수 있습니다.

## 화면과 코드

| 경로 | 구현 |
|---|---|
| `/` | [NearbyPage](src/pages/NearbyPage.tsx)가 화면 탭, 주소·장소 검색, 지도와 목록 시트, 충전 규격·최소 출력 설정, 급속·완속 선택과 비개방 보기를 연결합니다. |
| `/favorites` | [FavoritesPage](src/pages/FavoritesPage.tsx)에서 내 충전소의 빈 대수를 보고, 아파트 충전기를 검색해 담고, 충전 완료 알림을 켜고 끕니다. |
| `/highways`, `/highway/:code` | [HighwayPage](src/pages/HighwayPage.tsx)에서 노선과 방향을 고르고 노선 띠와 지도 보기를 전환합니다. 방향은 `dir` 쿼리에 저장합니다. |
| `/rest-area/:id` | [RestAreaPage](src/pages/RestAreaPage.tsx)가 휴게소 상태, IC 밖 우회 추천과 펼침 목록을 표시합니다. |

브랜드 색 `#2463D7`은 [앱인토스 설정](apps-in-toss.config.ts)의 `brand.primaryColor`와 [공통 CSS](src/index.css)의 `--brand-primary`에 정의합니다. 화면을 수정할 때는 [디자인 가이드](docs/design-guide.md)의 글자 크기, 44px 터치 영역, 화면 안전 영역 기준을 적용합니다.

## 검사와 빌드

```sh
npm test
npm run lint
npx tsc -b
npm run build
```

`npm run build`는 `dist/`와 앱인토스에 올릴 `chargeflow.ait`를 생성합니다. 일반 빌드에서 실기기 디버거 코드는 번들에서 제외됩니다.

### 실기기 디버그 빌드

실기기 디버거가 필요한 경우에만 `AIT_DEBUG_BUILD=1`을 켜고 `AIT_RELAY_KEYS`에 사용하는 릴레이의 공개키 JSON 배열을 제공합니다. [Vite 설정](vite.config.ts)이 이 값을 디버그 빌드에 전달합니다.

### 앱인토스 배포

배포 API 키는 [앱인토스 콘솔](https://apps-in-toss.toss.im/)의 워크스페이스 설정에서 발급받습니다. `VITE_API_BASE_URL`을 설정하지 않으면 배포 API(`https://chargeflow-api.vercel.app`)를 사용합니다. 검수에 사용할 일반 번들을 빌드한 뒤 배포 명령을 실행합니다.

```sh
npm run deploy
```
