import { Button, useToast } from "@toss/tds-mobile";
import { useState } from "react";

import { api } from "../api/client";
import type { HomeComplex } from "../api/types";
import { chargerSlots, notifyButtonState } from "../lib/home";
import { checkedText } from "../lib/nearby";
import { logClick } from "../lib/toss";
import { ChargerSlots } from "./ChargerSlots";

/**
 * 우리 단지 화면의 현황: 빈 대수(큰 숫자), 충전기 한 대당 칸 하나, 충전 완료 알림 버튼.
 * 알림 문구는 "충전이 완료된 곳이 있어요" — 자리가 비었다고 단정하지 않는다.
 */
export function HomeComplexCard({
  home,
  onChange,
}: {
  home: HomeComplex;
  onChange: (notify: HomeComplex["notify"]) => void;
}) {
  const { openToast } = useToast();
  const [busy, setBusy] = useState(false);
  const state = notifyButtonState(home.notify);
  const status = home.status;
  const checked = status ? checkedText(status.checked_at, Date.now()) : "";
  const { slots, more } = chargerSlots(status);

  const toggle = async () => {
    if (busy) return;
    setBusy(true);
    try {
      if (state === "subscribed") {
        logClick("home_notify_off");
        await api.unsubscribeHome();
        onChange({ ...home.notify, active: false });
      } else {
        logClick("home_notify_on");
        const r = await api.subscribeHome();
        onChange(r);
        openToast("충전이 끝난 곳이 생기면 한 번 알려 드릴게요");
      }
    } catch (e) {
      openToast(e instanceof Error ? e.message : "잠시 후 다시 시도해 주세요");
    } finally {
      setBusy(false);
    }
  };

  const meta = [
    status?.charging ? `충전 중 ${status.charging}대` : "",
    status?.unknown ? `확인 안 됨 ${status.unknown}대` : "",
    checked,
  ].filter(Boolean);

  return (
    <section className="home-card" aria-label="우리 단지 현황">
      {status ? (
        <p className="home-card__count">
          <strong
            className={
              status.available > 0
                ? "home-card__big home-card__big--open"
                : "home-card__big"
            }
          >
            {status.available}
          </strong>
          <span className="home-card__of">/ {status.total}대 비어 있음</span>
        </p>
      ) : (
        <p className="home-card__count">
          <span className="home-card__of">상태 확인 필요</span>
        </p>
      )}

      <ChargerSlots slots={slots} more={more} />

      {meta.length > 0 && <p className="home-card__meta">{meta.join(" · ")}</p>}

      {state === "toss-only" ? (
        <p className="home-card__note">토스 앱에서만 알림을 받을 수 있어요</p>
      ) : (
        <Button
          size="large"
          display="block"
          variant={state === "subscribed" ? "weak" : "fill"}
          aria-pressed={state === "subscribed"}
          loading={busy}
          onClick={() => void toggle()}
        >
          {state === "subscribed" ? "알림 신청됨 · 끄기" : "충전 끝나면 알림 받기"}
        </Button>
      )}
    </section>
  );
}
