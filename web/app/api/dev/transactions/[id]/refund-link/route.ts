import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { linkRefund, unlinkRefund } from "@/lib/api/dev-store";

export async function POST(request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    const body = (await request.json().catch(() => null)) as { originalId?: number } | null;
    if (!body || !body.originalId) {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "需要提供 originalId" },
        { status: 400 },
      );
    }
    return NextResponse.json(linkRefund(id, String(body.originalId)));
  } catch (error) {
    return jsonError(error);
  }
}

export async function DELETE(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    return NextResponse.json(unlinkRefund(id));
  } catch (error) {
    return jsonError(error);
  }
}
