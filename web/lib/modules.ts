"use client";

/**
 * P1 / P2 模块开关（§9.2 Q9）：`GET /settings` 返回 modules{wardrobe,intents,feedback}，
 * 前端据此隐藏入口；关闭后直接访问路由只渲染兜底提示。
 *
 * 失败时「按开启处理」（fail-open）：设置接口偶发失败不应该让整个衣橱入口消失。
 */
import { useEffect, useState } from "react";

import { getSettings } from "@/lib/api/client";
import type { ModuleKey, Modules } from "@/lib/api/types";

let cache: Promise<Modules> | null = null;

export function loadModules(): Promise<Modules> {
  if (!cache) {
    cache = getSettings()
      .then((settings) => settings.modules)
      .catch((error) => {
        cache = null;
        throw error;
      });
  }
  return cache;
}

/** 设置页保存开关后调用，让导航与路由立刻生效 */
export function invalidateModules() {
  cache = null;
}

/** null 表示还没读到（渲染时按开启处理） */
export function useModules(): Modules | null {
  const [modules, setModules] = useState<Modules | null>(null);

  useEffect(() => {
    let alive = true;
    loadModules()
      .then((value) => {
        if (alive) setModules(value);
      })
      .catch(() => {
        /* 读不到设置时保持 null，入口照常显示，不阻塞 P0 */
      });
    return () => {
      alive = false;
    };
  }, []);

  return modules;
}

/** 未读到设置（null）一律视为开启，避免设置接口故障导致功能消失 */
export function isModuleEnabled(modules: Modules | null, key: ModuleKey): boolean {
  return modules ? modules[key] !== false : true;
}