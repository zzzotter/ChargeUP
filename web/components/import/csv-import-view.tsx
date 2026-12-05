"use client";

import Link from "next/link";
import { useCallback, useRef, useState } from "react";
import {
  ArrowLeft,
  Check,
  Download,
  FileSpreadsheet,
  RefreshCw,
  TriangleAlert,
  Upload,
} from "lucide-react";

import { useInboxCount } from "@/components/inbox-count";
import { Button, ButtonLink, Card, CardHeader, Chip, Skeleton, cx } from "@/components/ui";
import { ApiError, importCsv } from "@/lib/api/client";
import type { ImportReport } from "@/lib/api/types";

type Step = "pick" | "done";
type Busy = null | "uploading";

const MAX_SIZE = 10 * 1024 * 1024;
const STEPS = ["选择文件", "导入结果"] as const;

const SAMPLES = [
  { name: "alipay-2026-11.csv", label: "支付宝样例", hint: "GBK · 24 行表头" },
  { name: "wechat-2026-11.csv", label: "微信样例", hint: "UTF-8 · 16 行表头" },
  { name: "no-header.csv", label: "坏文件", hint: "验证报错提示" },
];

function csvCell(value: string | number): string {
  let text = String(value ?? "");
  // 防 CSV 公式注入：Excel 会把 = + - @ 及制表/回车开头的单元格当公式执行
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function CsvImportView() {
  const { refresh: refreshInbox } = useInboxCount();
  const inputRef = useRef<HTMLInputElement>(null);

  const [step, setStep] = useState<Step>("pick");
  const [busy, setBusy] = useState<Busy>(null);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [fileName, setFileName] = useState("");
  const [dragging, setDragging] = useState(false);

  const upload = useCallback(
    async (file: File) => {
      if (!/\.(csv|xlsx|xlsm)$/i.test(file.name)) {
        setError("只支持 .csv / .xlsx 文件（支付宝/微信导出的账单）");
        return;
      }
      if (file.size > MAX_SIZE) {
        setError("文件超过 10MB，请拆分后再导入");
        return;
      }

      setBusy("uploading");
      setError(null);
      setFileName(file.name);
      try {
        const result = await importCsv(file);
        setReport(result);
        setStep("done");
        refreshInbox();
      } catch (err) {
        setReport(null);
        setError(err instanceof ApiError ? err.message : "导入失败，请检查文件或后端是否已启动");
      } finally {
        setBusy(null);
      }
    },
    [refreshInbox],
  );

  const loadSample = useCallback(
    async (name: string) => {
      setError(null);
      setBusy("uploading");
      try {
        const response = await fetch(`/samples/${name}`);
        if (!response.ok) throw new Error("sample missing");
        const blob = await response.blob();
        await upload(new File([blob], name, { type: "text/csv" }));
      } catch {
        setError("样例文件加载失败");
        setBusy(null);
      }
    },
    [upload],
  );

  function reset() {
    setStep("pick");
    setReport(null);
    setError(null);
    if (inputRef.current) inputRef.current.value = "";
  }

  function exportFailures() {
    if (!report) return;
    const lines = [
      "行号,原因,原始行",
      ...report.failures.map((item) => [item.rowNumber, item.reason, item.raw ?? ""].map(csvCell).join(",")),
    ];
    const blob = new Blob([`\uFEFF${lines.join("\n")}`], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `导入失败行-${fileName.replace(/\.(csv|xlsx|xlsm)$/i, "")}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  const stepIndex = step === "pick" ? 0 : 1;

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[15px] font-bold tracking-tight">账单导入</h1>
          <p className="mt-1 text-[11px] text-ink-3">
            支付宝 / 微信导出文件（CSV / XLSX）· 服务端解析、GBK 自动识别、按（来源 + 交易单号）幂等去重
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

      <div className="flex flex-wrap items-center gap-2 rounded-sm border border-line bg-surface px-3 py-2">
        {STEPS.map((label, index) => {
          const done = index < stepIndex;
          const active = index === stepIndex;
          return (
            <span key={label} className="flex items-center gap-1.5">
              <span
                className={cx(
                  "flex h-4 w-4 items-center justify-center rounded-full text-[9px]",
                  done
                    ? "bg-mint-50 text-mint-ink ring-1 ring-mint-100"
                    : active
                      ? "bg-coral text-ink-on-coral"
                      : "bg-sunken text-ink-4",
                )}
              >
                {done ? <Check size={9} /> : index + 1}
              </span>
              <span className={cx("text-[9.5px]", active ? "font-semibold text-ink" : "text-ink-4")}>
                {label}
              </span>
              {index < STEPS.length - 1 ? <span className="mx-1 h-px w-6 bg-line" /> : null}
            </span>
          );
        })}
        {fileName ? (
          <span className="ml-auto flex items-center gap-1.5">
            <Chip>{fileName}</Chip>
            {report ? <Chip tone="coral">已入库</Chip> : null}
          </span>
        ) : null}
      </div>

      {error ? (
        <p className="flex items-start gap-1.5 rounded-sm border border-alert-100 bg-alert-50 px-3 py-2 text-[10px] leading-relaxed text-alert-ink">
          <TriangleAlert size={12} className="mt-0.5 shrink-0" />
          {error}
        </p>
      ) : null}

      {step === "pick" ? (
        <Card className="p-4">
          <CardHeader
            title="选择账单文件"
            hint="≤10MB；解析入库一次完成，重复单号自动跳过"
            action={<Chip>CSV / XLSX</Chip>}
          />

          <label
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              const file = event.dataTransfer.files?.[0];
              if (file) void upload(file);
            }}
            className={cx(
              "mx-4 flex cursor-pointer flex-col items-center gap-1.5 rounded-md border border-dashed px-6 py-10 text-center transition-colors",
              dragging ? "border-coral bg-coral-50" : "border-line bg-canvas hover:bg-sunken/60",
              busy === "uploading" && "pointer-events-none opacity-60",
            )}
          >
            <Upload size={18} className="text-ink-4" />
            <span className="text-[11px] font-semibold">
              {busy === "uploading" ? "上传并解析中…" : "拖拽 CSV / XLSX 到这里，或点击选择文件"}
            </span>
            <span className="text-[9.5px] text-ink-4">
              支付宝（CSV / GBK）· 微信（CSV / XLSX）
            </span>
            <input
              ref={inputRef}
              type="file"
              accept=".csv,.xlsx,.xlsm,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="sr-only"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) void upload(file);
              }}
            />
          </label>

          <div className="flex flex-wrap items-center gap-2 px-4 pb-4 pt-3">
            <span className="text-[9.5px] text-ink-4">没有文件？用内置样例跑一遍：</span>
            {SAMPLES.map((sample) => (
              <Button
                key={sample.name}
                variant="tiny"
                onClick={() => void loadSample(sample.name)}
                className={cx(busy === "uploading" && "pointer-events-none opacity-60")}
              >
                <FileSpreadsheet size={11} />
                {sample.label}
                <span className="text-ink-4">{sample.hint}</span>
              </Button>
            ))}
          </div>

          {busy === "uploading" ? (
            <div className="flex flex-col gap-2 px-4 pb-4">
              <Skeleton className="h-3 w-full" />
              <Skeleton className="h-3 w-3/4" />
              <Skeleton className="h-3 w-1/2" />
            </div>
          ) : null}
        </Card>
      ) : null}

      {step === "done" && report ? (
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Card className="p-3">
              <p className="text-[9.5px] text-ink-3">识别行数</p>
              <p className="nums text-[18px] font-bold">{report.recognized}</p>
              <p className="text-[8.5px] text-ink-4">
                {report.skippedHeaderRows > 0
                  ? `另跳过 ${report.skippedHeaderRows} 行空行/页脚`
                  : "表头与空行自动跳过"}
              </p>
            </Card>
            <Card className="p-3">
              <p className="text-[9.5px] text-ink-3">新建</p>
              <p className="nums text-[18px] font-bold text-mint-ink">{report.created}</p>
              <p className="text-[8.5px] text-ink-4">耗时 {report.durationMs}ms</p>
            </Card>
            <Card className="p-3">
              <p className="text-[9.5px] text-ink-3">重复跳过</p>
              <p className="nums text-[18px] font-bold">{report.duplicated}</p>
              <p className="text-[8.5px] text-ink-4">来源 + 交易单号</p>
            </Card>
            <Card className="p-3">
              <p className="text-[9.5px] text-ink-3">解析失败</p>
              <p className={cx("nums text-[18px] font-bold", report.failed > 0 ? "text-alert-ink" : "text-ink-4")}>
                {report.failed}
              </p>
              <p className="text-[8.5px] text-ink-4">不阻塞其余入账</p>
            </Card>
          </div>

          {report.failures.length > 0 ? (
            <Card>
              <CardHeader
                title="失败明细"
                hint={`共 ${report.failed} 行，展示前 ${report.failures.length} 条`}
                action={
                  <Button variant="tiny" onClick={exportFailures}>
                    <Download size={11} />
                    导出失败行
                  </Button>
                }
              />
              <ul className="max-h-[240px] overflow-y-auto">
                {report.failures.map((item) => (
                  <li
                    key={item.rowNumber}
                    className="border-b border-line-soft px-4 py-2 text-[10px] last:border-b-0"
                  >
                    <div className="flex items-center gap-2">
                      <span className="w-9 shrink-0 text-ink-4">L{item.rowNumber}</span>
                      <span className="min-w-0 flex-1 truncate text-alert-ink">{item.reason}</span>
                    </div>
                    {item.raw ? (
                      <p className="mt-0.5 truncate pl-9 text-[9px] text-ink-4">{item.raw}</p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}

          <Card className="flex flex-col items-center gap-2 px-6 py-8 text-center">
            <span
              className={cx(
                "flex h-10 w-10 items-center justify-center rounded-full",
                report.created > 0 ? "bg-mint-50 text-mint-ink" : "bg-alert-50 text-alert-ink",
              )}
            >
              {report.created > 0 ? <Check size={18} /> : <TriangleAlert size={17} />}
            </span>
            <p className="text-[14px] font-semibold">
              {report.created > 0 ? `已入库 ${report.created} 条` : "没有记录入账"}
            </p>
            <p className="text-[10px] text-ink-4">
              {fileName} · 识别 {report.recognized} 行 · 重复 {report.duplicated} · 失败 {report.failed}
            </p>
            <p className="max-w-[26rem] text-[9.5px] leading-relaxed text-ink-4">
              {report.created > 0
                ? "命中关键词规则的记录已自动分类；未命中的进入待分类收件箱，可逐条归类或沉淀规则。"
                : "文件里没有可入账的记录。若是格式不符，请确认导出的是支付宝/微信账单 CSV；失败行可导出后核对。"}
            </p>
            <div className="mt-2 flex flex-wrap items-center justify-center gap-2">
              <ButtonLink href="/ledger">查看账本</ButtonLink>
              <ButtonLink href="/inbox" variant="ghost">
                去收件箱
              </ButtonLink>
              <Button variant="ghost" onClick={reset}>
                <RefreshCw size={11} />
                再导入一份
              </Button>
            </div>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
