import { NextRequest, NextResponse } from "next/server";
import { getServerSupabase } from "@/lib/supabase-server";

function collectKeys(prefix: string): string[] {
  const keys: string[] = [];
  for (const raw of [process.env[prefix], process.env[`${prefix}S`]]) {
    if (raw) {
      keys.push(...raw.split(/[,;\n]+/).map((s) => s.trim()).filter(Boolean));
    }
  }
  const numbered = Object.keys(process.env)
    .filter((k) => new RegExp(`^${prefix}_?\\d+$`).test(k))
    .sort((a, b) => Number(a.match(/\d+$/)?.[0] || 0) - Number(b.match(/\d+$/)?.[0] || 0));
  for (const envName of numbered) {
    const v = (process.env[envName] || "").trim();
    if (v) keys.push(...v.split(/[,;\n]+/).map((s) => s.trim()).filter(Boolean));
  }
  return Array.from(new Set(keys));
}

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

  const groqKeys = collectKeys("GROQ_API_KEY");
  const openrouterKeys = collectKeys("OPENROUTER_API_KEY");
  let newTitle = `${video.opening_name} Tactic! #Shorts`.slice(0, 55);
  let newCaption = video.instagram_caption;
  const promptMessages = [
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
  ];

  let resolved = false;
  for (const groqKey of groqKeys) {
    for (const model of ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai/gpt-oss-20b"]) {
      try {
        const res = await fetch("https://api.groq.com/openai/v1/chat/completions", {
          method: "POST",
          headers: {
            Authorization: `Bearer ${groqKey}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ model, max_tokens: 1200, temperature: 0.9, messages: promptMessages }),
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
          resolved = true;
          break;
        }
      } catch {
        continue;
      }
    }
    if (resolved) break;
  }

  if (!resolved) {
    for (const orKey of openrouterKeys) {
      for (const model of ["openai/gpt-4o-mini", "openai/gpt-4o", "meta-llama/llama-3.3-70b-instruct:free"]) {
        try {
          const res = await fetch("https://openrouter.ai/api/v1/chat/completions", {
            method: "POST",
            headers: {
              Authorization: `Bearer ${orKey}`,
              "HTTP-Referer": "https://chessshortsengine.vercel.app",
              "X-Title": "ChessShortsEngine",
              "Content-Type": "application/json",
            },
            body: JSON.stringify({ model, max_tokens: 1200, temperature: 0.9, messages: promptMessages }),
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
            resolved = true;
            break;
          }
        } catch {
          continue;
        }
      }
      if (resolved) break;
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
