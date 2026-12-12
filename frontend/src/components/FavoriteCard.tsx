import { Button, useToast } from "@toss/tds-mobile";
import { useState } from "react";

import { api } from "../api/client";
import type { Favorite } from "../api/types";
import { canNotify, chargerSlots, favoriteCountText, notifyButtonState } from "../lib/favorites";
import { useMinPower } from "../lib/store";
import { logClick } from "../lib/toss";
import { ChargerSlots } from "./ChargerSlots";

/**
 * 내 충전소 한 곳: 이름·주소, 빈 대수(큰 숫자), 충전기 한 대당 칸 하나, 충전 완료 알림, 지도에서 보기·빼기.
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

  const toggle = async () => {
    if (busy) return;
    setBusy(true);
    try {
      if (state === "subscribed") {
        logClick("favorite_notify_off");
        await api.unsubscribeMyStation(fav.id);
        onNotifyChange({ ...fav.notify, active: false });
      } else {
        logClick("favorite_notify_on", { kind: fav.kind });
        onNotifyChange(await api.subscribeMyStation(fav.id, minKw));
        openToast("충전이 끝난 곳이 생기면 한 번 알려 드릴게요");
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
      <h2 className="fav-card__name" id={`fav-${fav.id}`}>
        {fav.name}
      </h2>
      {fav.address && <p className="fav-card__addr">{fav.address}</p>}

      {matched ? (
        <p className="home-card__count">
          <strong
            className={status.available > 0 ? "home-card__big home-card__big--open" : "home-card__big"}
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

      {meta.length > 0 && <p className="home-card__meta">{meta.join(" · ")}</p>}

      {canNotify(fav) &&
        (state === "toss-only" ? (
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
        ))}

      <div className="fav-card__actions">
        <button type="button" className="fav-card__link press" onClick={onOpenMap}>
          지도에서 보기
        </button>
        <button type="button" className="fav-card__link fav-card__link--quiet press" onClick={onRemove}>
          빼기
        </button>
      </div>
    </section>
  );
}
