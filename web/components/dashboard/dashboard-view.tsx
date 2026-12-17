"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, CalendarDays, PenLine, RefreshCw, TriangleAlert } from "lucide-react";

import { CategoryDonut, sliceColor } from "@/components/charts/category-donut";
import { TrendBarChart } from "@/components/charts/trend-bar-chart";
import {
  Button,
  ButtonLink,
  Card,
  CardHeader,
  Chip,
  EmptyState,
  ErrorState,
  PageHeader,
  Skeleton,
  cx,
} from "@/components/ui";
import {
  ApiError,
  getBudget,
  getCategoryBreakdown,
  getMonthlyTrend,
  getMonthSummary,
  listAlerts,
  listTransactions,
} from "@/lib/api/client";
import type {
  AlertEvent,
  Budget,
  CategorySlice,
  MonthSummary,
  Transaction,
  TrendPoint,
} from "@/lib/api/types";
import { nameOf, useCategories } from "@/lib/categories";
import { formatCents, formatTxTime } from "@/lib/format";
import { isPeriod } from "@/lib/period";
import { usePeriod } from "@/lib/period-context";
import { periodRangeLabel } from "@/lib/period";
import { useBillingStartDay } from "@/lib/settings";

type Status = "loading" | "ready" | "error";
const RECENT_LIMIT = 5;

export function DashboardView() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // 账期来自全局状态（FE-05）；URL 里的 ?month= 优先，用于分享链接与刷新
  const { month: periodMonth, setMonth: setPeriodMonth } = usePeriod();
  const monthParam = searchParams.get("month");
  const month = isPeriod(monthParam) ? monthParam : periodMonth;
  // 账单起始日（BE-06）：决定这个账期具体覆盖哪几天
  const startDay = useBillingStartDay();

  const [status, setStatus] = useState<Status>("loading");
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<MonthSummary | null>(null);
  const categories = useCategories();
  const tones = Object.fromEntries(categories.map((item) => [item.id, item.tone]));
  const [trend, setTrend] = useState<TrendPoint[]>([]);
  const [slices, setSlices] = useState<CategorySlice[]>([]);
  const [recent, setRecent] = useState<Transaction[]>([]);
  const [budget, setBudget] = useState<Budget | null>(null);
  const [alerts, setAlerts] = useState<AlertEvent[]>([]);
  const [reloadKey, setReloadKey] = useState(0);
  /** 账期快速切换时丢弃过期响应，避免旧月份的数据盖住新月份（FE-05） */
  const loadSeq = useRef(0);

  const load = useCallback(async () => {
    const seq = ++loadSeq.current;
    setStatus("loading");
    try {
      const [nextSummary, nextTrend, nextSlices, page, nextBudget, alertPage] = await Promise.all([
        getMonthSummary(month),
        getMonthlyTrend(month, 6),
        getCategoryBreakdown(month),
        listTransactions({
          month,
          source: "ALL",
          categoryId: "ALL",
          keyword: "",
          direction: "ALL",
          page: 1,
          pageSize: RECENT_LIMIT,
        }),
        getBudget(),
        listAlerts({ month, pageSize: 10 }),
      ]);
      if (loadSeq.current !== seq) return;
      setSummary(nextSummary);
      setTrend(nextTrend);
      setSlices(nextSlices);
      setRecent(page.items);
      setBudget(nextBudget);
      setAlerts(alertPage.items);
      setStatus("ready");
      setError(null);
    } catch (err) {
      if (loadSeq.current !== seq) return;
      setStatus("error");
      setError(err instanceof ApiError ? err.message : "加载失败");
    }
  }, [month]);

  useEffect(() => {
    void load();
  }, [load, reloadKey]);

  // 分享链接 / 刷新带进来的账期，采纳为全局账期，之后导航不再被重置
  useEffect(() => {
    if (isPeriod(monthParam) && monthParam !== periodMonth) setPeriodMonth(monthParam);
  }, [monthParam, periodMonth, setPeriodMonth]);

  function changeMonth(next: string) {
    if (isPeriod(next)) setPeriodMonth(next);
    router.replace(next ? `/?month=${next}` : "/", { scroll: false });
  }

  const empty =
    status === "ready" &&
    (summary?.totalExpense ?? 0) === 0 &&
    (summary?.totalIncome ?? 0) === 0 &&
    recent.length === 0;

  // 环比：仅当上月有数据时给出百分比，避免 0 做的除数
  const currentExpense = trend[trend.length - 1]?.expense ?? 0;
  const previousExpense = trend[trend.length - 2]?.expense ?? 0;
  const deltaRatio = previousExpense > 0 ? (currentExpense - previousExpense) / previousExpense : null;
  const trendDelta =
    deltaRatio === null
      ? { label: "上月无数据", tone: "text-ink-4" }
      : {
          label: `较上月 ${deltaRatio >= 0 ? "+" : ""}${(deltaRatio * 100).toFixed(1)}%`,
          tone: deltaRatio > 0 ? "text-warn-ink" : "text-mint-ink",
        };

  // 预算：按「实际花费」计算（消费口径，扣除退款、不受工资影响）；未设置时 amount 为 null
  const budgetAmount = budget && budget.configured && budget.amount !== null ? budget.amount : 0;
  const spent = summary?.actualExpense ?? 0;
  const budgetRatio = budgetAmount > 0 ? spent / budgetAmount : 0;
  const warnLine = budget?.warnThreshold ?? 0.8;
  const alertLine = budget?.alertThreshold ?? 1;
  const budgetBarTone =
    budgetRatio >= alertLine ? "bg-alert" : budgetRatio >= warnLine ? "bg-warn" : "bg-mint";
  const unreadAlert =
    alerts.find((item) => !item.read && item.level === "ALERT") ??
    alerts.find((item) => !item.read) ??
    null;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="仪表盘"
        subtitle={`${periodRangeLabel(month, startDay)} · 总支出、实际花费、净流出与预算进度`}
        action={
          <div className="flex flex-wrap items-center justify-end gap-2">
            <label className="flex items-center gap-1.5 rounded-sm border border-line bg-surface px-2 py-1.5 text-[10px] text-ink-2 focus-within:border-coral focus-within:ring-2 focus-within:ring-coral-100">
              <CalendarDays size={11} className="text-ink-4" />
              <input
                type="month"
                value={month}
                aria-label="月份"
                onChange={(event) => changeMonth(event.target.value)}
                className="w-[102px] bg-transparent text-[10px] outline-none"
              />
            </label>
            <Button variant="ghost" onClick={() => setReloadKey((key) => key + 1)}>
              <RefreshCw size={11} />
              刷新
            </Button>
            <ButtonLink href="/import/quick" variant="ghost">
              <PenLine size={11} />
              记一笔
            </ButtonLink>
            <ButtonLink href="/import">导入账单</ButtonLink>
          </div>
        }
      />

      {status === "ready" && unreadAlert ? (
        <div
          className={cx(
            "flex flex-wrap items-center gap-2 rounded-sm border px-3 py-2",
            unreadAlert.level === "ALERT"
              ? "border-alert-100 bg-alert-50"
              : "border-warn-100 bg-warn-50",
          )}
        >
          <TriangleAlert
            size={12}
            className={unreadAlert.level === "ALERT" ? "text-alert-ink" : "text-warn-ink"}
          />
          <span
            className={cx(
              "text-[10px]",
              unreadAlert.level === "ALERT" ? "text-alert-ink" : "text-warn-ink",
            )}
          >
            {unreadAlert.period} 实际花费达预算的{" "}
            {Math.round((unreadAlert.actual / unreadAlert.budget) * 100)}%，跨过{" "}
            {Math.round(unreadAlert.threshold * 100)}%
            {unreadAlert.level === "ALERT" ? "告警线" : "预警线"}
          </span>
          <Link
            href="/budget"
            className={cx(
              "ml-auto text-[9.5px] underline decoration-dotted underline-offset-2",
              unreadAlert.level === "ALERT" ? "text-alert-ink" : "text-warn-ink",
            )}
          >
            查看预算
          </Link>
        </div>
      ) : null}

      {status === "error" ? (
        <Card>
          <ErrorState
            title="仪表盘加载失败"
            description={error}
            onRetry={() => setReloadKey((key) => key + 1)}
          />
        </Card>
      ) : null}

      {status === "loading" ? <DashboardSkeleton /> : null}

      {empty ? (
        <Card>
          <EmptyState
            title="这个月还没有流水"
            description="导入支付宝 / 微信账单，或先记一笔；入库后这里会出现支出趋势、分类分布与预算进度。"
            action={
              <span className="flex items-center gap-2">
                <ButtonLink href="/import">去导入</ButtonLink>
                <ButtonLink href="/import/quick" variant="ghost">
                  快捷记一笔
                </ButtonLink>
              </span>
            }
          />
        </Card>
      ) : null}

      {status === "ready" && !empty && summary ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="p-4">
              <p className="text-[10px] text-ink-3">总支出</p>
              <p className="nums mt-1 text-[22px] font-bold tracking-tight">
                {formatCents(summary.totalExpense)}
              </p>
              <p className="mt-1 text-[9px] text-ink-4">
                总额法，含已退款原单 · {summary.excludedTransferCount} 笔转账不计收支
              </p>
            </Card>

            <Card className="p-4">
              <p className="text-[10px] text-ink-3">实际花费</p>
              <p className="nums mt-1 text-[22px] font-bold tracking-tight">
                {formatCents(summary.actualExpense)}
              </p>
              <p className="mt-1 text-[9px] text-ink-4">已扣除退款 · 预算与预警按它计算</p>
            </Card>

            <Card className="p-4">
              <p className="text-[10px] text-ink-3">净流出</p>
              <p
                className={cx(
                  "nums mt-1 text-[22px] font-bold tracking-tight",
                  summary.netBalance < 0 && "text-mint-ink",
                )}
              >
                {formatCents(summary.netBalance)}
              </p>
              <p className="mt-1 text-[9px] text-ink-4">总支出 − 总收入 · 正值花超、负值有结余</p>
            </Card>

            <Card className="p-4">
              <p className="text-[10px] text-ink-3">总收入</p>
              <p className="nums mt-1 text-[22px] font-bold tracking-tight text-mint-ink">
                {formatCents(summary.totalIncome)}
              </p>
              <p className="mt-1 text-[9px] text-ink-4">
                含 {summary.refundIncomeCount} 笔真实退款（退款计入收入）
              </p>
            </Card>
          </div>

          <Card className="flex flex-wrap items-center justify-between gap-3 p-3.5">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <p className="text-[10px] text-ink-3">待处理</p>
              <p className="text-[11px] text-ink-2">
                <span className="nums font-semibold">{summary.uncategorized}</span> 笔待分类
              </p>
              <p className="text-[11px] text-ink-2">
                疑似重复 <span className="nums font-semibold">{summary.duplicate}</span> 笔，请核对后再处理
              </p>
            </div>
            <Link
              href="/inbox"
              className="text-[9.5px] text-ink-2 underline decoration-dotted underline-offset-2"
            >
              去收件箱
            </Link>
          </Card>

          <div className="grid items-start gap-3 lg:grid-cols-[1.55fr_1fr]">
            <Card>
              <CardHeader
                title="近 6 个月支出趋势"
                hint="总额法：含已退款原单，转账不计入"
                action={<Chip>单位：元</Chip>}
              />
              <div className="px-4 pb-3">
                <TrendBarChart data={trend} />
                <div className="mt-2 flex items-center justify-between border-t border-line-soft pt-2 text-[9.5px]">
                  <span className="text-ink-4">本月 {formatCents(summary.totalExpense)}</span>
                  <span className={cx("font-semibold", trendDelta.tone)}>{trendDelta.label}</span>
                </div>
              </div>
            </Card>

            <Card>
              <CardHeader
                title="分类支出分布"
                hint={`${month} · 总额法，含已退款原单`}
                action={<Chip>{slices.length} 个分类</Chip>}
              />
              <div className="px-4 pb-4">
                <CategoryDonut data={slices} total={summary.totalExpense} tones={tones} />
                <ul className="mt-2 flex flex-col gap-1.5">
                  {slices.slice(0, 5).map((slice) => (
                    <li key={slice.categoryId ?? "none"} className="flex items-center gap-2 text-[10px]">
                      <span
                        className="h-1.5 w-1.5 shrink-0 rounded-full"
                        style={{
                          background: sliceColor(
                            slice.categoryId,
                            slice.categoryId ? tones[slice.categoryId] : null,
                          ),
                        }}
                      />
                      <span className="min-w-0 flex-1 truncate text-ink-2">{slice.name}</span>
                      <span className="nums text-ink-3">{formatCents(slice.amount)}</span>
                      <span className="nums w-8 text-right font-semibold">
                        {Math.round(slice.ratio * 100)}%
                      </span>
                    </li>
                  ))}
                  {slices.length === 0 ? (
                    <li className="text-[10px] text-ink-4">本月还没有支出</li>
                  ) : null}
                </ul>
                <p className="mt-2 text-[9px] leading-relaxed text-ink-4">
                  分类与趋势按总额法统计，含后来被退款的原单；与实际花费不同属正常。
                </p>
              </div>
            </Card>
          </div>

          <div className="grid items-start gap-3 lg:grid-cols-[1.55fr_1fr]">
            <Card>
              <CardHeader
                title="最近流水"
                hint={`最近 ${recent.length} 条`}
                action={
                  <Link href="/ledger" className="text-[9.5px] text-ink-2 underline decoration-dotted underline-offset-2">
                    查看全部
                  </Link>
                }
              />
              <ul className="px-4 pb-2">
                {recent.length === 0 ? (
                  <li className="py-3 text-[10px] text-ink-4">本月还没有流水</li>
                ) : null}
                {recent.map((tx) => {
                  const income = tx.direction === "INCOME";
                  const transfer = tx.direction === "TRANSFER";
                  return (
                    <li key={tx.id} className="border-b border-line-soft last:border-b-0">
                      <Link
                        href={`/ledger/${tx.id}`}
                        className="flex items-center gap-2 py-2 hover:bg-canvas"
                      >
                        <span className="w-[72px] shrink-0 text-[9.5px] text-ink-3">
                          {formatTxTime(tx.occurredAt)}
                        </span>
                        <span className="min-w-0 flex-1 truncate text-[11px] font-semibold">
                          {tx.merchant}
                        </span>
                        <span className="hidden sm:block">
                          {transfer ? (
                            <Chip tone="lilac">转账</Chip>
                          ) : (
                            <Chip>{nameOf(categories, tx.categoryId) ?? "未分类"}</Chip>
                          )}
                        </span>
                        <span
                          className={cx(
                            "nums w-[74px] shrink-0 text-right text-[11px] font-semibold",
                            income && "text-mint-ink",
                            transfer && "text-ink-3",
                          )}
                        >
                          {transfer ? formatCents(tx.amount) : `${income ? "+" : "-"}${formatCents(tx.amount)}`}
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </Card>

            <Card>
              <CardHeader
                title="预算使用"
                hint={`${month} · 按实际花费`}
                action={
                  <Link
                    href="/budget"
                    className="text-[9.5px] text-ink-2 underline decoration-dotted underline-offset-2"
                  >
                    设置
                  </Link>
                }
              />
              <div className="px-4 pb-4">
                {budgetAmount > 0 ? (
                  <>
                    <div className="flex items-baseline gap-1.5">
                      <span className="nums text-[20px] font-bold">{formatCents(spent)}</span>
                      <span className="text-[9.5px] text-ink-4">/ {formatCents(budgetAmount)}</span>
                    </div>

                    <div className="relative mt-2 h-2 rounded-pill bg-sunken">
                      <div
                        className={cx("absolute inset-y-0 left-0 rounded-pill", budgetBarTone)}
                        style={{ width: `${Math.min(budgetRatio, 1) * 100}%` }}
                      />
                      <span
                        className="absolute -top-1 h-4 w-px bg-warn-ink/60"
                        style={{ left: `${Math.min(warnLine, 1) * 100}%` }}
                        title={`预警线 ${Math.round(warnLine * 100)}%`}
                      />
                      <span
                        className="absolute -top-1 h-4 w-px bg-alert-ink/60"
                        style={{ left: `${Math.min(alertLine, 1) * 100}%` }}
                        title={`告警线 ${Math.round(alertLine * 100)}%`}
                      />
                    </div>

                    <div className="mt-1.5 flex items-center justify-between text-[9px] text-ink-4">
                      <span>已用 {Math.round(budgetRatio * 100)}%</span>
                      <span>
                        预警 {Math.round(warnLine * 100)}% / 告警 {Math.round(alertLine * 100)}%
                      </span>
                    </div>
                    <p className="mt-1 text-[9px] text-ink-4">
                      剩余 {formatCents(Math.max(0, budgetAmount - spent))}
                    </p>
                  </>
                ) : (
                  <p className="text-[10px] text-ink-4">
                    还没有设置预算，
                    <Link href="/budget" className="text-coral-ink underline decoration-dotted underline-offset-2">
                      去设置
                    </Link>
                  </p>
                )}
              </div>
            </Card>
          </div>
        </>
      ) : null}
    </div>
  );
}

function DashboardSkeleton() {
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((index) => (
          <Card key={index} className="p-4">
            <Skeleton className="h-2.5 w-16" />
            <Skeleton className="mt-2 h-6 w-28" />
            <Skeleton className="mt-2 h-2 w-32" />
          </Card>
        ))}
      </div>
      <div className="grid items-start gap-3 lg:grid-cols-[1.55fr_1fr]">
        <Card className="p-4">
          <Skeleton className="mb-3 h-3 w-28" />
          <Skeleton className="h-[176px] w-full" />
        </Card>
        <Card className="p-4">
          <Skeleton className="mb-3 h-3 w-24" />
          <Skeleton className="mx-auto h-[140px] w-[140px] rounded-full" />
          <Skeleton className="mt-3 h-2.5 w-full" />
        </Card>
      </div>
      <Card className="p-4">
        <Skeleton className="mb-3 h-3 w-20" />
        {[0, 1, 2, 3].map((index) => (
          <Skeleton key={index} className="mb-2 h-3 w-full" />
        ))}
      </Card>
    </div>
  );
}
