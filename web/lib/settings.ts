"use client";

/**
 * 用户设置缓存（BE-06 / FE-10）：时薪、人设、模块开关与账单起始日都来自 `GET /settings`。
 * 一次请求、模块级缓存；模块开关与账期口径共用同一份数据，避免两个接口两套缓存。
 */
import { useEffect, useState } from "react";

import { getSettings } from "@/lib/api/client";
import type { UserSettings } from "@/lib/api/types";

let cache: Promise<UserSettings> | null = null;

export function loadSettings(): Promise<UserSettings> {
  if (!cache) {
    cache = getSettings().catch((error) => {
      cache = null;
      throw error;
    });
  }
  return cache;
}

/** 设置页保存后调用：模块开关与账期口径立刻按新值渲染 */
export function invalidateSettings() {
  cache = null;
}

export function useSettings(): UserSettings | null {
  const [settings, setSettings] = useState<UserSettings | null>(null);

  useEffect(() => {
    let alive = true;
    loadSettings()
      .then((value) => {
        if (alive) setSettings(value);
      })
      .catch(() => {
        /* 读不到设置时按默认值兜底，不阻塞页面 */
      });
    return () => {
      alive = false;
    };
  }, []);

  return settings;
}

/** 账单起始日：读不到设置时按 1（自然月）处理 */
export function useBillingStartDay(): number {
  const settings = useSettings();
  return settings?.billingCycleStartDay ?? 1;
}