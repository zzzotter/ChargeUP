"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Check, Trash2 } from "lucide-react";

import {
  Button,
  ButtonLink,
  Card,
  CardHeader,
  Chip,
  EmptyState,
  ErrorState,
  Skeleton,
  cx,
} from "@/components/ui";
import { ApiError, batchSoftDelete } from "@/lib/api/client";
import type { Transaction, TxPage } from "@/lib/api/types";
import { nameOf, useCategories } from "@/lib/categories";
import { STATUS_META, SOURCE_LABEL } from "@/lib/dict";
import { formatCents, formatTxTime } from "@/lib/format";

export type LoadStatus = "loading" | "ready" | "error";

const W_TIME = "w-[86px]";
const W_CAT = "w-[52px]";
const W_SRC = "w-[56px]";
const W_AMT = "w-[76px]";
const W_STAT = "w-[62px]";

type TableNotice = { tone: "ok" | "warn" | "err"; text: string } | null;

export function TransactionTable({
  page,
  status,
  hasFilters,
  errorDetail,
  excluded,
  onRetry,
  onPageChange,
  onClearFilters,
  onDeleted,
}: {
  page: TxPage | null;
  status: LoadStatus;
  hasFilters: boolean;
  errorDetail?: string | null;
  excluded?: { transfers: number; refunds: number };
  onRetry: () => void;
  onPageChange: (next: number) => void;
  onClearFilters: () => void;
  /** 批量移入回收后回调：由父组件重新拉取列表与概览 */
  onDeleted?: () => void;
}) {
  const lastPage = page ? Math.max(1, Math.ceil(page.total / page.pageSize)) : 1;
  const excludedText = excluded
    ? `${excluded.transfers} 笔转账不计收支 · ${excluded.refunds} 笔退款计入收入`
    : "转账不计收支 · 退款计入收入";

  // 账本批量软删除（FE-4）：选择状态只维护当前分页，翻页或切换筛选后清空
  const [selected, setSelected] = useState<string[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [notice, setNotice] = useState<TableNotice>(null);

  const pageIds = page ? page.items.map((item) => item.id) : [];
  const selectedOnPage = selected.filter((id) => pageIds.includes(id));
  const allChecked = pageIds.length > 0 && selectedOnPage.length === pageIds.length;
  const partiallyChecked = selectedOnPage.length > 0 && !allChecked;

  useEffect(() => {
    setSelected([]);
    setConfirming(false);
    setNotice(null);
  }, [page?.page]);

  useEffect(() => {
    if (status !== "ready") {
      setSelected([]);
      setConfirming(false);
    }
  }, [status]);

  function toggleSelected(id: string) {
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
    setConfirming(false);
  }

  function togglePageSelection() {
    setSelected(allChecked ? [] : pageIds);
    setConfirming(false);
  }

  async function handleBatchDelete() {
    const ids = selectedOnPage;
    if (ids.length === 0 || deleting) return;
    setDeleting(true);
    setNotice(null);
    try {
      const result = await batchSoftDelete(ids);
      const skipped = Math.max(0, ids.length - result.deleted);
      setSelected([]);
      setConfirming(false);
      setNotice({
        tone: skipped > 0 ? "warn" : "ok",
        text: `已移入回收 ${result.deleted} 笔（可恢复，未物理删除）${
          skipped > 0 ? `；${skipped} 笔已不存在或已删除，已跳过` : ""
        }`,
      });
      onDeleted?.();
    } catch (error) {
      setNotice({
        tone: "err",
        text: error instanceof ApiError ? error.message : "移入回收失败，请重试",
      });
    } finally {
      setDeleting(false);
    }
  }

  return (
    <Card className="flex min-w-0 flex-col">
      <CardHeader
        title="流水明细"
        hint={status === "ready" && page ? `共 ${page.total} 条 · ${excludedText}` : excludedText}
        action={
          status === "ready" && page && page.items.length > 0 ? (
            <button
              type="button"
              role="checkbox"
              aria-checked={allChecked}
              aria-label="全选本页"
              onClick={togglePageSelection}
              className="flex items-center gap-1.5 rounded-pill px-1 py-0.5 text-[9.5px] text-ink-2 hover:text-ink"
            >
              <span
                className={cx(
                  "flex h-3.5 w-3.5 items-center justify-center rounded-[4px] border",
                  allChecked
                    ? "border-coral bg-coral text-ink-on-coral"
                    : partiallyChecked
                      ? "border-coral bg-coral-50 text-coral-ink"
                      : "border-line bg-surface",
                )}
              >
                {allChecked ? (
                  <Check size={9} />
                ) : partiallyChecked ? (
                  <span className="h-1.5 w-1.5 rounded-[1px] bg-coral" />
                ) : null}
              </span>
              {allChecked ? "取消全选" : "全选本页"}
            </button>
          ) : null
        }
      />

      {notice ? (
        <p
          className={cx(
            "mx-4 mb-2 rounded-sm border px-3 py-2 text-[10px] leading-relaxed",
            notice.tone === "ok"
              ? "border-mint-100 bg-mint-50 text-mint-ink"
              : notice.tone === "warn"
                ? "border-warn-100 bg-warn-50 text-warn-ink"
                : "border-alert-100 bg-alert-50 text-alert-ink",
          )}
        >
          {notice.text}
        </p>
      ) : null}

      <div className="hidden items-center gap-3 border-b border-line px-4 pb-1.5 text-[9px] text-ink-4 sm:flex">
        <button
          type="button"
          role="checkbox"
          aria-checked={allChecked}
          aria-label="全选本页"
          onClick={togglePageSelection}
          className={cx(
            "flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[4px] border",
            allChecked
              ? "border-coral bg-coral text-ink-on-coral"
              : partiallyChecked
                ? "border-coral bg-coral-50 text-coral-ink"
                : "border-line bg-surface",
          )}
        >
          {allChecked ? (
            <Check size={9} />
          ) : partiallyChecked ? (
            <span className="h-1.5 w-1.5 rounded-[1px] bg-coral" />
          ) : null}
        </button>
        <span className={W_TIME}>时间</span>
        <span className="flex-1">商户 / 名称</span>
        <span className={W_CAT}>分类</span>
        <span className={cx(W_SRC, "hidden lg:block")}>来源</span>
        <span className={cx(W_AMT, "text-right")}>金额</span>
        <span className={cx(W_STAT, "hidden text-right lg:block")}>状态</span>
      </div>

      {status === "loading" ? <SkeletonRows /> : null}

      {status === "error" ? (
        <ErrorState
          title="列表加载失败"
          description={errorDetail}
          onRetry={onRetry}
        />
      ) : null}

      {status === "ready" && page && page.items.length === 0 ? (
        hasFilters ? (
          <EmptyState
            title="当前条件没有匹配记录"
            description="换个来源、分类或关键词试试；也可以清空筛选回到本月全部流水。"
            action={<Button onClick={onClearFilters}>清除筛选</Button>}
          />
        ) : (
          <EmptyState
            title="这个月还没有流水"
            description="导入支付宝 / 微信账单，或先记一笔；入库后这里会按分类与来源自动归档。"
            action={<ButtonLink href="/import">去导入</ButtonLink>}
          />
        )
      ) : null}

      {status === "ready" && page && page.items.length > 0 ? (
        <ul>
          {page.items.map((row) => (
            <TransactionRow
              key={row.id}
              row={row}
              checked={selectedOnPage.includes(row.id)}
              onToggle={() => toggleSelected(row.id)}
            />
          ))}
        </ul>
      ) : null}

      {status === "ready" && selectedOnPage.length > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft bg-sunken px-4 py-2 text-[9.5px] text-ink-2">
          <span className="nums">已选 {selectedOnPage.length} 笔</span>
          <span className="flex flex-wrap items-center gap-2">
            {confirming ? (
              <>
                <span className="text-alert-ink">
                  确认把这 {selectedOnPage.length} 笔移入回收？可恢复
                </span>
                <Button
                  variant="tiny"
                  onClick={() => void handleBatchDelete()}
                  className={cx(
                    "border-alert-100 bg-alert-50 font-semibold text-alert-ink",
                    deleting && "pointer-events-none opacity-60",
                  )}
                >
                  {deleting ? "处理中…" : "确认移入回收"}
                </Button>
                <Button
                  variant="tiny"
                  onClick={() => setConfirming(false)}
                  className={cx(deleting && "pointer-events-none opacity-60")}
                >
                  取消
                </Button>
              </>
            ) : (
              <>
                <Button variant="tiny" onClick={() => setConfirming(true)}>
                  <Trash2 size={10} />
                  移入回收
                </Button>
                <button
                  type="button"
                  onClick={() => setSelected([])}
                  className="text-ink-3 underline decoration-dotted underline-offset-2 hover:text-ink-2"
                >
                  清空选择
                </button>
              </>
            )}
          </span>
        </div>
      ) : null}

      <footer className="mt-auto flex items-center justify-between gap-2 border-t border-line-soft px-4 py-2 text-[9.5px] text-ink-4">
        <span>
          {status === "ready" && page
            ? `第 ${page.page} / ${lastPage} 页 · 每页 ${page.pageSize} 条`
            : "—"}
        </span>
        <span className="flex items-center gap-1.5">
          <Button
            variant="tiny"
            onClick={() => onPageChange(Math.max(1, (page?.page ?? 1) - 1))}
            className={page && page.page > 1 && status === "ready" ? "" : "opacity-40"}
          >
            上一页
          </Button>
          <Button
            variant="tiny"
            onClick={() => onPageChange(Math.min(lastPage, (page?.page ?? 1) + 1))}
            className={page && page.page < lastPage && status === "ready" ? "" : "opacity-40"}
          >
            下一页
          </Button>
        </span>
      </footer>
    </Card>
  );
}

function TransactionRow({
  row,
  checked,
  onToggle,
}: {
  row: Transaction;
  checked: boolean;
  onToggle: () => void;
}) {
  const categories = useCategories();
  const category = nameOf(categories, row.categoryId);
  const status = STATUS_META[row.status];
  const income = row.direction === "INCOME";
  const transfer = row.direction === "TRANSFER";

  return (
    <li
      className={cx(
        "flex items-center gap-3 border-b border-line-soft px-4 py-2.5 last:border-b-0",
        checked ? "bg-sunken" : "hover:bg-canvas",
      )}
    >
      <button
        type="button"
        role="checkbox"
        aria-checked={checked}
        aria-label={`勾选 ${row.merchant}`}
        onClick={onToggle}
        className={cx(
          "flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[4px] border",
          checked ? "border-coral bg-coral text-ink-on-coral" : "border-line bg-surface",
        )}
      >
        {checked ? <Check size={9} /> : null}
      </button>

      <Link href={`/ledger/${row.id}`} className="flex min-w-0 flex-1 items-center gap-3">
        <span className={cx(W_TIME, "hidden shrink-0 text-[10px] text-ink-3 sm:block")}>
          {formatTxTime(row.occurredAt)}
        </span>

        <div className="min-w-0 flex-1">
          <p className="truncate text-[12px] font-semibold">{row.merchant}</p>
          <p className="mt-0.5 truncate text-[9px] text-ink-4 sm:hidden">
            {formatTxTime(row.occurredAt)} · {SOURCE_LABEL[row.source]} · {category ?? "未分类"}
            {row.note ? ` · ${row.note}` : ""}
          </p>
        </div>

        <span className={cx(W_CAT, "hidden sm:block")}>
          {category ? <Chip>{category}</Chip> : <Chip tone="warn">未分类</Chip>}
        </span>

        <span className={cx(W_SRC, "hidden text-[10px] text-ink-4 lg:block")}>
          {SOURCE_LABEL[row.source]}
        </span>

        <span
          className={cx(
            W_AMT,
            "shrink-0 text-right text-[12px] font-semibold nums",
            income && "text-mint-ink",
            transfer && "text-ink-3",
          )}
        >
          {transfer ? formatCents(row.amount) : `${income ? "+" : "-"}${formatCents(row.amount)}`}
        </span>

        <span className={cx(W_STAT, "hidden justify-end lg:flex")}>
          {transfer ? <Chip tone="lilac">转账</Chip> : <Chip tone={status.tone}>{status.label}</Chip>}
        </span>
      </Link>
    </li>
  );
}

function SkeletonRows() {
  return (
    <ul aria-hidden>
      {[0, 1, 2, 3, 4, 5].map((index) => (
        <li
          key={index}
          className="flex items-center gap-3 border-b border-line-soft px-4 py-3 last:border-b-0"
        >
          <Skeleton className="h-3.5 w-3.5 shrink-0" />
          <Skeleton className={cx(W_TIME, "hidden h-2.5 sm:block")} />
          <div className="flex-1">
            <Skeleton className="h-3 w-2/5" />
            <Skeleton className="mt-1.5 h-2 w-1/4 sm:hidden" />
          </div>
          <Skeleton className={cx(W_CAT, "hidden h-2.5 sm:block")} />
          <Skeleton className={cx(W_SRC, "hidden h-2.5 lg:block")} />
          <Skeleton className={cx(W_AMT, "h-3")} />
          <Skeleton className={cx(W_STAT, "hidden h-2.5 lg:block")} />
        </li>
      ))}
    </ul>
  );
}
