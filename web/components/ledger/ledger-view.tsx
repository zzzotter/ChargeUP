"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { LedgerFilterBar } from "@/components/ledger/filter-bar";
import { TransactionTable, type LoadStatus } from "@/components/ledger/transaction-table";
import { ButtonLink, Card, CardHeader, Divider, PageHeader } from "@/components/ui";
import { ApiError, getMonthSummary, listTransactions } from "@/lib/api/client";
import type { LedgerFilters, MonthSummary, TxDirection, TxPage, TxSource } from "@/lib/api/types";
import { formatCents } from "@/lib/format";
import { isPeriod, periodRangeLabel } from "@/lib/period";
import { usePeriod } from "@/lib/period-context";
import { useBillingStartDay } from "@/lib/settings";

const PAGE_SIZE = 10;
const ALL_MONTHS = "all";
const VALID_SOURCES: Array<TxSource | "ALL"> = ["ALL", "ALIPAY", "WECHAT", "SCREENSHOT", "MANUAL"];
const VALID_DIRECTIONS: Array<TxDirection | "ALL"> = ["ALL", "EXPENSE", "INCOME", "TRANSFER"];

type UrlPatch = Partial<Record<"month" | "source" | "direction" | "category" | "q" | "page", string | null>>;

export function LedgerView() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // 账期共用全局状态（FE-05）：URL 上的 ?month= 优先（分享/刷新），否则用全局账期
  const { month: periodMonth, setMonth: setPeriodMonth } = usePeriod();
  // 账单起始日（BE-06）：账期 subtitle 展示具体日期范围
  const startDay = useBillingStartDay();

  const monthParam = searchParams.get("month");
  const sourceParam = searchParams.get("source") as (TxSource | "ALL") | null;
  const directionParam = searchParams.get("direction") as (TxDirection | "ALL") | null;
  const filters: LedgerFilters = {
    month: monthParam === ALL_MONTHS ? "" : isPeriod(monthParam) ? monthParam : periodMonth,
    source: sourceParam && VALID_SOURCES.includes(sourceParam) ? sourceParam : "ALL",
    categoryId: searchParams.get("category") ?? "ALL",
    keyword: searchParams.get("q") ?? "",
    direction:
      directionParam && VALID_DIRECTIONS.includes(directionParam) ? directionParam : "ALL",
  };
  const page = Math.max(1, Number(searchParams.get("page") ?? 1) || 1);

  const [status, setStatus] = useState<LoadStatus>("loading");
  const [data, setData] = useState<TxPage | null>(null);
  const [summary, setSummary] = useState<MonthSummary | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const { month, source, categoryId, keyword, direction } = filters;

  /** 所有筛选与分页都写进 URL，刷新/分享可复现 */
  const applyUrl = useCallback(
    (patch: UrlPatch, resetPage = true) => {
      const next = new URLSearchParams(searchParams.toString());
      for (const [key, value] of Object.entries(patch)) {
        if (value === null || value === "") next.delete(key);
        else next.set(key, value);
      }
      if (resetPage) next.delete("page");
      // 账期一旦确定就写进 URL：复制地址给别人，看到的是同一个账期（FE-05）
      if (month && !next.get("month")) next.set("month", month);
      const query = next.toString();
      router.replace(query ? `/ledger?${query}` : "/ledger", { scroll: false });
    },
    [router, searchParams, month],
  );

  const handleFilterChange = useCallback(
    (patch: Partial<LedgerFilters>) => {
      const urlPatch: UrlPatch = {};
      if (patch.month !== undefined) {
        urlPatch.month = patch.month || ALL_MONTHS;
        // 选了具体账期就同步到全局状态，之后切页面仍停在这个账期
        if (isPeriod(patch.month)) setPeriodMonth(patch.month);
      }
      if (patch.source !== undefined) urlPatch.source = patch.source === "ALL" ? null : patch.source;
      if (patch.direction !== undefined)
        urlPatch.direction = patch.direction === "ALL" ? null : patch.direction;
      if (patch.categoryId !== undefined)
        urlPatch.category = patch.categoryId === "ALL" ? null : patch.categoryId;
      if (patch.keyword !== undefined) urlPatch.q = patch.keyword.trim() || null;
      applyUrl(urlPatch);
    },
    [applyUrl, setPeriodMonth],
  );

  // 分享链接 / 刷新带进来的账期，采纳为全局账期（FE-05）
  useEffect(() => {
    if (isPeriod(monthParam) && monthParam !== periodMonth) setPeriodMonth(monthParam);
  }, [monthParam, periodMonth, setPeriodMonth]);

  useEffect(() => {
    let alive = true;
    setStatus("loading");

    listTransactions({ month, source, categoryId, keyword, direction, page, pageSize: PAGE_SIZE })
      .then((result) => {
        if (!alive) return;
        setData(result);
        setErrorText(null);
        setStatus("ready");
        // 页码越界时服务端会收敛到最后一页，这里同步回 URL
        if (result.page !== page) applyUrl({ page: String(result.page) }, false);
      })
      .catch((error: unknown) => {
        if (!alive) return;
        setStatus("error");
        setErrorText(error instanceof ApiError ? error.message : "未知错误");
      });

    getMonthSummary(month)
      .then((result) => {
        if (alive) setSummary(result);
      })
      .catch(() => {
        /* 概览失败不阻塞列表 */
      });

    return () => {
      alive = false;
    };
  }, [month, source, categoryId, keyword, direction, page, reloadKey, applyUrl]);

  const hasFilters =
    source !== "ALL" || categoryId !== "ALL" || keyword.trim() !== "" || direction !== "ALL";

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="账本"
        subtitle={
          status === "ready" && data
            ? `${month ? periodRangeLabel(month, startDay) : "全部月份"} · ${data.total} 条`
            : status === "error"
              ? "加载失败"
              : "加载中…"
        }
        action={<ButtonLink href="/import">导入账单</ButtonLink>}
      />

      <LedgerFilterBar value={filters} onChange={handleFilterChange} onReset={() => router.replace("/ledger", { scroll: false })} />

      <div className="grid items-start gap-3 lg:grid-cols-[1fr_168px]">
        <TransactionTable
          page={data}
          status={status}
          hasFilters={hasFilters}
          errorDetail={errorText}
          excluded={
            summary
              ? { transfers: summary.excludedTransferCount, refunds: summary.refundIncomeCount }
              : undefined
          }
          onRetry={() => setReloadKey((key) => key + 1)}
          onPageChange={(next) => applyUrl({ page: next > 1 ? String(next) : null }, false)}
          onClearFilters={() => router.replace("/ledger", { scroll: false })}
          onDeleted={() => setReloadKey((key) => key + 1)}
        />
        <MonthSummary summary={summary} month={month} startDay={startDay} />
      </div>
    </div>
  );
}

function MonthSummary({
  summary,
  month,
  startDay,
}: {
  summary: MonthSummary | null;
  month: string;
  startDay: number;
}) {
  const rows = [
    { label: "总支出", value: summary ? formatCents(summary.totalExpense) : "—", tone: "" },
    {
      label: "实际花费",
      value: summary ? formatCents(summary.actualExpense) : "—",
      tone: "",
    },
    {
      label: "总收入",
      value: summary ? formatCents(summary.totalIncome) : "—",
      tone: "text-mint-ink",
    },
    {
      label: "净流出",
      value: summary ? formatCents(summary.netBalance) : "—",
      tone: summary && summary.netBalance < 0 ? "text-mint-ink" : "",
    },
  ];

  return (
    <Card className="lg:sticky lg:top-4">
      <CardHeader title="账期概览" hint={month ? periodRangeLabel(month, startDay) : "全部月份"} />
      <div className="flex flex-col gap-2 px-4 pb-3.5 text-[10px]">
        {rows.map((row) => (
          <div key={row.label} className="flex items-center justify-between">
            <span className="text-ink-3">{row.label}</span>
            <span className={`nums font-semibold ${row.tone}`}>{row.value}</span>
          </div>
        ))}
        <Divider className="my-1" />
        <div className="flex items-center justify-between">
          <span className="text-ink-3">未分类</span>
          <span className="nums font-semibold">{summary ? `${summary.uncategorized} 笔` : "—"}</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-ink-3">疑似重复</span>
          <span className="nums font-semibold">{summary ? `${summary.duplicate} 笔` : "—"}</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-ink-3">退款计入收入</span>
          <span className="nums font-semibold">{summary ? `${summary.refundIncomeCount} 笔` : "—"}</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-ink-3">转账不计收支</span>
          <span className="nums font-semibold">{summary ? `${summary.excludedTransferCount} 笔` : "—"}</span>
        </div>
        <p className="mt-1 text-[9px] leading-relaxed text-ink-4">
          总额法：总支出含已退款原单，退款计入收入；净流出 = 总支出 − 总收入
        </p>
      </div>
    </Card>
  );
}
