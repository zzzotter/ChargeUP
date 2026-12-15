"use client";

import Link from "next/link";
import { useEffect } from "react";
import { RotateCcw, TriangleAlert } from "lucide-react";

/**
 * 全局错误边界：渲染期抛错时兜底，避免白屏。
 * 数据请求的错误由各页面的错误态处理，这里只接未捕获的异常。
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("[app-error]", error);
  }, [error]);

  return (
    <div className="flex min-h-[70vh] flex-col items-center justify-center gap-2 text-center">
      <span className="flex h-10 w-10 items-center justify-center rounded-full bg-alert-50 text-alert-ink">
        <TriangleAlert size={17} />
      </span>
      <p className="text-sm font-semibold">页面出错了</p>
      <p className="max-w-[24rem] text-[10px] leading-relaxed text-ink-4">
        这一页没有正常显示，可以先重试一次；如果反复出现，重启应用后再试。
      </p>
      <div className="mt-2 flex items-center gap-2">
        <button
          type="button"
          onClick={reset}
          className="press inline-flex items-center gap-1.5 rounded-pill border border-line bg-surface px-3 py-1.5 text-[11px] text-ink-2 hover:bg-sunken"
        >
          <RotateCcw size={11} />
          重试
        </button>
        <Link
          href="/"
          className="press inline-flex items-center gap-1.5 rounded-pill bg-coral px-3.5 py-2 text-[11px] font-semibold text-ink-on-coral"
        >
          回到仪表盘
        </Link>
      </div>
    </div>
  );
}
