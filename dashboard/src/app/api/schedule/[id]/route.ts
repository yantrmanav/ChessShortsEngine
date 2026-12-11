import { NextRequest, NextResponse } from "next/server";
import { getServerSupabase } from "@/lib/supabase-server";

export async function PATCH(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ error: "Supabase not configured" }, { status: 503 });
  }
  const { id } = await context.params;
  const body = await req.json();
  const updates: Record<string, unknown> = {};
  if ("video_id" in body) updates.video_id = body.video_id;
  if ("scheduled_for" in body) updates.scheduled_for = body.scheduled_for;
  if ("status" in body) updates.status = body.status;

  const { data, error } = await sb
    .from("daily_schedule")
    .update(updates)
    .eq("id", id)
    .select("*, video:videos(id,game_id,title,video_genre,theme,status,opening_name)")
    .single();

  if (error) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
  return NextResponse.json({ slot: data });
}
