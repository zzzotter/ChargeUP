/**
 * 截图识别（本地 OCR）相关前端类型。
 *
 * 设计要点：OCR 只负责把账单截图解析成“可编辑草稿”，
 * 用户在确认前可逐行修改、删除、跳过，再提交后端入账。
 */

/** 截图候选行的方向：后端仅接受支出 / 收入（不允许转账） */
export type ScreenshotDirection = "EXPENSE" | "INCOME";

/** 校对表格里的一行候选 */
export type ScreenshotCandidate = {
  /** 前端临时编号，用于跳过 / 失败回传，不写入数据库 */
  clientId: string;
  merchant: string;
  /** 整数「分」，非负，方向由 direction 表达 */
  amount: number;
  direction: ScreenshotDirection;
  /** ISO 8601 带时区，如 2026-12-09T12:00:00+08:00 */
  occurredAt: string;
  note: string;
  /** false 表示该行被用户跳过，不参与提交 */
  keep: boolean;
};

/** 提交后端后的单条失败信息 */
export type ScreenshotFailure = {
  clientId: string | null;
  reason: string;
};

/** 提交截图候选的返回结果 */
export type ScreenshotSubmitResult = {
  created: number;
  skipped: number;
  failed: number;
  failures: ScreenshotFailure[];
};
