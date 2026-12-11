import { useToast } from "@toss/tds-mobile";
import { useState } from "react";

import { api } from "../api/client";
import type { HomeComplex } from "../api/types";
import { homeCountText, notifyButtonState } from "../lib/home";
import { checkedText } from "../lib/nearby";
import { logClick } from "../lib/toss";

/**
 * 주변 지도 위 맨 위에 얹는 우리 단지 카드: 이름·확인 시각, 빈 대수, 충전 완료 알림 버튼.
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
  const checked = home.status ? checkedText(home.status.checked_at, Date.now()) : "";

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

  return (
    <section className="home-card glass" aria-label="우리 단지">
      <div className="home-card__text">
        <p className="home-card__name">
          <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
            <path
              d="M3 9 10 3l7 6v7.5a1 1 0 0 1-1 1h-3.5V12h-5v5.5H4a1 1 0 0 1-1-1V9Z"
              fill="currentColor"
            />
          </svg>
          <span>{home.name}</span>
        </p>
        <p
          className={
            home.status && home.status.available > 0
              ? "home-card__count home-card__count--open"
              : "home-card__count"
          }
        >
          {homeCountText(home.status)}
          {checked && <span className="home-card__time">{checked}</span>}
        </p>
      </div>
      {state === "toss-only" ? (
        <p className="home-card__note">토스 앱에서만 알림을 받을 수 있어요</p>
      ) : (
        <button
          type="button"
          className={
            state === "subscribed"
              ? "home-card__btn home-card__btn--on press"
              : "home-card__btn press"
          }
          aria-pressed={state === "subscribed"}
          aria-busy={busy}
          onClick={() => void toggle()}
        >
          {state === "subscribed" ? "알림 신청됨" : "충전 끝나면 알림"}
        </button>
      )}
    </section>
  );
}
