"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ChevronLeft,
  Hourglass,
  Link2,
  ShieldCheck,
  ShoppingBag,
  TriangleAlert,
  X,
} from "lucide-react";

import { Countdown } from "@/components/intents/countdown";
import { PersuasionCard } from "@/components/intents/persuasion-card";
import { SimilarList, type SimilarStatus } from "@/components/intents/similar-list";
import { ModuleDisabledCard } from "@/components/module-gate";
import {
  Button,
  ButtonLink,
  Card,
  CardHeader,
  Chip,
  Divider,
  ErrorState,
  PageHeader,
  Skeleton,
  cx,
} from "@/components/ui";
import {
  ApiError,
  decideIntent,
  deferIntent,
  findSimilarItems,
  getPurchaseIntent,
  startIntentCooling,
} from "@/lib/api/client";
import type { PurchaseIntent, SimilarMatch } from "@/lib/api/types";
import { formatCents } from "@/lib/format";
import {
  canDecide,
  canDefer,
  decisionLabel,
  decisionNextStep,
  formatCountdown,
  groupOf,
} from "@/lib/intents";
import { isModuleEnabled, useModules } from "@/lib/modules";

type Status = "loading" | "ready" | "error";
type Notice = { tone: "ok" | "err"; text: string } | null;
type Choice = "BOUGHT" | "ABANDONED";

const STATUS_LABEL: Record<"CREATED" | "COOLING" | "AWAITING" | "DECIDED", string> = {
  CREATED: "待开始",
  COOLING: "冷静中",
  AWAITING: "冷静期已结束",
  DECIDED: "已决策",
};

const STATUS_TONE: Record<"CREATED" | "COOLING" | "AWAITING" | "DECIDED", "lilac" | "coral" | "warn" | "mint"> =
  {
    CREATED: "lilac",
    COOLING: "coral",
    AWAITING: "warn",
    DECIDED: "mint",
  };

function shortDateTime(iso: string | null): string {
  return iso ? iso.slice(0, 16).replace("T", " ") : "—";
}

export function IntentDetailView({ id }: { id: string }) {
  const router = useRouter();
  const modules = useModules();

  const [status, setStatus] = useState<Status>("loading");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [intent, setIntent] = useState<PurchaseIntent | null>(null);

  const [busy, setBusy] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<Choice | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  /** 相似物品（W15 决策依据）；失败只提示「暂无法比对」，不影响决策 */
  const [similarStatus, setSimilarStatus] = useState<SimilarStatus>("idle");
  const [matches, setMatches] = useState<SimilarMatch[]>([]);
  const [similarError, setSimilarError] = useState<string | null>(null);
  /** 进度条依赖当前时间：挂载后再算，避免 SSR 与浏览器时钟差造成水合告警 */
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  const loadSimilar = useCallback(async () => {
    setSimilarStatus("loading");
    setSimilarError(null);
    try {
      setMatches(await findSimilarItems(id));
      setSimilarStatus("ready");
    } catch (error) {
      setSimilarStatus("error");
      setSimilarError(
        error instanceof ApiError
          ? `${error.message}　暂无法比对，不影响你做决定。`
          : "暂无法比对，不影响你做决定。",
      );
    }
  }, [id]);

  const intentsEnabled = isModuleEnabled(modules, "intents");

  useEffect(() => {
    if (!intentsEnabled) return;
    void loadSimilar();
  }, [intentsEnabled, loadSimilar]);

  const reload = useCallback(() => setReloadKey((key) => key + 1), []);

  useEffect(() => {
    let alive = true;
    setStatus("loading");
    getPurchaseIntent(id)
      .then((record) => {
        if (!alive) return;
        setIntent(record);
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
  }, [id, reloadKey]);

  const group = intent ? groupOf(intent) : null;

  /** 统一的动作执行：成功更新本地状态；409 提示并刷新；404 落到错误态 */
  const run = useCallback(
    async (label: string, action: () => Promise<PurchaseIntent>, successText: (next: PurchaseIntent) => string) => {
      setBusy(label);
      setNotice(null);
      try {
        const next = await action();
        setIntent(next);
        setNotice({ tone: "ok", text: successText(next) });
      } catch (error) {
        if (error instanceof ApiError) {
          setNotice({ tone: "err", text: error.message });
          // 409 非法流转 / 404：以服务端为准重新拉一次
          if (error.status === 409 || error.status === 404) reload();
        } else {
          setNotice({ tone: "err", text: "操作失败，请稍后重试" });
        }
      } finally {
        setBusy(null);
        setConfirming(null);
      }
    },
    [reload],
  );

  async function handleDecision(choice: Choice) {
    if (!intent) return;
    await run(
      choice,
      () => decideIntent(intent.id, choice),
      (next) =>
        next.decision === "ABANDONED"
          ? `已放弃「${next.itemName}」，省下 ${formatCents(next.price)}。`
          : `已买下「${next.itemName}」。`,
    );
  }

  async function handleDefer() {
    if (!intent) return;
    await run("DEFERRED", () => deferIntent(intent.id), () => "已延期 48 小时，到期后仍需最终决定。");
  }

  async function handleStartCooling() {
    if (!intent) return;
    await run(
      "COOLING",
      () => startIntentCooling(intent.id),
      () => "已进入 48 小时冷静期，倒计时已开始。",
    );
  }

  const progress = useMemo(() => {
    if (!mounted || !intent?.coolingEndsAt || !intent.createdAt) return null;
    const start = Date.parse(intent.createdAt);
    const end = Date.parse(intent.coolingEndsAt);
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return null;
    const ratio = (Date.now() - start) / (end - start);
    return Math.min(1, Math.max(0, ratio));
  }, [intent, mounted]);

  if (modules && !isModuleEnabled(modules, "intents")) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="意图详情" subtitle="冷静期、劝阻与决策" />
        <ModuleDisabledCard moduleKey="intents" />
      </div>
    );
  }

  if (status === "loading") {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="意图详情" subtitle="加载中…" />
        <Card className="p-5">
          <Skeleton className="mx-auto h-2.5 w-20" />
          <Skeleton className="mx-auto mt-3 h-9 w-40" />
          <Skeleton className="mx-auto mt-2 h-2 w-32" />
        </Card>
        <div className="grid items-start gap-3 lg:grid-cols-[1fr_260px]">
          <Card className="p-4">
            <Skeleton className="h-24 w-full" />
          </Card>
          <Card className="p-4">
            <Skeleton className="h-24 w-full" />
          </Card>
        </div>
      </div>
    );
  }

  if (status === "error" || !intent || !group) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="意图详情" subtitle="无法打开这条意图" />
        <Card>
          <ErrorState
            title="意图不存在"
            description={`${loadError ?? "记录不存在"}　链接里的编号可能不正确，或者这条意图已被移除。`}
            onRetry={reload}
            extra={
              <ButtonLink href="/intents" variant="ghost">
                <ChevronLeft size={11} />
                返回意图列表
              </ButtonLink>
            }
          />
        </Card>
      </div>
    );
  }

  const decided = intent.status === "DECIDED";
  const expired = Boolean(intent.expired) || group === "AWAITING";

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title={intent.itemName}
        subtitle={`${formatCents(intent.price)} · ${STATUS_LABEL[group]} · 记录于 ${shortDateTime(intent.createdAt)}`}
        action={
          <ButtonLink href="/intents" variant="ghost">
            <ChevronLeft size={11} />
            返回列表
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

      {expired && !decided ? (
        <p className="flex items-start gap-1.5 rounded-sm border border-warn-100 bg-warn-50 px-3 py-2 text-[10px] leading-relaxed text-warn-ink">
          <TriangleAlert size={11} className="mt-0.5 shrink-0" />
          冷静期已结束，现在做决定：买下、放弃，或再延期一次。决策不可撤销（延期除外）。
        </p>
      ) : null}

      {/* W15：顶部倒计时是视觉焦点 */}
      <Card className="px-5 py-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-full bg-coral-50 text-coral-ink">
              <Hourglass size={16} />
            </span>
            <div>
              <p className="text-[11px] font-semibold">冷静期倒计时</p>
              <p className="text-[9px] text-ink-4">
                {intent.coolingEndsAt ? `冷静至 ${shortDateTime(intent.coolingEndsAt)}` : "还没有进入冷静期"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Countdown
              endsAt={intent.coolingEndsAt}
              expired={expired}
              onExpire={reload}
              className="min-w-[132px]"
            />
            <Chip tone={STATUS_TONE[group]}>{STATUS_LABEL[group]}</Chip>
          </div>
        </div>

        {progress !== null ? (
          <div className="mt-4">
            <div className="h-1.5 rounded-pill bg-sunken">
              <div
                className={cx("h-full rounded-pill", expired ? "bg-warn" : "bg-coral")}
                style={{ width: `${Math.round(progress * 100)}%` }}
              />
            </div>
            <div className="mt-1 flex justify-between text-[8.5px] text-ink-4">
              <span>记录</span>
              <span>{progress >= 1 ? "冷静期已走完" : `已过 ${Math.round(progress * 100)}%`}</span>
              <span>到期</span>
            </div>
          </div>
        ) : null}
      </Card>

      <div className="grid items-start gap-3 lg:grid-cols-[1fr_260px]">
        <div className="flex flex-col gap-3">
          <PersuasionCard intentId={intent.id} enabled={intent.status !== "CREATED"} />

          <Card className="p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-[12px] font-semibold">做决定</h2>
              <span className="text-[9px] text-ink-4">决策后不可撤销（延期除外）</span>
            </div>

            {decided ? (
              <div className="rounded-sm border border-mint-100 bg-mint-50 px-3 py-3">
                <p className="flex items-center gap-1.5 text-[11px] font-semibold text-mint-ink">
                  <ShieldCheck size={13} />
                  {decisionLabel(intent) ?? "已决策"}
                  {intent.decision === "ABANDONED" ? (
                    <span className="nums ml-1 font-normal">· 省下 {formatCents(intent.price)}</span>
                  ) : null}
                </p>
                <p className="mt-1 text-[9.5px] leading-relaxed text-mint-ink/80">
                  {decisionNextStep(intent)}
                </p>
                {intent.decision === "BOUGHT" ? (
                  <Link
                    href="/import/quick"
                    className="mt-2 inline-block text-[9.5px] text-coral-ink underline decoration-dotted underline-offset-2"
                  >
                    去快捷填写记一笔 →
                  </Link>
                ) : null}
              </div>
            ) : group === "CREATED" ? (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="primary"
                  onClick={() => void handleStartCooling()}
                  className={cx(busy === "COOLING" && "pointer-events-none opacity-60")}
                >
                  <Hourglass size={12} />
                  {busy === "COOLING" ? "处理中…" : "进入冷静期 48 小时"}
                </Button>
                <span className="text-[9px] text-ink-4">还没开始冷却，进入后才能做决定。</span>
              </div>
            ) : (
              <>
                <div className="grid gap-2 sm:grid-cols-3">
                  <DecisionButton
                    icon={<ShoppingBag size={13} />}
                    title="买下"
                    hint="想清楚了，确实需要"
                    tone="coral"
                    active={confirming === "BOUGHT"}
                    disabled={busy !== null}
                    onClick={() => setConfirming("BOUGHT")}
                  />
                  <DecisionButton
                    icon={<X size={13} />}
                    title="放弃"
                    hint="不买了，省下这笔钱"
                    tone="mint"
                    active={confirming === "ABANDONED"}
                    disabled={busy !== null}
                    onClick={() => setConfirming("ABANDONED")}
                  />
                  <DecisionButton
                    icon={<Hourglass size={13} />}
                    title="延期 48 小时"
                    hint={canDefer(intent) ? "再想想，只能用一次" : "已延期过，不能再延"}
                    tone="lilac"
                    disabled={busy !== null || !canDefer(intent)}
                    onClick={() => void handleDefer()}
                  />
                </div>

                {confirming ? (
                  <div className="mt-3 flex flex-wrap items-center gap-2 rounded-sm border border-alert-100 bg-alert-50 px-3 py-2">
                    <span className="text-[10px] text-alert-ink">
                      确认{confirming === "BOUGHT" ? "买下" : "放弃"}？该决策不可撤销。
                    </span>
                    <Button
                      variant="tiny"
                      onClick={() => void handleDecision(confirming)}
                      className={cx(busy !== null && "pointer-events-none opacity-50")}
                    >
                      {busy ? "处理中…" : "确认"}
                    </Button>
                    <Button variant="tiny" onClick={() => setConfirming(null)}>
                      取消
                    </Button>
                  </div>
                ) : (
                  <p className="mt-3 text-[9px] leading-relaxed text-ink-4">
                    {canDecide(intent)
                      ? "冷静期没结束也可以提前决定；延期只推迟截止时间，不改状态。"
                      : "当前状态不可决策。"}
                  </p>
                )}
              </>
            )}
          </Card>

          <Card>
            <CardHeader title="意图信息" />
            <div className="flex flex-col gap-2 px-4 pb-4 text-[10px]">
              <div className="flex items-center justify-between gap-3">
                <span className="text-ink-4">价格</span>
                <span className="nums font-semibold">{formatCents(intent.price)}</span>
              </div>
              <div className="flex items-center justify-between gap-3">
                <span className="text-ink-4">记录时间</span>
                <span className="nums">{shortDateTime(intent.createdAt)}</span>
              </div>
              <div className="flex items-center justify-between gap-3">
                <span className="text-ink-4">冷静截止</span>
                <span className="nums">{shortDateTime(intent.coolingEndsAt)}</span>
              </div>
              <div className="flex items-center justify-between gap-3">
                <span className="text-ink-4">是否延期过</span>
                <span>{intent.deferredOnce ? "已延期一次" : "未延期"}</span>
              </div>
              {intent.reason ? (
                <>
                  <Divider className="my-1" />
                  <div>
                    <p className="text-ink-4">想买的理由</p>
                    <p className="mt-1 whitespace-pre-wrap leading-relaxed text-ink-2">{intent.reason}</p>
                  </div>
                </>
              ) : null}
              {intent.link && /^https?:\/\//i.test(intent.link) ? (
                <>
                  <Divider className="my-1" />
                  <a
                    href={intent.link}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-1.5 break-all text-[9.5px] text-coral-ink underline decoration-dotted underline-offset-2"
                  >
                    <Link2 size={10} className="shrink-0" />
                    {intent.link}
                  </a>
                </>
              ) : null}
              {intent.imageUrl ? (
                <a
                  href={intent.imageUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="text-[9.5px] text-coral-ink underline decoration-dotted underline-offset-2"
                >
                  查看商品图
                </a>
              ) : null}
            </div>
          </Card>

          <SimilarList
            status={similarStatus}
            matches={matches}
            error={similarError}
            onRetry={() => void loadSimilar()}
            title="相似物品对比"
            hint={
              similarStatus === "ready"
                ? matches.length > 0
                  ? `衣橱里找到 ${matches.length} 件相似物品`
                  : "衣橱里没有相似物品"
                : undefined
            }
          />
        </div>

        <div className="flex flex-col gap-3">
          <Card className="p-4">
            <h2 className="text-[11px] font-semibold text-ink-2">当前状态</h2>
            <div className="mt-2 flex flex-col gap-2">
              <Chip tone={STATUS_TONE[group]}>{STATUS_LABEL[group]}</Chip>
              <p className="text-[9.5px] leading-relaxed text-ink-4">
                {group === "CREATED"
                  ? "刚记下来，还没开始冷静期。"
                  : group === "COOLING"
                    ? `冷静期还剩 ${formatCountdown(Math.max(0, intent.remainingSeconds ?? 0) * 1000).clock}。`
                    : group === "AWAITING"
                      ? "冷静期已结束，等你做最终决定。"
                      : `已决策：${decisionLabel(intent) ?? "—"}。`}
              </p>
            </div>
          </Card>

          <Card flat>
            <CardHeader title="规则说明" />
            <ul className="flex flex-col gap-1.5 px-4 pb-4 text-[9px] leading-relaxed text-ink-4">
              <li>· 状态机不可逆：待开始 → 冷静中 → 已决策。</li>
              <li>· 延期只能一次，且不改变「冷静中」状态，只推迟截止时间。</li>
              <li>· 决策必须在冷静期中；重复决策会返回 409 并自动刷新。</li>
              <li>· 到期提醒只在站内展示，不依赖系统推送。</li>
              <li>
                ·{" "}
                <Link href="/intents" className="underline decoration-dotted underline-offset-2">
                  回到意图列表
                </Link>
                {" "}查看全部。
              </li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

function DecisionButton({
  icon,
  title,
  hint,
  tone,
  disabled = false,
  active = false,
  onClick,
}: {
  icon: React.ReactNode;
  title: string;
  hint: string;
  tone: "coral" | "mint" | "lilac";
  disabled?: boolean;
  active?: boolean;
  onClick: () => void;
}) {
  const toneClass = {
    coral: "border-coral-100 bg-coral-50 text-coral-ink hover:bg-coral-100/60",
    mint: "border-mint-100 bg-mint-50 text-mint-ink hover:bg-mint-100/60",
    lilac: "border-lilac-100 bg-lilac-50 text-lilac-ink hover:bg-lilac-100/60",
  }[tone];

  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={cx(
        "press flex flex-col items-start gap-1 rounded-md border px-3 py-2.5 text-left transition-colors",
        toneClass,
        active && "ring-2 ring-alert-100",
        disabled && "cursor-not-allowed opacity-50",
      )}
    >
      <span className="flex items-center gap-1.5 text-[11px] font-semibold">
        {icon}
        {title}
      </span>
      <span className="text-[8.5px] leading-snug opacity-80">{hint}</span>
    </button>
  );
}
