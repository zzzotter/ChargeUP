"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowDownWideNarrow,
  ChevronLeft,
  ChevronRight,
  ImageOff,
  Plus,
  Search,
  Sparkles,
} from "lucide-react";

import { FeedbackBanner } from "@/components/wardrobe/feedback-banner";
import { ModuleDisabledCard } from "@/components/module-gate";
import {
  Button,
  ButtonLink,
  Card,
  CardHeader,
  Chip,
  EmptyState,
  ErrorState,
  FIELD,
  PageHeader,
  Skeleton,
  cx,
} from "@/components/ui";
import { ApiError, getWardrobeItem, listWardrobeItems, resolveAssetUrl } from "@/lib/api/client";
import type { WardrobeItem } from "@/lib/api/types";
import { nameOf, useCategories } from "@/lib/categories";
import { dismissFeedback, feedbackEnabled, isFeedbackDismissed } from "@/lib/feedback";
import { formatCents } from "@/lib/format";
import { isModuleEnabled, useModules } from "@/lib/modules";
import { pickEncouragement } from "@/lib/wardrobe";

type Status = "loading" | "ready" | "error";

const PAGE_SIZE = 12;

/** §7.2：sort=purchasedAt|dailyCost|category，`-` 前缀表示降序 */
const SORTS = [
  { value: "-purchasedAt", label: "购入时间" },
  { value: "-dailyCost", label: "日均成本" },
  { value: "category", label: "分类" },
] as const;

/** ISO 时间 → "10-12" */
function shortDate(iso: string): string {
  return iso.slice(5, 10);
}

export function WardrobeView() {
  const modules = useModules();
  const categories = useCategories();
  const router = useRouter();
  const searchParams = useSearchParams();
  const savedId = searchParams.get("saved");

  const [status, setStatus] = useState<Status>("loading");
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<WardrobeItem[]>([]);
  const [topItems, setTopItems] = useState<WardrobeItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);

  const [sort, setSort] = useState<string>("-purchasedAt");
  const [keywordInput, setKeywordInput] = useState("");
  const [keyword, setKeyword] = useState("");

  /** 建档/编辑保存后带 ?saved=<id> 回到列表：展示「日均成本 + 鼓励语」，可一键关闭 */
  const [feedbackItem, setFeedbackItem] = useState<WardrobeItem | null>(null);
  const [feedbackVisible, setFeedbackVisible] = useState(true);

  const load = useCallback(async () => {
    setStatus("loading");
    try {
      // 网格按当前排序分页取；洞察 Top3 另取一次「日均成本降序」的前 3 条，
      // 这样 Top3 覆盖全部物品，而不是只统计当前页。
      const [grid, top] = await Promise.all([
        listWardrobeItems({ sort, q: keyword, page, pageSize: PAGE_SIZE }),
        listWardrobeItems({ sort: "-dailyCost", q: keyword, pageSize: 3 }),
      ]);
      setItems(grid.items);
      setTotal(grid.total);
      setTopItems(top.items);
      setStatus("ready");
      setError(null);
    } catch (err) {
      setStatus("error");
      setError(err instanceof ApiError ? err.message : "加载失败");
    }
  }, [sort, keyword, page]);

  useEffect(() => {
    if (!isModuleEnabled(modules, "wardrobe")) return;
    void load();
  }, [load, modules]);

  // 只在「模块开启 + 用户没关过反馈」时取一次刚保存的物品
  useEffect(() => {
    if (!savedId || !feedbackEnabled(modules) || isFeedbackDismissed()) return;
    let alive = true;
    getWardrobeItem(savedId)
      .then((item) => {
        if (alive) setFeedbackItem(item);
      })
      .catch(() => {
        /* 反馈不是主流程：取不到就不展示 */
      });
    return () => {
      alive = false;
    };
  }, [savedId, modules]);

  function closeFeedback() {
    setFeedbackItem(null);
    setFeedbackVisible(false);
    dismissFeedback();
    router.replace("/wardrobe");
  }

  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const isEmpty = status === "ready" && items.length === 0;

  const stats = useMemo(() => {
    const invested = items.reduce((sum, item) => sum + item.price, 0);
    const worn = items.reduce((sum, item) => sum + item.daysSince, 0);
    return { invested, worn };
  }, [items]);

  if (modules && !isModuleEnabled(modules, "wardrobe")) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="衣橱物品" subtitle="买回来的东西，每天到底花多少钱" />
        <ModuleDisabledCard moduleKey="wardrobe" />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="衣橱物品"
        subtitle="买回来的东西，每天到底花多少钱"
        action={
          <ButtonLink href="/wardrobe/new">
            <Plus size={12} />
            建档
          </ButtonLink>
        }
      />

      {feedbackItem && feedbackVisible ? (
        <FeedbackBanner
          itemName={feedbackItem.name}
          dailyCost={feedbackItem.dailyCost}
          daysSince={feedbackItem.daysSince}
          text={
            feedbackItem.firstWornAt
              ? pickEncouragement(Number(feedbackItem.id) || 3)
              : "首穿日期还空着，先按 1 天算；补上日期后日均成本会更真实。"
          }
          onDismiss={closeFeedback}
        />
      ) : null}

      <div className="grid items-start gap-3 lg:grid-cols-[1fr_252px]">
        <div className="flex min-w-0 flex-col gap-3">
          <Card className="p-3">
            <div className="flex flex-wrap items-center gap-2">
              <form
                className="flex min-w-0 flex-1 items-center gap-1.5"
                onSubmit={(event) => {
                  event.preventDefault();
                  setPage(1);
                  setKeyword(keywordInput);
                }}
              >
                <label className="relative min-w-0 flex-1">
                  <Search
                    size={12}
                    className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-4"
                  />
                  <input
                    value={keywordInput}
                    onChange={(event) => setKeywordInput(event.target.value)}
                    placeholder="按物品名称搜索"
                    className={cx(FIELD, "pl-7")}
                  />
                </label>
                <Button variant="ghost" type="submit">
                  搜索
                </Button>
                {keyword ? (
                  <Button
                    variant="tiny"
                    onClick={() => {
                      setKeyword("");
                      setKeywordInput("");
                      setPage(1);
                    }}
                  >
                    清除
                  </Button>
                ) : null}
              </form>

              <label className="flex items-center gap-1.5">
                <ArrowDownWideNarrow size={12} className="text-ink-4" />
                <select
                  value={sort}
                  onChange={(event) => {
                    setSort(event.target.value);
                    setPage(1);
                  }}
                  className={cx(FIELD, "w-auto py-1.5")}
                >
                  {SORTS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </Card>

          {status === "error" ? (
            <Card>
              <ErrorState title="衣橱加载失败" description={error} onRetry={() => void load()} />
            </Card>
          ) : null}

          {status === "loading" ? (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {Array.from({ length: 6 }).map((_, index) => (
                <Card key={index} className="overflow-hidden">
                  <Skeleton className="aspect-[4/3] w-full rounded-none" />
                  <div className="p-3">
                    <Skeleton className="h-3 w-24" />
                    <Skeleton className="mt-1.5 h-2 w-16" />
                    <Skeleton className="mt-3 h-2 w-full" />
                  </div>
                </Card>
              ))}
            </div>
          ) : null}

          {isEmpty ? (
            <Card>
              <EmptyState
                title="还没有建档的物品"
                description="记下第一件物品，就能看到它每天花你多少钱；首穿日期可以留空，会按 1 天兜底。"
                action={
                  <ButtonLink href="/wardrobe/new">
                    <Plus size={12} />
                    记录第一件物品
                  </ButtonLink>
                }
              />
            </Card>
          ) : null}

          {status === "ready" && items.length > 0 ? (
            <>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {items.map((item) => (
                  <WardrobeCard key={item.id} item={item} categories={categories} />
                ))}
              </div>

              {lastPage > 1 ? (
                <div className="flex items-center justify-between rounded-md border border-line bg-surface px-3 py-2 text-[10px] text-ink-3">
                  <span>
                    第 {page} / {lastPage} 页 · 共 {total} 件
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Button
                      variant="tiny"
                      onClick={() => setPage((value) => Math.max(1, value - 1))}
                      className={cx(page <= 1 && "pointer-events-none opacity-40")}
                    >
                      <ChevronLeft size={11} />
                      上一页
                    </Button>
                    <Button
                      variant="tiny"
                      onClick={() => setPage((value) => Math.min(lastPage, value + 1))}
                      className={cx(page >= lastPage && "pointer-events-none opacity-40")}
                    >
                      下一页
                      <ChevronRight size={11} />
                    </Button>
                  </div>
                </div>
              ) : null}
            </>
          ) : null}
        </div>

        <div className="flex flex-col gap-3">
          <Card>
            <CardHeader title="日均成本 Top3" hint="全部物品" />
            <div className="px-4 pb-4">
              {topItems.length === 0 ? (
                <p className="py-4 text-center text-[10px] text-ink-4">建档后这里会挑出最「烧钱」的三件。</p>
              ) : (
                <ol className="flex flex-col gap-2">
                  {topItems.map((item, index) => {
                    const max = Math.max(1, topItems[0]?.dailyCost ?? 1);
                    return (
                      <li key={item.id} className="flex flex-col gap-1">
                        <div className="flex items-baseline justify-between gap-2">
                          <span className="flex min-w-0 items-baseline gap-1.5">
                            <span className="nums text-[10px] font-bold text-ink-4">{index + 1}</span>
                            <span className="truncate text-[10.5px] font-semibold">{item.name}</span>
                          </span>
                          <span className="nums shrink-0 text-[10.5px] font-semibold text-mint-ink">
                            {formatCents(item.dailyCost)}
                          </span>
                        </div>
                        <div className="h-1.5 rounded-pill bg-sunken">
                          <div
                            className="h-full rounded-pill bg-mint"
                            style={{ width: `${Math.max(6, (item.dailyCost / max) * 100)}%` }}
                          />
                        </div>
                      </li>
                    );
                  })}
                </ol>
              )}
            </div>
          </Card>

          <Card flat>
            <CardHeader title="本页概览" />
            <dl className="flex flex-col gap-1.5 px-4 pb-4 text-[9.5px]">
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">本页物品</dt>
                <dd className="nums font-semibold">{items.length} 件</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">本页购入总额</dt>
                <dd className="nums font-semibold">{formatCents(stats.invested)}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-4">累计已穿</dt>
                <dd className="nums font-semibold">{stats.worn} 天</dd>
              </div>
            </dl>
          </Card>

          <Card flat>
            <CardHeader title="日均成本怎么算" />
            <ul className="flex flex-col gap-1.5 px-4 pb-4 text-[9.5px] leading-relaxed text-ink-4">
              <li className="flex items-start gap-1.5">
                <Sparkles size={11} className="mt-0.5 shrink-0" />
            日均成本 = 购入价 ÷ 已穿天数（不足 1 天按 1 天算）。
              </li>
              <li>· 首穿日期留空时按 1 天计，页面不报错。</li>
              <li>· 穿得越久，日均成本越低，越「值回票价」。</li>
              <li>
                · <Link href="/import/quick" className="underline decoration-dotted underline-offset-2">去记一笔</Link>
                {" "}或回{" "}
                <Link href="/" className="underline decoration-dotted underline-offset-2">仪表盘</Link>
              </li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

/** 单张物品卡：图片占主体，日均成本压在图片下沿，其余信息围绕图片排布（FE-08 第 3 条） */
function WardrobeCard({
  item,
  categories,
}: {
  item: WardrobeItem;
  categories: ReturnType<typeof useCategories>;
}) {
  const categoryName = nameOf(categories, item.categoryId);
  const imageSrc = resolveAssetUrl(item.imageUrl);
  return (
    <Link href={`/wardrobe/${item.id}`} className="block">
      <article className="lift flex h-full flex-col overflow-hidden rounded-md border border-line bg-surface shadow-1">
        <div className="relative aspect-[4/3] w-full overflow-hidden bg-sunken">
          {imageSrc ? (
            <img
              src={imageSrc}
              alt={item.name}
              loading="lazy"
              className="h-full w-full object-cover"
            />
          ) : (
            <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-sunken text-ink-4">
              <ImageOff size={20} strokeWidth={1.5} />
              <span className="text-[9px]">还没有图片</span>
            </div>
          )}

          <span className="absolute right-2 top-2">
            <Chip tone={item.daysSince >= 30 ? "mint" : "default"}>已穿 {item.daysSince} 天</Chip>
          </span>

          <div className="absolute inset-x-2 bottom-2 rounded-sm bg-surface/95 px-2.5 py-1.5 shadow-1">
            <p className="text-[8.5px] tracking-wide text-mint-ink">日均成本</p>
            <p className="nums text-[17px] font-bold leading-tight text-mint-ink">
              {formatCents(item.dailyCost)}
            </p>
          </div>
        </div>

        <div className="flex flex-1 flex-col gap-1.5 p-3">
          <h3 className="truncate text-[12px] font-semibold">{item.name}</h3>
          <p className="truncate text-[9.5px] text-ink-4">
            {categoryName ?? "未分类"} · 购入 {shortDate(item.purchasedAt)}
          </p>
          <div className="mt-auto flex items-center justify-between gap-2 text-[9.5px] text-ink-3">
            <span className="nums">购入价 {formatCents(item.price)}</span>
            {item.firstWornAt ? (
              <span>首穿 {shortDate(item.firstWornAt)}</span>
            ) : (
              <span className="text-ink-4">未填首穿 · 按 1 天</span>
            )}
          </div>
        </div>
      </article>
    </Link>
  );
}
