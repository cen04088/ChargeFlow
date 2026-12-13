import { useToast } from "@toss/tds-mobile";
import { useState } from "react";

import { api } from "../api/client";
import type { Favorite } from "../api/types";
import {
  agreementAllowsNotify,
  canNotify,
  cardAddress,
  chargerSlots,
  favoriteCountText,
  notifyBellLabel,
  notifyButtonState,
} from "../lib/favorites";
import { useMinPower } from "../lib/store";
import { logClick, requestChargeDoneAgreement } from "../lib/toss";
import { ChargerSlots } from "./ChargerSlots";

/**
 * 내 충전소 한 곳: 이름 옆 알림 종, 주소, 빈 대수(큰 숫자), 충전기 한 대당 칸 하나, 지도에서 보기·빼기.
 * 종을 켜 두면 끌 때까지 충전이 끝날 때마다 알린다(같은 곳은 몇 시간에 한 번).
 * 빈 대수는 내 차 설정에 맞는 충전기만 센다. 알림 문구는 "충전이 완료된 곳이 있어요" — 자리가 비었다고 단정하지 않는다.
 */
export function FavoriteCard({
  fav,
  onNotifyChange,
  onOpenMap,
  onRemove,
}: {
  fav: Favorite;
  onNotifyChange: (notify: Favorite["notify"]) => void;
  onOpenMap: () => void;
  onRemove: () => void;
}) {
  const { openToast } = useToast();
  const [minKw] = useMinPower();
  const [busy, setBusy] = useState(false);
  const state = notifyButtonState(fav.notify);
  const status = fav.status;
  const matched = !!status && status.matched > 0;
  const { slots, more } = chargerSlots(matched ? status : null);
  const address = cardAddress(fav.name, fav.address);

  const toggle = async () => {
    if (busy) return;
    if (state === "toss-only") {
      openToast("토스 앱에서만 알림을 받을 수 있어요");
      return;
    }
    setBusy(true);
    try {
      if (state === "subscribed") {
        logClick("favorite_notify_off");
        await api.unsubscribeMyStation(fav.id);
        onNotifyChange({ ...fav.notify, active: false });
        openToast("이곳 알림을 껐어요");
      } else {
        logClick("favorite_notify_on", { kind: fav.kind });
        const agreed = await requestChargeDoneAgreement(agreementAllowsNotify);
        if (!agreed.ok) {
          if (agreed.reason === "unsupported") {
            openToast(
              agreed.message ?? "토스 앱을 업데이트하면 알림을 받을 수 있어요",
            );
          } else if (agreed.reason === "failed") {
            openToast("잠시 후 다시 시도해 주세요");
          }
          return;
        }
        onNotifyChange(await api.subscribeMyStation(fav.id, minKw));
        openToast("충전이 끝난 곳이 생기면 알려 드릴게요");
      }
    } catch (e) {
      openToast(e instanceof Error ? e.message : "잠시 후 다시 시도해 주세요");
    } finally {
      setBusy(false);
    }
  };

  const meta = matched
    ? [
        status.charging ? `충전 중 ${status.charging}대` : "",
        status.unknown ? `확인 안 됨 ${status.unknown}대` : "",
      ].filter(Boolean)
    : [];

  return (
    <section className="fav-card" aria-labelledby={`fav-${fav.id}`}>
      <div className="fav-card__head">
        <h2 className="fav-card__name" id={`fav-${fav.id}`}>
          {fav.name}
        </h2>
        {canNotify(fav) && (
          <BellButton
            on={state === "subscribed"}
            busy={busy}
            label={notifyBellLabel(state)}
            onClick={() => void toggle()}
          />
        )}
      </div>
      {address && <p className="fav-card__addr">{address}</p>}

      <div className="fav-card__status">
        {matched ? (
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
            <span className="home-card__of">{favoriteCountText(status)}</span>
          </p>
        )}

        <ChargerSlots slots={slots} more={more} />
      </div>

      {meta.length > 0 && <p className="home-card__meta">{meta.join(" · ")}</p>}

      <div className="fav-card__actions">
        <button
          type="button"
          className="fav-card__link press"
          onClick={onOpenMap}
        >
          지도에서 보기
        </button>
        <button
          type="button"
          className="fav-card__link fav-card__link--quiet press"
          onClick={onRemove}
        >
          빼기
        </button>
      </div>
    </section>
  );
}

/** 켜면 채워진 종, 끄면 빈 종 */
function BellButton({
  on,
  busy,
  label,
  onClick,
}: {
  on: boolean;
  busy: boolean;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className={on ? "fav-bell fav-bell--on press" : "fav-bell press"}
      aria-pressed={on}
      aria-busy={busy}
      aria-label={label}
      onClick={onClick}
    >
      <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M12 3.5a5.5 5.5 0 0 0-5.5 5.5v3.6L5 15.5v1h14v-1l-1.5-2.9V9A5.5 5.5 0 0 0 12 3.5Z"
          fill={on ? "currentColor" : "none"}
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinejoin="round"
        />
        <path
          d="M9.8 19.2a2.3 2.3 0 0 0 4.4 0"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
      </svg>
    </button>
  );
}
