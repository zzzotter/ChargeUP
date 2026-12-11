"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Hourglass, Plus, ShieldCheck, Target, TriangleAlert } from "lucide-react";

import { ModuleDisabledCard } from "@/components/module-gate";
import {
  Button,
  ButtonLink,
  Card,
  Chip,
  EmptyState,
  ErrorState,
  PageHeader,
  Skeleton,
  cx,
} from "@/components/ui";
import { ApiError, listPurchaseIntents, startIntentCooling } from "@/lib/api/client";
import type { PurchaseIntent } from "@/lib/api/types";
import { formatCents } from "@/lib/format";
import {
  INTENT_GROUP_KEYS,
  INTENT_GROUP_LABEL,
  abandonedSavings,
  averageCoolingHours,
  awaitingCount,
  decisionLabel,
  filterByGroup,
  formatRemaining,
  groupOf,
  interceptionRate,
  type IntentGroupKey,
} from "@/lib/intents";
import { isModuleEnabled, useModules } from "@/lib/modules";

type Status = "loading" | "ready" | "error";
type Tab = IntentGroupKey | "ALL";

const PAGE_LIMIT = 100;

const GROUP_TONE: Record<IntentGroupKey, "default" | "coral" | "mint" | "lilac" | "warn" | "alert"> =
  {
    CREATED: "lilac",
    COOLING: "coral",
    AWAITING: "warn",
    DECIDED: "mint",
  };

function shortDate(iso: string | null): string {
  return iso ? iso.slice(5, 10) : "—";
}

function shortDateTime(iso: string | null): string {
  return iso ? iso.slice(5, 16).replace("T", " ") : "—";
}

export function IntentsView() {
  const modules = useModules();

  const [status, setStatus] = useState<Status>("loading");
  const [error, setError] = useState<string | null>(null);
  const [intents, setIntents] = useState<PurchaseIntent[]>([]);
  const [total, setTotal] = useState(0);
  const [tab, setTab] = useState<Tab>("ALL");
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setStatus("loading");
    try {
      const page = await listPurchaseIntents({ pageSize: PAGE_LIMIT });
      setIntents(page.items);
      setTotal(page.total);
      setStatus("ready");
      setError(null);
    } catch (err) {
      setStatus("error");
      setError(err instanceof ApiError ? err.message : "加载失败");
    }
  }, []);

  useEffect(() => {
    if (!isModuleEnabled(modules, "intents")) return;
    void load();
  }, [load, modules]);

  const stats = useMemo(
    () => ({
      rate: interceptionRate(intents),
      cooling: averageCoolingHours(intents),
      awaiting: awaitingCount(intents),
      saved: abandonedSavings(intents),
    }),
    [intents],
  );

  const visible = useMemo(() => filterByGroup(intents, tab), [intents, tab]);

  const counts = useMemo(() => {
    const map: Record<IntentGroupKey, number> = { CREATED: 0, COOLING: 0, AWAITING: 0, DECIDED: 0 };
    for (const intent of intents) map[groupOf(intent)] += 1;
    return map;
  }, [intents]);

  async function handleStartCooling(intent: PurchaseIntent) {
    setBusyId(intent.id);
    setNotice(null);
    try {
      const updated = await startIntentCooling(intent.id);
      setIntents((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setNotice(`「${updated.itemName}」已进入 48 小时冷静期，到期后再做决定。`);
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : "操作失败，请稍后重试");
    } finally {
      setBusyId(null);
    }
  }

  if (modules && !isModuleEnabled(modules, "intents")) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="购买意图" subtitle="P2 消费干预 · 冷静期" />
        <ModuleDisabledCard moduleKey="intents" />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="购买意图"
        subtitle="P2 消费干预 · 想买先记下来，冷静 48 小时再决定"
        action={
          <ButtonLink href="/intents/new">
            <Plus size={12} />
            新建意图
          </ButtonLink>
        }
      />

      {notice ? (
        <p className="rounded-sm border border-mint-100 bg-mint-50 px-3 py-2 text-[10px] text-mint-ink">
          {notice}
        </p>
      ) : null}

      {status === "error" ? (
        <Card>
          <ErrorState title="意图加载失败" description={error} onRetry={() => void load()} />
        </Card>
      ) : null}

      {status === "loading" ? (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            {[0, 1, 2].map((index) => (
              <Card key={index} className="p-4">
                <Skeleton className="h-2.5 w-16" />
                <Skeleton className="mt-2 h-6 w-24" />
                <Skeleton className="mt-2 h-2 w-20" />
              </Card>
            ))}
          </div>
          <Card className="p-3">
            {[0, 1, 2, 3].map((index) => (
              <div key={index} className="flex items-center gap-3 border-b border-line-soft py-2.5 last:border-b-0">
                <Skeleton className="h-3 w-32" />
                <Skeleton className="ml-auto h-3 w-16" />
                <Skeleton className="h-3 w-20" />
              </div>
            ))}
          </Card>
        </>
      ) : null}

      {status === "ready" ? (
        <>
          {/* W13：顶部三张统计卡——拦截率 / 平均冷静时长 / 到期提醒数 */}
          <div className="grid gap-3 sm:grid-cols-3">
            <Card className="p-4">
              <p className="flex items-center gap-1.5 text-[9.5px] text-ink-3">
                <ShieldCheck size={11} className="text-mint-ink" />
                拦截率
              </p>
              <p className="nums mt-1 text-[20px] font-bold leading-tight">
                {Math.round(stats.rate * 100)}
                <span className="ml-0.5 text-[11px] font-semibold text-ink-4">%</span>
              </p>
              <p className="mt-1 text-[9px] text-ink-4">
                放弃 {intents.filter((item) => item.decision === "ABANDONED").length} / 已决策{" "}
                {counts.DECIDED} 件
              </p>
            </Card>

            <Card className="p-4">
              <p className="flex items-center gap-1.5 text-[9.5px] text-ink-3">
                <Hourglass size={11} className="text-coral-ink" />
                平均冷静时长
              </p>
              <p className="nums mt-1 text-[20px] font-bold leading-tight">
                {stats.cooling === null ? "—" : Math.round(stats.cooling)}
                <span className="ml-0.5 text-[11px] font-semibold text-ink-4">小时</span>
              </p>
              <p className="mt-1 text-[9px] text-ink-4">
                {stats.cooling === null ? "还没有进入冷静期的意图" : "延期一次会变成 96 小时"}
              </p>
            </Card>

            <Card className="p-4">
              <p className="flex items-center gap-1.5 text-[9.5px] text-ink-3">
                <TriangleAlert size={11} className="text-warn-ink" />
                到期提醒
              </p>
              <p className="nums mt-1 text-[20px] font-bold leading-tight">
                {stats.awaiting}
                <span className="ml-0.5 text-[11px] font-semibold text-ink-4">件</span>
              </p>
              <p className="mt-1 text-[9px] text-ink-4">
                {stats.awaiting > 0 ? "冷静期已结束，等你做决定" : "暂时没有到期的意图"}
              </p>
            </Card>
          </div>

          {stats.saved > 0 ? (
            <p className="rounded-sm border border-mint-100 bg-mint-50 px-3 py-2 text-[10px] text-mint-ink">
              截至现在，放弃掉的 {intents.filter((item) => item.decision === "ABANDONED").length} 件一共省下{" "}
              <span className="nums font-semibold">{formatCents(stats.saved)}</span>。
            </p>
          ) : null}

          <div className="flex flex-wrap items-center gap-1.5">
            <TabButton active={tab === "ALL"} onClick={() => setTab("ALL")}>
              全部 {intents.length}
            </TabButton>
            {INTENT_GROUP_KEYS.map((key) => (
              <TabButton key={key} active={tab === key} onClick={() => setTab(key)}>
                {INTENT_GROUP_LABEL[key]} {counts[key]}
              </TabButton>
            ))}
            {total > intents.length ? (
              <span className="ml-auto text-[9px] text-ink-4">
                共 {total} 条，当前展示前 {intents.length} 条
              </span>
            ) : null}
          </div>

          {visible.length === 0 ? (
            <Card>
              <EmptyState
                title={intents.length === 0 ? "还没有想买的东西" : "这一组暂时是空的"}
                description={
                  intents.length === 0
                    ? "把想买的东西记下来，设定 48 小时冷静期；到期再决定买下还是放弃，避免冲动消费。"
                    : "换个分组看看，或新建一条意图。"
                }
                action={
                  <ButtonLink href="/intents/new">
                    <Plus size={12} />
                    新建意图
                  </ButtonLink>
                }
              />
            </Card>
          ) : (
            <Card className="divide-y divide-line-soft">
              {visible.map((intent) => (
                <IntentRow
                  key={intent.id}
                  intent={intent}
                  busy={busyId === intent.id}
                  onStartCooling={() => void handleStartCooling(intent)}
                />
              ))}
            </Card>
          )}

          <p className="text-[9px] leading-relaxed text-ink-4">
            状态机不可逆：待开始 → 冷静中 → 已决策（延期只改截止时间，不改状态）。点任意意图进入详情，可看秒级倒计时并做买下 / 放弃 / 延期决定；到期提醒仅在站内展示。
          </p>
        </>
      ) : null}
    </div>
  );
}

function TabButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cx(
        "press rounded-pill border px-2.5 py-1 text-[10px]",
        active
          ? "border-coral-100 bg-coral-50 font-semibold text-coral-ink"
          : "border-line bg-surface text-ink-3 hover:bg-sunken",
      )}
    >
      {children}
    </button>
  );
}

function IntentRow({
  intent,
  busy,
  onStartCooling,
}: {
  intent: PurchaseIntent;
  busy: boolean;
  onStartCooling: () => void;
}) {
  const group = groupOf(intent);
  const decision = decisionLabel(intent);
  const saving = intent.decision === "ABANDONED" ? intent.price : 0;

  return (
    <div className="flex flex-wrap items-center gap-2 px-3.5 py-3">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <Link
            href={`/intents/${intent.id}`}
            className="truncate text-[11.5px] font-semibold hover:underline"
          >
            {intent.itemName}
          </Link>
          <Chip tone={GROUP_TONE[group]}>{INTENT_GROUP_LABEL[group]}</Chip>
          {intent.deferredOnce ? <Chip tone="lilac">已延期一次</Chip> : null}
        </div>
        <p className="mt-0.5 truncate text-[9.5px] text-ink-4">
          {intent.reason ? `${intent.reason} · ` : ""}
          记录于 {shortDate(intent.createdAt)}
          {intent.coolingEndsAt ? ` · 冷静至 ${shortDateTime(intent.coolingEndsAt)}` : ""}
        </p>
      </div>

      <div className="text-right">
        <p className="nums text-[11.5px] font-semibold">{formatCents(intent.price)}</p>
        <p className="text-[9px] text-ink-4">
          {intent.status === "COOLING_DOWN"
            ? `剩余 ${formatRemaining(intent.remainingSeconds, intent.expired)}`
            : "—"}
        </p>
      </div>

      <div className="ml-1 flex w-[104px] shrink-0 items-center justify-end gap-1.5">
        {decision ? (
          <span className="text-right">
            <span className="block text-[9.5px] font-semibold text-ink-2">{decision}</span>
            {saving > 0 ? (
              <span className="nums block text-[9px] text-mint-ink">省下 {formatCents(saving)}</span>
            ) : null}
          </span>
        ) : group === "CREATED" ? (
          <Button
            variant="tiny"
            onClick={onStartCooling}
            className={cx(busy && "pointer-events-none opacity-50")}
          >
            <Hourglass size={10} />
            {busy ? "处理中…" : "进入冷静期"}
          </Button>
        ) : group === "AWAITING" ? (
          <Link
            href={`/intents/${intent.id}`}
            className="press flex items-center gap-1 rounded-pill border border-warn-100 bg-warn-50 px-2.5 py-1 text-[10px] font-semibold text-warn-ink hover:bg-warn-100/60"
          >
            <TriangleAlert size={10} />
            去决策
          </Link>
        ) : (
          <Link
            href={`/intents/${intent.id}`}
            className="flex items-center gap-1 text-[9.5px] text-ink-3 underline decoration-dotted underline-offset-2"
          >
            <Target size={10} />
            查看
          </Link>
        )}
      </div>
    </div>
  );
}