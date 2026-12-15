import { BottomSheet, Paragraph } from "@toss/tds-mobile";
import { adaptive } from "@toss/tds-colors";

import type { NearbyStation } from "../api/types";
import { chargerSlots } from "../lib/favorites";
import { countText, unknownCount } from "../lib/nearby";
import { connectorName } from "../lib/store";
import { logClick, openDirections } from "../lib/toss";
import { ChargerSlots } from "./ChargerSlots";
import { SheetHeading } from "./SheetHeading";

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="detail-row">
      <Paragraph typography="t6" color={adaptive.grey600}>
        {label}
      </Paragraph>
      <Paragraph typography="t6" color={adaptive.grey800}>
        {value}
      </Paragraph>
    </div>
  );
}

/** 내 충전소 별: 켜짐은 채운 별, 꺼짐은 테두리 별 */
function StarButton({
  on,
  busy,
  onClick,
}: {
  on: boolean;
  busy: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className={on ? "sheet-star sheet-star--on press" : "sheet-star press"}
      aria-pressed={on}
      aria-busy={busy}
      aria-label={on ? "내 충전소에서 빼기" : "내 충전소에 넣기"}
      onClick={onClick}
    >
      <svg width="24" height="24" viewBox="0 0 20 20" aria-hidden="true">
        <path
          d="m10 2.8 2.2 4.5 4.9.7-3.55 3.47.84 4.9L10 14.06l-4.39 2.3.84-4.9L2.9 8l4.9-.7L10 2.8Z"
          fill={on ? "currentColor" : "none"}
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinejoin="round"
        />
      </svg>
    </button>
  );
}

/** 내 주변 충전소를 누르면 여는 상세 */
export function NearbySheet({
  station: s,
  onClose,
  favorite = false,
  favoriteBusy = false,
  onToggleFavorite,
}: {
  station: NearbyStation | null;
  onClose: () => void;
  /** 이 충전소가 내 충전소에 있나 */
  favorite?: boolean;
  favoriteBusy?: boolean;
  onToggleFavorite?: () => void;
}) {
  return (
    <BottomSheet
      open={s != null}
      onDimmerClick={onClose}
      onClose={onClose}
      aria-label={s?.name}
      header={
        s && (
          <SheetHeading
            title={s.name}
            onClose={onClose}
            action={
              onToggleFavorite &&
              !s.restricted && (
                <StarButton
                  on={favorite}
                  busy={favoriteBusy}
                  onClick={onToggleFavorite}
                />
              )
            }
          />
        )
      }
      headerDescription={
        s?.address ? (
          <BottomSheet.HeaderDescription>
            {s.address}
          </BottomSheet.HeaderDescription>
        ) : undefined
      }
      cta={
        s && (
          <BottomSheet.CTA
            onClick={() => {
              logClick("nearby_directions", { station_id: s.id });
              void openDirections(s.name, s.latitude, s.longitude);
            }}
          >
            길찾기
          </BottomSheet.CTA>
        )
      }
    >
      {s && (
        <div className="detail-list">
          <div className={`sheet-availability sheet-availability--${s.state}`}>
            <p>빈 충전기</p>
            <div className="sheet-availability__count">
              {/* 빈 곳이 없으면 목록·핀과 같은 낱말("충전 중"/"이용 불가")로 */}
              <strong>
                {s.state === "available" ? `${s.available}대` : countText(s)}
              </strong>
              <span>
                {s.state === "available"
                  ? ` / ${s.total}대`
                  : s.state === "unknown"
                    ? ` · 전체 ${s.total}대`
                    : ` · ${s.available} / ${s.total}대`}
              </span>
            </div>
            {/* 내 충전소 화면과 같은 충전기 칸: 한 대 = 칸 하나 */}
            <ChargerSlots
              {...chargerSlots({
                available: s.available,
                charging: s.charging,
                offline: s.offline,
                unknown: unknownCount(s),
              })}
            />
            {unknownCount(s) > 0 && (
              <p>
                {unknownCount(s) === s.total
                  ? "최근 상태 정보가 없어 빈자리를 알 수 없어요"
                  : `${unknownCount(s)}대는 최근 상태 정보가 없어 빈자리를 알 수 없어요`}
              </p>
            )}
            {s.restricted && unknownCount(s) < s.total && (
              <p>마지막으로 보고된 상태로 세었어요</p>
            )}
            {/* 아파트는 일부 충전기만 공공데이터에 올라온 곳이 있다(산내마을6단지 파워큐브 1대) */}
            <p>
              {s.restricted
                ? "공공데이터에 등록된 충전기만 보여요. 실제 대수와 다를 수 있어요"
                : "공공데이터라 현장과 다를 수 있어요"}
            </p>
          </div>
          <Detail
            label="충전기"
            value={`최대 ${s.power_kw}kW · ${s.total}대`}
          />
          {s.connectors.length > 0 && (
            <Detail
              label="커넥터"
              value={s.connectors.map(connectorName).join(", ")}
            />
          )}
          {s.restricted && (
            <Detail label="이용" value="입주민·관계자 전용일 수 있어요" />
          )}
          {s.open_hours && <Detail label="운영 시간" value={s.open_hours} />}
          {s.operator && <Detail label="운영사" value={s.operator} />}
        </div>
      )}
    </BottomSheet>
  );
}
