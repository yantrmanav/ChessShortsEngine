import { NextResponse } from "next/server";
import { DeleteObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getServerSupabase } from "@/lib/supabase-server";

export async function POST() {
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

  const { data: rows } = await sb
    .from("videos")
    .select("id,b2_key")
    .in("status", ["published", "Published"])
    .not("b2_key", "is", null);

  const client = new S3Client({
    endpoint,
    region,
    credentials: { accessKeyId: keyId, secretAccessKey: appKey },
    forcePathStyle: true,
  });

  let pruned = 0;
  for (const r of rows || []) {
    if (!r.b2_key) continue;
    try {
      await client.send(new DeleteObjectCommand({ Bucket: bucket, Key: r.b2_key }));
      await sb.from("videos").update({ b2_key: null, b2_size_bytes: 0 }).eq("id", r.id);
      pruned += 1;
    } catch {
      // continue pruning remaining objects
    }
  }

  return NextResponse.json({ pruned });
}
