"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { Check, ChevronRight, Hourglass, ImageIcon, Link2, Sparkles, Target } from "lucide-react";

import { SimilarList, type SimilarStatus } from "@/components/intents/similar-list";
import { ModuleDisabledCard } from "@/components/module-gate";
import {
  Button,
  ButtonLink,
  Card,
  CardHeader,
  Chip,
  PageHeader,
  cx,
} from "@/components/ui";
import {
  ApiError,
  createPurchaseIntent,
  findSimilarItems,
  startIntentCooling,
} from "@/lib/api/client";
import type { PurchaseIntent, SimilarMatch } from "@/lib/api/types";
import { formatCents, parseYuanToCents } from "@/lib/format";
import { isModuleEnabled, useModules } from "@/lib/modules";

type Notice = { tone: "ok" | "err"; text: string } | null;

const FIELD =
  "w-full rounded-sm border border-line bg-surface px-2.5 py-2 text-[12px] text-ink outline-none placeholder:text-ink-4 focus:border-coral focus:ring-2 focus:ring-coral-100";

function fieldClass(error?: string) {
  return error ? `${FIELD} border-alert-100 ring-1 ring-alert-100` : FIELD;
}

export function IntentCreateView() {
  const router = useRouter();
  const modules = useModules();

  const [itemName, setItemName] = useState("");
  const [priceInput, setPriceInput] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const [link, setLink] = useState("");
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<Notice>(null);
  const [saving, setSaving] = useState(false);

  /** 保存后的意图；有值即进入「相似匹配」步骤（F10 第 3–4 步） */
  const [created, setCreated] = useState<PurchaseIntent | null>(null);
  const [similarStatus, setSimilarStatus] = useState<SimilarStatus>("idle");
  const [matches, setMatches] = useState<SimilarMatch[]>([]);
  const [similarError, setSimilarError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  const priceCents = parseYuanToCents(priceInput);
  // 按 48 小时冷静期估算「每天多花多少钱」，帮用户在录入时就看清成本
  const perDayIfBought = priceCents && priceCents > 0 ? Math.round(priceCents / 2) : null;

  function validate(): boolean {
    const next: Record<string, string> = {};
    if (!itemName.trim()) next.itemName = "物品名称不能为空";
    else if (itemName.trim().length > 255) next.itemName = "物品名称不能超过 255 字";

    if (!priceInput.trim()) next.price = "请填写价格";
    else if (priceCents === null) next.price = "价格需为数字，最多两位小数";
    else if (priceCents <= 0) next.price = "价格必须大于 0";

    if (imageUrl.trim().length > 1024) next.imageUrl = "图片地址不能超过 1024 字符";
    if (link.trim().length > 1024) next.link = "链接不能超过 1024 字符";
    if (reason.length > 2000) next.reason = "理由不能超过 2000 字";

    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function handleSubmit() {
    setNotice(null);
    if (!validate() || priceCents === null) return;

    setSaving(true);
    try {
      const intent = await createPurchaseIntent({
        itemName: itemName.trim(),
        price: priceCents,
        imageUrl: imageUrl.trim() || null,
        link: link.trim() || null,
        reason: reason.trim() || null,
      });
      // 初始状态 CREATED；紧接着触发相似度检测（F10 第 3 步），结果并置在右侧
      setCreated(intent);
      void loadSimilar(intent.id);
    } catch (error) {
      if (error instanceof ApiError) {
        const mapped: Record<string, string> = {};
        for (const fieldError of error.fieldErrors) {
          mapped[fieldError.field.replace(/^body\./, "")] = fieldError.reason;
        }
        if (Object.keys(mapped).length > 0) setErrors(mapped);
        setNotice({ tone: "err", text: error.message });
      } else {
        setNotice({ tone: "err", text: "保存失败，请稍后重试" });
      }
    } finally {
      setSaving(false);
    }
  }

  const loadSimilar = useCallback(async (intentId: string) => {
    setSimilarStatus("loading");
    setSimilarError(null);
    try {
      const found = await findSimilarItems(intentId);
      setMatches(found);
      setSimilarStatus("ready");
    } catch (error) {
      // 比对失败不阻塞创建（F10 降级）：只提示「暂无法比对」，仍可继续
      setSimilarStatus("error");
      setSimilarError(
        error instanceof ApiError
          ? `${error.message}　可以先去列表，之后再回看。`
          : "暂无法比对，不影响继续记录与决策。",
      );
    }
  }, []);

  async function handleStartCooling() {
    if (!created) return;
    setStarting(true);
    setNotice(null);
    try {
      await startIntentCooling(created.id);
      router.push(`/intents/${created.id}`);
      router.refresh();
    } catch (error) {
      setNotice({
        tone: "err",
        text: error instanceof ApiError ? error.message : "进入冷静期失败，请稍后重试",
      });
      setStarting(false);
    }
  }

  if (modules && !isModuleEnabled(modules, "intents")) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="新建意图" subtitle="P2 消费干预" />
        <ModuleDisabledCard moduleKey="intents" />
      </div>
    );
  }

  // F10 第 3–5 步：保存成功 → 相似度检测结果并置右侧 → 用户决定是否进入冷静期
  if (created) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader
          title="已记录，先看看有没有相似的"
          subtitle={`${created.itemName} · ${formatCents(created.price)} · 待开始`}
          action={
            <Link
              href="/intents"
              className="text-[10px] text-ink-2 underline decoration-dotted underline-offset-2"
            >
              返回意图列表
            </Link>
          }
        />

        {notice ? (
          <p
            className={cx(
              "rounded-sm border px-3 py-2 text-[10px]",
              notice.tone === "ok"
                ? "border-mint-100 bg-mint-50 text-mint-ink"
                : "border-alert-100 bg-alert-50 text-alert-ink",
            )}
          >
            {notice.text}
          </p>
        ) : null}

        <div className="grid items-start gap-3 lg:grid-cols-[1fr_320px]">
          <div className="flex flex-col gap-3">
            <Card className="p-4">
              <div className="flex flex-wrap items-center gap-1.5">
                <Chip tone="mint">
                  <Check size={10} />
                  已保存
                </Chip>
                <Chip tone="lilac">待开始</Chip>
              </div>
              <h2 className="mt-2 text-[13px] font-semibold">{created.itemName}</h2>
              <p className="nums mt-1 text-[19px] font-bold leading-tight">
                {formatCents(created.price)}
              </p>
              <p className="mt-2 text-[9.5px] leading-relaxed text-ink-4">
                接下来：进入 48 小时冷静期 → 到期看相似物品与劝阻 → 做最终决定。
              </p>

              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Button
                  variant="primary"
                  onClick={() => void handleStartCooling()}
                  className={cx(starting && "pointer-events-none opacity-60")}
                >
                  <Hourglass size={12} />
                  {starting ? "处理中…" : "进入冷静期 48 小时"}
                </Button>
                <ButtonLink href={`/intents/${created.id}`} variant="ghost">
                  先看详情
                  <ChevronRight size={11} />
                </ButtonLink>
                <ButtonLink href="/intents" variant="ghost">
                  返回列表
                </ButtonLink>
              </div>
            </Card>

            <Card flat>
              <CardHeader title="还没开始计时" />
              <p className="px-4 pb-4 text-[9px] leading-relaxed text-ink-4">
                意图已保存为「待开始」。不进入冷静期也可以，但不会开始 48 小时倒计时；
                之后在列表或详情页随时可以点「进入冷静期」。
              </p>
            </Card>
          </div>

          <div className="flex flex-col gap-3">
            <SimilarList
              status={similarStatus}
              matches={matches}
              error={similarError}
              onRetry={() => void loadSimilar(created.id)}
              title="相似物品对比"
              hint={
                similarStatus === "ready"
                  ? matches.length > 0
                    ? `衣橱里找到 ${matches.length} 件相似物品`
                    : "衣橱里没有相似物品"
                  : undefined
              }
            />

            <Card flat>
              <CardHeader title="怎么读这个列表" />
              <ul className="flex flex-col gap-1.5 px-4 pb-4 text-[9px] leading-relaxed text-ink-4">
                <li>· 相似度 = 名称相似 × 0.8 + 价格接近度 × 0.2，低于 30% 不展示。</li>
                <li>· 「同款不同代」说明你可能已经有这件东西，先看日均成本。</li>
                <li>· 日均成本按「购入价 ÷ 购入至今的天数」计算，可与其他物品横向对比。</li>
                <li>· 比对失败只提示「暂无法比对」，不阻塞创建与后续决策。</li>
              </ul>
            </Card>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="新建购买意图"
        subtitle="先把想买的东西记下来，冷静 48 小时再决定"
        action={
          <Link
            href="/intents"
            className="text-[10px] text-ink-2 underline decoration-dotted underline-offset-2"
          >
            返回意图列表
          </Link>
        }
      />

      {notice ? (
        <p
          className={cx(
            "rounded-sm border px-3 py-2 text-[10px]",
            notice.tone === "ok"
              ? "border-mint-100 bg-mint-50 text-mint-ink"
              : "border-alert-100 bg-alert-50 text-alert-ink",
          )}
        >
          {notice.text}
        </p>
      ) : null}

      <div className="grid items-start gap-3 lg:grid-cols-[1fr_268px]">
        <Card className="p-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5 sm:col-span-2">
              <span className="text-[9.5px] text-ink-3">物品名称</span>
              <input
                value={itemName}
                onChange={(event) => setItemName(event.target.value)}
                placeholder="例如：降噪耳机"
                maxLength={255}
                className={fieldClass(errors.itemName)}
              />
              <span className={cx("text-[9px]", errors.itemName ? "text-alert-ink" : "text-ink-4")}>
                {errors.itemName ?? "必填，最多 255 字"}
              </span>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-[9.5px] text-ink-3">价格（元）</span>
              <input
                value={priceInput}
                onChange={(event) => setPriceInput(event.target.value)}
                inputMode="decimal"
                placeholder="1899.00"
                className={cx(fieldClass(errors.price), "nums text-[15px] font-bold")}
              />
              <span className={cx("text-[9px]", errors.price ? "text-alert-ink" : "text-ink-4")}>
                {errors.price ?? "保存时转整数「分」，必须大于 0"}
              </span>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="flex items-center gap-1 text-[9.5px] text-ink-3">
                <ImageIcon size={10} />
                图片地址（可选）
              </span>
              <input
                value={imageUrl}
                onChange={(event) => setImageUrl(event.target.value)}
                placeholder="https://…"
                className={fieldClass(errors.imageUrl)}
              />
              <span className={cx("text-[9px]", errors.imageUrl ? "text-alert-ink" : "text-ink-4")}>
                {errors.imageUrl ?? "商品图链接，最多 1024 字符"}
              </span>
            </label>

            <label className="flex flex-col gap-1.5 sm:col-span-2">
              <span className="flex items-center gap-1 text-[9.5px] text-ink-3">
                <Link2 size={10} />
                商品链接（可选）
              </span>
              <input
                value={link}
                onChange={(event) => setLink(event.target.value)}
                placeholder="https://…"
                className={fieldClass(errors.link)}
              />
              <span className={cx("text-[9px]", errors.link ? "text-alert-ink" : "text-ink-4")}>
                {errors.link ?? "方便之后回看，最多 1024 字符"}
              </span>
            </label>

            <label className="flex flex-col gap-1.5 sm:col-span-2">
              <span className="text-[9.5px] text-ink-3">想买的理由（可选）</span>
              <textarea
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                rows={3}
                placeholder="为什么想买？现在是否已经有替代品？"
                className={cx(FIELD, "resize-none")}
              />
              <span className={cx("text-[9px]", errors.reason ? "text-alert-ink" : "text-ink-4")}>
                {errors.reason ?? `${reason.length} / 2000 字`}
              </span>
            </label>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line-soft pt-3">
            <Button
              variant="primary"
              onClick={() => void handleSubmit()}
              className={cx(saving && "pointer-events-none opacity-60")}
            >
              <Check size={12} />
              {saving ? "保存中…" : "保存意图"}
            </Button>
            <ButtonLink href="/intents" variant="ghost">
              取消
            </ButtonLink>
            <span className="ml-auto text-[9px] text-ink-4">保存后为「待开始」，需手动进入冷静期</span>
          </div>
        </Card>

        <div className="flex flex-col gap-3">
          <Card className="p-4">
            <h2 className="text-[11px] font-semibold text-ink-2">这笔钱的分量</h2>
            <div className="mt-3 rounded-sm bg-lilac-50 px-3 py-3 text-center">
              <p className="text-[8.5px] tracking-wide text-lilac-ink">如果买下</p>
              <p className="nums mt-0.5 text-[22px] font-bold leading-tight text-lilac-ink">
                {formatCents(priceCents ?? 0)}
              </p>
              <p className="mt-1 text-[9px] text-lilac-ink/80">
                {perDayIfBought === null
                  ? "填价格后按 48 小时折算"
                  : `相当于每天 ${formatCents(perDayIfBought)}`}
              </p>
            </div>
            <p className="mt-2 text-[9px] leading-relaxed text-ink-4">
              折算仅用于对照，不代表物品的日均成本；物品日均成本在「衣橱物品」里按实际穿着天数计算。
            </p>
          </Card>

          <Card>
            <CardHeader title="接下来会发生什么" />
            <ol className="flex flex-col gap-2.5 px-4 pb-4 text-[9.5px]">
              <li className="flex items-start gap-2">
                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-coral-50 text-[8.5px] font-bold text-coral-ink">
                  1
                </span>
                <span>
                  <span className="font-semibold">进入冷静期 48 小时</span>
                  <span className="block text-ink-4">保存后在列表点「进入冷静期」</span>
                </span>
              </li>
              <li className="flex items-start gap-2">
                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-lilac-50 text-[8.5px] font-bold text-lilac-ink">
                  2
                </span>
                <span>
                  <span className="font-semibold">到期看 AI 劝阻</span>
                  <span className="block text-ink-4">人设切换与工时换算，超时会降级为模板文案</span>
                </span>
              </li>
              <li className="flex items-start gap-2">
                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-mint-50 text-[8.5px] font-bold text-mint-ink">
                  3
                </span>
                <span>
                  <span className="font-semibold">做决定</span>
                  <span className="block text-ink-4">买下 / 放弃 / 延期一次，延期后仍需最终决定</span>
                </span>
              </li>
            </ol>
          </Card>

          <Card flat>
            <CardHeader title="为什么是 48 小时" />
            <p className="flex items-start gap-1.5 px-4 pb-4 text-[9px] leading-relaxed text-ink-4">
              <Hourglass size={11} className="mt-0.5 shrink-0 text-coral-ink" />
              冲动消费的峰值通常只持续几小时。隔一晚再决定，多数「想要」会自然降温。
            </p>
            <p className="flex items-start gap-1.5 px-4 pb-4 text-[9px] leading-relaxed text-ink-4">
              <Target size={11} className="mt-0.5 shrink-0 text-lilac-ink" />
              配合「衣橱物品」的日均成本，能直接看到同类物品你每天花了多少钱。
            </p>
            <p className="flex items-start gap-1.5 px-4 pb-4 text-[9px] leading-relaxed text-ink-4">
              <Sparkles size={11} className="mt-0.5 shrink-0 text-mint-ink" />
              <span>
                放弃的意图会计入拦截率与「省下金额」，让克制有正反馈。
              </span>
            </p>
          </Card>
        </div>
      </div>
    </div>
  );
}