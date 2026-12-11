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

  const allowed = [
    "title",
    "description",
    "tags",
    "instagram_caption",
    "suggested_audio_mood",
    "roast_popup",
    "engagement_question",
    "status",
    "views",
    "likes",
    "shares",
    "comments",
  ];
  const updates: Record<string, unknown> = { updated_at: new Date().toISOString() };
  for (const key of allowed) {
    if (key in body) updates[key] = body[key];
  }

  const { data, error } = await sb
    .from("videos")
    .update(updates)
    .eq("id", id)
    .select("*")
    .single();

  if (error) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
  return NextResponse.json({ video: data });
}

export async function DELETE(
  _req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ error: "Supabase not configured" }, { status: 503 });
  }
  const { id } = await context.params;
  const { data: existing } = await sb
    .from("videos")
    .select("game_id, video_url")
    .eq("id", id)
    .single();

  if (existing?.video_url) {
    const fileName = existing.video_url.split("/").pop();
    if (fileName) {
      await sb.storage.from("chess-videos").remove([fileName]);
    }
  }

  const { error } = await sb.from("videos").delete().eq("id", id);
  if (error) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
  return NextResponse.json({ deleted: true, id });
}
