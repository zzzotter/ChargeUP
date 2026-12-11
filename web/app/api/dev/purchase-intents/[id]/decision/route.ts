import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { decideIntent } from "@/lib/api/dev-store";

const DECISIONS = ["BOUGHT", "ABANDONED", "DEFERRED"] as const;
type RawDecision = (typeof DECISIONS)[number];

/** 对齐后端 POST /purchase-intents/{id}/decision：非法流转 409 */
export async function POST(request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    const body = (await request.json().catch(() => null)) as { decision?: string } | null;
    const decision = body?.decision?.toUpperCase() as RawDecision | undefined;

    if (!decision || !DECISIONS.includes(decision)) {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "decision 必须是 BOUGHT / ABANDONED / DEFERRED" },
        { status: 422 },
      );
    }

    return NextResponse.json(decideIntent(id, decision));
  } catch (error) {
    return jsonError(error);
  }
}