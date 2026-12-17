import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { listRefundCandidates } from "@/lib/api/dev-store";

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    return NextResponse.json(listRefundCandidates(id));
  } catch (error) {
    return jsonError(error);
  }
}
