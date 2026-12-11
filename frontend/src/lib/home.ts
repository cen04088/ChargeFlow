import type { ComplexCandidate, HomeStatus } from "../api/types";

/** 서버 home.MIN_QUERY와 같다 */
export const COMPLEX_MIN_QUERY = 2;

export function canSearch(q: string): boolean {
  return q.trim().length >= COMPLEX_MIN_QUERY;
}

export function homeCountText(status: HomeStatus | null): string {
  if (!status) return "상태 확인 필요";
  return `${status.available} / ${status.total}대 비어 있음`;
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
  return status ? `우리 단지 ${status.available}대` : "우리 단지";
}
