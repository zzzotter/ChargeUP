import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { saveWardrobeImage } from "@/lib/api/dev-store";

/**
 * 开发桩：POST /api/dev/wardrobe-items/image（对应 BE-04 / §5.2）
 * multipart/form-data，字段名 file；只接受 jpg / png / webp 且不超过 5MB。
 */
export async function POST(request: Request) {
  try {
    const form = await request.formData().catch(() => null);
    const file = form?.get("file");
    if (!file || typeof file === "string") {
      return NextResponse.json(
        { code: "VALIDATION_ERROR", message: "请选择要上传的图片文件" },
        { status: 422 },
      );
    }

    return NextResponse.json(saveWardrobeImage(await file.arrayBuffer()));
  } catch (error) {
    return jsonError(error);
  }
}
