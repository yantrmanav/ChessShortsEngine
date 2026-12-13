import { NextRequest, NextResponse } from "next/server";
import { getServerSupabase } from "@/lib/supabase-server";
import { DEMO_VIDEOS } from "@/lib/supabase";

export async function GET() {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ videos: DEMO_VIDEOS, configured: false });
  }
  const allRows: Record<string, unknown>[] = [];
  const pageSize = 1000;
  for (let offset = 0; offset < 5000; offset += pageSize) {
    const { data, error } = await sb
      .from("videos")
      .select(
        "id,game_id,platform,opening_name,eco_code,theme,title,description,tags,instagram_caption,suggested_audio_mood,roast_popup,engagement_question,video_genre,user_won,status,youtube_video_id,instagram_media_id,facebook_video_id,views,likes,shares,comments,engagement_rate,generation_time_sec,video_duration_sec,b2_key,b2_size_bytes,storage_provider,excitement_score,scheduled_for,published_at,created_at,updated_at"
      )
      .order("created_at", { ascending: false })
      .range(offset, offset + pageSize - 1);

    if (error) {
      return NextResponse.json({ error: error.message }, { status: 500 });
    }
    if (!data || data.length === 0) break;
    allRows.push(...data);
    if (data.length < pageSize) break;
  }

  return NextResponse.json({ videos: allRows, configured: true });
}

export async function POST(req: NextRequest) {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ error: "Supabase not configured" }, { status: 503 });
  }
  const body = await req.json();
  const payload = {
    game_id: body.game_id || `manual_${Date.now()}`,
    platform: body.platform || "local",
    opening_name: body.opening_name || "Chess Game",
    theme: body.theme || "Midnight Indigo",
    title: body.title || "Insane Chess Tactic #Shorts",
    description: body.description || "#chess #chessshorts #checkmate",
    tags: Array.isArray(body.tags) ? body.tags : ["chess", "chess shorts"],
    instagram_caption: body.instagram_caption || "",
    suggested_audio_mood: body.suggested_audio_mood || "High-Tempo Phonk",
    roast_popup: body.roast_popup || "PURE TACTICAL CHAOS",
    engagement_question: body.engagement_question || "Did you spot the winning move?",
    status: body.status || "Queued",
  };

  const { data, error } = await sb.from("videos").insert(payload).select("*").single();
  if (error) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
  return NextResponse.json({ video: data }, { status: 201 });
}
