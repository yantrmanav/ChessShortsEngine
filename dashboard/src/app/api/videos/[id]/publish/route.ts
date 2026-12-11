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
  let igError: string | null = null;
  const igUserId = (process.env.IG_USER_ID || "").trim();
  const igToken = (process.env.IG_ACCESS_TOKEN || "").trim();

  if (!igContainerId) {
    if (!igUserId || !igToken) {
      igError = "IG_USER_ID / IG_ACCESS_TOKEN not configured on dashboard; queued for worker.";
    } else if (!video.video_url) {
      igError = "Missing Supabase video_url; queued for worker.";
    } else {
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
        const json = await res.json();
        if (res.ok && json.id) {
          igContainerId = json.id;
        } else {
          igError = json?.error?.message || `Instagram API error (${res.status})`;
        }
      } catch (err) {
        igError = err instanceof Error ? err.message : "Instagram network error";
      }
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
    ig_error: igError,
    queued_for_youtube: true,
  });
}
