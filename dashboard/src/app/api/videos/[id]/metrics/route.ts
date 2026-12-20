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

  let views = Number(video.views || 0);
  let likes = Number(video.likes || 0);
  let shares = Number(video.shares || 0);
  let comments = Number(video.comments || 0);
  let note = "Metrics synced.";

  const igToken = (process.env.IG_ACCESS_TOKEN || "").trim();
  if (video.instagram_media_id && igToken) {
    try {
      const url = `https://graph.facebook.com/v21.0/${video.instagram_media_id}/insights?metric=views,likes,shares,comments&access_token=${encodeURIComponent(igToken)}`;
      const res = await fetch(url);
      const json = await res.json();
      if (res.ok && Array.isArray(json.data)) {
        for (const item of json.data) {
          const val = Number(item?.values?.[0]?.value ?? 0);
          if (item.name === "views" || item.name === "plays") views = Math.max(views, val);
          if (item.name === "likes") likes = val;
          if (item.name === "shares") shares = val;
          if (item.name === "comments") comments = val;
        }
        note = "Live Instagram Reel insights synced.";
      } else {
        note = json?.error?.message || "Instagram insights not yet available for unpublished/new media.";
      }
    } catch (err) {
      note = err instanceof Error ? err.message : "Failed to query Instagram insights.";
    }
  } else {
    note = "No published Instagram media ID yet (or IG_ACCESS_TOKEN missing).";
  }

  const { data: updated } = await sb
    .from("videos")
    .update({
      views,
      likes,
      shares,
      comments,
      updated_at: new Date().toISOString(),
    })
    .eq("id", id)
    .select("*")
    .single();

  await sb.from("analytics_logs").insert({
    video_id: id,
    views,
    likes,
    shares,
    comments,
  });

  return NextResponse.json({ video: updated, note });
}
