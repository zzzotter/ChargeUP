import { Sparkles, X } from "lucide-react";

import { formatCents } from "@/lib/format";

/**
 * 反馈文案条（§F9 第 5 步）：建档/编辑保存后给出「日均成本 + 鼓励语」，
 * 右上角一键关闭（关闭后不再打扰，见 lib/feedback.ts）。
 */
export function FeedbackBanner({
  itemName,
  dailyCost,
  daysSince,
  text,
  onDismiss,
}: {
  itemName: string;
  dailyCost: number;
  daysSince: number;
  text: string;
  onDismiss: () => void;
}) {
  return (
    <div className="flex items-start gap-2 rounded-md border border-mint-100 bg-mint-50 px-3 py-2.5">
      <Sparkles size={13} className="mt-0.5 shrink-0 text-mint-ink" />
      <div className="min-w-0 flex-1">
        <p className="text-[10.5px] font-semibold text-mint-ink">
          已记下「{itemName}」· 日均成本 {formatCents(dailyCost)}
          <span className="ml-1 font-normal text-mint-ink/70">（已穿 {daysSince} 天）</span>
        </p>
        <p className="mt-0.5 text-[9.5px] leading-relaxed text-mint-ink/80">{text}</p>
      </div>
      <button
        type="button"
        onClick={onDismiss}
        className="press mt-0.5 shrink-0 rounded-full p-0.5 text-mint-ink/60 hover:text-mint-ink"
        aria-label="关闭反馈文案"
        title="关闭后不再提示"
      >
        <X size={12} />
      </button>
    </div>
  );
}