import type { ModuleKey } from "@/lib/api/types";

import { ButtonLink, Card, Chip } from "@/components/ui";

const MODULE_LABELS: Record<ModuleKey, string> = {
  wardrobe: "衣橱物品",
  intents: "购买意图",
  feedback: "反馈文案",
};

/**
 * 模块关闭时的路由兜底（§9.2 Q9）：入口本身已隐藏，
 * 这里是「直接输地址」的最后一道拦截，不影响记账主流程。
 */
export function ModuleDisabledCard({ moduleKey }: { moduleKey: ModuleKey }) {
  return (
    <Card className="flex flex-col items-center gap-2 px-6 py-12 text-center">
      <Chip tone="lilac">模块已关闭</Chip>
      <p className="mt-1 text-xs font-semibold text-ink-2">
        {MODULE_LABELS[moduleKey]} 已在设置中关闭
      </p>
      <p className="max-w-[26rem] text-[10px] leading-relaxed text-ink-4">
        关闭这个模块后，入口会整块隐藏，直接打开这一页也只会看到这个提示；记账、账本、预算等功能照常使用。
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
