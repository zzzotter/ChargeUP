import { NextRequest, NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { getBudget, saveBudget } from "@/lib/api/dev-store";
import { currentMonth } from "@/lib/clock";
import type { Budget } from "@/lib/api/types";

const PERIOD_PATTERN = /^\d{4}-(0[1-9]|1[0-2])$/;

/** 对齐后端 GET /budget：未传 month 时按服务端当前月返回 */
export async function GET(request: NextRequest) {
  const url = new URL(request.url);
  const month = url.searchParams.get("month");
  if (month !== null && !PERIOD_PATTERN.test(month)) {
    return NextResponse.json(
      { code: "VALIDATION_ERROR", message: "month 需为 YYYY-MM 格式" },
      { status: 422 },
    );
  }
  return NextResponse.json(getBudget(month ?? currentMonth()));
}

/** 对齐后端 PUT /budget：month 可选，缺省为服务端当前月 */
export async function PUT(request: Request) {
  try {
    const body = (await request.json().catch(() => null)) as Partial<Budget> | null;
    if (!body) {
      return NextResponse.json({ code: "VALIDATION_ERROR", message: "请求体不是合法 JSON" }, { status: 400 });
    }

    const month = body.month ?? currentMonth();
    if (!PERIOD_PATTERN.test(month)) {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "month 需为 YYYY-MM 格式" },
        { status: 422 },
      );
    }

    return NextResponse.json(saveBudget({ ...body, month }));
  } catch (error) {
    return jsonError(error);
  }
}