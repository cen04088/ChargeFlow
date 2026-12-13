import type { ComplexCandidate, Favorite, FavoriteStatus } from "../api/types";

/** 서버 favorites.MIN_QUERY와 같다 */
export const COMPLEX_MIN_QUERY = 2;

export function canSearch(q: string): boolean {
  return q.trim().length >= COMPLEX_MIN_QUERY;
}

export function favoriteCountText(status: FavoriteStatus | null): string {
  if (!status) return "상태 확인 필요";
  if (status.matched === 0) return "내 차 설정에 맞는 충전기가 없어요";
  const base = `${status.available} / ${status.total}대 비어 있음`;
  return status.unknown ? `${base} · 확인 안 됨 ${status.unknown}대` : base;
}

export function complexCaption(
  c: Pick<ComplexCandidate, "slow_count" | "charger_count" | "station_count">,
): string {
  const parts = [`완속 ${c.slow_count}대`];
  if (c.charger_count !== c.slow_count)
    parts.push(`충전기 ${c.charger_count}대`);
  if (c.station_count > 1) parts.push(`충전소 ${c.station_count}곳`);
  return parts.join(" · ");
}

export type NotifyButtonState = "subscribe" | "subscribed" | "toss-only";

/** 알림은 토스 앱 사용자만 받을 수 있다 — 웹에서는 신청 버튼 대신 안내 */
export function notifyButtonState(notify: {
  active: boolean;
  deliverable: boolean;
}): NotifyButtonState {
  if (!notify.deliverable) return "toss-only";
  return notify.active ? "subscribed" : "subscribe";
}

/** 카드에 보일 주소. 주소가 이름을 되풀이할 뿐이면(띄어쓰기 무시) 감춘다 */
export function cardAddress(name: string, address: string): string | null {
  const addr = address.trim();
  if (!addr) return null;
  const squash = (s: string) => s.replace(/\s+/g, "");
  return squash(addr).endsWith(squash(name)) ? null : addr;
}

/** 토스 알림 동의 화면의 결과. 동의했거나 이미 동의한 경우만 알림을 켠다 */
export function agreementAllowsNotify(
  type: "newAgreement" | "alreadyAgreed" | "agreementRejected",
): boolean {
  return type === "newAgreement" || type === "alreadyAgreed";
}

export function notifyBellLabel(state: NotifyButtonState): string {
  return state === "subscribed" ? "충전 완료 알림 끄기" : "충전 완료 알림 켜기";
}

/** 맞는 충전기가 없다고 확인된 곳만 알림을 막는다(상태를 모를 때는 켤 수 있음) */
export function canNotify(f: Favorite): boolean {
  return !f.status || f.status.matched > 0;
}

export function favoritePinText(status: FavoriteStatus | null): string {
  // 별 아이콘이 '내 충전소'를 말해 주므로 글자는 빈 대수만
  return status && status.matched > 0 ? `${status.available}대` : "";
}

/** 지도 검색 결과에서 별 핀과 겹치는 핀을 빼려고 쓰는 공용 충전소 stat_id */
export function favoriteStatIds(list: Favorite[]): Set<string> {
  return new Set(list.filter((f) => f.kind === "station").map((f) => f.ref));
}

export type ChargerSlot = "open" | "busy" | "off" | "unknown";
/** 한 줄에 그리는 칸 수의 상한. 넘는 대수는 "+N"으로만 적는다 */
export const MAX_SLOTS = 24;

/** 충전기 한 대를 칸 하나로: 빈 칸 → 충전 중 → 고장 → 확인 안 됨 */
export function chargerSlots(
  status:
    | (Pick<FavoriteStatus, "available" | "charging" | "offline"> & {
        unknown?: number;
      })
    | null,
  max: number = MAX_SLOTS,
): { slots: ChargerSlot[]; more: number } {
  if (!status) return { slots: [], more: 0 };
  const all: ChargerSlot[] = [
    ...Array<ChargerSlot>(status.available).fill("open"),
    ...Array<ChargerSlot>(status.charging).fill("busy"),
    ...Array<ChargerSlot>(status.offline).fill("off"),
    ...Array<ChargerSlot>(status.unknown ?? 0).fill("unknown"),
  ];
  return { slots: all.slice(0, max), more: Math.max(0, all.length - max) };
}

/** 주변 지도를 이 즐겨찾기 중심으로 연다(공용 충전소면 상세 시트까지) */
export interface FocusState {
  center: { lat: number; lng: number };
  label: string;
  focusStatId?: string;
}

export function focusState(f: Favorite): FocusState | null {
  const lat = Number(f.latitude);
  const lng = Number(f.longitude);
  if (
    f.latitude == null ||
    f.longitude == null ||
    !Number.isFinite(lat) ||
    !Number.isFinite(lng)
  )
    return null;
  return {
    center: { lat, lng },
    label: f.name,
    ...(f.kind === "station" ? { focusStatId: f.ref } : {}),
  };
}
