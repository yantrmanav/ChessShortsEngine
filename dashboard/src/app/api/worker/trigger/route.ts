import { NextResponse } from "next/server";

async function dispatchWorkflow() {
  const pat = (process.env.GITHUB_PAT_KEY || process.env.GITHUB_TOKEN || "").trim();
  const repo = (process.env.GITHUB_REPO || "yantrmanav/ChessShortsEngine").trim();
  if (!pat) {
    return NextResponse.json(
      { error: "GITHUB_PAT_KEY not configured on dashboard server." },
      { status: 503 }
    );
  }

  const res = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/chess_worker.yml/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${pat}`,
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main" }),
    }
  );

  if (!res.ok) {
    const errText = await res.text();
    return NextResponse.json(
      { error: `GitHub dispatch failed (${res.status}): ${errText}` },
      { status: res.status }
    );
  }

  return NextResponse.json({ triggered: true, workflow: "chess_worker.yml" });
}

export async function POST() {
  return dispatchWorkflow();
}

export async function GET() {
  return dispatchWorkflow();
}
