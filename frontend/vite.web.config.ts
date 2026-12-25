import { copyFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const src = (path: string) => fileURLToPath(new URL(`./src/web/${path}`, import.meta.url))

// 토스 앱 밖에서 여는 웹 버전(GitHub Pages). TDS와 앱인토스 SDK는 앱인토스 안에서만 쓸 수 있어
// src/web의 부품으로 바꿔 끼운다. 앱인토스 번들은 vite.config.ts가 만든다.
export default defineConfig({
  base: '/ChargeFlow/',
  build: { outDir: 'dist-web' },
  define: {
    __DEBUG_BUILD__: 'false',
    __AIT_RELAY_KEYS__: '[]',
    'import.meta.env.VITE_START_REGION': JSON.stringify('서울'),
  },
  resolve: {
    alias: [
      { find: /^@toss\/tds-mobile(-ait)?$/, replacement: src('ui.tsx') },
      { find: /^@toss\/tds-colors$/, replacement: src('colors.ts') },
      { find: /^@apps-in-toss\/web-framework(\/config)?$/, replacement: src('sdk.ts') },
      // 서버 대신 저장해 둔 데이터를 읽는다
      { find: /^\.\.\/api\/client$/, replacement: src('api.ts') },
      // 카카오맵을 못 쓰면 공개 지도로 바꾸는 로더(src/web/kakao.ts는 원래 파일을 확장자까지 적어 부른다)
      { find: /^(\.|\.\.\/lib)\/kakao$/, replacement: src('kakao.ts') },
    ],
  },
  plugins: [
    react(),
    {
      // GitHub Pages는 없는 경로에 404.html을 준다 → 화면 주소로 바로 들어와도 앱이 열린다
      name: 'spa-fallback',
      closeBundle: () => {
        copyFileSync('dist-web/index.html', 'dist-web/404.html')
        writeFileSync('dist-web/.nojekyll', '')
      },
    },
  ],
})
