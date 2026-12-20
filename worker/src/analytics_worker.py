"""6-hour analytics collector & self-optimizing YouTube title refresher."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests

from src.config import AppConfig
from src.db_sync import SupabaseSync
from src.metadata_gen import refresh_title_with_groq
from src.uploader import get_youtube_service


def _fetch_youtube_stats(youtube: Any, video_id: str) -> dict[str, int]:
    res = youtube.videos().list(part="statistics,snippet", id=video_id).execute()
    items = res.get("items", [])
    if not items:
        return {}
    stats = items[0].get("statistics", {})
    return {
        "views": int(stats.get("viewCount", 0)),
        "likes": int(stats.get("likeCount", 0)),
        "comments": int(stats.get("commentCount", 0)),
    }


def _fetch_instagram_stats(media_id: str, access_token: str) -> dict[str, int]:
    url = f"https://graph.facebook.com/v21.0/{media_id}/insights"
    resp = requests.get(
        url,
        params={"metric": "views,likes,shares,comments", "access_token": access_token},
        timeout=15,
    )
    if resp.status_code != 200:
        resp = requests.get(
            url,
            params={"metric": "plays,likes,shares,comments", "access_token": access_token},
            timeout=15,
        )
    if resp.status_code != 200:
        return {}
    out: dict[str, int] = {}
    for item in resp.json().get("data", []):
        name = item.get("name")
        vals = item.get("values", [])
        val = int(vals[0].get("value", 0)) if vals else 0
        if name in {"views", "plays"}:
            out["views"] = max(out.get("views", 0), val)
        elif name in {"likes", "shares", "comments"}:
            out[name] = val
    return out


def run_analytics_sync(cfg: AppConfig, db: SupabaseSync) -> None:
    """Query YouTube & Instagram metrics, update Supabase, and refresh low-view titles."""
    if not db.enabled:
        return

    videos = db.list_uploaded_videos()
    if not videos:
        return

    youtube = None
    if cfg.enable_youtube_upload and cfg.youtube_token_path.exists():
        try:
            youtube = get_youtube_service(cfg)
        except Exception as exc:
            print(f"[analytics] YouTube auth skipped: {exc}")

    now = datetime.now(timezone.utc)
    for row in videos:
        # Fast sync for videos published in the last 7 days; older videos every 6 hours
        pub_raw = row.get("published_at")
        last_sync_raw = row.get("last_metrics_sync")
        is_recent = True
        if pub_raw:
            try:
                pub_dt = datetime.fromisoformat(str(pub_raw).replace("Z", "+00:00"))
                is_recent = (now - pub_dt).total_seconds() <= 7 * 86400
            except Exception:
                pass
        if not is_recent and last_sync_raw:
            try:
                sync_dt = datetime.fromisoformat(str(last_sync_raw).replace("Z", "+00:00"))
                if (now - sync_dt).total_seconds() < 6 * 3600:
                    continue
            except Exception:
                pass

        yt_id = row.get("youtube_video_id")
        ig_id = row.get("instagram_media_id")
        total_views = 0
        total_likes = 0
        total_shares = 0
        total_comments = 0

        if youtube and yt_id:
            try:
                yt_stats = _fetch_youtube_stats(youtube, yt_id)
                total_views += yt_stats.get("views", 0)
                total_likes += yt_stats.get("likes", 0)
                total_comments += yt_stats.get("comments", 0)
            except Exception as exc:
                print(f"[analytics] YT stats error for {yt_id}: {exc}")

        if cfg.ig_access_token and ig_id:
            try:
                ig_stats = _fetch_instagram_stats(ig_id, cfg.ig_access_token)
                total_views += ig_stats.get("views", 0)
                total_likes += ig_stats.get("likes", 0)
                total_shares += ig_stats.get("shares", 0)
                total_comments += ig_stats.get("comments", 0)
            except Exception as exc:
                print(f"[analytics] IG stats error for {ig_id}: {exc}")

        final_views = total_views if (youtube or not yt_id) else max(int(row.get("views") or 0), total_views)
        final_likes = total_likes if (youtube or not yt_id) else max(int(row.get("likes") or 0), total_likes)
        final_shares = total_shares if (youtube or not yt_id) else max(int(row.get("shares") or 0), total_shares)
        final_comments = total_comments if (youtube or not yt_id) else max(int(row.get("comments") or 0), total_comments)
        eng_rate = round((final_likes + final_comments + final_shares) / max(final_views, 1), 4)
        db.update_metrics(
            row["game_id"],
            row.get("id"),
            {
                "views": final_views,
                "likes": final_likes,
                "shares": final_shares,
                "comments": final_comments,
                "engagement_rate": eng_rate,
            },
        )

        # Self-Optimizing Title Refresher: <500 views after 12h on published YT Short
        if (
            youtube
            and yt_id
            and str(row.get("status") or "").lower() == "published"
            and not row.get("title_refreshed")
            and final_views < 500
            and row.get("published_at")
        ):
            try:
                pub_dt = datetime.fromisoformat(row["published_at"].replace("Z", "+00:00"))
                age_hours = (now - pub_dt).total_seconds() / 3600.0
                if age_hours >= 12.0:
                    new_title = refresh_title_with_groq(
                        row["title"],
                        row.get("opening_name", "Chess"),
                        cfg.groq_api_key,
                        cfg.openrouter_api_key,
                    )
                    yt_item = youtube.videos().list(part="snippet", id=yt_id).execute()["items"][0]
                    snippet = yt_item["snippet"]
                    snippet["title"] = new_title
                    youtube.videos().update(
                        part="snippet", body={"id": yt_id, "snippet": snippet}
                    ).execute()
                    db.log_title_refresh(
                        row["id"], yt_id, row["title"], new_title, total_views
                    )
                    print(f"[analytics] Refreshed title for {yt_id}: {new_title}")
            except Exception as exc:
                print(f"[analytics] Title refresh failed for {yt_id}: {exc}")
