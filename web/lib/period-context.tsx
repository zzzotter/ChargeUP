"use client";

/**
 * 全局账期状态（FE-05 / 缺陷 5）。
 *
 * 口径：
 * - 整个应用只有一个「当前账期」，仪表盘、账本等页面都读这一份，不再各自取当月；
 * - 只在**首次进入应用**时默认定位到最新账期（服务端时区的当月，§2.4）；
 * - 之后切换账期会写入会话存储，页面间导航与刷新都不会再被重置；
 * - 分享链接里的 `?month=` 会被采纳为当前账期，保证「复制地址给谁，看的都是同一账期」。
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { currentMonth } from "@/lib/clock";
import { currentPeriod, isPeriod, PERIOD_QUERY_KEY, pickInitialPeriod } from "@/lib/period";
import { loadSettings } from "@/lib/settings";

/** 会话级存储：同一标签页内刷新保持，新开标签页仍从最新账期开始 */
const STORAGE_KEY = "ledger-guard.period";

type PeriodValue = {
  /** 当前账期 "YYYY-MM" */
  month: string;
  /** 切换账期：同时写入会话存储，之后导航/刷新不再回到最新账期 */
  setMonth: (next: string) => void;
};

const PeriodContext = createContext<PeriodValue | null>(null);

function readStored(): string | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    return isPeriod(raw) ? raw : null;
  } catch {
    return null;
  }
}

function writeStored(month: string) {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, month);
  } catch {
    /* 隐私模式等场景写不了，退化为仅本次页面生命周期内有效 */
  }
}

export function PeriodProvider({ children }: { children: React.ReactNode }) {
  // 首帧取服务端时区的当月：SSR 与客户端水合得到同一个值，避免闪烁
  const [month, setMonthState] = useState<string>(() => currentMonth());

  // 挂载后按优先级采纳：URL 里分享的账期 > 本次会话上次选的账期 > 最新账期
  useEffect(() => {
    let alive = true;
    const fromUrl = new URLSearchParams(window.location.search).get(PERIOD_QUERY_KEY);
    const stored = readStored();

    // 「最新账期」要按账单起始日算（BE-06）：起始日 15 时，12-10 仍属于 11 月账期
    loadSettings()
      .then((settings) => {
        if (!alive) return;
        const next = pickInitialPeriod({
          fromUrl,
          stored,
          latest: currentPeriod(settings.billingCycleStartDay),
        });
        setMonthState((prev) => (prev === next ? prev : next));
      })
      .catch(() => {
        if (!alive) return;
        const next = pickInitialPeriod({ fromUrl, stored, latest: currentMonth() });
        setMonthState((prev) => (prev === next ? prev : next));
      });

    return () => {
      alive = false;
    };
  }, []);

  const setMonth = useCallback((next: string) => {
    if (!isPeriod(next)) return;
    setMonthState(next);
    writeStored(next);
  }, []);

  const value = useMemo(() => ({ month, setMonth }), [month, setMonth]);

  return <PeriodContext.Provider value={value}>{children}</PeriodContext.Provider>;
}

export function usePeriod(): PeriodValue {
  const value = useContext(PeriodContext);
  if (!value) {
    throw new Error("usePeriod 必须在 PeriodProvider 内使用");
  }
  return value;
}
