import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";

export type Mode = "nearby" | "favorites" | "highway";

const ORDER: Mode[] = ["nearby", "favorites", "highway"];

const LABEL: Record<Mode, string> = {
  nearby: "주변",
  favorites: "내 충전소",
  highway: "고속도로",
};

function ModeIcon({ mode }: { mode: Mode }) {
  if (mode === "nearby")
    return (
      <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path
          d="M10 17.5s5.5-4.9 5.5-9.2a5.5 5.5 0 0 0-11 0c0 4.3 5.5 9.2 5.5 9.2Z"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinejoin="round"
        />
        <circle cx="10" cy="8.3" r="1.8" fill="currentColor" />
      </svg>
    );
  if (mode === "favorites")
    return (
      <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path
          d="m10 2.8 2.2 4.5 4.9.7-3.55 3.47.84 4.9L10 14.06l-4.39 2.3.84-4.9L2.9 8l4.9-.7L10 2.8Z"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinejoin="round"
        />
      </svg>
    );
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M6.5 3 3.5 17M13.5 3l3 14" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      <path d="M10 3.5v2.5M10 8.75v2.5M10 14v2.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

/** 탭 안에 들어가는 아이콘 + 이름. 다른 화면으로 가는 링크의 내용으로도 쓴다 */
export function ModeTabLabel({ mode }: { mode: Mode }) {
  return (
    <>
      <ModeIcon mode={mode} />
      {LABEL[mode]}
    </>
  );
}

/** 내 충전소 화면으로 가는 탭 링크 — 어느 화면에서나 같다 */
export function FavoritesTabLink({ onClick }: { onClick?: () => void }) {
  return (
    <Link to="/favorites" className="mode-tab press" onClick={onClick}>
      <ModeTabLabel mode="favorites" />
    </Link>
  );
}

/**
 * 화면 맨 위의 세 칸 탭(주변 | 내 충전소 | 고속도로). 모든 화면에서 같은 자리에 둔다.
 * 지금 화면 칸은 채워서 보여 주고, 다른 칸은 화면마다 뒤로가기 처리가 달라 링크를 받아서 그린다
 * (링크에는 className="mode-tab press"를 준다).
 */
export function ModeTabs({
  current,
  links,
}: {
  current: Mode;
  links: Partial<Record<Mode, ReactNode>>;
}) {
  return (
    <nav className="mode-tabs" aria-label="화면 바꾸기">
      {ORDER.map((mode) =>
        mode === current ? (
          <span key={mode} className="mode-tab mode-tab--on" aria-current="page">
            <ModeTabLabel mode={mode} />
          </span>
        ) : (
          <Fragment key={mode}>{links[mode]}</Fragment>
        ),
      )}
    </nav>
  );
}
