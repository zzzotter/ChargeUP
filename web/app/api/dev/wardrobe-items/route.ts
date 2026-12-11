import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { createWardrobeItem, listWardrobeItems } from "@/lib/api/dev-store";
import type { NewWardrobeItemInput } from "@/lib/api/types";

/** 对齐后端 GET /wardrobe-items：sort=purchasedAt|dailyCost|category，q，page */
export async function GET(request: Request) {
  try {
    const { searchParams } = new URL(request.url);
    const page = Math.max(Number(searchParams.get("page") ?? 1) || 1, 1);
    const pageSize = Math.min(Math.max(Number(searchParams.get("pageSize") ?? 20) || 20, 1), 100);

    return NextResponse.json(
      listWardrobeItems({
        q: searchParams.get("q") ?? "",
        sort: searchParams.get("sort") ?? "-purchasedAt",
        page,
        pageSize,
      }),
    );
  } catch (error) {
    return jsonError(error);
  }
}

/** 对齐后端 POST /wardrobe-items：建档只提交约定字段，图片以哈希表达 */
export async function POST(request: Request) {
  try {
    const body = (await request.json().catch(() => null)) as NewWardrobeItemInput | null;
    if (!body) {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "请求体不是合法 JSON" },
        { status: 400 },
      );
    }
    return NextResponse.json(createWardrobeItem(body), { status: 201 });
  } catch (error) {
    return jsonError(error);
  }
}