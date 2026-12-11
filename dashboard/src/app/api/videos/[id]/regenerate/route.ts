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

  const groqKey = (process.env.GROQ_API_KEY || "").trim();
  let newTitle = `${video.opening_name} Tactic! #Shorts`.slice(0, 55);
  let newCaption = video.instagram_caption;

  if (groqKey) {
    for (const model of ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]) {
      try {
        const res = await fetch("https://api.groq.com/openai/v1/chat/completions", {
          method: "POST",
          headers: {
            Authorization: `Bearer ${groqKey}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            model,
            max_tokens: 1200,
            temperature: 0.9,
            messages: [
              {
                role: "system",
                content:
                  'Return ONLY JSON {"title": "... #Shorts", "instagram_caption": "..."} with a fresher, higher-CTR chess hook (max 55 chars for title).',
              },
              {
                role: "user",
                content: JSON.stringify({
                  old_title: video.title,
                  opening: video.opening_name,
                  genre: video.video_genre,
                }),
              },
            ],
          }),
        });
        if (!res.ok) continue;
        const json = await res.json();
        const raw = json?.choices?.[0]?.message?.content || "";
        const s = raw.indexOf("{");
        const e = raw.lastIndexOf("}");
        if (s !== -1 && e !== -1) {
          const parsed = JSON.parse(raw.slice(s, e + 1));
          if (parsed.title) newTitle = String(parsed.title).slice(0, 55);
          if (parsed.instagram_caption) newCaption = String(parsed.instagram_caption);
          break;
        }
      } catch {
        continue;
      }
    }
  }

  const { data: updated, error: upErr } = await sb
    .from("videos")
    .update({
      title: newTitle,
      instagram_caption: newCaption,
      title_refreshed: true,
      updated_at: new Date().toISOString(),
    })
    .eq("id", id)
    .select("*")
    .single();

  if (upErr) {
    return NextResponse.json({ error: upErr.message }, { status: 500 });
  }
  return NextResponse.json({ video: updated });
}
