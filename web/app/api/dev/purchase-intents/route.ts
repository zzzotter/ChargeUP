import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { createPurchaseIntent, listPurchaseIntents } from "@/lib/api/dev-store";
import type { IntentStatus, NewPurchaseIntentInput, PurchaseIntent } from "@/lib/api/types";

const STATUSES: IntentStatus[] = ["CREATED", "COOLING_DOWN", "DECIDED"];

/** 对齐后端 GET /purchase-intents：status 过滤 + 分页 */
export async function GET(request: Request) {
  try {
    const { searchParams } = new URL(request.url);
    const rawStatus = searchParams.get("status");
    const page = Math.max(Number(searchParams.get("page") ?? 1) || 1, 1);
    const pageSize = Math.min(Math.max(Number(searchParams.get("pageSize") ?? 20) || 20, 1), 100);

    return NextResponse.json(
      listPurchaseIntents({
        status: STATUSES.includes(rawStatus as IntentStatus)
          ? (rawStatus as IntentStatus)
          : undefined,
        page,
        pageSize,
      }),
    );
  } catch (error) {
    return jsonError(error);
  }
}

/** 对齐后端 POST /purchase-intents：初始 CREATED */
export async function POST(request: Request) {
  try {
    const body = (await request.json().catch(() => null)) as NewPurchaseIntentInput | null;
    if (!body) {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "请求体不是合法 JSON" },
        { status: 400 },
      );
    }
    const created: PurchaseIntent = createPurchaseIntent(body);
    return NextResponse.json(created, { status: 201 });
  } catch (error) {
    return jsonError(error);
  }
}