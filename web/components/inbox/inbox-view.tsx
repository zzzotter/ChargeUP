"use client";

import { Check, RefreshCw, Trash2, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { useInboxCount } from "@/components/inbox-count";
import {
  Button,
  ButtonLink,
  Card,
  CardHeader,
  Chip,
  Divider,
  EmptyState,
  ErrorState,
  PageHeader,
  Skeleton,
  cx,
} from "@/components/ui";
import {
  ApiError,
  batchSoftDelete,
  batchClassify,
  listCategories,
  listInbox,
  undoClassify,
} from "@/lib/api/client";
import type { CategoryWithCount, Transaction } from "@/lib/api/types";
import { SOURCE_LABEL } from "@/lib/dict";
import { formatCents, formatTxTime } from "@/lib/format";
import { selectableCategories } from "@/lib/category-select";
import {
  guessKeyword,
  isPageFullySelected,
  pageSelection,
  sumSelectedAmount,
  togglePageSelection,
  toggleSelection,
} from "@/lib/inbox";

type Status = "loading" | "ready" | "error";
type NoticeTone = "ok" | "warn" | "err";
/** undo=true 表示这条提示来自一次归类，可以就地撤销（FE-01） */
type Notice = { tone: NoticeTone; text: string; undo?: boolean } | null;

/** 最近一次归类的「id 集合 + 原状态」，供「撤销上一步」回退（FE-01） */
type LastClassify = {
  entries: Array<{ id: string; categoryId: string | null }>;
  categoryName: string;
  keyword: string | null;
};

const PAGE_SIZE = 20;

const NOTICE_TONE: Record<NoticeTone, string> = {
  ok: "border-mint-100 bg-mint-50 text-mint-ink",
  warn: "border-warn-100 bg-warn-50 text-warn-ink",
  err: "border-alert-100 bg-alert-50 text-alert-ink",
};

export function InboxView() {
  const { refresh: refreshBadge } = useInboxCount();
  const [status, setStatus] = useState<Status>("loading");
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<Transaction[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [categories, setCategories] = useState<CategoryWithCount[]>([]);

  // 勾选模型：单条与批量都先勾选、再确认归类
  const [checked, setChecked] = useState<string[]>([]);
  const [categoryId, setCategoryId] = useState<string | null>(null);
  const [withRule, setWithRule] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [busy, setBusy] = useState(false);
  const [undoBusy, setUndoBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [lastClassify, setLastClassify] = useState<LastClassify | null>(null);

  const load = useCallback(async (targetPage: number, silent = false) => {
    if (!silent) setStatus("loading");
    try {
      const [inbox, cats] = await Promise.all([
        listInbox(targetPage, PAGE_SIZE),
        listCategories(),
      ]);
      // 分页边界：归类后末页可能被清空，回退一页重新加载
      if (inbox.items.length === 0 && inbox.total > 0 && targetPage > 1) {
        setTotal(inbox.total);
        setPage(targetPage - 1);
        return;
      }
      setItems(inbox.items);
      setTotal(inbox.total);
      setPage(targetPage);
      setCategories(cats);
      setChecked([]);
      setStatus("ready");
      setError(null);
    } catch (err) {
      setStatus("error");
      setError(err instanceof ApiError ? err.message : "加载失败");
    }
  }, []);

  useEffect(() => {
    void load(page);
  }, [load, page]);

  const pageIds = useMemo(() => items.map((item) => item.id), [items]);
  // 只按当前页计算选中：翻页后残留的旧 id 不计入数量，也不会被误归类
  const checkedOnPage = useMemo(() => pageSelection(checked, pageIds), [checked, pageIds]);
  const checkedItems = useMemo(
    () => items.filter((item) => checkedOnPage.includes(item.id)),
    [items, checkedOnPage],
  );
  const allChecked = isPageFullySelected(checked, pageIds);
  const partiallyChecked = checkedOnPage.length > 0 && !allChecked;
  const singleChecked = checkedItems.length === 1 ? checkedItems[0] : null;
  const singleId = singleChecked?.id ?? null;
  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const selectedAmount = sumSelectedAmount(items, checkedOnPage);
  /** 勾选集合签名：选择一变就收起「删除」二次确认，避免误删 */
  const selectionKey = checkedOnPage.join(",");

  useEffect(() => {
    setConfirmDelete(false);
  }, [selectionKey]);

  /** 勾选记录的方向集合：一致时只给同类分类，避免逐条被判「方向不一致」 */
  const directions = useMemo(
    () => new Set(checkedItems.map((item) => item.direction)),
    [checkedItems],
  );
  const availableCategories = useMemo(() => {
    // 归类选择器只列启用分类（FE-02）；勾选方向一致时再收窄到同类型
    const [only] = directions.size === 1 ? [...directions] : [undefined];
    return selectableCategories(categories, { type: only });
  }, [categories, directions]);

  // 换页或换勾选后，已选分类若不在可选范围就清空，避免提交非法组合
  useEffect(() => {
    if (categoryId && !availableCategories.some((category) => category.id === categoryId)) {
      setCategoryId(null);
    }
  }, [availableCategories, categoryId]);

  // 只有单条勾选时才谈得上「该商户的规则」：预填关键词并重置开关
  useEffect(() => {
    setWithRule(false);
    setKeyword(singleChecked ? guessKeyword(singleChecked.merchant) : "");
    // 依赖只取 id：勾选集合变化时才重置表单
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [singleId]);

  function handlePageChange(next: number) {
    const target = Math.min(Math.max(1, next), lastPage);
    if (target === page) return;
    setNotice(null);
    setPage(target);
  }

  async function classify() {
    if (!categoryId || checkedOnPage.length === 0 || busy) return;
    const ids = checkedOnPage;
    const entries = checkedItems.map((item) => ({ id: item.id, categoryId: item.categoryId }));
    const useRule = Boolean(singleChecked && withRule && keyword.trim());
    const label = categories.find((category) => category.id === categoryId)?.name ?? "所选分类";
    setBusy(true);
    setNotice(null);
    try {
      const result = await batchClassify({
        ids,
        categoryId,
        createRule: useRule ? { keyword: keyword.trim() } : undefined,
      });
      const skipped = Math.max(0, ids.length - result.updated);
      const firstReason = result.failed?.[0]?.reason;
      const extras: string[] = [];
      if (result.rule) extras.push(`已建立规则「${result.rule.keyword}」`);
      if (skipped > 0) extras.push(`跳过 ${skipped} 笔（${firstReason ?? "记录已变更"}）`);
      setNotice({
        tone: skipped > 0 ? "warn" : "ok",
        text: `已归入「${label}」共 ${result.updated} 笔${extras.length > 0 ? `，${extras.join("，")}` : ""}`,
        undo: true,
      });
      setLastClassify({ entries, categoryName: label, keyword: useRule ? keyword.trim() : null });
      refreshBadge();
      await load(page, true);
    } catch (err) {
      const duplicated = err instanceof ApiError && err.status === 409;
      setNotice({
        tone: "err",
        text: duplicated
          ? `关键词「${keyword.trim()}」已有规则，本次未归类；取消勾选「同时建立关键词规则」后重试即可。`
          : err instanceof ApiError
            ? err.message
            : "归类失败，请重试",
      });
    } finally {
      setBusy(false);
    }
  }

  async function undo() {
    if (!lastClassify || undoBusy) return;
    setUndoBusy(true);
    setNotice(null);
    try {
      const result = await undoClassify(lastClassify.entries);
      const keptRule = lastClassify.keyword
        ? "（关键词规则已保留，可在分类页删除）"
        : "";
      if (result.failed > 0) {
        setNotice({
          tone: "warn",
          text: `已撤销 ${result.reverted} 笔，另有 ${result.failed} 笔未恢复（记录可能已被改动），可重试${keptRule}`,
          undo: true,
        });
      } else {
        setNotice({
          tone: "ok",
          text: `已撤销上一步：${result.reverted} 笔从「${lastClassify.categoryName}」回到待分类${keptRule}`,
        });
        setLastClassify(null);
      }
      refreshBadge();
      await load(page, true);
    } catch {
      setNotice({ tone: "err", text: "撤销失败，请刷新后重试" });
    } finally {
      setUndoBusy(false);
    }
  }

  /** 删除所选（FE-03）：批量软删除，移入回收而不是物理删除 */
  async function deleteSelected() {
    const ids = checkedOnPage;
    if (ids.length === 0 || deleting) return;
    setDeleting(true);
    setNotice(null);
    try {
      const result = await batchSoftDelete(ids);
      // 已删除的记录不能再参与「撤销上一步归类」，否则回退会命中 404
      setLastClassify((prev) => {
        if (!prev) return prev;
        const rest = prev.entries.filter((entry) => !ids.includes(entry.id));
        return rest.length > 0 ? { ...prev, entries: rest } : null;
      });
      setConfirmDelete(false);
      const skipped = Math.max(0, ids.length - result.deleted);
      setNotice({
        tone: skipped > 0 ? "warn" : "ok",
        text: `已删除 ${result.deleted} 笔，均移入回收（未物理删除）${
          skipped > 0 ? `；${skipped} 笔已不存在或已删除，已跳过` : ""
        }`,
      });
      refreshBadge();
      await load(page, true);
    } catch (err) {
      setNotice({ tone: "err", text: err instanceof ApiError ? err.message : "删除失败，请重试" });
    } finally {
      setDeleting(false);
    }
  }

  const subtitleText =
    total > 0 ? `${total} 笔待归类 · 勾选后确认归类，支持撤销上一步` : "全部处理完了";

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="待分类收件箱"
        subtitle={subtitleText}
        action={
          <Button
            variant="ghost"
            onClick={() => {
              void load(page);
              refreshBadge();
            }}
          >
            <RefreshCw size={11} />
            刷新
          </Button>
        }
      />

      {notice ? (
        <div
          className={cx(
            "flex flex-wrap items-center justify-between gap-2 rounded-sm border px-3 py-2 text-[10px] leading-relaxed",
            NOTICE_TONE[notice.tone],
          )}
        >
          <span className="min-w-0 break-words">{notice.text}</span>
          <span className="flex flex-wrap items-center gap-1.5">
            {lastClassify && notice.undo ? (
              <Button
                variant="tiny"
                onClick={() => void undo()}
                className={cx(undoBusy && "pointer-events-none opacity-60")}
              >
                <Undo2 size={10} />
                {undoBusy
                  ? "撤销中…"
                  : `撤销上一步（${lastClassify.entries.length} 笔）`}
              </Button>
            ) : null}
            <button
              type="button"
              onClick={() => setNotice(null)}
              aria-label="关闭提示"
              className="text-ink-4 hover:text-ink-2"
            >
              <X size={11} />
            </button>
          </span>
        </div>
      ) : null}

      <div className="grid grid-cols-1 items-start gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="min-w-0">
          <CardHeader
            title="待分类"
            hint={
              status === "ready"
                ? checkedOnPage.length > 0
                  ? `已选 ${checkedOnPage.length} / 本页 ${items.length} 笔`
                  : `${total} 笔`
                : undefined
            }
            action={
              <>
                <span className="hidden sm:inline-flex">
                  <Chip>按日期倒序</Chip>
                </span>
                {status === "ready" && items.length > 0 ? (
                  <button
                    type="button"
                    role="checkbox"
                    aria-checked={allChecked}
                    aria-label="全选本页"
                    onClick={() => setChecked((prev) => togglePageSelection(prev, pageIds))}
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
                ) : null}
              </>
            }
          />

          {status === "loading" ? (
            <ul aria-hidden>
              {[0, 1, 2, 3].map((index) => (
                <li
                  key={index}
                  className="flex items-center gap-2.5 border-b border-line-soft px-3 py-3"
                >
                  <Skeleton className="h-3.5 w-3.5" />
                  <div className="flex-1">
                    <Skeleton className="h-3 w-2/5" />
                    <Skeleton className="mt-1.5 h-2 w-1/4" />
                  </div>
                  <Skeleton className="h-3 w-16" />
                </li>
              ))}
            </ul>
          ) : null}

          {status === "error" ? (
            <ErrorState
              title="收件箱加载失败"
              description={error}
              onRetry={() => void load(page)}
              compact
            />
          ) : null}

          {status === "ready" && total === 0 ? (
            <EmptyState
              title="收件箱清空了"
              description="所有交易都已经有分类。新导入且未命中规则的交易会自动出现在这里。"
              action={<ButtonLink href="/ledger">去账本</ButtonLink>}
            />
          ) : null}

          {status === "ready" && total > 0 ? (
            <ul>
              {items.map((item) => {
                const isChecked = checkedOnPage.includes(item.id);
                const income = item.direction === "INCOME";
                return (
                  <li
                    key={item.id}
                    onClick={() => setChecked((prev) => toggleSelection(prev, item.id))}
                    className={cx(
                      "flex cursor-pointer items-center gap-2.5 border-b border-line-soft px-3 py-2.5 last:border-b-0",
                      isChecked ? "bg-sunken" : "hover:bg-canvas",
                    )}
                  >
                    <button
                      type="button"
                      role="checkbox"
                      aria-checked={isChecked}
                      aria-label={`勾选 ${item.merchant}`}
                      onClick={(event) => {
                        event.stopPropagation();
                        setChecked((prev) => toggleSelection(prev, item.id));
                      }}
                      className={cx(
                        "flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[4px] border",
                        isChecked
                          ? "border-coral bg-coral text-ink-on-coral"
                          : "border-line bg-surface",
                      )}
                    >
                      {isChecked ? <Check size={9} /> : null}
                    </button>

                    <span
                      className={cx(
                        "h-1.5 w-1.5 shrink-0 rounded-full",
                        item.status === "duplicate" ? "bg-warn" : "bg-ink-4",
                      )}
                    />

                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[10.5px] font-semibold">{item.merchant}</p>
                      <p className="mt-0.5 truncate text-[9px] text-ink-4">
                        {formatTxTime(item.occurredAt)} · {SOURCE_LABEL[item.source]}
                        {item.note ? ` · ${item.note}` : ""}
                      </p>
                    </div>

                    <span
                      className={cx(
                        "nums shrink-0 text-[11px] font-semibold",
                        income && "text-mint-ink",
                      )}
                    >
                      {income ? "+" : "-"}
                      {formatCents(item.amount)}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : null}

          {status === "ready" && checkedOnPage.length > 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft bg-sunken px-3 py-2 text-[9.5px] text-ink-2">
              <span className="nums">
                已勾选 {checkedOnPage.length} 笔 · 合计 {formatCents(selectedAmount)}
              </span>
              <span className="flex flex-wrap items-center gap-2">
                {confirmDelete ? (
                  <>
                    <span className="text-alert-ink">
                      删除这 {checkedOnPage.length} 笔？移入回收
                    </span>
                    <Button
                      variant="tiny"
                      onClick={() => void deleteSelected()}
                      className={cx(
                        "border-alert-100 bg-alert-50 font-semibold text-alert-ink",
                        deleting && "pointer-events-none opacity-60",
                      )}
                    >
                      {deleting ? "删除中…" : "确认删除"}
                    </Button>
                    <Button
                      variant="tiny"
                      onClick={() => setConfirmDelete(false)}
                      className={cx(deleting && "pointer-events-none opacity-60")}
                    >
                      取消
                    </Button>
                  </>
                ) : (
                  <>
                    <Button
                      variant="tiny"
                      onClick={() => setConfirmDelete(true)}
                      className={cx(deleting && "pointer-events-none opacity-60")}
                    >
                      <Trash2 size={10} />
                      删除所选
                    </Button>
                    <button
                      type="button"
                      onClick={() => setChecked([])}
                      className="text-ink-3 underline decoration-dotted underline-offset-2 hover:text-ink-2"
                    >
                      清空选择
                    </button>
                  </>
                )}
              </span>
            </div>
          ) : null}

          {status === "ready" && total > 0 ? (
            <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft px-3 py-2 text-[9.5px] text-ink-4">
              <span>{`第 ${page} / ${lastPage} 页 · 每页 ${PAGE_SIZE} 笔`}</span>
              <span className="flex items-center gap-1.5">
                <Button
                  variant="tiny"
                  onClick={() => handlePageChange(page - 1)}
                  className={page > 1 ? "" : "pointer-events-none opacity-40"}
                >
                  上一页
                </Button>
                <Button
                  variant="tiny"
                  onClick={() => handlePageChange(page + 1)}
                  className={page < lastPage ? "" : "pointer-events-none opacity-40"}
                >
                  下一页
                </Button>
              </span>
            </footer>
          ) : null}
        </Card>

        <div className="flex min-w-0 flex-col gap-3">
          <Card>
            <CardHeader
              title="归类操作"
              hint={
                checkedOnPage.length > 0 ? `已勾选 ${checkedOnPage.length} 笔` : undefined
              }
            />
            <div className="flex flex-col gap-2 px-4 pb-4">
              {checkedOnPage.length === 0 ? (
                <>
                  <p className="text-[10px] leading-relaxed text-ink-4">
                    在左侧勾选要归类的记录（可多选），再选择分类确认。单条与批量走同一套勾选流程。
                  </p>
                  {lastClassify ? (
                    <>
                      <Divider className="my-1" />
                      <p className="text-[9.5px] text-ink-3">
                        最近一次：归入「{lastClassify.categoryName}」{lastClassify.entries.length} 笔
                      </p>
                      <Button
                        variant="ghost"
                        onClick={() => void undo()}
                        className={cx(
                          "self-start",
                          undoBusy && "pointer-events-none opacity-60",
                        )}
                      >
                        <Undo2 size={10} />
                        {undoBusy ? "撤销中…" : "撤销上一步"}
                      </Button>
                    </>
                  ) : null}
                </>
              ) : (
                <>
                  {singleChecked ? (
                    <>
                      <div className="flex items-center justify-between gap-2">
                        <p className="min-w-0 truncate text-[11px] font-semibold">
                          {singleChecked.merchant}
                        </p>
                        <span className="nums shrink-0 text-[11px] font-semibold">
                          {formatCents(singleChecked.amount)}
                        </span>
                      </div>
                      <p className="text-[9px] text-ink-4">
                        {SOURCE_LABEL[singleChecked.source]} ·{" "}
                        {formatTxTime(singleChecked.occurredAt)} · 无规则命中
                      </p>
                    </>
                  ) : (
                    <>
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-[11px] font-semibold">
                          批量归类 · {checkedOnPage.length} 笔
                        </p>
                        <span className="nums shrink-0 text-[11px] font-semibold">
                          {formatCents(selectedAmount)}
                        </span>
                      </div>
                      <p className="text-[9px] text-ink-4">已勾选的记录将统一归入同一分类</p>
                    </>
                  )}

                  <Divider className="my-1" />

                  <p className="text-[9.5px] text-ink-3">① 指定分类</p>
                  <div className="flex flex-wrap gap-1.5">
                    {availableCategories.map((category) => {
                      const active = category.id === categoryId;
                      return (
                        <button
                          key={category.id}
                          type="button"
                          onClick={() => setCategoryId(category.id)}
                          className={cx(
                            "rounded-pill border px-2.5 py-1 text-[10px]",
                            active
                              ? "border-coral-100 bg-coral-50 font-semibold text-coral-ink"
                              : "border-line bg-surface text-ink-2 hover:bg-sunken",
                          )}
                        >
                          {category.name}
                        </button>
                      );
                    })}
                  </div>
                  {availableCategories.length === 0 ? (
                    <p className="text-[9px] text-ink-4">
                      暂无可用分类，请先到分类页新建一个。
                    </p>
                  ) : null}
                  {directions.size > 1 ? (
                    <p className="text-[9px] leading-relaxed text-warn-ink">
                      勾选里同时有收入与支出：一次只能按一种方向归类，方向不一致的记录会被跳过。
                    </p>
                  ) : null}

                  <Divider className="my-1" />

                  <label
                    className={cx(
                      "flex items-start gap-1.5 text-[9.5px] text-ink-2",
                      !singleChecked && "opacity-50",
                    )}
                  >
                    <input
                      type="checkbox"
                      checked={withRule}
                      disabled={!singleChecked}
                      onChange={(event) => setWithRule(event.target.checked)}
                      className="mt-0.5 h-3 w-3 accent-coral"
                    />
                    <span>② 同时为该商户建立关键词规则</span>
                  </label>
                  <input
                    value={keyword}
                    onChange={(event) => setKeyword(event.target.value)}
                    disabled={!withRule || !singleChecked}
                    placeholder="关键词"
                    className={cx(
                      "w-full rounded-sm border border-line bg-surface px-2 py-1.5 text-[10px] outline-none placeholder:text-ink-4 focus:border-coral focus:ring-2 focus:ring-coral-100",
                      (!withRule || !singleChecked) && "opacity-50",
                    )}
                  />
                  <p className="text-[9px] leading-relaxed text-ink-4">
                    {singleChecked
                      ? "用户规则优先于内置词库，命中后不再进收件箱"
                      : "批量归类只改分类，不沉淀规则；需要建规则时勾选单条处理"}
                  </p>

                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    <Button
                      variant="primary"
                      onClick={() => void classify()}
                      className={cx((!categoryId || busy) && "pointer-events-none opacity-50")}
                    >
                      {busy
                        ? "归类中…"
                        : `确认归类${checkedOnPage.length > 1 ? `（${checkedOnPage.length} 笔）` : ""}`}
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => setChecked([])}
                      className={cx(busy && "pointer-events-none opacity-50")}
                    >
                      清空选择
                    </Button>
                  </div>
                  <p className="text-[9px] leading-relaxed text-ink-4">
                    归类完成后可在上方提示条点「撤销上一步」一键回退。
                  </p>
                </>
              )}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
