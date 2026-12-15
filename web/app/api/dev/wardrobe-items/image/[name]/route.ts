import { NextResponse } from "next/server";

import { getWardrobeImage } from "@/lib/api/dev-store";

/** 开发桩：读取上传过的图片（内容哈希命名，可长缓存） */
export async function GET(_request: Request, context: { params: Promise<{ name: string }> }) {
  const { name } = await context.params;
  const stored = getWardrobeImage(name);
  if (!stored) {
    return NextResponse.json({ code: "NOT_FOUND", message: "图片不存在" }, { status: 404 });
  }

  return new NextResponse(stored.data, {
    headers: {
      "content-type": stored.contentType,
      "cache-control": "public, max-age=31536000, immutable",
    },
  });
}
