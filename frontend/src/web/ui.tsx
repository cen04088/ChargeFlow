/* eslint-disable react-refresh/only-export-components, @typescript-eslint/no-unused-vars -- TDS와 같은 속성을 받기만 한다 */
/**
 * 웹 버전에서 TDS(@toss/tds-mobile) 대신 쓰는 부품.
 * TDS는 앱인토스 안에서만 쓸 수 있어 웹 빌드에는 넣지 않는다(vite.web.config.ts가 바꿔 끼운다).
 * 화면 코드가 실제로 쓰는 속성만 받는다.
 */
import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type CSSProperties,
  type HTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

import { takenAt } from "./clock.ts";
import { showToast } from "./toast";
import "./ui.css";

const cx = (...names: (string | false | undefined)[]) =>
  names.filter(Boolean).join(" ");

// ── 버튼 ──────────────────────────────────────
interface ButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "color"> {
  size?: "medium" | "large";
  variant?: "fill" | "weak";
  color?: "primary" | "dark";
  display?: "inline" | "block" | "full";
  loading?: boolean;
}

export function Button({
  size = "medium",
  variant = "fill",
  color = "primary",
  display = "inline",
  loading,
  className,
  children,
  onClick,
  ...rest
}: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      aria-busy={loading || undefined}
      onClick={loading ? undefined : onClick}
      className={cx(
        "w-button",
        `w-button--${size}`,
        `w-button--${variant}-${color}`,
        display !== "inline" && "w-button--full",
        className,
      )}
    >
      {loading ? <span className="w-spinner" aria-label="불러오는 중" /> : children}
    </button>
  );
}

const ICONS: Record<string, ReactNode> = {
  "icon-star-mono": (
    <path
      d="m12 3.2 2.7 5.5 6 .9-4.35 4.25 1.03 6L12 17l-5.38 2.85 1.03-6L3.3 9.6l6-.9L12 3.2Z"
      fill="currentColor"
    />
  ),
  "icon-share-mono": (
    <path
      d="M12 15V4m0 0L8 8m4-4 4 4M5 13v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  ),
};

interface IconButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "color"> {
  name?: string;
  src?: string;
  variant?: "clear";
  iconSize?: number;
  color?: string;
}

export function IconButton({
  name,
  src,
  variant: _variant,
  iconSize = 24,
  color,
  className,
  ...rest
}: IconButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      className={cx("w-icon-button", className)}
      style={{ color }}
    >
      {src ? (
        <img src={src} alt="" width={iconSize} height={iconSize} />
      ) : (
        <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" aria-hidden="true">
          {name && ICONS[name]}
        </svg>
      )}
    </button>
  );
}

// ── 글자 ──────────────────────────────────────
const FONT_SIZE: Record<string, number> = { t5: 17, t6: 15, t7: 13 };

export interface TextProps {
  typography?: string;
  fontWeight?: "regular" | "medium" | "bold";
  color?: string;
}

function textStyle({ typography, fontWeight, color }: TextProps): CSSProperties {
  return {
    fontSize: typography && FONT_SIZE[typography],
    fontWeight: fontWeight && { regular: 400, medium: 500, bold: 700 }[fontWeight],
    color,
  };
}

export function Paragraph({ children, ...text }: TextProps & { children?: ReactNode }) {
  return (
    <p className="w-paragraph" style={textStyle(text)}>
      {children}
    </p>
  );
}

export function Badge({
  children,
}: {
  size?: "small";
  variant?: "weak";
  color?: "green";
  children: ReactNode;
}) {
  return <span className="w-badge">{children}</span>;
}

// ── 목록 줄 ────────────────────────────────────
interface ListRowProps extends HTMLAttributes<HTMLElement> {
  as?: "div";
  left?: ReactNode;
  contents: ReactNode;
  right?: ReactNode;
  arrowType?: "right";
  horizontalPadding?: "small";
  border?: "none";
  withTouchEffect?: boolean;
}

function ListRowRoot({
  as,
  left,
  contents,
  right,
  arrowType,
  horizontalPadding,
  border: _border,
  withTouchEffect: _touch,
  className,
  ...rest
}: ListRowProps) {
  const Tag = as ?? (rest.onClick ? "button" : "div");
  return (
    <Tag
      {...(Tag === "button" ? { type: "button" as const } : {})}
      {...rest}
      className={cx("w-row", horizontalPadding === "small" && "w-row--tight", className)}
    >
      {left}
      <span className="w-row__contents">{contents}</span>
      {right != null && <span className="w-row__right">{right}</span>}
      {arrowType === "right" && (
        <svg className="w-row__arrow" width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
          <path d="m7.5 4.5 5.5 5.5-5.5 5.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )}
    </Tag>
  );
}

function ListRowTexts({
  top,
  topProps,
  bottom,
  bottomProps,
}: {
  type?: "1RowTypeA" | "2RowTypeA";
  top: ReactNode;
  topProps?: TextProps;
  bottom?: ReactNode;
  bottomProps?: TextProps;
}) {
  return (
    <>
      <span className="w-row__top" style={topProps && textStyle(topProps)}>
        {top}
      </span>
      {bottom != null && (
        <span className="w-row__bottom" style={bottomProps && textStyle(bottomProps)}>
          {bottom}
        </span>
      )}
    </>
  );
}

function ListRowAssetText({
  backgroundColor,
  color,
  children,
}: {
  shape?: "squircle";
  size?: "medium";
  backgroundColor?: string;
  color?: string;
  children: ReactNode;
}) {
  return (
    <span className="w-row__asset" style={{ backgroundColor, color }}>
      {children}
    </span>
  );
}

export const ListRow = Object.assign(ListRowRoot, {
  Texts: ListRowTexts,
  AssetText: ListRowAssetText,
});

// ── 고르기 ─────────────────────────────────────
export function Chip({
  wrap,
  className,
  children,
  ...rest
}: {
  kind?: "select";
  size?: "medium";
  margin?: "none";
  wrap?: boolean;
  className?: string;
  children: ReactNode;
  "aria-label"?: string;
}) {
  return (
    <div role="group" {...pickAria(rest)} className={cx("w-chips", wrap && "w-chips--wrap", className)}>
      {children}
    </div>
  );
}

const pickAria = (p: { "aria-label"?: string }) => ({ "aria-label": p["aria-label"] });

export function ChipItem({
  selected,
  left,
  className,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { selected?: boolean; left?: ReactNode }) {
  return (
    <button
      type="button"
      {...rest}
      aria-pressed={!!selected}
      className={cx("w-chip", selected && "w-chip--on", className)}
    >
      <div className="w-chip__bg" aria-hidden="true" />
      {left}
      <span className="w-chip__text">{children}</span>
    </button>
  );
}

const Segment = createContext<{ value?: string; onChange?: (v: string) => void }>({});

export const SegmentedControl = Object.assign(
  function SegmentedControl({
    value,
    onChange,
    children,
  }: {
    size?: "large";
    alignment?: "fluid";
    value: string;
    onChange: (v: string) => void;
    children: ReactNode;
  }) {
    return (
      <Segment.Provider value={{ value, onChange }}>
        <div role="group" className="w-segment">
          {children}
        </div>
      </Segment.Provider>
    );
  },
  {
    Item: function SegmentItem({ value, children }: { value: string; children: ReactNode }) {
      const s = useContext(Segment);
      return (
        <button
          type="button"
          className="w-segment__item"
          aria-pressed={s.value === value}
          onClick={() => s.onChange?.(value)}
        >
          {children}
        </button>
      );
    },
  },
);

const TabSelect = createContext<(el: HTMLElement) => void>(() => {});

export const Tab = Object.assign(
  function Tab({
    onChange,
    children,
  }: {
    onChange: (index: number) => void;
    fluid?: boolean;
    children: ReactNode;
  }) {
    return (
      <TabSelect.Provider
        value={(el) => onChange(Array.from(el.parentElement?.children ?? []).indexOf(el))}
      >
        <div role="tablist" className="w-tabs">
          {children}
        </div>
      </TabSelect.Provider>
    );
  },
  {
    Item: function TabItem({ selected, children }: { selected: boolean; children: ReactNode }) {
      const select = useContext(TabSelect);
      return (
        <button
          type="button"
          role="tab"
          aria-selected={selected}
          className="w-tabs__item"
          onClick={(e) => select(e.currentTarget)}
        >
          {children}
        </button>
      );
    },
  },
);

export function SearchField({
  onDeleteClick,
  className,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { onDeleteClick: () => void }) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <div className={cx("w-search", className)}>
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
        <path d="m17 17-3.6-3.6M15 9A6 6 0 1 1 3 9a6 6 0 0 1 12 0Z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      </svg>
      <input ref={ref} type="text" enterKeyHint="search" autoComplete="off" {...rest} />
      {rest.value ? (
        <button
          type="button"
          aria-label="지우기"
          onClick={() => {
            onDeleteClick();
            ref.current?.focus();
          }}
        >
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
            <path d="m4 4 8 8m0-8-8 8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        </button>
      ) : null}
    </div>
  );
}

// ── 상태 화면 ───────────────────────────────────
export function Skeleton({
  repeatLastItemCount = 3,
}: {
  pattern?: "listOnly";
  repeatLastItemCount?: number;
}) {
  return (
    <div className="w-skeleton" aria-hidden="true">
      {Array.from({ length: repeatLastItemCount }, (_, i) => (
        <div key={i} className="w-skeleton__row" />
      ))}
    </div>
  );
}

export const Result = Object.assign(
  function Result({
    title,
    description,
    button,
  }: {
    title: ReactNode;
    description?: ReactNode;
    button?: ReactNode;
  }) {
    return (
      <div className="w-result" role="alert">
        <p className="w-result__title">{title}</p>
        {description && <p className="w-result__desc">{description}</p>}
        {button}
      </div>
    );
  },
  {
    Button: ({ onClick, children }: { onClick: () => void; children: ReactNode }) => (
      <Button variant="weak" onClick={onClick}>
        {children}
      </Button>
    ),
  },
);

// ── 시트와 확인 창 ─────────────────────────────────
/** 브라우저 기본 dialog로 연다: 포커스 가두기와 Esc 닫기를 브라우저가 맡는다 */
function Modal({
  className,
  onClose,
  children,
  ...aria
}: {
  className: string;
  onClose: () => void;
  children: ReactNode;
  "aria-label"?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.showModal();
    const { overflow } = document.body.style;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = overflow;
      el.close();
    };
  }, []);
  return createPortal(
    <dialog
      ref={ref}
      {...aria}
      className={className}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      {children}
    </dialog>,
    document.body,
  );
}

export const BottomSheet = Object.assign(
  function BottomSheet({
    open,
    onClose,
    header,
    headerDescription,
    cta,
    children,
    ...rest
  }: {
    open: boolean;
    onClose: () => void;
    onDimmerClick?: () => void;
    header?: ReactNode;
    headerDescription?: ReactNode;
    cta?: ReactNode;
    children?: ReactNode;
    "aria-label"?: string;
  }) {
    if (!open) return null;
    return (
      <Modal className="w-sheet" onClose={onClose} {...pickAria(rest)}>
        <div className="w-sheet__panel">
          {header}
          {headerDescription}
          <div className="w-sheet__body">{children}</div>
          {cta && <div className="w-sheet__cta">{cta}</div>}
        </div>
      </Modal>
    );
  },
  {
    Header: ({ children }: { children: ReactNode }) => (
      <h2 className="w-sheet__header">{children}</h2>
    ),
    HeaderDescription: ({ children }: { children: ReactNode }) => (
      <p className="w-sheet__desc">{children}</p>
    ),
    CTA: ({ onClick, children }: { onClick: () => void; children: ReactNode }) => (
      <Button size="large" display="full" onClick={onClick}>
        {children}
      </Button>
    ),
  },
);

interface ConfirmOptions {
  title: string;
  description?: string;
  confirmButton: string;
  cancelButton: ReactNode;
}

const CancelContext = createContext<() => void>(() => {});

export const ConfirmDialog = {
  CancelButton: function CancelButton({
    onClick,
    children,
  }: {
    onClick?: () => void;
    children: ReactNode;
  }) {
    const cancel = useContext(CancelContext);
    return (
      <Button
        size="large"
        variant="weak"
        color="dark"
        display="full"
        onClick={() => {
          onClick?.();
          cancel();
        }}
      >
        {children}
      </Button>
    );
  },
};

const openToast = (message: string) => showToast(message);
const toast = { openToast };
export const useToast = () => toast;

const DialogContext = createContext<{
  openConfirm: (o: ConfirmOptions) => Promise<boolean>;
}>({ openConfirm: () => Promise.resolve(false) });
export const useDialog = () => useContext(DialogContext);

const NOTICE = `전시용 화면 · ${new Date(takenAt).toLocaleString("ko-KR", {
  timeZone: "Asia/Seoul",
  month: "long",
  day: "numeric",
  hour: "numeric",
})} 데이터예요`;

/** @toss/tds-mobile-ait의 TDSMobileAITProvider 자리에 들어간다 */
export function TDSMobileAITProvider({
  children,
}: {
  brandPrimaryColor?: string;
  children: ReactNode;
}) {
  const [asking, setAsking] = useState<
    (ConfirmOptions & { resolve: (ok: boolean) => void }) | null
  >(null);
  const [dialog] = useState(() => ({
    openConfirm: (o: ConfirmOptions) =>
      new Promise<boolean>((resolve) => setAsking({ ...o, resolve })),
  }));
  const answer = (ok: boolean) => {
    asking?.resolve(ok);
    setAsking(null);
  };
  return (
    <DialogContext.Provider value={dialog}>
      <p className="w-notice">{NOTICE}</p>
      {children}
      {asking && (
        <Modal className="w-confirm" aria-label={asking.title} onClose={() => answer(false)}>
          <div className="w-confirm__panel">
            <h2>{asking.title}</h2>
            {asking.description && <p>{asking.description}</p>}
            <div className="w-confirm__actions">
              <CancelContext.Provider value={() => answer(false)}>
                {typeof asking.cancelButton === "string" ? (
                  <ConfirmDialog.CancelButton>{asking.cancelButton}</ConfirmDialog.CancelButton>
                ) : (
                  asking.cancelButton
                )}
              </CancelContext.Provider>
              <Button size="large" display="full" onClick={() => answer(true)}>
                {asking.confirmButton}
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </DialogContext.Provider>
  );
}
