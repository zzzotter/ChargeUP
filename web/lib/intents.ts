/**
 * P2 购买意图的纯函数：状态分组与列表统计。
 *
 * 状态枚举与后端冻结值一致（§7.3）：
 *   IntentStatus = CREATED · COOLING_DOWN · DECIDED
 *   Decision    = BOUGHT · ABANDONED · DEFERRED（一次性延期，仍须最终决策）
 *
 * 列表的四个筛选组比枚举多一个「待决策」：它由 COOLING_DOWN + expired 派生，
 * 不新增后端状态，只是把「冷静期已到、还没做决定」单独拎出来。
 */
import type { PurchaseIntent } from "@/lib/api/types";

export const INTENT_GROUP_KEYS = ["CREATED", "COOLING", "AWAITING", "DECIDED"] as const;
export type IntentGroupKey = (typeof INTENT_GROUP_KEYS)[number];

export const INTENT_GROUP_LABEL: Record<IntentGroupKey, string> = {
  CREATED: "待开始",
  COOLING: "冷静中",
  AWAITING: "待决策",
  DECIDED: "已决策",
};

/** 单个意图属于哪个筛选组 */
export function groupOf(intent: PurchaseIntent): IntentGroupKey {
  if (intent.status === "DECIDED") return "DECIDED";
  if (intent.status === "CREATED") return "CREATED";
  return intent.expired ? "AWAITING" : "COOLING";
}

/** 按组筛选；`ALL` 返回原数组 */
export function filterByGroup(
  intents: PurchaseIntent[],
  group: IntentGroupKey | "ALL",
): PurchaseIntent[] {
  return group === "ALL" ? intents : intents.filter((intent) => groupOf(intent) === group);
}

/** 拦截率 = 放弃数 ÷ 已决策数；没有已决策记录时为 0 */
export function interceptionRate(intents: PurchaseIntent[]): number {
  const decided = intents.filter((intent) => intent.status === "DECIDED");
  if (decided.length === 0) return 0;
  const abandoned = decided.filter((intent) => intent.decision === "ABANDONED").length;
  return abandoned / decided.length;
}

/** 到期提醒数：冷静期已结束但仍待决策 */
export function awaitingCount(intents: PurchaseIntent[]): number {
  return intents.filter((intent) => groupOf(intent) === "AWAITING").length;
}

/** 放弃累计省下的金额（整数分） */
export function abandonedSavings(intents: PurchaseIntent[]): number {
  return intents
    .filter((intent) => intent.decision === "ABANDONED")
    .reduce((sum, intent) => sum + intent.price, 0);
}

/**
 * 平均冷静时长（小时）：按「计划冷却窗口」计算——
 * 有 coolingEndsAt 的意图取 (coolingEndsAt - createdAt)，延期一次即 96h。
 * 没有冷却记录时返回 null（页面显示「—」）。
 */
export function averageCoolingHours(intents: PurchaseIntent[], hours = 3600_000): number | null {
  const windows = intents
    .filter((intent) => intent.coolingEndsAt && intent.createdAt)
    .map(
      (intent) =>
        (Date.parse(intent.coolingEndsAt as string) - Date.parse(intent.createdAt as string)) / hours,
    )
    .filter((value) => Number.isFinite(value) && value > 0);
  if (windows.length === 0) return null;
  return windows.reduce((sum, value) => sum + value, 0) / windows.length;
}

/** 剩余时间文案：秒 → 「1 天 3 小时」/「42 分钟」/「已到期」 */
export function formatRemaining(remainingSeconds: number | undefined, expired?: boolean): string {
  if (expired) return "已到期";
  if (remainingSeconds === undefined) return "—";
  if (remainingSeconds <= 0) return "已到期";

  const totalMinutes = Math.floor(remainingSeconds / 60);
  const days = Math.floor(totalMinutes / (60 * 24));
  const hours = Math.floor((totalMinutes % (60 * 24)) / 60);
  const minutes = totalMinutes % 60;

  if (days > 0) return `${days} 天 ${hours} 小时`;
  if (hours > 0) return `${hours} 小时 ${minutes} 分`;
  return `${Math.max(1, minutes)} 分钟`;
}

/** 决策结果文案；null 表示还没决定 */
export function decisionLabel(intent: PurchaseIntent): string | null {
  if (intent.decision === "BOUGHT") return "已买下";
  if (intent.decision === "ABANDONED") return "已放弃";
  if (intent.decision === "DEFERRED") return "已延期（仅一次）";
  return null;
}

/* ------------------------------------------------------------ 冷静期与决策 */

/** 只有冷静期中的意图可以决策（后端同样约束，否则 409） */
export function canDecide(intent: PurchaseIntent): boolean {
  return intent.status === "COOLING_DOWN";
}

/** 延期仅一次，且必须处于冷静期 */
export function canDefer(intent: PurchaseIntent): boolean {
  return canDecide(intent) && !intent.deferredOnce;
}

/** 倒计时展示：毫秒 → { days, clock: "HH:MM:SS" }；已结束返回 0 与全零 */
export function formatCountdown(remainingMs: number): { days: number; clock: string } {
  const total = Math.max(0, Math.floor(remainingMs / 1000));
  const days = Math.floor(total / 86_400);
  const hours = Math.floor((total % 86_400) / 3_600);
  const minutes = Math.floor((total % 3_600) / 60);
  const seconds = total % 60;
  const pad = (value: number) => String(value).padStart(2, "0");
  return { days, clock: `${pad(hours)}:${pad(minutes)}:${pad(seconds)}` };
}

/** 决策后的下一步提示：买下不自动记账（Q6），给出去快捷填写的指引 */
export function decisionNextStep(intent: PurchaseIntent): string | null {
  if (intent.decision === "BOUGHT") return "买下不会自动记账，需要的话去「快捷填写」补一笔。";
  if (intent.decision === "ABANDONED") return "这笔钱省下来了，已计入拦截率与省下金额。";
  if (intent.decision === "DEFERRED") return "已延期 48 小时，到期后仍需做最终决定。";
  return null;
}