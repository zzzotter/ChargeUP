import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { deleteCategory, renameCategory, setCategoryActive } from "@/lib/api/dev-store";

type PatchBody = { name?: unknown; isActive?: unknown };

export async function PATCH(request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    const body = (await request.json().catch(() => null)) as PatchBody | null;
    if (!body) {
      return NextResponse.json({ code: "VALIDATION_ERROR", message: "请求体不是合法 JSON" }, { status: 400 });
    }

    // 与后端 CategoryUpdateRequest 一致：name 与 isActive 都是可选字段
    if (typeof body.isActive === "boolean") {
      const updated = setCategoryActive(id, body.isActive);
      if (typeof body.name !== "string") return NextResponse.json(updated);
      return NextResponse.json(renameCategory(id, body.name));
    }
    if (typeof body.name === "string") {
      return NextResponse.json(renameCategory(id, body.name));
    }
    return NextResponse.json(
      { code: "VALIDATION_ERROR", message: "name 或 isActive 至少提供一个" },
      { status: 422 },
    );
  } catch (error) {
    return jsonError(error);
  }
}

export async function DELETE(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    deleteCategory(id);
    return new NextResponse(null, { status: 204 });
  } catch (error) {
    return jsonError(error);
  }
}