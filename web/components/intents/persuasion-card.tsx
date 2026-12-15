"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Sparkles, TriangleAlert, Wallet } from "lucide-react";

import { Button, Card, CardHeader, Chip, Skeleton, cx } from "@/components/ui";
import { ApiError, generatePersuasion, getSettings, updateSettings } from "@/lib/api/client";
import type { Persona, Persuasion } from "@/lib/api/types";
import { parseYuanToCents } from "@/lib/format";
import { PERSONA_HINT, PERSONA_ORDER, formatWorkHours, personaLabel } from "@/lib/intents";

type Status = "idle" | "loading" | "ready" | "error";

/**
 * AI 劝阻卡（W15 / F11）：
 * - 人设切换（直言 / 委婉 / 理性）即时重新生成；
 * - 工时换算由服务端按「价格 ÷ 时薪」给出，未设置时薪时提示就地设置；
 * - 8 秒超时或 AI 不可用时后端返回 200 + degraded=true 的模板文案，前端只判 degraded（Q8）；
 * - 密钥只在服务端，前端不持有任何 AI 凭证。
 */
export function PersuasionCard({ intentId, enabled }: { intentId: string; enabled: boolean }) {
  const [persona, setPersona] = useState<Persona>("RATIONAL");
  const [hourlyRate, setHourlyRate] = useState<number | null>(null);
  const [settingsReady, setSettingsReady] = useState(false);
  const [status, setStatus] = useState<Status>("idle");
  const [persuasion, setPersuasion] = useState<Persuasion | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [showRate, setShowRate] = useState(false);
  const [rateInput, setRateInput] = useState("");
  const [rateError, setRateError] = useState<string | null>(null);
  const [savingRate, setSavingRate] = useState(false);

  // 默认人设与时薪来自 /settings（人设是 P17 的默认值，时薪是工时换算的唯一来源）
  useEffect(() => {
    let alive = true;
    getSettings()
      .then((settings) => {
        if (!alive) return;
        setPersona(settings.persona);
        setHourlyRate(settings.hourlyRate);
        setSettingsReady(true);
      })
      .catch(() => {
        if (alive) setSettingsReady(true);
      });
    return () => {
      alive = false;
    };
  }, []);

  const generate = useCallback(
    async (next: Persona) => {
      setStatus("loading");
      setError(null);
      try {
        setPersuasion(await generatePersuasion(intentId, next));
        setStatus("ready");
      } catch (err) {
        setStatus("error");
        setError(
          err instanceof ApiError
            ? `${err.message}　决策按钮不受影响，可以直接做决定。`
            : "劝阻生成失败，决策按钮不受影响。",
        );
      }
    },
    [intentId],
  );

  useEffect(() => {
    if (!enabled || !settingsReady) return;
    void generate(persona);
  }, [enabled, settingsReady, persona, generate]);

  async function saveHourlyRate() {
    const cents = parseYuanToCents(rateInput);
    if (cents === null || cents <= 0) {
      setRateError("请输入大于 0 的金额，最多两位小数");
      return;
    }
    setSavingRate(true);
    setRateError(null);
    try {
      const saved = await updateSettings({ hourlyRate: cents });
      setHourlyRate(saved.hourlyRate);
      setShowRate(false);
      // 时薪变了，工时换算跟着重算
      await generate(persona);
    } catch (err) {
      setRateError(err instanceof ApiError ? err.message : "保存失败，请稍后重试");
    } finally {
      setSavingRate(false);
    }
  }

  if (!enabled) return null;

  const hoursText = persuasion ? formatWorkHours(persuasion.workHours) : null;

  return (
    <Card>
      <CardHeader
        title="AI 劝阻"
        hint={
          status === "ready" && persuasion
            ? persuasion.degraded
              ? "内置文案"
              : "智能生成"
            : undefined
        }
        action={
          <Button
            variant="tiny"
            onClick={() => void generate(persona)}
            className={cx(status === "loading" && "pointer-events-none opacity-50")}
          >
            <RefreshCw size={10} />
            重新生成
          </Button>
        }
      />

      <div className="px-4 pb-4">
        {/* 人设切换 */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 flex items-center gap-1 text-[9px] text-ink-4">
            <Sparkles size={10} />
            人设
          </span>
          {PERSONA_ORDER.map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => setPersona(key)}
              className={cx(
                "press rounded-pill border px-2.5 py-1 text-[10px]",
                persona === key
                  ? "border-coral-100 bg-coral-50 font-semibold text-coral-ink"
                  : "border-line bg-surface text-ink-3 hover:bg-sunken",
              )}
            >
              {personaLabel(key)}
            </button>
          ))}
        </div>
        <p className="mt-1 text-[9px] text-ink-4">{PERSONA_HINT[persona]}</p>

        {/* 智能能力状态（FE-09）：区分「真实智能结果」与「内置文案降级」 */}
        {status === "ready" && persuasion ? (
          <p className="mt-2 flex flex-wrap items-center gap-1.5 text-[9px] text-ink-4">
            {persuasion.degraded ? (
              <>
                <Chip tone="warn">内置文案</Chip>
                <span>暂未接入智能服务，或这次生成超时</span>
              </>
            ) : (
              <>
                <Chip tone="mint">智能生成</Chip>
                <span>由已接入的智能服务生成</span>
              </>
            )}
          </p>
        ) : null}

        {/* 劝阻正文 */}
        <div className="mt-3 min-h-[62px]">
          {status === "loading" ? (
            <div className="flex flex-col gap-2">
              <Skeleton className="h-2.5 w-full" />
              <Skeleton className="h-2.5 w-[92%]" />
              <Skeleton className="h-2.5 w-[70%]" />
            </div>
          ) : null}

          {status === "error" ? (
            <p className="flex items-start gap-1.5 rounded-sm border border-warn-100 bg-warn-50 px-2.5 py-2 text-[9.5px] leading-relaxed text-warn-ink">
              <TriangleAlert size={11} className="mt-0.5 shrink-0" />
              {error}
            </p>
          ) : null}

          {status === "ready" && persuasion ? (
            <p className="whitespace-pre-wrap text-[11px] leading-relaxed text-ink-2">
              {persuasion.text}
            </p>
          ) : null}
        </div>

        {/* 工时换算 + 降级说明 */}
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line-soft pt-2.5">
          <span className="flex items-center gap-1 text-[9px] text-ink-4">
            <Wallet size={10} />
            工时换算
          </span>

          {hoursText ? (
            <Chip tone="lilac">≈ {hoursText}工资</Chip>
          ) : (
            <button
              type="button"
              onClick={() => {
                setShowRate((value) => !value);
                setRateError(null);
              }}
              className="text-[9px] text-coral-ink underline decoration-dotted underline-offset-2"
            >
              设置时薪后可换算工时
            </button>
          )}

          {hourlyRate ? (
            <span className="nums text-[9px] text-ink-4">
              时薪 ¥{(hourlyRate / 100).toFixed(2)}/小时
            </span>
          ) : null}

          <span className="ml-auto text-[9px] text-ink-4">由服务器生成，页面不留存任何密钥</span>
        </div>

        {showRate ? (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 rounded-sm border border-line bg-canvas px-2.5 py-2">
            <span className="text-[9px] text-ink-3">时薪（元/小时）</span>
            <input
              value={rateInput}
              onChange={(event) => setRateInput(event.target.value)}
              inputMode="decimal"
              placeholder="80.00"
              className="w-24 rounded-sm border border-line bg-surface px-2 py-1 text-[11px] outline-none focus:border-coral focus:ring-2 focus:ring-coral-100"
            />
            <Button
              variant="tiny"
              onClick={() => void saveHourlyRate()}
              className={cx(savingRate && "pointer-events-none opacity-50")}
            >
              {savingRate ? "保存中…" : "保存"}
            </Button>
            <span className="text-[9px] text-ink-4">仅用于工时换算，保存在你的设置里</span>
            {rateError ? <span className="text-[9px] text-alert-ink">{rateError}</span> : null}
          </div>
        ) : null}

        {persuasion?.degraded ? (
          <p className="mt-2 text-[9px] leading-relaxed text-ink-4">
            内置文案来自本地，不依赖外部服务；买下 / 放弃 / 延期照常可用。
          </p>
        ) : null}
      </div>
    </Card>
  );
}
