import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { findSimilarItems } from "@/lib/api/dev-store";

/** 对齐后端 POST /purchase-intents/{id}/similar：按相似度降序、最多 10 条 */
export async function POST(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    return NextResponse.json(findSimilarItems(id));
  } catch (error) {
    return jsonError(error);
  }
}