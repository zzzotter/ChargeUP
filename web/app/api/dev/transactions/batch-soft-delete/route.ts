import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { softDeleteTransactions } from "@/lib/api/dev-store";

/**
 * 开发桩：POST /api/dev/transactions/batch-soft-delete（对应 BE-03 / §5.1）
 * 请求 { ids: [...] }，响应 { deleted }；不物理删除，不存在或已删除的 id 不计入。
 */
export async function POST(request: Request) {
  try {
    const body = (await request.json().catch(() => null)) as { ids?: unknown } | null;
    const ids = Array.isArray(body?.ids) ? body.ids.map((id) => String(id)) : [];
    if (ids.length === 0) {
      return NextResponse.json({ code: "VALIDATION_ERROR", message: "ids 不能为空" }, { status: 422 });
    }
    return NextResponse.json(softDeleteTransactions(ids));
  } catch (error) {
    return jsonError(error);
  }
}