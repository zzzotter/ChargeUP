/**
 * P1 物品档案的纯函数：已穿天数与日均成本。
 *
 * 口径与后端 `WardrobeItem.daily_cost_cents` / `WardrobeService._days_since` 完全一致，
 * 保证「建档页实时预览」与「列表接口返回值」不会出现两个数字：
 * - 未填写首穿日期 → 按 1 天计（§F9 降级，不报错）；
 * - 首穿日期为未来日期 → 同样兜底为 1 天；
 * - 日均成本 = price / max(1, days)，四舍五入到整数「分」
 *   （后端写法是 `(price + days // 2) // days`，这里用整数运算复刻）。
 */
// 显式 .ts 扩展：Node 原生 test runner 直接跑 TS 时需要（tsconfig 已开 allowImportingTsExtensions）
import { todayISO } from "./clock.ts";

/** 两个 `YYYY-MM-DD` 之间相差的天数（later - earlier），按日历日计算，避免夏令时误差 */
export function dateDiffDays(later: string, earlier: string): number {
  const [laterYear, laterMonth, laterDay] = later.split("-").map(Number);
  const [earlierYear, earlierMonth, earlierDay] = earlier.split("-").map(Number);
  const laterUtc = Date.UTC(laterYear, laterMonth - 1, laterDay);
  const earlierUtc = Date.UTC(earlierYear, earlierMonth - 1, earlierDay);
  return Math.round((laterUtc - earlierUtc) / 86_400_000);
}

/** ISO 时间 → Asia/Shanghai 下的日期（`YYYY-MM-DD`），与后端按 APP_TIMEZONE 归档一致 */
export function localDate(iso: string): string {
  return todayISO(new Date(iso));
}

/** 已穿天数：首穿为空或为未来日期时兜底为 1（§P1 边界） */
export function daysSince(firstWornAt: string | null | undefined, today: string = todayISO()): number {
  if (!firstWornAt) return 1;
  const worn = localDate(firstWornAt);
  return Math.max(1, dateDiffDays(today, worn));
}

/** 日均成本（整数分）：price / max(1, days)，四舍五入 */
export function dailyCostCents(price: number, days: number): number {
  const safeDays = Math.max(1, Math.trunc(days));
  const safePrice = Math.max(0, Math.trunc(price));
  return Math.floor((safePrice + Math.floor(safeDays / 2)) / safeDays);
}

/** 建档页实时预览：一次算出天数与日均成本，避免两个函数各自兜底产生分歧 */
export function previewDailyCost(
  price: number,
  firstWornAt: string | null | undefined,
  today: string = todayISO(),
): { daysSince: number; dailyCost: number } {
  const days = daysSince(firstWornAt, today);
  return { daysSince: days, dailyCost: dailyCostCents(price, days) };
}

/** 首穿日期不得早于购入日期（与后端领域校验一致） */
export function firstWornIsValid(purchasedAt: string, firstWornAt: string | null | undefined): boolean {
  if (!firstWornAt) return true;
  return dateDiffDays(localDate(firstWornAt), localDate(purchasedAt)) >= 0;
}

/** 衣橱图片的校验口径（BE-04 / §5.2）：与后端上传端点保持一致 */
export const WARDROBE_IMAGE_MAX_BYTES = 5 * 1024 * 1024;
export const WARDROBE_IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;

/**
 * 上传前的本地校验：返回给用户看的错误文案，通过时返回 null。
 * 服务端会再按文件头校验一次（改扩展名绕不过去）。
 */
export function validateWardrobeImage(input: { type: string; size: number }): string | null {
  if (!(WARDROBE_IMAGE_TYPES as readonly string[]).includes(input.type)) {
    return "只支持 jpg / png / webp 图片";
  }
  if (input.size <= 0) return "图片文件为空，请重新选择";
  if (input.size > WARDROBE_IMAGE_MAX_BYTES) return "图片不能超过 5MB，请压缩后再试";
  return null;
}

/** 建档成功后的随机鼓励文案（§F9 第 5 步），可在页面上关闭 */
export const ENCOURAGEMENTS = [
  "又给衣橱记了一笔，平均到每天就没那么心疼了。",
  "好东西值得被穿很多次，日均成本会替你说话。",
  "记下来，才知道哪些是真爱、哪些是冲动。",
  "日均成本越低，这件东西越「值回票价」。",
] as const;

export function pickEncouragement(seed: number = Date.now()): string {
  return ENCOURAGEMENTS[Math.abs(seed) % ENCOURAGEMENTS.length];
}
