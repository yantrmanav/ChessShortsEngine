import { NextRequest, NextResponse } from "next/server";
import { getServerSupabase } from "@/lib/supabase-server";

const DEFAULT_AUTOMATION = {
  id: 1,
  master_autopilot_enabled: true,
  min_daily_uploads: 4,
  max_daily_uploads: 4,
  active_window_start: "08:30",
  active_window_end: "22:15",
  timezone: "Asia/Kolkata",
  youtube_auto_publish: true,
  instagram_auto_publish: true,
  rendering_paused: false,
  render_batch_size: 15,
  last_worker_heartbeat: null,
  last_worker_status: "idle",
};

export async function GET() {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({
      automation: DEFAULT_AUTOMATION,
      schedule: [],
      b2_bytes: 0,
      configured: false,
    });
  }

  const today = new Date().toISOString().slice(0, 10);
  const [{ data: autoRow }, { data: schedRows }, { data: sizeRows }] = await Promise.all([
    sb.from("automation_settings").select("*").eq("id", 1).single(),
    sb
      .from("daily_schedule")
      .select("*, video:videos(id,game_id,title,video_genre,theme,status,opening_name)")
      .gte("schedule_date", today)
      .order("scheduled_for", { ascending: true })
      .limit(1000),
    sb.from("videos").select("b2_size_bytes").not("b2_key", "is", null),
  ]);

  const b2Bytes = (sizeRows || []).reduce(
    (sum: number, r: { b2_size_bytes?: number | null }) => sum + Number(r.b2_size_bytes || 0),
    0
  );

  return NextResponse.json({
    automation: autoRow || DEFAULT_AUTOMATION,
    schedule: schedRows || [],
    b2_bytes: b2Bytes,
    configured: true,
  });
}

export async function PUT(req: NextRequest) {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ error: "Supabase not configured" }, { status: 503 });
  }
  const body = await req.json();
  const payload = {
    id: 1,
    master_autopilot_enabled: Boolean(body.master_autopilot_enabled ?? true),
    min_daily_uploads: Number(body.min_daily_uploads ?? 3),
    max_daily_uploads: Number(body.max_daily_uploads ?? 5),
    active_window_start: String(body.active_window_start || "08:00"),
    active_window_end: String(body.active_window_end || "22:30"),
    timezone: String(body.timezone || "Asia/Kolkata"),
    youtube_auto_publish: Boolean(body.youtube_auto_publish ?? true),
    instagram_auto_publish: Boolean(body.instagram_auto_publish ?? true),
    rendering_paused: Boolean(body.rendering_paused ?? false),
    render_batch_size: Number(body.render_batch_size ?? 5),
    updated_at: new Date().toISOString(),
  };

  const { data, error } = await sb
    .from("automation_settings")
    .upsert(payload)
    .select("*")
    .single();
  if (error) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
  return NextResponse.json({ automation: data });
}
