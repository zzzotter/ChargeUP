import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { startIntentCooling } from "@/lib/api/dev-store";

/** 对齐后端 POST /purchase-intents/{id}/cooling：CREATED → COOLING_DOWN（48h） */
export async function POST(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    return NextResponse.json(startIntentCooling(id));
  } catch (error) {
    return jsonError(error);
  }
}