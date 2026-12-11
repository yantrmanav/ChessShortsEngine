import { NextRequest, NextResponse } from "next/server";
import { getServerSupabase } from "@/lib/supabase-server";

export async function POST(
  _req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ error: "Supabase not configured" }, { status: 503 });
  }
  const { id } = await context.params;
  const { data: video, error } = await sb.from("videos").select("*").eq("id", id).single();
  if (error || !video) {
    return NextResponse.json({ error: error?.message || "Video not found" }, { status: 404 });
  }

  let igContainerId: string | null = video.instagram_media_id || null;
  const igUserId = process.env.IG_USER_ID || "";
  const igToken = process.env.IG_ACCESS_TOKEN || "";

  // If Instagram credentials & public video_url exist, create IG Reel draft container immediately
  if (igUserId && igToken && video.video_url && !igContainerId) {
    try {
      const params = new URLSearchParams({
        media_type: "REELS",
        video_url: video.video_url,
        caption: video.instagram_caption || video.title,
        access_token: igToken,
      });
      const res = await fetch(`https://graph.facebook.com/v21.0/${igUserId}/media?${params.toString()}`, {
        method: "POST",
      });
      if (res.ok) {
        const json = await res.json();
        igContainerId = json.id || null;
      }
    } catch {
      // Fall back to worker queue
    }
  }

  const nextStatus = igContainerId ? "Private/Draft" : video.status;
  const { data: updated, error: upErr } = await sb
    .from("videos")
    .update({
      instagram_media_id: igContainerId,
      upload_requested: true,
      status: nextStatus,
      updated_at: new Date().toISOString(),
    })
    .eq("id", id)
    .select("*")
    .single();

  if (upErr) {
    return NextResponse.json({ error: upErr.message }, { status: 500 });
  }

  return NextResponse.json({
    video: updated,
    ig_draft_created: Boolean(igContainerId),
    queued_for_youtube: true,
  });
}
