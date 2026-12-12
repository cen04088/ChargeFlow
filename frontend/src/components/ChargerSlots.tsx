import type { ChargerSlot } from "../lib/favorites";

const SLOT_LABEL: Record<ChargerSlot, string> = {
  open: "빈 칸",
  busy: "충전 중",
  off: "고장",
  unknown: "확인 안 됨",
};

/** 충전기 한 대 = 칸 하나. 빈 칸 초록, 충전 중 진회색, 고장 연회색, 확인 안 됨 점선 (숫자는 옆 글자가 읽어 준다) */
export function ChargerSlots({
  slots,
  more,
  size = "md",
}: {
  slots: ChargerSlot[];
  more: number;
  size?: "sm" | "md";
}) {
  if (slots.length === 0) return null;
  return (
    <span className={`charger-slots charger-slots--${size}`} aria-hidden="true">
      {slots.map((s, i) => (
        <span key={i} className={`charger-slot charger-slot--${s}`} title={SLOT_LABEL[s]} />
      ))}
      {more > 0 && <span className="charger-slots__more">+{more}</span>}
    </span>
  );
}
