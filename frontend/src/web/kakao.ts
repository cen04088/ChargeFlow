import { loadKakaoMaps as loadKakao } from "../lib/kakao.ts";

/** 카카오맵을 쓸 수 없는 주소(도메인 미등록)에서는 같은 모양의 공개 지도를 쓴다 */
export async function loadKakaoMaps() {
  const kakao = await loadKakao();
  if (kakao) return kakao;
  try {
    const { openMaps } = await import("./map.ts");
    window.kakao = { maps: openMaps };
    return window.kakao;
  } catch {
    return null;
  }
}
