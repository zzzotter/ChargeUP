import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import {
  getWardrobeItem,
  softDeleteWardrobeItem,
  updateWardrobeItem,
} from "@/lib/api/dev-store";
import type { NewWardrobeItemInput } from "@/lib/api/types";

type PatchBody = Partial<NewWardrobeItemInput> & {
  clearFirstWorn?: boolean;
  clearCategory?: boolean;
};

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    return NextResponse.json(getWardrobeItem(id));
  } catch (error) {
    return jsonError(error);
  }
}

/** 对齐后端 PATCH /wardrobe-items/{id}：图片变更需重新哈希 */
export async function PATCH(request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    const body = (await request.json().catch(() => null)) as PatchBody | null;
    if (!body) {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "请求体不是合法 JSON" },
        { status: 400 },
      );
    }
    return NextResponse.json(updateWardrobeItem(id, body));
  } catch (error) {
    return jsonError(error);
  }
}

/** 对齐后端 DELETE /wardrobe-items/{id}：204 软删除 */
export async function DELETE(_request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    softDeleteWardrobeItem(id);
    return new NextResponse(null, { status: 204 });
  } catch (error) {
    return jsonError(error);
  }
}