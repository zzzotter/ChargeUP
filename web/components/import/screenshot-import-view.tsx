"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import {
  ArrowLeft,
  Check,
  ImageIcon,
  RefreshCw,
  TriangleAlert,
  Upload,
  X,
} from "lucide-react";

import { Button, ButtonLink, Card, CardHeader, Chip, Skeleton, cx } from "@/components/ui";
import { ApiError, submitScreenshotCandidates } from "@/lib/api/client";
import { recognizeImage, terminateOcr } from "@/lib/screenshot/ocr";
import { parseOcrLines } from "@/lib/screenshot/parse";
import type { ScreenshotCandidate, ScreenshotSubmitResult } from "@/lib/screenshot/types";
import { formatCents, parseYuanToCents, splitOccurredAt, joinOccurredAt } from "@/lib/format";

type Step = "pick" | "recognizing" | "review" | "done";

const MAX_FILES = 8;
const MAX_SIZE = 10 * 1024 * 1024;

function localDateParts(date: Date): { year: number; defaultDate: string } {
  const pad = (value: number) => String(value).padStart(2, "0");
  return {
    year: date.getFullYear(),
    defaultDate: `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
  };
}

export function ScreenshotImportView() {
  const inputRef = useRef<HTMLInputElement>(null);

  const [step, setStep] = useState<Step>("pick");
  const [files, setFiles] = useState<File[]>([]);
  const [previews, setPreviews] = useState<string[]>([]);
  const [progress, setProgress] = useState({ current: 0, total: 0, ratio: 0 });
  const [candidates, setCandidates] = useState<ScreenshotCandidate[]>([]);
  const [amountDraft, setAmountDraft] = useState<Record<string, string>>({});
  const [result, setResult] = useState<ScreenshotSubmitResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  function acceptFiles(incoming: FileList | File[]) {
    setError(null);
    const list = Array.from(incoming).filter((file) => /image\/(png|jpeg)/.test(file.type));
    if (list.length === 0) {
      setError("只支持 PNG / JPG 图片");
      return;
    }
    const merged = [...files, ...list].slice(0, MAX_FILES);
    const oversized = merged.find((file) => file.size > MAX_SIZE);
    if (oversized) {
      setError("单张图片不能超过 10MB");
      return;
    }
    setFiles(merged);
    setPreviews(merged.map((file) => URL.createObjectURL(file)));
  }

  function removeFile(index: number) {
    const next = files.filter((_, i) => i !== index);
    URL.revokeObjectURL(previews[index]);
    setFiles(next);
    setPreviews(next.map((file) => URL.createObjectURL(file)));
    if (inputRef.current) inputRef.current.value = "";
  }

  async function runRecognition() {
    if (files.length === 0) return;
    setStep("recognizing");
    setError(null);

    try {
      const collected: Awaited<ReturnType<typeof recognizeImage>> = [];
      for (let i = 0; i < files.length; i += 1) {
        setProgress({ current: i + 1, total: files.length, ratio: 0 });
        const lines = await recognizeImage(files[i], (ratio) =>
          setProgress({ current: i + 1, total: files.length, ratio }),
        );
        collected.push(...lines);
      }

      const { year, defaultDate } = localDateParts(new Date());
      const parsed = parseOcrLines(collected, { year, defaultDate });
      if (parsed.length === 0) {
        setError("没有从图片中识别出带金额的记录，请确认截图清晰、完整后重试");
        setStep("pick");
        return;
      }
      setCandidates(parsed);
      setAmountDraft(
        Object.fromEntries(parsed.map((candidate) => [candidate.clientId, (candidate.amount / 100).toFixed(2)])),
      );
      setStep("review");
    } catch (err) {
      setError(err instanceof Error ? err.message : "识别失败，请稍后重试");
      setStep("pick");
    }
  }

  function updateCandidate(clientId: string, patch: Partial<ScreenshotCandidate>) {
    setCandidates((prev) =>
      prev.map((candidate) => (candidate.clientId === clientId ? { ...candidate, ...patch } : candidate)),
    );
  }

  function setAllKeep(keep: boolean) {
    setCandidates((prev) => prev.map((candidate) => ({ ...candidate, keep })));
  }

  async function submit() {
    setError(null);
    const kept = candidates.filter((candidate) => candidate.keep);
    if (kept.length === 0) {
      setError("没有要入账的记录，请至少保留一行");
      return;
    }

    let invalid = false;
    const resolved = candidates.map((candidate) => {
      if (!candidate.keep) return candidate;
      const cents = parseYuanToCents(amountDraft[candidate.clientId] ?? "");
      if (cents === null || cents <= 0) {
        invalid = true;
        return candidate;
      }
      return { ...candidate, amount: cents };
    });
    if (invalid) {
      setError("有保留行的金额无效，请填写大于 0 的数字（最多两位小数）");
      return;
    }

    setSubmitting(true);
    try {
      setResult(await submitScreenshotCandidates(resolved));
      setStep("done");
    }catch (err) {
      setError(err instanceof ApiError ? err.message : "提交失败，请稍后重试");
    } finally {
      setSubmitting(false);
    }
  }

  async function reset() {
    await terminateOcr();
    previews.forEach((url) => URL.revokeObjectURL(url));
    setFiles([]);
    setPreviews([]);
    setCandidates([]);
    setAmountDraft({});
    setResult(null);
    setError(null);
    if (inputRef.current) inputRef.current.value = "";
    setStep("pick");
  }

  const keptCount = candidates.filter((candidate) => candidate.keep).length;

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[15px] font-bold tracking-tight">截图识别</h1>
          <p className="mt-1 text-[11px] text-ink-3">
            上传账单列表截图，在这台设备上识别，图片不会上传；确认校对后再入账
          </p>
        </div>
        <Link
          href="/import"
          className="inline-flex items-center gap-1 text-[10px] text-ink-2 underline decoration-dotted underline-offset-2"
        >
          <ArrowLeft size={11} />
          返回导入中心
        </Link>
      </header>

      {error ? (
        <p className="flex items-start gap-1.5 rounded-sm border border-alert-100 bg-alert-50 px-3 py-2 text-[10px] leading-relaxed text-alert-ink">
          <TriangleAlert size={12} className="mt-0.5 shrink-0" />
          {error}
        </p>
      ) : null}

      {step === "pick" || step === "recognizing" ? (
        <Card className="p-4">
          <CardHeader
            title="选择账单截图"
            hint={`最多 ${MAX_FILES} 张，单张 ≤10MB，支持 PNG / JPG`}
            action={<Chip>图片不外传</Chip>}
          />

          <label
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              acceptFiles(event.dataTransfer.files);
            }}
            className="mx-4 flex cursor-pointer flex-col items-center gap-1.5 rounded-md border border-dashed px-6 py-10 text-center transition-colors border-line bg-canvas hover:bg-sunken/60"
          >
            <Upload size={18} className="text-ink-4" />
            <span className="text-[11px] font-semibold">把账单截图拖到这里，或点击选择图片</span>
            <span className="text-[9.5px] text-ink-4">建议截取清晰、完整的账单列表区域</span>
            <input
              ref={inputRef}
              type="file"
              accept="image/png,image/jpeg"
              multiple
              className="sr-only"
              onChange={(event) => event.target.files && acceptFiles(event.target.files)}
            />
          </label>

          {files.length > 0 ? (
            <div className="mt-4 grid grid-cols-2 gap-3 px-4 sm:grid-cols-4">
              {files.map((file, index) => (
                <div key={`${file.name}-${index}`} className="relative rounded-sm border border-line p-1">
                  <img src={previews[index]} alt={file.name} className="h-24 w-full rounded-sm object-cover" />
                  <button
                    type="button"
                    onClick={() => removeFile(index)}
                    className="absolute -right-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-alert-ink text-white"
                    aria-label="移除图片"
                  >
                    <X size={11} />
                  </button>
                  <p className="mt-1 truncate text-[9px] text-ink-4">{file.name}</p>
                </div>
              ))}
            </div>
          ) : null}

          {step === "recognizing" ? (
            <div className="mt-4 px-4">
              <p className="text-[10px] font-semibold">
                正在识别第 {progress.current} / {progress.total} 张（{Math.round(progress.ratio * 100)}%）
              </p>
              <div className="mt-2 flex flex-col gap-2">
                <Skeleton className="h-3 w-full" />
                <Skeleton className="h-3 w-2/3" />
              </div>
            </div>
          ) : null}

          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line-soft pt-3">
            <Button
              variant="primary"
              onClick={() => void runRecognition()}
              className={cx((files.length === 0 || step === "recognizing") && "pointer-events-none opacity-60")}
            >
              <ImageIcon size={12} />
              开始识别
            </Button>
            <span className="text-[9px] text-ink-4">已选 {files.length} 张，首次识别需加载中文识别数据，请耐心等待</span>
          </div>
        </Card>
      ) : null}

      {step === "review" ? (
        <div className="flex flex-col gap-3">
          <Card className="p-3">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-[11px] font-semibold">逐行校对（{candidates.length} 行候选）</p>
              <Button variant="tiny" onClick={() => setAllKeep(true)}>全部保留</Button>
              <Button variant="tiny" onClick={() => setAllKeep(false)}>全部跳过</Button>
              <span className="ml-auto text-[9.5px] text-ink-4">当前保留 {keptCount} 行</span>
            </div>
          </Card>

          <Card>
            <div className="hidden grid-cols-[36px_1fr_120px_90px_150px] gap-2 border-b border-line px-4 py-2 text-[9px] text-ink-4 sm:grid">
              <span>入账</span>
              <span>商户 / 名称</span>
              <span>金额（元）</span>
              <span>方向</span>
              <span>日期 / 时间</span>
            </div>

            <ul className="max-h-[420px] overflow-y-auto">
              {candidates.map((candidate) => {
                const parts = splitOccurredAt(candidate.occurredAt);
                const draft = amountDraft[candidate.clientId] ?? "";
                const draftInvalid = candidate.keep && (parseYuanToCents(draft) === null);
                return (
                  <li
                    key={candidate.clientId}
                    className="grid grid-cols-1 gap-2 border-b border-line-soft px-4 py-3 last:border-b-0 sm:grid-cols-[36px_1fr_120px_90px_150px] sm:items-center"
                  >
                    <input
                      type="checkbox"
                      checked={candidate.keep}
                      onChange={(event) => updateCandidate(candidate.clientId, { keep: event.target.checked })}
                    />
                    <input
                      value={candidate.merchant}
                      onChange={(event) => updateCandidate(candidate.clientId, { merchant: event.target.value })}
                      placeholder="商户 / 名称"
                      className="w-full rounded-sm border border-line bg-surface px-2 py-1 text-[11px] outline-none focus:border-coral"
                    />
                    <div className="flex flex-col gap-0.5">
                      <input
                        value={draft}
                        onChange={(event) =>
                          setAmountDraft((prev) => ({ ...prev, [candidate.clientId]: event.target.value }))
                        }
                        inputMode="decimal"
                        className={cx(
                          "nums w-full rounded-sm border bg-surface px-2 py-1 text-[11px] outline-none focus:border-coral",
                          draftInvalid ? "border-alert-ink" : "border-line",
                        )}
                      />
                      {draftInvalid ? <span className="text-[8.5px] text-alert-ink">金额无效</span> : null}
                    </div>
                    <div className="flex gap-1">
                      {(["EXPENSE", "INCOME"] as const).map((direction) => (
                        <button
                          key={direction}
                          type="button"
                          onClick={() => updateCandidate(candidate.clientId, { direction })}
                          className={cx(
                            "flex-1 rounded-pill border px-1 py-1 text-[10px]",
                            candidate.direction === direction
                              ? "border-coral-100 bg-coral-5 font-semibold text-coral-ink"
                              : "border-line text-ink-3",
                          )}
                        >
                          {direction === "EXPENSE" ? "支出" : "收入"}
                        </button>
                      ))}
                    </div>
                    <div className="flex gap-1">
                      <input
                        type="date"
                        value={parts.date}
                        onChange={(event) =>
                          updateCandidate(candidate.clientId, {
                            occurredAt: joinOccurredAt(event.target.value, parts.time),
                          })
                        }
                        className="w-full rounded-sm border border-line bg-surface px-1 py-1 text-[10px] outline-none focus:border-coral"
                      />
                      <input
                        type="time"
                        value={parts.time}
                        onChange={(event) =>
                          updateCandidate(candidate.clientId, {
                            occurredAt: joinOccurredAt(parts.date, event.target.value),
                          })
                        }
                        className="w-20 rounded-sm border border-line bg-surface px-1 py-1 text-[10px] outline-none focus:border-coral"
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          </Card>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              onClick={() => void submit()}
              className={cx(submitting && "pointer-events-none opacity-60")}
            >
              <Check size={12} />
              {submitting ? "提交中…" : `确认入账（${keptCount} 行）`}
            </Button>
            <Button variant="ghost" onClick={() => void reset()}>
              <RefreshCw size={11} />
              重新选择图片
            </Button>
          </div>
        </div>
      ) : null}

      {step === "done" && result ? (
        <Card className="flex flex-col items-center gap-2 px-6 py-8 text-center">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-mint-5 text-mint-ink">
            <Check size={18} />
          </span>
          <p className="text-[14px] font-semibold">已入账 {result.created} 条</p>
          <p className="text-[10px] text-ink-4">
            跳过 {result.skipped} 条 · 失败 {result.failed} 条
          </p>
          {result.failures.length > 0 ? (
            <ul className="mt-2 w-full max-w-[28rem] rounded-sm border border-line p-3 text-left text-[10px]">
              {result.failures.map((failure, index) => (
                <li key={index} className="py-0.5 text-alert-ink">
                  {failure.clientId ? `${failure.clientId}：` : ""}{failure.reason}
                </li>
              ))}
            </ul>
          ) : null}
          <div className="mt-2 flex flex-wrap justify-center gap-2">
            <ButtonLink href="/ledger">查看账本</ButtonLink>
            <ButtonLink href="/import" variant="ghost">返回导入中心</ButtonLink>
          </div>
        </Card>
      ) : null}
    </div>
  );
}
