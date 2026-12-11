import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { getSettings, saveSettings } from "@/lib/api/dev-store";
import type { UserSettings } from "@/lib/api/types";

/** 对齐后端 GET /settings：模块开关决定 P1/P2 入口是否显示 */
export async function GET() {
  return NextResponse.json(getSettings());
}

/** 对齐后端 PATCH /settings：局部更新，未提供的字段保持不变 */
export async function PATCH(request: Request) {
  try {
    const body = (await request.json().catch(() => null)) as Partial<UserSettings> | null;
    if (!body) {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "请求体不是合法 JSON" },
        { status: 400 },
      );
    }
    return NextResponse.json(saveSettings(body));
  } catch (error) {
    return jsonError(error);
  }
}