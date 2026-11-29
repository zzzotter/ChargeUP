import { NextRequest, NextResponse } from "next/server";

import { listImportsPage } from "@/lib/api/dev-store";

/** 对齐后端 GET /imports：返回分页对象 Page<ImportRecord> */
export async function GET(request: NextRequest) {
  const url = new URL(request.url);
  const page = Math.max(1, Number(url.searchParams.get("page") ?? "1"));
  const pageSize = Math.min(100, Math.max(1, Number(url.searchParams.get("pageSize") ?? "20")));
  return NextResponse.json(listImportsPage(page, pageSize));
}
