import { NextRequest, NextResponse } from "next/server";

import { listInbox } from "@/lib/api/dev-store";

/** 对齐后端 GET /transactions/inbox：支持 page/pageSize 分页 */
export async function GET(request: NextRequest) {
  const url = new URL(request.url);
  const page = Math.max(1, Number(url.searchParams.get("page") ?? "1"));
  const pageSize = Math.min(100, Math.max(1, Number(url.searchParams.get("pageSize") ?? "20")));
  return NextResponse.json(listInbox(page, pageSize));
}
