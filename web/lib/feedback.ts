"use client";

/**
 * 反馈文案（鼓励语）的开关与「一键关闭」。
 *
 * 依据：
 * - P17 设置里 `modules.feedback` 是反馈文案总开关，关闭后不再出现鼓励语；
 * - 第 14 天完成判定「反馈可一键关闭」：用户点一次关闭后本次浏览器不再打扰，
 *   选择记在 localStorage（个人自托管，不上报服务端）。
 */
import type { Modules } from "@/lib/api/types";

export const FEEDBACK_DISMISSED_KEY = "ledger-guard.feedback-dismissed";

/** modules 还没读到时按开启处理；显式关闭则不再展示 */
export function feedbackEnabled(modules: Modules | null): boolean {
  return modules ? modules.feedback !== false : true;
}

export function isFeedbackDismissed(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(FEEDBACK_DISMISSED_KEY) === "1";
  } catch {
    // 隐私模式 / 存储被禁用时按未关闭处理，不影响主流程
    return false;
  }
}

export function dismissFeedback(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(FEEDBACK_DISMISSED_KEY, "1");
  } catch {
    /* 存不进去也不影响本次会话已关闭的视觉状态 */
  }
}

/** 重新打开（设置页恢复反馈时用） */
export function resetFeedbackDismissed(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(FEEDBACK_DISMISSED_KEY);
  } catch {
    /* ignore */
  }
}