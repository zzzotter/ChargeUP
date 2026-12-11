"use client";

import { RotateCcw, TriangleAlert } from "lucide-react";

import { Button, Card, CardHeader, Chip, Skeleton, cx } from "@/components/ui";
import type { SimilarMatch } from "@/lib/api/types";
import { formatCents } from "@/lib/format";
import { formatSimilarity, similarityLabel } from "@/lib/intents";

export type SimilarStatus = "idle" | "loading" | "ready" | "error";

/**
 * 相似物品匹配卡（W14/W15）：
 * 突出「同款不同代 / 视觉相似」+ 相似度 + 日均成本三点，帮用户判断「是不是已经有类似的东西」。
 */
export function SimilarList({
  status,
  matches,
  error,
  onRetry,
  title = "相似物品",
  hint,
}: {
  status: SimilarStatus;
  matches: SimilarMatch[];
  error?: string | null;
  onRetry?: () => void;
  title?: string;
  hint?: string;
}) {
  return (
    <Card>
      <CardHeader
        title={title}
        hint={hint ?? (status === "ready" ? `衣橱里找到 ${matches.length} 件` : undefined)}
        action={
          status === "error" && onRetry ? (
            <Button variant="tiny" onClick={onRetry}>
              <RotateCcw size={10} />
              重试
            </Button>
          ) : null
        }
      />
      <div className="px-4 pb-4">
        {status === "idle" || status === "loading" ? (
          <div className="flex flex-col gap-2">
            {[0, 1, 2].map((index) => (
              <div key={index} className="rounded-sm border border-line-soft p-2.5">
                <Skeleton className="h-2.5 w-28" />
                <Skeleton className="mt-2 h-1.5 w-full" />
                <Skeleton className="mt-2 h-2 w-20" />
              </div>
            ))}
          </div>
        ) : null}

        {status === "error" ? (
          <p className="flex items-start gap-1.5 rounded-sm border border-warn-100 bg-warn-50 px-2.5 py-2 text-[9.5px] leading-relaxed text-warn-ink">
            <TriangleAlert size={11} className="mt-0.5 shrink-0" />
            {error ?? "暂无法比对，不影响继续记录与决策。"}
          </p>
        ) : null}

        {status === "ready" && matches.length === 0 ? (
          <div className="py-4 text-center">
            <p className="text-[10px] font-semibold text-ink-2">衣橱里没有相似物品</p>
            <p className="mt-1 text-[9px] leading-relaxed text-ink-4">
              这是一次「新需求」，不是重复购买；也可以先把它记进衣橱再看日均成本。
            </p>
          </div>
        ) : null}

        {status === "ready" && matches.length > 0 ? (
          <ul className="flex flex-col gap-2">
            {matches.map((match) => (
              <li
                key={match.itemId}
                className="rounded-sm border border-line-soft px-2.5 py-2 transition-colors hover:bg-canvas"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                    <span className="truncate text-[10.5px] font-semibold">{match.name}</span>
                    <Chip
                      tone={
                        match.similarity >= 0.8 ? "coral" : match.similarity >= 0.55 ? "lilac" : "default"
                      }
                    >
                      {similarityLabel(match.similarity)}
                    </Chip>
                  </div>
                  <span className="nums shrink-0 text-[10px] font-semibold text-mint-ink">
                    {formatCents(match.dailyCost)}
                    <span className="ml-0.5 text-[8.5px] font-normal text-ink-4">/天</span>
                  </span>
                </div>

                <div className="mt-1.5 flex items-center gap-2">
                  <div className="h-1.5 flex-1 rounded-pill bg-sunken">
                    <div
                      className={cx(
                        "h-full rounded-pill",
                        match.similarity >= 0.8
                          ? "bg-coral"
                          : match.similarity >= 0.55
                            ? "bg-lilac"
                            : "bg-ink-4",
                      )}
                      style={{ width: `${Math.max(4, Math.round(match.similarity * 100))}%` }}
                    />
                  </div>
                  <span className="nums w-9 shrink-0 text-right text-[9px] text-ink-3">
                    {formatSimilarity(match.similarity)}
                  </span>
                </div>

                <p className="mt-1 text-[8.5px] text-ink-4">
                  购入于 {match.purchasedAt.slice(5, 10)} · 日均成本按购入至今计算
                </p>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </Card>
  );
}