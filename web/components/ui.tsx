import Link from "next/link";
import { RotateCcw, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

export function cx(...parts: Array<string | false | null | undefined>) {
  return parts.filter(Boolean).join(" ");
}

/* ------------------------------------------------------------ 表单控件 */

/**
 * 统一的输入框 / 下拉 / 文本域样式（§2 反廉价红线：禁止原生未修饰控件——
 * input / select / date 必须套用统一描边、圆角与聚焦光晕）。
 * 各页面只引用这里的常量，避免每页各写一份导致漂移。
 */
export const FIELD =
  "w-full rounded-sm border border-line bg-surface px-2.5 py-2 text-[12px] text-ink outline-none placeholder:text-ink-4 focus:border-coral focus:ring-2 focus:ring-coral-100";

export function fieldClass(error?: string) {
  return error ? `${FIELD} border-alert-100 ring-1 ring-alert-100` : FIELD;
}

/* ---------------------------------------------------------------- 页头 */

export function PageHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[15px] font-bold tracking-tight">{title}</h1>
        {subtitle ? <p className="mt-1 text-[11px] text-ink-3">{subtitle}</p> : null}
      </div>
      {action ? (
        <div className="flex max-w-full flex-wrap items-center justify-end gap-2">{action}</div>
      ) : null}
    </header>
  );
}

/* ---------------------------------------------------------------- 容器 */

export function Card({
  children,
  className,
  flat = false,
}: {
  children: ReactNode;
  className?: string;
  flat?: boolean;
}) {
  return (
    <section
      className={cx(
        "rounded-md border border-line",
        flat ? "bg-canvas" : "bg-surface shadow-1",
        className,
      )}
    >
      {children}
    </section>
  );
}

export function CardHeader({
  title,
  hint,
  action,
}: {
  title: ReactNode;
  hint?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-2 px-4 pb-2.5 pt-3.5">
      <h2 className="text-[12px] font-semibold">
        {title}
        {hint ? <span className="ml-1.5 text-[10px] font-normal text-ink-4">{hint}</span> : null}
      </h2>
      {action ? <div className="flex shrink-0 items-center gap-1.5">{action}</div> : null}
    </div>
  );
}

/* ---------------------------------------------------------------- 按钮 */

const BTN_BASE =
  "press inline-flex items-center gap-1.5 rounded-pill text-[11px] font-semibold whitespace-nowrap";

const BTN_VARIANTS = {
  primary: "bg-coral px-3.5 py-2 text-ink-on-coral",
  dark: "bg-ink px-3.5 py-2 text-canvas",
  ghost: "border border-line bg-surface px-3 py-1.5 text-ink-2 hover:bg-sunken",
  tiny: "border border-line bg-surface px-2.5 py-1 text-[10px] text-ink-2 hover:bg-sunken",
} as const;

type Variant = keyof typeof BTN_VARIANTS;

export function Button({
  children,
  variant = "primary",
  className,
  type = "button",
  onClick,
}: {
  children: ReactNode;
  variant?: Variant;
  className?: string;
  type?: "button" | "submit";
  onClick?: () => void;
}) {
  return (
    <button type={type} onClick={onClick} className={cx(BTN_BASE, BTN_VARIANTS[variant], className)}>
      {children}
    </button>
  );
}

export function ButtonLink({
  href,
  children,
  variant = "primary",
  className,
}: {
  href: string;
  children: ReactNode;
  variant?: Variant;
  className?: string;
}) {
  return (
    <Link href={href} className={cx(BTN_BASE, BTN_VARIANTS[variant], className)}>
      {children}
    </Link>
  );
}

/* ---------------------------------------------------------------- 开关 */

/**
 * 开关（P17「开关切换即保存，无需二次确认」）。
 * 用于分类停用/启用（FE-02）等二元状态，避免用「删除」表达可逆操作。
 */
export function Switch({
  checked,
  onChange,
  label,
  disabled = false,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  /** 无障碍名称，如「停用 餐饮」 */
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cx(
        "relative inline-flex h-3.5 w-6 shrink-0 items-center rounded-pill border transition-colors",
        checked ? "border-coral bg-coral" : "border-line bg-sunken",
        disabled && "pointer-events-none opacity-50",
      )}
    >
      <span
        className={cx(
          "h-2.5 w-2.5 rounded-full bg-surface shadow-1 transition-transform",
          checked ? "translate-x-[11px]" : "translate-x-[2px]",
        )}
      />
    </button>
  );
}

/* ---------------------------------------------------------------- 标签 */

const CHIP_VARIANTS = {
  default: "border-line bg-sunken text-ink-2",
  coral: "border-coral-100 bg-coral-50 text-coral-ink",
  mint: "border-mint-100 bg-mint-50 text-mint-ink",
  lilac: "border-lilac-100 bg-lilac-50 text-lilac-ink",
  warn: "border-warn-100 bg-warn-50 text-warn-ink",
  alert: "border-alert-100 bg-alert-50 text-alert-ink",
} as const;

export function Chip({
  children,
  tone = "default",
  className,
}: {
  children: ReactNode;
  tone?: keyof typeof CHIP_VARIANTS;
  className?: string;
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 rounded-pill border px-2 py-0.5 text-[9.5px] whitespace-nowrap",
        CHIP_VARIANTS[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/* ---------------------------------------------------------------- 空态 / 骨架 */

export function EmptyArt() {
  return (
    <span className="relative mb-1 block h-14 w-24" aria-hidden>
      <span className="absolute bottom-0 left-2 h-8 w-14 rounded-md bg-coral-50" />
      <span className="absolute bottom-0 right-2 h-12 w-8 rounded-md bg-mint-50" />
      <span className="absolute right-7 top-0 h-6 w-6 rounded-full bg-lilac-50" />
    </span>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-1.5 px-6 py-10 text-center">
      <EmptyArt />
      <p className="text-xs font-semibold text-ink-2">{title}</p>
      <p className="max-w-[22rem] text-[10px] leading-relaxed text-ink-4">{description}</p>
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <span className={cx("skeleton block", className)} aria-hidden />;
}

/** 错误态：所有页面统一用它，避免各写一套 */
export function ErrorState({
  title = "加载失败",
  description,
  onRetry,
  extra,
  compact = false,
}: {
  title?: string;
  description?: string | null;
  onRetry?: () => void;
  extra?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div
      className={cx(
        "flex flex-col items-center justify-center gap-2 text-center",
        compact ? "px-4 py-8" : "px-6 py-12",
      )}
    >
      <span className="flex h-9 w-9 items-center justify-center rounded-full bg-alert-50 text-alert-ink">
        <TriangleAlert size={15} />
      </span>
      <p className="text-xs font-semibold text-ink-2">{title}</p>
      <p className="max-w-[22rem] text-[10px] leading-relaxed text-ink-4">
        {description ?? "请求没有成功。可重试一次，或检查后端是否已启动。"}
      </p>
      <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
        {onRetry ? (
          <Button variant="ghost" onClick={onRetry}>
            <RotateCcw size={11} />
            重试
          </Button>
        ) : null}
        {extra}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- 其他 */

export function Divider({ className }: { className?: string }) {
  return <hr className={cx("border-0 border-t border-line-soft", className)} />;
}

export function DevNote({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-sm border border-dashed border-line bg-canvas px-3 py-2 text-[9.5px] leading-relaxed text-ink-4">
      {children}
    </p>
  );
}
