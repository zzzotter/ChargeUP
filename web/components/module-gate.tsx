import type { ModuleKey } from "@/lib/api/types";

import { ButtonLink, Card, Chip } from "@/components/ui";

const MODULE_LABELS: Record<ModuleKey, string> = {
  wardrobe: "消费档案（P1）",
  intents: "购买意图（P2）",
  feedback: "反馈文案",
};

/**
 * 模块关闭时的路由兜底（§9.2 Q9）：P1/P2 入口本身已隐藏，
 * 这里是「直接输 URL」的最后一道拦截，不影响 P0 记账主流程。
 */
export function ModuleDisabledCard({ moduleKey }: { moduleKey: ModuleKey }) {
  return (
    <Card className="flex flex-col items-center gap-2 px-6 py-12 text-center">
      <Chip tone="lilac">403 · 模块已关闭</Chip>
      <p className="mt-1 text-xs font-semibold text-ink-2">
        {MODULE_LABELS[moduleKey]} 已在设置中关闭
      </p>
      <p className="max-w-[26rem] text-[10px] leading-relaxed text-ink-4">
        模块关闭后入口会整块隐藏，直接访问该路由也只会看到这个提示；记账、账本、预算等 P0 功能不受影响。
      </p>
      <div className="mt-2 flex items-center gap-2">
        <ButtonLink href="/settings" variant="ghost">
          去设置开启
        </ButtonLink>
        <ButtonLink href="/" variant="ghost">
          返回仪表盘
        </ButtonLink>
      </div>
    </Card>
  );
}