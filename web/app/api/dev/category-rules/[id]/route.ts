import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { deleteRule, setRuleActive } from "@/lib/api/dev-store";

/** 启用/停用规则（FE-5）：PATCH { isActive }，内置规则也可停用，删除保护不变 */
export async function PATCH(request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    const body = (await request.json().catch(() => null)) as { isActive?: unknown } | null;
    if (!body || typeof body.isActive !== "boolean") {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "isActive 需为布尔值" },
        { status: 422 },
      );
    }
    return NextResponse.json(setRuleActive(id, body.isActive));
  } catch (error) {
    return jsonError(error);
  }
}

export async function DELETE(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    deleteRule(id);
    return new NextResponse(null, { status: 204 });
  } catch (error) {
    return jsonError(error);
  }
}