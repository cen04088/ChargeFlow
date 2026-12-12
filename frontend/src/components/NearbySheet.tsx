import { BottomSheet, Paragraph } from "@toss/tds-mobile";
import { adaptive } from "@toss/tds-colors";

import type { NearbyStation } from "../api/types";
import { chargerSlots } from "../lib/home";
import { countText } from "../lib/nearby";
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

/** 내 주변 충전소를 누르면 여는 상세 */
export function NearbySheet({
  station: s,
  onClose,
}: {
  station: NearbyStation | null;
  onClose: () => void;
}) {
  return (
    <BottomSheet
      open={s != null}
      onDimmerClick={onClose}
      onClose={onClose}
      aria-label={s?.name}
      header={s && <SheetHeading title={s.name} onClose={onClose} />}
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
                  : ` · ${s.available} / ${s.total}대`}
              </span>
            </div>
            {/* 우리 집 화면과 같은 충전기 칸: 한 대 = 칸 하나 */}
            <ChargerSlots
              {...chargerSlots({
                available: s.available,
                charging: s.charging,
                offline: s.offline,
                unknown: Math.max(0, s.total - s.available - s.charging - s.offline),
              })}
            />
            <p>공공데이터라 현장과 다를 수 있어요</p>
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
          {s.open_hours && <Detail label="운영 시간" value={s.open_hours} />}
          {s.operator && <Detail label="운영사" value={s.operator} />}
        </div>
      )}
    </BottomSheet>
  );
}
