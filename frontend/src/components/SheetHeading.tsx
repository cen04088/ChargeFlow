import { BottomSheet, IconButton } from "@toss/tds-mobile";
import type { ReactNode } from "react";

import closeIcon from "../assets/close.svg";

export function SheetHeading({
  title,
  onClose,
  action,
}: {
  title: string;
  onClose: () => void;
  /** 닫기 앞에 두는 버튼(예: 내 충전소 별) */
  action?: ReactNode;
}) {
  return (
    <BottomSheet.Header>
      <span className="sheet-heading">
        <span>{title}</span>
        {action}
        <IconButton
          src={closeIcon}
          variant="clear"
          iconSize={20}
          aria-label="닫기"
          onClick={onClose}
        />
      </span>
    </BottomSheet.Header>
  );
}
