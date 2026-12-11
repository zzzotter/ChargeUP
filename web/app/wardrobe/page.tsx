import { Suspense } from "react";

import { WardrobeView } from "@/components/wardrobe/wardrobe-view";
import { Card, Skeleton } from "@/components/ui";

export default function WardrobePage() {
  // useSearchParams（?saved= 反馈条）需要 Suspense 边界；首屏给与网格同构的骨架
  return (
    <Suspense fallback={<WardrobeFallback />}>
      <WardrobeView />
    </Suspense>
  );
}

function WardrobeFallback() {
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-[15px] font-bold tracking-tight">衣橱物品</h1>
        <p className="mt-1 text-[11px] text-ink-3">加载中…</p>
      </div>
      <div className="grid items-start gap-3 lg:grid-cols-[1fr_252px]">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((index) => (
            <Card key={index} className="p-3">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="mt-1.5 h-2 w-16" />
              <Skeleton className="mt-3 h-[52px] w-full" />
              <Skeleton className="mt-2 h-2 w-full" />
            </Card>
          ))}
        </div>
        <Card className="p-4">
          <Skeleton className="h-3 w-20" />
          <Skeleton className="mt-3 h-24 w-full" />
        </Card>
      </div>
    </div>
  );
}