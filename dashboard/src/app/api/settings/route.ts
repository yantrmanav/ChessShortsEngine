import { NextRequest, NextResponse } from "next/server";
import { getServerSupabase } from "@/lib/supabase-server";
import { DEMO_SETTINGS } from "@/lib/supabase";

export async function GET() {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ settings: DEMO_SETTINGS, configured: false });
  }
  const { data, error } = await sb.from("settings").select("*").eq("id", 1).single();
  if (error) {
    return NextResponse.json({ settings: DEMO_SETTINGS, configured: true });
  }
  return NextResponse.json({ settings: data, configured: true });
}

export async function PUT(req: NextRequest) {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ error: "Supabase not configured" }, { status: 503 });
  }
  const body = await req.json();
  const payload = {
    id: 1,
    max_uploads_per_day: Number(body.max_uploads_per_day ?? 3),
    min_eval_swing_to_render: Number(body.min_eval_swing_to_render ?? 150),
    enable_voiceover: Boolean(body.enable_voiceover ?? true),
    enable_gm_fallback: Boolean(body.enable_gm_fallback ?? true),
    backlog_requested: Boolean(body.backlog_requested ?? false),
    backlog_limit: Number(body.backlog_limit ?? 100),
    updated_at: new Date().toISOString(),
  };

  const { data, error } = await sb.from("settings").upsert(payload).select("*").single();
  if (error) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
  return NextResponse.json({ settings: data });
}
