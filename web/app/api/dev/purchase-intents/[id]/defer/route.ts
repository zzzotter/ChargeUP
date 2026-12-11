import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { deferIntent } from "@/lib/api/dev-store";

/** 对齐后端 POST /purchase-intents/{id}/defer：仅一次，二次延期 409 */
export async function POST(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    return NextResponse.json(deferIntent(id));
  } catch (error) {
    return jsonError(error);
  }
}