"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, ImagePlus, Info, ShieldCheck, Sparkles, X } from "lucide-react";

import { ModuleDisabledCard } from "@/components/module-gate";
import {
  Button,
  ButtonLink,
  Card,
  CardHeader,
  Chip,
  FIELD,
  fieldClass,
  PageHeader,
  cx,
} from "@/components/ui";
import {
  ApiError,
  createWardrobeItem,
  listWardrobeItems,
  uploadWardrobeImage,
} from "@/lib/api/client";
import type { CategoryWithCount, WardrobeItem } from "@/lib/api/types";
import { useCategories } from "@/lib/categories";
import { selectableCategories } from "@/lib/category-select";
import { todayISO } from "@/lib/clock";
import { dismissFeedback, feedbackEnabled, isFeedbackDismissed } from "@/lib/feedback";
import { formatCents, parseYuanToCents } from "@/lib/format";
import { isModuleEnabled, useModules } from "@/lib/modules";
import {
  dateDiffDays,
  localDate,
  pickEncouragement,
  previewDailyCost,
  validateWardrobeImage,
} from "@/lib/wardrobe";

type Notice = { tone: "ok" | "err"; text: string } | null;

/** 浏览器本地 SHA-256：上传前就能给出「这张图已经有过了」的提示（FE-08 第 4 条） */
async function sha256Hex(file: File): Promise<string> {
  if (!globalThis.crypto?.subtle) {
    throw new Error("无法读取这张图片");
  }
  const buffer = await file.arrayBuffer();
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest))
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

/** 日期输入 → 带时区的 ISO（与后端 APP_TIMEZONE=Asia/Shanghai 一致） */
function dateToIso(date: string): string {
  return `${date}T00:00:00+08:00`;
}

function shortDate(iso: string): string {
  return iso.slice(5, 10);
}

export function WardrobeCreateView() {
  const router = useRouter();
  const modules = useModules();
  const categories = useCategories();

  const expenseCategories = useMemo<CategoryWithCount[]>(
    // 建档归类只列启用分类（FE-02）
    () => selectableCategories(categories, { type: "EXPENSE" }),
    [categories],
  );

  const today = useMemo(() => todayISO(), []);
  const [name, setName] = useState("");
  const [priceInput, setPriceInput] = useState("");
  const [purchasedAt, setPurchasedAt] = useState(today);
  const [firstWornAt, setFirstWornAt] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<Notice>(null);
  const [saving, setSaving] = useState(false);

  const [imageHash, setImageHash] = useState<string | null>(null);
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [imageHashBusy, setImageHashBusy] = useState(false);
  const [imageError, setImageError] = useState<string | null>(null);
  const [imageMessage, setImageMessage] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [duplicateOf, setDuplicateOf] = useState<WardrobeItem | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const uploadSeqRef = useRef(0);

  const [encouragement, setEncouragement] = useState(() => pickEncouragement());
  const [showEncouragement, setShowEncouragement] = useState(true);
  /** localStorage 只在挂载后读，避免 SSR 与首帧水合不一致 */
  const [feedbackClosed, setFeedbackClosed] = useState(false);

  useEffect(() => {
    setFeedbackClosed(isFeedbackDismissed());
  }, []);

  const feedbackAllowed = feedbackEnabled(modules) && !feedbackClosed && showEncouragement;

  /** 已有物品的图片哈希：用于「复用已有存储」提示，一次拉全量（个人账本量级） */
  const [existing, setExisting] = useState<WardrobeItem[]>([]);

  useEffect(() => {
    let alive = true;
    listWardrobeItems({ pageSize: 100 })
      .then((page) => {
        if (alive) setExisting(page.items);
      })
      .catch(() => {
        /* 拿不到历史物品不影响建档，最多少一次去重提示 */
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const priceCents = parseYuanToCents(priceInput);
  const firstWornIso = firstWornAt ? dateToIso(firstWornAt) : null;
  const purchasedIso = purchasedAt ? dateToIso(purchasedAt) : null;

  // 实时预览与列表接口同一口径：首穿留空 / 未来日期均按 1 天兜底
  const preview = previewDailyCost(priceCents ?? 0, firstWornIso, today);
  const priceIsZero = priceCents === 0;
  const firstWornBeforePurchase =
    Boolean(firstWornAt) &&
    Boolean(purchasedAt) &&
    dateDiffDays(localDate(firstWornIso as string), localDate(purchasedIso as string)) < 0;

  const handleImage = useCallback(
    async (file: File | null) => {
      const seq = ++uploadSeqRef.current;
      setPreviewUrl(null);
      setImageHash(null);
      setImageUrl(null);
      setDuplicateOf(null);
      setImageMessage(null);
      setImageError(null);
      if (!file) return;

      const problem = validateWardrobeImage(file);
      if (problem) {
        setImageError(problem);
        return;
      }

      setPreviewUrl(URL.createObjectURL(file));
      setImageHashBusy(true);
      try {
        // 先算本地哈希：上传还没完成就能提示「这张图和某件物品一样」
        const hash = await sha256Hex(file);
        if (seq !== uploadSeqRef.current) return;
        setImageHash(hash);
        const matched = existing.find((item) => item.imageHash === hash) ?? null;
        setDuplicateOf(matched);
        setImageMessage(
          matched
            ? `这张图和「${matched.name}」一样，上传后会自动复用，不重复占用空间`
            : "图片已就绪，正在上传…",
        );

        // 真正把图片交给服务端，拿到可访问地址后随物品一起保存
        const uploaded = await uploadWardrobeImage(file);
        if (seq !== uploadSeqRef.current) return;
        setImageUrl(uploaded.imageUrl);
        setImageHash(uploaded.imageHash);
        const matchedByServer =
          existing.find((item) => item.imageHash === uploaded.imageHash) ?? null;
        setDuplicateOf(matchedByServer);
        setImageMessage(
          matchedByServer
            ? `这张图和「${matchedByServer.name}」一样，保存时会自动复用，不重复占用空间`
            : "图片已上传，保存时随物品一起记录",
        );
      } catch (err) {
        if (seq !== uploadSeqRef.current) return;
        // 上传失败不阻塞建档：清掉地址，保留本地预览，用户可换一张或重试
        setImageUrl(null);
        setImageHash(null);
        setDuplicateOf(null);
        setImageMessage(null);
        setImageError(
          err instanceof ApiError
            ? `图片上传失败：${err.message}`
            : "图片上传失败，可以换一张或稍后重试；不带图片也能保存",
        );
      } finally {
        if (seq === uploadSeqRef.current) setImageHashBusy(false);
      }
    },
    [existing],
  );

  function validate(): boolean {
    const next: Record<string, string> = {};
    if (!name.trim()) next.name = "物品名称不能为空";
    else if (name.trim().length > 255) next.name = "物品名称不能超过 255 字";

    if (!priceInput.trim()) next.price = "请填写购入价格";
    else if (priceCents === null) next.price = "价格需为数字，最多两位小数（如 1299 或 1299.90）";

    if (!purchasedAt) next.purchasedAt = "请选择购入日期";
    if (firstWornBeforePurchase) next.firstWornAt = "首次穿着日期不能早于购入日期";

    setErrors(next);
    return Object.keys(next).length === 0 && priceCents !== null;
  }

  async function handleSubmit() {
    setNotice(null);
    if (!validate() || priceCents === null) return;

    setSaving(true);
    try {
      const created = await createWardrobeItem({
        name: name.trim(),
        price: priceCents,
        purchasedAt: purchasedIso as string,
        categoryId: categoryId || null,
        firstWornAt: firstWornIso,
        imageHash,
        imageUrl,
      });
      // 回到列表并带 ?saved=<id>：列表页展示「日均成本 + 鼓励语」并可一键关闭（§F9 第 5 步）
      router.push(`/wardrobe?saved=${created.id}`);
      router.refresh();
    } catch (err) {
      if (err instanceof ApiError) {
        const mapped: Record<string, string> = {};
        for (const fieldError of err.fieldErrors) {
          mapped[fieldError.field.replace(/^body\./, "")] = fieldError.reason;
        }
        if (Object.keys(mapped).length > 0) setErrors(mapped);
        const imageError = err.fieldErrors.find((fieldError) => {
          const field = fieldError.field.replace(/^body\./, "");
          return field === "imageUrl" || field === "imageHash" || field === "image";
        });
        if (imageError) setImageMessage(imageError.reason);
        setNotice({ tone: "err", text: err.message });
      } else {
        setNotice({ tone: "err", text: "保存失败，请稍后重试" });
      }
      setSaving(false);
    }
  }

  if (modules && !isModuleEnabled(modules, "wardrobe")) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="物品建档" subtitle="记下买回来的东西，随时看日均成本" />
        <ModuleDisabledCard moduleKey="wardrobe" />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="物品建档"
        subtitle="录入名称、价格与日期 · 图片上传后由服务端校验并按哈希去重"
        action={
          <Link
            href="/wardrobe"
            className="text-[10px] text-ink-2 underline decoration-dotted underline-offset-2"
          >
            返回衣橱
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
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={255}
                className={fieldClass(errors.name)}
              />
              <span className={cx("text-[9px]", errors.name ? "text-alert-ink" : "text-ink-4")}>
                {errors.name ?? "必填，最多 255 字"}
              </span>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-[9.5px] text-ink-3">购入价格（元）</span>
              <input
                value={priceInput}
                onChange={(event) => setPriceInput(event.target.value)}
                inputMode="decimal"
                className={cx(fieldClass(errors.price), "nums text-[15px] font-bold")}
              />
              <span className={cx("text-[9px]", errors.price ? "text-alert-ink" : "text-ink-4")}>
                {errors.price ?? (priceIsZero ? "价格为 0：允许保存，日均成本会显示 ¥0.00" : "最多两位小数")}
              </span>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-[9.5px] text-ink-3">购入日期</span>
              <input
                type="date"
                value={purchasedAt}
                onChange={(event) => setPurchasedAt(event.target.value)}
                className={fieldClass(errors.purchasedAt)}
              />
              <span className={cx("text-[9px]", errors.purchasedAt ? "text-alert-ink" : "text-ink-4")}>
                {errors.purchasedAt ?? "必填"}
              </span>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-[9.5px] text-ink-3">首次穿着日期（可留空）</span>
              <input
                type="date"
                value={firstWornAt}
                onChange={(event) => setFirstWornAt(event.target.value)}
                className={fieldClass(errors.firstWornAt)}
              />
              <span className={cx("text-[9px]", errors.firstWornAt ? "text-alert-ink" : "text-ink-4")}>
                {errors.firstWornAt ?? "留空按 max(1, 天数) 兜底，页面不报错"}
              </span>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-[9.5px] text-ink-3">分类（可留空）</span>
              <select
                value={categoryId}
                onChange={(event) => setCategoryId(event.target.value)}
                className={fieldClass(errors.categoryId)}
              >
                <option value="">不分类</option>
                {expenseCategories.map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                  </option>
                ))}
              </select>
              <span className={cx("text-[9px]", errors.categoryId ? "text-alert-ink" : "text-ink-4")}>
                {errors.categoryId ?? "只列出支出分类"}
              </span>
            </label>
          </div>

          <div className="mt-4 border-t border-line-soft pt-3">
            <p className="mb-2 text-[9.5px] text-ink-3">物品图片（可选）</p>
            <div className="flex flex-wrap items-start gap-3">
              <label className="press flex h-[86px] w-[86px] cursor-pointer flex-col items-center justify-center gap-1 rounded-sm border border-dashed border-line bg-canvas text-ink-4 hover:bg-sunken">
                <ImagePlus size={16} />
                <span className="text-[9px]">选择图片</span>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(event) => void handleImage(event.target.files?.[0] ?? null)}
                />
              </label>

              {previewUrl ? (
                <div className="relative">
                  <img
                    src={previewUrl}
                    alt="物品预览"
                    className="h-[86px] w-[86px] rounded-sm border border-line object-cover"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      void handleImage(null);
                      if (fileInputRef.current) fileInputRef.current.value = "";
                    }}
                    className="press absolute -right-1.5 -top-1.5 flex h-4 w-4 items-center justify-center rounded-full border border-line bg-surface text-ink-3"
                    aria-label="移除图片"
                  >
                    <X size={9} />
                  </button>
                </div>
              ) : null}

              <div className="min-w-0 flex-1 text-[9.5px] leading-relaxed">
                {imageError ? (
                  <p className="text-alert-ink">{imageError}</p>
                ) : imageHashBusy ? (
                  <p className="text-ink-4">正在上传并校验图片…</p>
                ) : imageMessage ? (
                  <p className={duplicateOf ? "text-warn-ink" : "text-ink-4"}>{imageMessage}</p>
                ) : (
                  <p className="text-ink-4">
                    支持 jpg / png / webp，单张不超过 5MB。图片上传到服务端后按内容哈希去重存储。
                  </p>
                )}
                {imageHash ? (
                  <p className="mt-1 break-all font-mono text-[8.5px] text-ink-4">
                    sha256:{imageHash.slice(0, 16)}…
                  </p>
                ) : null}
              </div>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line-soft pt-3">
            <Button
              variant="primary"
              onClick={() => void handleSubmit()}
              className={cx((saving || imageHashBusy) && "pointer-events-none opacity-60")}
            >
              <Check size={12} />
              {saving ? "保存中…" : imageHashBusy ? "等图片上传…" : "保存并返回衣橱"}
            </Button>
            <ButtonLink href="/wardrobe" variant="ghost">
              取消
            </ButtonLink>
            <span className="ml-auto text-[9px] text-ink-4">保存后按当天重算日均成本</span>
          </div>
        </Card>

        <div className="flex flex-col gap-3">
          <Card className="p-4">
            <h2 className="text-[11px] font-semibold text-ink-2">建档预览</h2>
            <div className="mt-3 rounded-sm bg-mint-50 px-3 py-3 text-center">
              <p className="text-[8.5px] tracking-wide text-mint-ink">日均成本</p>
              <p className="nums mt-0.5 text-[22px] font-bold leading-tight text-mint-ink">
                {formatCents(preview.dailyCost)}
              </p>
              <p className="mt-1 text-[9px] text-mint-ink/80">
                购入价 {formatCents(priceCents ?? 0)} ÷ {preview.daysSince} 天
              </p>
            </div>

            <dl className="mt-3 flex flex-col gap-1.5 text-[9.5px]">
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">已穿天数</dt>
                <dd className="nums font-semibold">
                  {preview.daysSince} 天
                  {!firstWornAt ? <span className="ml-1 text-ink-4">（兜底）</span> : null}
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">购入日期</dt>
                <dd className="nums">{purchasedAt ? shortDate(purchasedIso as string) : "—"}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">首穿日期</dt>
                <dd className="nums">{firstWornAt ? shortDate(firstWornIso as string) : "未填写"}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">图片</dt>
                <dd>
                  {imageHashBusy
                    ? "上传中…"
                    : imageUrl
                      ? duplicateOf
                        ? "复用已有图片"
                        : "已上传"
                      : "未上传"}
                </dd>
              </div>
            </dl>

            {priceIsZero ? (
              <p className="mt-3 flex items-start gap-1.5 rounded-sm border border-warn-100 bg-warn-50 px-2 py-1.5 text-[9px] leading-relaxed text-warn-ink">
                <Info size={10} className="mt-0.5 shrink-0" />
                价格为 0 时仍可保存，日均成本会显示 ¥0.00，之后可在详情页补价格。
              </p>
            ) : null}
          </Card>

          {feedbackAllowed ? (
            <Card flat className="relative px-4 py-3">
              <button
                type="button"
                onClick={() => {
                  setShowEncouragement(false);
                  dismissFeedback();
                }}
                className="absolute right-2 top-2 text-ink-4 hover:text-ink-2"
                aria-label="关闭鼓励文案"
                title="关闭后不再提示"
              >
                <X size={11} />
              </button>
              <p className="flex items-start gap-1.5 pr-4 text-[9.5px] leading-relaxed text-ink-3">
                <Sparkles size={11} className="mt-0.5 shrink-0 text-mint-ink" />
                {encouragement}
              </p>
              <button
                type="button"
                onClick={() => setEncouragement(pickEncouragement(Date.now() + 1))}
                className="mt-1.5 text-[9px] text-ink-4 underline decoration-dotted underline-offset-2"
              >
                换一句
              </button>
            </Card>
          ) : null}

          <Card>
            <CardHeader title="图片去重" />
            <p className="flex items-start gap-1.5 px-4 pb-3 text-[9px] leading-relaxed text-ink-4">
              <ShieldCheck size={11} className="mt-0.5 shrink-0 text-mint-ink" />
              图片由服务端校验真实格式并计算 SHA-256，相同内容只存储一份；预览仅用于当前页面上传前查看。
            </p>
            <p className="px-4 pb-4 text-[9px] leading-relaxed text-ink-4">
              <Chip tone="lilac">可关闭</Chip>
              <span className="ml-1.5 align-middle">关闭衣橱模块后，这一页会整块隐藏，不影响记账。</span>
            </p>
          </Card>
        </div>
      </div>
    </div>
  );
}
