"use client";

import { useEffect, useRef, useState } from "react";

import { formatCountdown } from "@/lib/intents";
import { cx } from "@/components/ui";

/**
 * 冷静期倒计时（W15：顶部视觉焦点，秒级刷新但不阻塞交互）。
 *
 * - 间隔只更新本组件内的时间戳，不影响页面其它区域的交互；
 * - 首帧渲染占位符，避免 SSR 与浏览器时钟差导致水合不一致；
 * - 到期时回调一次 `onExpire`，由父组件刷新状态（站内提醒，不依赖系统推送）。
 */
export function Countdown({
  endsAt,
  expired = false,
  onExpire,
  className,
}: {
  endsAt: string | null;
  expired?: boolean;
  onExpire?: () => void;
  className?: string;
}) {
  const [now, setNow] = useState<number | null>(null);
  const firedRef = useRef(false);

  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    // 换了一条意图时允许重新触发
    firedRef.current = false;
  }, [endsAt]);

  const remainingMs = now === null || !endsAt ? null : Date.parse(endsAt) - now;
  const isOver = expired || (remainingMs !== null && remainingMs <= 0);
  const display = remainingMs === null ? null : formatCountdown(remainingMs);

  useEffect(() => {
    if (!isOver || firedRef.current) return;
    firedRef.current = true;
    onExpire?.();
  }, [isOver, onExpire]);

  if (!endsAt) {
    return (
      <div className={cx("text-center", className)}>
        <p className="nums text-[26px] font-bold leading-none tracking-tight text-ink-4">--:--:--</p>
        <p className="mt-1 text-[9px] text-ink-4">尚未进入冷静期</p>
      </div>
    );
  }

  return (
    <div className={cx("text-center", className)}>
      <p
        className={cx(
          "nums text-[30px] font-bold leading-none tracking-tight",
          isOver ? "text-warn-ink" : "text-ink",
        )}
      >
        {display ? display.clock : "--:--:--"}
      </p>
      <p className={cx("mt-1 text-[9px]", isOver ? "text-warn-ink" : "text-ink-4")}>
        {isOver
          ? "冷静期已结束，可以做决定了"
          : display && display.days > 0
            ? `还剩 ${display.days} 天`
            : "冷静期中"}
      </p>
    </div>
  );
}