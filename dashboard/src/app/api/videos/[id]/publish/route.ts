import { NextRequest, NextResponse } from "next/server";
import { GetObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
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
  let igUserId = (process.env.IG_USER_ID || "").trim();
  const igToken = (process.env.IG_ACCESS_TOKEN || "").trim();
  if (igUserId && igToken && !igUserId.startsWith("1784")) {
    try {
      const r = await fetch(
        `https://graph.facebook.com/v21.0/${igUserId}?fields=instagram_business_account{id}&access_token=${encodeURIComponent(igToken)}`
      );
      if (r.ok) {
        const j = await r.json();
        if (j?.instagram_business_account?.id) {
          igUserId = String(j.instagram_business_account.id);
        }
      }
    } catch {
      // keep existing igUserId
    }
  }

  let playableUrl: string | null = video.video_url || null;
  if (!playableUrl && video.b2_key) {
    const endpoint = (process.env.B2_ENDPOINT_URL || "").trim();
    const region = (process.env.B2_REGION || "ca-east-006").trim();
    const keyId = (process.env.B2_KEY_ID || "").trim();
    const appKey = (process.env.B2_APPLICATION_KEY || process.env.B2_BUCKET_KEY || "").trim();
    const bucket = (process.env.B2_BUCKET_NAME || "").trim();
    if (endpoint && keyId && appKey && bucket) {
      const s3 = new S3Client({
        endpoint,
        region,
        credentials: { accessKeyId: keyId, secretAccessKey: appKey },
        forcePathStyle: true,
      });
      playableUrl = await getSignedUrl(
        s3,
        new GetObjectCommand({ Bucket: bucket, Key: video.b2_key }),
        { expiresIn: 3600 }
      );
    }
  }

  if (!igContainerId) {
    if (!igUserId || !igToken) {
      igError = "IG_USER_ID / IG_ACCESS_TOKEN not configured on dashboard; queued for worker.";
    } else if (!playableUrl) {
      igError = "Missing B2 presigned URL or video_url; queued for worker.";
    } else {
      try {
        const params = new URLSearchParams({
          media_type: "REELS",
          video_url: playableUrl,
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
