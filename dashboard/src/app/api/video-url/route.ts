import { NextRequest, NextResponse } from "next/server";
import { GetObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
import { getServerSupabase } from "@/lib/supabase-server";

function makeB2Client(): { client: S3Client; bucket: string } | null {
  const endpoint = (process.env.B2_ENDPOINT_URL || "").trim();
  const region = (process.env.B2_REGION || "ca-east-006").trim();
  const keyId = (process.env.B2_KEY_ID || "").trim();
  const appKey = (process.env.B2_APPLICATION_KEY || process.env.B2_BUCKET_KEY || "").trim();
  const bucket = (process.env.B2_BUCKET_NAME || "").trim();
  if (!endpoint || !keyId || !appKey || !bucket) return null;

  const client = new S3Client({
    endpoint,
    region,
    credentials: { accessKeyId: keyId, secretAccessKey: appKey },
    forcePathStyle: true,
  });
  return { client, bucket };
}

export async function GET(req: NextRequest) {
  const id = req.nextUrl.searchParams.get("id");
  if (!id) {
    return NextResponse.json({ error: "Missing video id" }, { status: 400 });
  }
  const sb = getServerSupabase();
  if (!sb) {
    return NextResponse.json({ error: "Supabase not configured" }, { status: 503 });
  }

  const { data: video, error } = await sb
    .from("videos")
    .select("id,game_id,b2_key,video_url,storage_provider")
    .eq("id", id)
    .single();

  if (error || !video) {
    return NextResponse.json({ error: error?.message || "Video not found" }, { status: 404 });
  }

  if (video.b2_key) {
    const b2 = makeB2Client();
    if (!b2) {
      return NextResponse.json({ error: "Backblaze B2 credentials not configured" }, { status: 503 });
    }
    const cmd = new GetObjectCommand({ Bucket: b2.bucket, Key: video.b2_key });
    const url = await getSignedUrl(b2.client, cmd, { expiresIn: 7200 });
    return NextResponse.json({ url, provider: "b2", expires_in: 7200 });
  }

  if (video.video_url) {
    return NextResponse.json({ url: video.video_url, provider: video.storage_provider || "supabase" });
  }

  return NextResponse.json({ error: "No stored video file for this record" }, { status: 404 });
}
