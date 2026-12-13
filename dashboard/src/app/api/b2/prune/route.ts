import { NextRequest, NextResponse } from "next/server";
import { DeleteObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getServerSupabase } from "@/lib/supabase-server";

export async function POST(req: NextRequest) {
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ error: "Supabase not configured" }, { status: 503 });
  }

  const endpoint = (process.env.B2_ENDPOINT_URL || "").trim();
  const region = (process.env.B2_REGION || "ca-east-006").trim();
  const keyId = (process.env.B2_KEY_ID || "").trim();
  const appKey = (process.env.B2_APPLICATION_KEY || process.env.B2_BUCKET_KEY || "").trim();
  const bucket = (process.env.B2_BUCKET_NAME || "").trim();
  if (!endpoint || !keyId || !appKey || !bucket) {
    return NextResponse.json({ error: "B2 credentials not configured" }, { status: 503 });
  }

  let body: { mode?: string; videoId?: string } = {};
  try {
    body = await req.json();
  } catch {
    body = {};
  }
  const mode = body.mode || "all3_30h";

  const client = new S3Client({
    endpoint,
    region,
    credentials: { accessKeyId: keyId, secretAccessKey: appKey },
    forcePathStyle: true,
  });

  if (mode === "free_b2_file" && body.videoId) {
    const { data: v } = await sb
      .from("videos")
      .select("id,b2_key,status")
      .eq("id", body.videoId)
      .single();
    if (!v?.b2_key) {
      return NextResponse.json({ pruned: 0, note: "No B2 file attached." });
    }
    await client.send(new DeleteObjectCommand({ Bucket: bucket, Key: v.b2_key }));
    const nextStatus = ["published", "Published"].includes(v.status) ? v.status : "queued";
    await sb
      .from("videos")
      .update({
        b2_key: null,
        b2_size_bytes: 0,
        storage_provider: nextStatus === "queued" ? "b2" : "pruned",
        status: nextStatus,
        updated_at: new Date().toISOString(),
      })
      .eq("id", v.id);
    return NextResponse.json({ pruned: 1, mode });
  }

  const cutoffMs = Date.now() - 30 * 3600 * 1000;
  const rows: Array<{
    id: string;
    b2_key: string | null;
    youtube_video_id: string | null;
    instagram_media_id: string | null;
    facebook_video_id: string | null;
    published_at: string | null;
    status: string;
  }> = [];

  for (let offset = 0; offset < 5000; offset += 1000) {
    const { data } = await sb
      .from("videos")
      .select("id,b2_key,youtube_video_id,instagram_media_id,facebook_video_id,published_at,status")
      .not("b2_key", "is", null)
      .range(offset, offset + 999);
    if (!data || data.length === 0) break;
    rows.push(...data);
    if (data.length < 1000) break;
  }

  let pruned = 0;
  let skippedNotAll3 = 0;
  let skippedUnder30h = 0;

  for (const r of rows) {
    if (!r.b2_key) continue;
    const isPub = ["published", "Published"].includes(r.status);
    if (!isPub) continue;

    const hasAll3 = Boolean(r.youtube_video_id && r.instagram_media_id && r.facebook_video_id);
    if (mode !== "any_published" && !hasAll3) {
      skippedNotAll3 += 1;
      continue;
    }
    if (mode === "all3_30h") {
      const pubMs = r.published_at ? new Date(r.published_at).getTime() : NaN;
      if (Number.isNaN(pubMs) || pubMs > cutoffMs) {
        skippedUnder30h += 1;
        continue;
      }
    }

    try {
      await client.send(new DeleteObjectCommand({ Bucket: bucket, Key: r.b2_key }));
      await sb
        .from("videos")
        .update({
          b2_key: null,
          b2_size_bytes: 0,
          storage_provider: "pruned",
          updated_at: new Date().toISOString(),
        })
        .eq("id", r.id);
      pruned += 1;
    } catch {
      // continue pruning remaining objects
    }
  }

  return NextResponse.json({
    pruned,
    skipped_not_all3: skippedNotAll3,
    skipped_under_30h: skippedUnder30h,
    mode,
  });
}
