"use client";

import { useEffect, useState } from "react";

import { Card, CardHeader, Chip, ErrorState, Skeleton } from "@/components/ui";
import { listImports } from "@/lib/api/client";
import type { ImportRecord, Page } from "@/lib/api/types";
import { SOURCE_LABEL } from "@/lib/dict";

function formatTime(iso: string) {
  return iso.slice(5, 16).replace("T", " ");
}

/** 导入历史：读取 /imports，提供加载 / 空 / 错误三态 */
export function ImportHistory() {
  const [page, setPage] = useState<Page<ImportRecord> | null>(null);
  const [failed, setFailed] = useState(false);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let alive = true;
    setPage(null);
    setFailed(false);
    listImports()
      .then((result) => {
        if (alive) setPage(result);
      })
      .catch(() => {
        if (!alive) return;
        setPage({ items: [], page: 1, pageSize: 20, total: 0 });
        setFailed(true);
      });
    return () => {
      alive = false;
    };
  }, [nonce]);

  const items = page?.items ?? null;

  return (
    <Card>
      <CardHeader
        title="导入历史"
        hint={page && page.total > 0 ? `共 ${page.total} 条，显示最近 ${page.items.length} 条` : "只保留统计结果，不保存账单内容"}
      />
      <div className="px-4 pb-3.5">
        {failed ? (
          <ErrorState
            title="导入历史加载失败"
            description="导入记录暂时没能加载出来；可以重试，或稍后再看。"
            onRetry={() => setNonce((value) => value + 1)}
            compact
          />
        ) : items === null ? (
          <div className="flex flex-col gap-2 py-1">
            {[0, 1, 2].map((index) => (
              <Skeleton key={index} className="h-3 w-full" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <p className="py-4 text-[10px] text-ink-4">还没有导入记录，先从上面的入口导入一份账单。</p>
        ) : (
          <ul className="flex flex-col">
            {items.map((item) => (
              <li
                key={item.importId}
                className="flex items-center gap-2 border-b border-line-soft py-2 text-[10px] last:border-b-0"
              >
                <span className="w-[74px] shrink-0 text-[9.5px] text-ink-4">
                  {formatTime(item.createdAt)}
                </span>
                <span className="min-w-0 flex-1 truncate">{item.fileName}</span>
                <Chip>{SOURCE_LABEL[item.source]}</Chip>
                <span className="shrink-0 text-mint-ink">+{item.created}</span>
                <span className="shrink-0 text-ink-4">重复 {item.duplicated}</span>
                <span className={item.failed > 0 ? "shrink-0 text-alert-ink" : "shrink-0 text-ink-4"}>
                  失败 {item.failed}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
