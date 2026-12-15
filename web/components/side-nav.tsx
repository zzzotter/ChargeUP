"use client";

import Link from "next/link";
import { NotebookPen } from "lucide-react";

import { isActive, NAV_GROUPS } from "@/lib/nav";
import { isModuleEnabled, useModules } from "@/lib/modules";
import { usePeriod } from "@/lib/period-context";
import { withPeriod } from "@/lib/period";

export function SideNav({
  pathname,
  inboxCount,
}: {
  pathname: string;
  inboxCount?: number | null;
}) {
  const modules = useModules();
  // 导航链接带上当前账期：从仪表盘切到账本，看到的还是同一个账期（FE-05）
  const { month } = usePeriod();
  // P1/P2 关闭时整块隐藏入口；分组内全部隐藏则连标题一起收起
  const groups = NAV_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter(
      (item) => !item.moduleKey || isModuleEnabled(modules, item.moduleKey),
    ),
  })).filter((group) => group.items.length > 0);

  return (
    <aside className="hidden w-[232px] shrink-0 flex-col border-r border-line bg-surface/60 md:flex">
      <div className="flex items-center gap-2 px-5 pb-3 pt-5">
        <span className="flex h-8 w-8 items-center justify-center rounded-sm bg-coral-50 text-coral">
          <NotebookPen size={16} strokeWidth={1.7} />
        </span>
        <span className="text-sm font-semibold tracking-tight">
          ledger-guard
          <span className="block text-[10px] font-normal text-ink-4">手账式记账 · 消费干预</span>
        </span>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 pb-4">
        {groups.map((group) => (
          <div key={group.title} className="mb-1">
            <p className="px-3 pb-1 pt-3 text-[10px] tracking-[0.14em] text-ink-4">{group.title}</p>
            {group.items.map((item) => {
              const active = isActive(pathname, item.href);
              const Icon = item.icon;
              const badgeValue =
                item.badgeKey === "inbox" && inboxCount && inboxCount > 0 ? inboxCount : null;
              return (
                <Link
                  key={item.href}
                  href={withPeriod(item.href, month)}
                  className={[
                    "flex items-center gap-2 rounded-sm px-3 py-2 text-xs transition-colors",
                    active
                      ? "bg-coral-50 font-semibold text-ink ring-1 ring-coral-100"
                      : "text-ink-2 hover:bg-sunken",
                  ].join(" ")}
                >
                  <Icon size={14} strokeWidth={1.7} />
                  <span>{item.label}</span>
                  {badgeValue ? (
                    <span className="ml-auto rounded-pill border border-line bg-sunken px-1.5 text-[9px] text-ink-2">
                      {badgeValue > 99 ? "99+" : badgeValue}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      <p className="border-t border-line-soft px-4 py-3 text-[9px] leading-relaxed text-ink-4">
        账目只保存在你自己的设备上
        <br />
        不上传、不共享
      </p>
    </aside>
  );
}
