"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronLeft, History, ImageOff, ImagePlus, Sparkles, Trash2, X } from "lucide-react";

import { ModuleDisabledCard } from "@/components/module-gate";
import {
  Button,
  ButtonLink,
  Card,
  CardHeader,
  Chip,
  Divider,
  ErrorState,
  FIELD,
  fieldClass,
  PageHeader,
  Skeleton,
  cx,
} from "@/components/ui";
import {
  ApiError,
  deleteWardrobeItem,
  getWardrobeItem,
  resolveAssetUrl,
  uploadWardrobeImage,
  updateWardrobeItem,
} from "@/lib/api/client";
import type { WardrobeItem } from "@/lib/api/types";
import { nameOf, useCategories } from "@/lib/categories";
import { isCategoryActive, selectableCategories } from "@/lib/category-select";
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

type Status = "loading" | "ready" | "error";
type Notice = { tone: "ok" | "err"; text: string } | null;

function dateToIso(date: string): string {
  return `${date}T00:00:00+08:00`;
}

function shortDate(iso: string): string {
  return iso.slice(5, 10);
}

function dateOnly(iso: string | null): string {
  return iso ? iso.slice(0, 10) : "";
}

export function WardrobeDetailView({ id }: { id: string }) {
  const router = useRouter();
  const modules = useModules();
  const categories = useCategories();

  const [status, setStatus] = useState<Status>("loading");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [item, setItem] = useState<WardrobeItem | null>(null);

  const [name, setName] = useState("");
  const [priceInput, setPriceInput] = useState("");
  const [purchasedAt, setPurchasedAt] = useState("");
  const [firstWornAt, setFirstWornAt] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  // 图片：真实上传后由服务端返回地址，保存时随物品一起提交（FE-08）
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [imageHash, setImageHash] = useState<string | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [imageBusy, setImageBusy] = useState(false);
  const [imageError, setImageError] = useState<string | null>(null);
  const imageInputRef = useRef<HTMLInputElement>(null);

  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [showFeedback, setShowFeedback] = useState(true);
  /** localStorage 只在挂载后读，避免 SSR 与首帧水合不一致 */
  const [feedbackClosed, setFeedbackClosed] = useState(false);

  useEffect(() => {
    setFeedbackClosed(isFeedbackDismissed());
  }, []);

  const expenseCategories = useMemo(
    // 归类选择器只列启用分类；物品当前所属分类若已停用，仍保留在选项里（FE-02）
    () => selectableCategories(categories, { type: "EXPENSE", keepIds: [categoryId] }),
    [categories, categoryId],
  );

  const hydrate = useCallback((record: WardrobeItem) => {
    setName(record.name);
    setPriceInput((record.price / 100).toFixed(2));
    setPurchasedAt(dateOnly(record.purchasedAt));
    setFirstWornAt(dateOnly(record.firstWornAt));
    setCategoryId(record.categoryId ?? "");
    setImageUrl(record.imageUrl);
    setImageHash(record.imageHash);
    setImagePreview(null);
    setImageError(null);
    setErrors({});
  }, []);

  useEffect(() => {
    let alive = true;
    setStatus("loading");
    getWardrobeItem(id)
      .then((record) => {
        if (!alive) return;
        setItem(record);
        hydrate(record);
        setStatus("ready");
        setLoadError(null);
      })
      .catch((error: unknown) => {
        if (!alive) return;
        setLoadError(error instanceof ApiError ? error.message : "加载失败");
        setStatus("error");
      });
    return () => {
      alive = false;
    };
  }, [id, hydrate, reloadKey]);

  const priceCents = parseYuanToCents(priceInput);
  const firstWornIso = firstWornAt ? dateToIso(firstWornAt) : null;
  const purchasedIso = purchasedAt ? dateToIso(purchasedAt) : null;
  const preview = previewDailyCost(priceCents ?? 0, firstWornIso);
  const firstWornBeforePurchase =
    Boolean(firstWornAt) &&
    Boolean(purchasedAt) &&
    dateDiffDays(localDate(firstWornIso as string), localDate(purchasedIso as string)) < 0;

  // 反馈文案：总开关（modules.feedback）+ 用户已一键关闭，任一为否则不展示
  const feedbackVisible = feedbackEnabled(modules) && showFeedback && !feedbackClosed;
  const encouragement = useMemo(() => pickEncouragement(Number(id) || 7), [id]);
  /** 展示优先用本地预览（上传中），其次用服务端地址 */
  const shownImage = imagePreview ?? resolveAssetUrl(imageUrl);

  useEffect(() => {
    return () => {
      if (imagePreview) URL.revokeObjectURL(imagePreview);
    };
  }, [imagePreview]);

  const handleImage = useCallback(async (file: File | null) => {
    if (!file) return;
    setImageError(null);
    const problem = validateWardrobeImage(file);
    if (problem) {
      setImageError(problem);
      return;
    }

    setImagePreview(URL.createObjectURL(file));
    setImageBusy(true);
    try {
      const uploaded = await uploadWardrobeImage(file);
      setImageUrl(uploaded.imageUrl);
      setImageHash(uploaded.imageHash);
      setNotice({ tone: "ok", text: "图片已上传，点「保存修改」后生效" });
    } catch (error) {
      setImagePreview(null);
      setImageError(error instanceof ApiError ? error.message : "图片上传失败，请稍后重试");
    } finally {
      setImageBusy(false);
    }
  }, []);

  async function handleSave() {
    if (!item) return;
    const next: Record<string, string> = {};
    if (!name.trim()) next.name = "物品名称不能为空";
    else if (name.trim().length > 255) next.name = "物品名称不能超过 255 字";
    if (!priceInput.trim()) next.price = "请填写购入价格";
    else if (priceCents === null) next.price = "价格需为数字，最多两位小数";
    if (!purchasedAt) next.purchasedAt = "请选择购入日期";
    if (firstWornBeforePurchase) next.firstWornAt = "首次穿着日期不能早于购入日期";
    setErrors(next);
    if (Object.keys(next).length > 0 || priceCents === null) return;

    setSaving(true);
    setNotice(null);
    try {
      const updated = await updateWardrobeItem(item.id, {
        name: name.trim(),
        price: priceCents,
        purchasedAt: purchasedIso as string,
        // 只有真的换过图才提交，避免把已有图片地址覆盖成空
        ...(imageUrl && imageUrl !== item.imageUrl
          ? { imageUrl, imageHash: imageHash ?? undefined }
          : {}),
        // 清空与赋值必须二选一，避免后端「互斥」校验 422
        ...(firstWornIso ? { firstWornAt: firstWornIso } : { clearFirstWorn: true }),
        ...(categoryId ? { categoryId } : { clearCategory: true }),
      });
      setItem(updated);
      hydrate(updated);
      setNotice({ tone: "ok", text: `已保存，日均成本按今天重算为 ${formatCents(updated.dailyCost)}` });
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

  async function handleDelete() {
    if (!item) return;
    setDeleting(true);
    setNotice(null);
    try {
      await deleteWardrobeItem(item.id);
      router.push("/wardrobe");
      router.refresh();
    } catch (error) {
      setNotice({ tone: "err", text: error instanceof ApiError ? error.message : "删除失败" });
      setDeleting(false);
      setConfirmDelete(false);
    }
  }

  if (modules && !isModuleEnabled(modules, "wardrobe")) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="物品详情" subtitle="穿着时间线与日均成本" />
        <ModuleDisabledCard moduleKey="wardrobe" />
      </div>
    );
  }

  if (status === "loading") {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="物品详情" subtitle="加载中…" />
        <div className="grid items-start gap-3 lg:grid-cols-[1fr_252px]">
          <Card className="p-4">
            <Skeleton className="mb-3 h-3 w-24" />
            <div className="grid gap-3 sm:grid-cols-2">
              {[0, 1, 2, 3, 4].map((index) => (
                <Skeleton key={index} className="h-9" />
              ))}
            </div>
            <Skeleton className="mt-4 h-8 w-32" />
          </Card>
          <div className="flex flex-col gap-3">
            <Card className="p-4">
              <Skeleton className="h-[92px] w-full" />
            </Card>
            <Card className="p-4">
              <Skeleton className="h-24 w-full" />
            </Card>
          </div>
        </div>
      </div>
    );
  }

  if (status === "error" || !item) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="物品详情" subtitle="无法打开这件物品" />
        <Card>
          <ErrorState
            title="物品不存在或已移入回收"
            description={`${loadError ?? "记录不存在"}　它可能已经被移出衣橱，也可能是链接里的编号不正确。`}
            onRetry={() => setReloadKey((key) => key + 1)}
            extra={
              <ButtonLink href="/wardrobe" variant="ghost">
                <ChevronLeft size={11} />
                返回衣橱
              </ButtonLink>
            }
          />
        </Card>
      </div>
    );
  }

  const categoryName = nameOf(categories, item.categoryId);
  const timeline = item.wornTimeline ?? [];
  const firstWornMissing = !item.firstWornAt;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title={item.name}
        subtitle={`${categoryName ?? "未分类"} · 购入 ${shortDate(item.purchasedAt)} · 日均成本 ${formatCents(item.dailyCost)}`}
        action={
          <ButtonLink href="/wardrobe" variant="ghost">
            <ChevronLeft size={11} />
            返回衣橱
          </ButtonLink>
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

      <div className="grid items-start gap-3 lg:grid-cols-[1fr_252px]">
        <Card className="p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[12px] font-semibold">编辑物品</h2>
            <div className="flex items-center gap-1.5">
          <Chip tone="lilac">衣橱</Chip>
              {item.firstWornAt ? <Chip tone="mint">已穿 {item.daysSince} 天</Chip> : <Chip tone="warn">首穿未填</Chip>}
            </div>
          </div>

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
                {errors.price ?? (priceCents === 0 ? "价格为 0：允许保存，日均成本显示 ¥0.00" : "最多两位小数")}
              </span>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-[9.5px] text-ink-3">分类</span>
              <select
                value={categoryId}
                onChange={(event) => setCategoryId(event.target.value)}
                className={fieldClass(errors.categoryId)}
              >
                <option value="">不分类</option>
                {expenseCategories.map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                    {isCategoryActive(category) ? "" : "（已停用）"}
                  </option>
                ))}
              </select>
              <span className={cx("text-[9px]", errors.categoryId ? "text-alert-ink" : "text-ink-4")}>
                {errors.categoryId ?? "只列出支出分类"}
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
          </div>

          <div className="mt-4 border-t border-line-soft pt-3">
            <p className="mb-2 text-[9.5px] text-ink-3">物品图片</p>
            <div className="flex flex-wrap items-start gap-3">
              <button
                type="button"
                onClick={() => imageInputRef.current?.click()}
                className="press relative h-[86px] w-[86px] shrink-0 overflow-hidden rounded-sm border border-dashed border-line bg-canvas text-ink-4 hover:bg-sunken"
                aria-label={shownImage ? "更换物品图片" : "选择物品图片"}
              >
                {shownImage ? (
                  <img src={shownImage} alt="物品图片" className="h-full w-full object-cover" />
                ) : (
                  <span className="flex h-full w-full flex-col items-center justify-center gap-1">
                    <ImagePlus size={16} />
                    <span className="text-[9px]">选择图片</span>
                  </span>
                )}
              </button>
              <input
                ref={imageInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={(event) => void handleImage(event.target.files?.[0] ?? null)}
              />

              <div className="min-w-0 flex-1 text-[9.5px] leading-relaxed">
                {imageError ? (
                  <p className="text-alert-ink">{imageError}</p>
                ) : imageBusy ? (
                  <p className="text-ink-4">正在上传图片…</p>
                ) : (
                  <p className="text-ink-4">
                    支持 jpg / png / webp，单张不超过 5MB。点图片可更换，保存修改后生效；同一张图不会重复占用空间。
                  </p>
                )}
              </div>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              onClick={() => void handleSave()}
              className={cx((saving || imageBusy) && "pointer-events-none opacity-60")}
            >
              <Check size={12} />
              {saving ? "保存中…" : imageBusy ? "等图片上传…" : "保存修改"}
            </Button>
            <Button
              variant="ghost"
              onClick={() => hydrate(item)}
              className={cx(saving && "pointer-events-none opacity-60")}
            >
              撤销修改
            </Button>

            <span className="ml-auto">
              {confirmDelete ? (
                <span className="flex items-center gap-1.5">
                  <span className="text-[9.5px] text-alert-ink">确认移出衣橱？</span>
                  <Button
                    variant="tiny"
                    onClick={() => void handleDelete()}
                    className={cx(deleting && "pointer-events-none opacity-50")}
                  >
                    {deleting ? "处理中…" : "确认"}
                  </Button>
                  <Button variant="tiny" onClick={() => setConfirmDelete(false)}>
                    取消
                  </Button>
                </span>
              ) : (
                <Button variant="tiny" onClick={() => setConfirmDelete(true)}>
                  <Trash2 size={11} />
                  移出衣橱
                </Button>
              )}
            </span>
          </div>
        </Card>

        <div className="flex flex-col gap-3">
          <Card className="overflow-hidden">
            <div className="relative aspect-[4/3] w-full bg-sunken">
              {shownImage ? (
                <img src={shownImage} alt={item.name} className="h-full w-full object-cover" />
              ) : (
                <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 text-ink-4">
                  <ImageOff size={20} strokeWidth={1.5} />
                  <span className="text-[9px]">还没有图片</span>
                </div>
              )}
            </div>
          </Card>

          <Card className="p-4">
            <h2 className="text-[11px] font-semibold text-ink-2">日均成本</h2>
            <div className="mt-2 rounded-sm bg-mint-50 px-3 py-3 text-center">
              <p className="text-[8.5px] tracking-wide text-mint-ink">今天的日均成本</p>
              <p className="nums mt-0.5 text-[22px] font-bold leading-tight text-mint-ink">
                {formatCents(item.dailyCost)}
              </p>
              <p className="mt-1 text-[9px] text-mint-ink/80">
                {formatCents(item.price)} ÷ {item.daysSince} 天
              </p>
            </div>

            <dl className="mt-3 flex flex-col gap-1.5 text-[9.5px]">
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">已穿天数</dt>
                <dd className="nums font-semibold">
                  {item.daysSince} 天
                  {firstWornMissing ? <span className="ml-1 text-ink-4">（兜底）</span> : null}
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">购入价</dt>
                <dd className="nums font-semibold">{formatCents(item.price)}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">购入日期</dt>
                <dd className="nums">{shortDate(item.purchasedAt)}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">首穿日期</dt>
                <dd className="nums">{item.firstWornAt ? shortDate(item.firstWornAt) : "未填写"}</dd>
              </div>
            </dl>

            {feedbackVisible ? (
              <div className="mt-3 flex items-start gap-1.5 border-t border-line-soft pt-2.5">
                <Sparkles size={11} className="mt-0.5 shrink-0 text-mint-ink" />
                <p className="min-w-0 flex-1 text-[9px] leading-relaxed text-ink-3">
                  {firstWornMissing
                    ? "还没填首穿日期，日均成本先按 1 天算；穿上后填上日期，数字会立刻降下来。"
                    : encouragement}
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setShowFeedback(false);
                    setFeedbackClosed(true);
                    dismissFeedback();
                  }}
                  className="shrink-0 text-ink-4 hover:text-ink-2"
                  aria-label="关闭反馈文案"
                  title="关闭后不再提示"
                >
                  <X size={10} />
                </button>
              </div>
            ) : null}
          </Card>

          <Card>
            <CardHeader title="穿着时间线" hint={`${timeline.length} 个节点`} />
            <div className="px-4 pb-4">
              <Divider className="mb-3" />
              {timeline.length === 0 ? (
                <p className="py-3 text-center text-[9.5px] text-ink-4">还没有时间线节点。</p>
              ) : (
                <ol className="relative flex flex-col gap-3 border-l border-line-soft pl-3.5">
                  {timeline.map((event, index) => (
                    <li key={`${event.label}-${event.at}`} className="relative">
                      <span
                        className={cx(
                          "absolute -left-[18.5px] top-1 h-2 w-2 rounded-full border",
                          index === timeline.length - 1
                            ? "border-mint bg-mint"
                            : "border-line bg-surface",
                        )}
                      />
                      <p className="text-[10px] font-semibold">{event.label}</p>
                      <p className="nums mt-0.5 text-[9px] text-ink-4">
                        {event.at.slice(0, 10)}
                        {event.label === "购入" ? ` · ${formatCents(item.price)}` : ""}
                      </p>
                    </li>
                  ))}
                  {firstWornMissing ? (
                    <li className="relative">
                      <span className="absolute -left-[18.5px] top-1 h-2 w-2 rounded-full border border-dashed border-line bg-canvas" />
                      <p className="text-[10px] font-semibold text-ink-4">首次穿着待填写</p>
                      <p className="mt-0.5 text-[9px] text-ink-4">补上日期后日均成本会更真实</p>
                    </li>
                  ) : null}
                </ol>
              )}

              <p className="mt-3 flex items-start gap-1.5 text-[9px] leading-relaxed text-ink-4">
                <History size={10} className="mt-0.5 shrink-0" />
                时间线按事件时间升序；穿着次数记录将在后续版本扩展。
              </p>
            </div>
          </Card>

          <Card flat>
            <CardHeader title="数据说明" />
            <ul className="flex flex-col gap-1.5 px-4 pb-4 text-[9.5px] leading-relaxed text-ink-4">
              <li>· 价格按购入价记录，日均成本自动换算。</li>
              <li>· 日均成本 = 购入价 ÷ max(1, 已穿天数)，随日期每天重算。</li>
              <li>· 删除只是移出衣橱，记录不会被永久抹掉。</li>
              {item.imageHash ? (
                <li>· 图片：已记录，可在建档页重新上传。</li>
              ) : (
                <li>· 未关联图片。</li>
              )}
              <li>
                ·{" "}
                <Link href="/wardrobe" className="underline decoration-dotted underline-offset-2">
                  回到衣橱
                </Link>
                {" "}看全部物品。
              </li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}
