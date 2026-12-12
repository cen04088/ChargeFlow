import type { ComplexCandidate, HomeStatus } from "../api/types";

/** 서버 home.MIN_QUERY와 같다 */
export const COMPLEX_MIN_QUERY = 2;

export function canSearch(q: string): boolean {
  return q.trim().length >= COMPLEX_MIN_QUERY;
}

export function homeCountText(status: HomeStatus | null): string {
  if (!status) return "상태 확인 필요";
  const base = `${status.available} / ${status.total}대 비어 있음`;
  return status.unknown ? `${base} · 확인 안 됨 ${status.unknown}대` : base;
}

export function complexCaption(
  c: Pick<ComplexCandidate, "slow_count" | "charger_count" | "station_count">,
): string {
  const parts = [`완속 ${c.slow_count}대`];
  if (c.charger_count !== c.slow_count) parts.push(`충전기 ${c.charger_count}대`);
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

export function homePinText(status: HomeStatus | null): string {
  // 집 아이콘이 '우리 집'을 말해 주므로 글자는 빈 대수만
  return status ? `${status.available}대` : "";
}

export type ChargerSlot = "open" | "busy" | "off" | "unknown";
/** 한 줄에 그리는 칸 수의 상한. 넘는 대수는 "+N"으로만 적는다 */
export const MAX_SLOTS = 24;

/** 충전기 한 대를 칸 하나로: 빈 칸 → 충전 중 → 고장 → 확인 안 됨 */
export function chargerSlots(
  status: Pick<HomeStatus, "available" | "charging" | "offline" | "unknown"> | null,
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
