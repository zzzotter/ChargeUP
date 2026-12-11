import { NextResponse } from "next/server";

import { jsonError } from "@/lib/api/dev-errors";
import { generatePersuasion, getSettings } from "@/lib/api/dev-store";
import type { Persona } from "@/lib/api/types";

const PERSONAS: Persona[] = ["DIRECT", "GENTLE", "RATIONAL"];

/** 对齐后端 POST /purchase-intents/{id}/persuasion：缺省人设取设置里的默认值 */
export async function POST(request: Request, context: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await context.params;
    const body = (await request.json().catch(() => null)) as { persona?: string } | null;
    const raw = body?.persona?.toUpperCase() as Persona | undefined;

    const persona = raw && PERSONAS.includes(raw) ? raw : getSettings().persona;
    return NextResponse.json(generatePersuasion(id, persona));
  } catch (error) {
    return jsonError(error);
  }
}