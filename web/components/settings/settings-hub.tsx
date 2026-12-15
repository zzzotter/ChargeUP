"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ChevronRight,
  Gauge,
  Lock,
  Receipt,
  Settings as SettingsIcon,
  ShieldCheck,
  Shirt,
  Tags,
  Target,
  Upload,
} from "lucide-react";

import { Button, Card, CardHeader, Chip, PageHeader, cx } from "@/components/ui";
import { ApiError, updateSettings } from "@/lib/api/client";
import type { ModuleKey } from "@/lib/api/types";
import { isModuleEnabled, useModules } from "@/lib/modules";
import { currentPeriod, periodRangeLabel } from "@/lib/period";
import { invalidateSettings, loadSettings } from "@/lib/settings";

/**
 * P17「我的」聚合页（W16：移动端「我的」聚合设置、衣橱、意图与分类管理）。
 *
 * 桌面端的侧栏在 <768px 收起为底部 5 项 Tab，衣橱 / 意图 / 分类 / 预算只能从这里进入，
 * 因此本页的首要职责是把这些入口补齐，而不是堆设置项。
 */
const ENTRIES: Array<{
  href: string;
  label: string;
  desc: string;
  icon: typeof Shirt;
  moduleKey?: ModuleKey;
  tone: "coral" | "mint" | "lilac" | "default";
}> = [
  {
    href: "/ledger",
    label: "账本",
    desc: "全部流水、筛选与编辑",
    icon: Receipt,
    tone: "coral",
  },
  {
    href: "/wardrobe",
    label: "衣橱物品",
    desc: "买回来的东西每天花多少钱",
    icon: Shirt,
    moduleKey: "wardrobe",
    tone: "mint",
  },
  {
    href: "/intents",
    label: "购买意图",
    desc: "想买的东西先冷静 48 小时",
    icon: Target,
    moduleKey: "intents",
    tone: "lilac",
  },
  {
    href: "/categories",
    label: "分类与规则",
    desc: "分类与关键词规则",
    icon: Tags,
    tone: "default",
  },
  {
    href: "/budget",
    label: "预算与预警",
    desc: "月度预算与提醒线",
    icon: Gauge,
    tone: "default",
  },
  {
    href: "/import",
    label: "导入账单",
    desc: "CSV / 截图 / 快捷填写",
    icon: Upload,
    tone: "default",
  },
];

const TONE_CLASS = {
  coral: "bg-coral-50 text-coral-ink",
  mint: "bg-mint-50 text-mint-ink",
  lilac: "bg-lilac-50 text-lilac-ink",
  default: "bg-sunken text-ink-2",
} as const;

const PRIVACY = [
  "账目只保存在你自己的设备上，不会上传，也不做任何统计上报；截图识别也在这台设备上完成。",
  "智能建议由服务器生成，密钥不经过页面，你也不会在浏览器里看到它。",
  "账目不会被永久抹掉：删除只是把记录移出账本，数据仍留在你自己的库里。",
  "单人使用：没有账号体系，服务默认只在本机可访问。",
];

export function SettingsHub() {
  const modules = useModules();

  const entries = ENTRIES.filter(
    (entry) => !entry.moduleKey || isModuleEnabled(modules, entry.moduleKey),
  );

  // 账期设置（FE-10）：账单起始日 1–28，保存后统计/预算/趋势都按新边界计算
  const [startDay, setStartDay] = useState(1);
  const [savedStartDay, setSavedStartDay] = useState(1);
  const [savingCycle, setSavingCycle] = useState(false);
  const [cycleNotice, setCycleNotice] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    let alive = true;
    loadSettings()
      .then((settings) => {
        if (!alive) return;
        setStartDay(settings.billingCycleStartDay);
        setSavedStartDay(settings.billingCycleStartDay);
      })
      .catch(() => {
        /* 读不到设置时按默认 1（自然月）展示，不阻塞页面 */
      });
    return () => {
      alive = false;
    };
  }, []);

  async function saveStartDay() {
    setSavingCycle(true);
    setCycleNotice(null);
    try {
      const saved = await updateSettings({ billingCycleStartDay: startDay });
      invalidateSettings();
      setSavedStartDay(saved.billingCycleStartDay);
      setStartDay(saved.billingCycleStartDay);
      setCycleNotice({
        tone: "ok",
        text:
          saved.billingCycleStartDay === 1
            ? "已设为每月 1 日，统计与预算按自然月计算"
            : `已设为每月 ${saved.billingCycleStartDay} 日，统计、预算与趋势都会按新账期计算`,
      });
    } catch (error) {
      setCycleNotice({
        tone: "err",
        text: error instanceof ApiError ? error.message : "保存失败，请稍后重试",
      });
    } finally {
      setSavingCycle(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="我的" subtitle="快捷入口 · 数据与隐私说明" />

      <Card>
        <CardHeader title="快捷入口" hint="移动端底部「我的」聚合页" />
        <div className="grid gap-2 px-4 pb-4 sm:grid-cols-2">
          {entries.map((entry) => {
            const Icon = entry.icon;
            return (
              <Link
                key={entry.href}
                href={entry.href}
                className="press flex items-center gap-2.5 rounded-sm border border-line-soft px-3 py-2.5 transition-colors hover:bg-canvas"
              >
                <span
                  className={cx(
                    "flex h-8 w-8 shrink-0 items-center justify-center rounded-sm",
                    TONE_CLASS[entry.tone],
                  )}
                >
                  <Icon size={15} strokeWidth={1.75} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[11.5px] font-semibold">{entry.label}</span>
                  <span className="block truncate text-[9px] text-ink-4">{entry.desc}</span>
                </span>
                <ChevronRight size={13} className="shrink-0 text-ink-4" />
              </Link>
            );
          })}
        </div>
      </Card>

      <Card>
        <CardHeader
          title="账期设置"
          hint="统计、预算与趋势都按这个账期计算"
          action={<Chip tone={savedStartDay === 1 ? "default" : "coral"}>
            {savedStartDay === 1 ? "自然月" : `每月 ${savedStartDay} 日起`}
          </Chip>}
        />
        <div className="flex flex-col gap-2 px-4 pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[9.5px] text-ink-3">账单起始日</span>
            <select
              value={startDay}
              onChange={(event) => setStartDay(Number(event.target.value))}
              aria-label="账单起始日"
              className="rounded-sm border border-line bg-surface px-2 py-1.5 text-[10px] text-ink-2 outline-none focus:border-coral focus:ring-2 focus:ring-coral-100"
            >
              {Array.from({ length: 28 }, (_, index) => index + 1).map((day) => (
                <option key={day} value={day}>
                  {day === 1 ? "1 日（自然月）" : `${day} 日`}
                </option>
              ))}
            </select>
            <Button
              variant="tiny"
              onClick={() => void saveStartDay()}
              className={cx(
                (savingCycle || startDay === savedStartDay) && "pointer-events-none opacity-50",
              )}
            >
              {savingCycle ? "保存中…" : "保存"}
            </Button>
            <span className="text-[9px] text-ink-4">
              当前账期 {periodRangeLabel(currentPeriod(savedStartDay), savedStartDay)}
            </span>
          </div>
          <p className="text-[9px] leading-relaxed text-ink-4">
            从每月这一天开始算一个新账期，到次月同一天的前一天为止；选 1 日就是自然月。
            改完后仪表盘、账本筛选、预算与趋势都会立刻按新账期计算。
          </p>
          {cycleNotice ? (
            <p
              className={cx(
                "rounded-sm border px-2.5 py-1.5 text-[9.5px] leading-relaxed",
                cycleNotice.tone === "ok"
                  ? "border-mint-100 bg-mint-50 text-mint-ink"
                  : "border-alert-100 bg-alert-50 text-alert-ink",
              )}
            >
              {cycleNotice.text}
            </p>
          ) : null}
        </div>
      </Card>

      <Card>
        <CardHeader
          title="数据与隐私"
          hint="四条承诺"
          action={<Chip tone="mint">本地优先</Chip>}
        />
        <ul className="flex flex-col gap-2 px-4 pb-4">
          {PRIVACY.map((item) => (
            <li key={item} className="flex items-start gap-2 text-[10px] leading-relaxed text-ink-2">
              <ShieldCheck size={12} className="mt-0.5 shrink-0 text-mint-ink" />
              {item}
            </li>
          ))}
        </ul>
      </Card>

      <Card flat>
        <CardHeader title="关于设置项" />
        <ul className="flex flex-col gap-1.5 px-4 pb-4 text-[9.5px] leading-relaxed text-ink-4">
          <li className="flex items-start gap-1.5">
            <SettingsIcon size={11} className="mt-0.5 shrink-0" />
            时薪（用来把价格换算成工时）目前可在「购买意图 → 详情 → 智能劝阻卡」内就地设置。
          </li>
          <li className="flex items-start gap-1.5">
            <Lock size={11} className="mt-0.5 shrink-0" />
            默认语气、时薪的集中编辑，以及衣橱 / 购买意图 / 反馈文案的开关，会在后续版本补齐；
            现在的开关已经对入口生效：关闭后入口整块隐藏。
          </li>
        </ul>
      </Card>
    </div>
  );
}
