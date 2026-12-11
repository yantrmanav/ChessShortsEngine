"""Deterministic 3-5 daily upload scheduler with genre-weighted video selection."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from src.config import AppConfig
from src.db_sync import SupabaseSync
from src.metadata_gen import ViralMetadata
from src.state import StateManager
from src.uploader import upload_video


def _pick_weighted_video(
    ready_videos: list[dict[str, Any]],
    genre_weights: dict[str, float],
    used_ids: set[str],
    rng: random.Random,
    preferred_theme: str | None = None,
) -> dict[str, Any] | None:
    pool = [v for v in ready_videos if v["id"] not in used_ids]
    if not pool:
        return None
    if preferred_theme:
        themed_pool = [v for v in pool if v.get("theme") == preferred_theme]
        if themed_pool:
            pool = themed_pool
    # 20% exploration, 80% genre-performance + excitement weighted
    if rng.random() < 0.20 or not genre_weights:
        return pool[0]

    def score_fn(v: dict[str, Any]) -> float:
        g = v.get("video_genre") or "CHAOS_BLUNDER"
        gw = genre_weights.get(g, 1.0)
        exc = float(v.get("excitement_score") or 100)
        return (1.0 + gw) * (1.0 + exc / 500.0)

    return max(pool, key=score_fn)


def ensure_todays_schedule(db: SupabaseSync, auto_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Create today's 3-5 randomized slots (>= 2h apart) if not already in daily_schedule."""
    if not db.enabled:
        return []

    tz_name = str(auto_cfg.get("timezone") or "Asia/Kolkata")
    tz = ZoneInfo(tz_name)
    now_local = datetime.now(tz)
    today_str = now_local.strftime("%Y-%m-%d")

    existing = (
        db.client.table("daily_schedule")
        .select("*")
        .eq("schedule_date", today_str)
        .order("slot_index")
        .execute()
    ).data or []
    min_up = max(1, int(auto_cfg.get("min_daily_uploads") or 4))
    max_up = max(min_up, int(auto_cfg.get("max_daily_uploads") or 4))
    start_hhmm = str(auto_cfg.get("active_window_start") or "08:30")
    end_hhmm = str(auto_cfg.get("active_window_end") or "22:15")

    sh, sm = (int(x) for x in start_hhmm.split(":"))
    eh, em = (int(x) for x in end_hhmm.split(":"))
    start_min = sh * 60 + sm
    end_min = max(start_min + 60, eh * 60 + em)

    rng = random.Random(int(now_local.strftime("%Y%m%d")))
    target_n = rng.randint(min_up, max_up)

    if len(existing) >= target_n:
        return existing

    # High-engagement YT Shorts & IG Reels peak windows (Morning, Lunch, Evening, Prime Night)
    if target_n == 4:
        peak_windows = [
            (8 * 60 + 30, 9 * 60 + 30),    # 08:30 - 09:30 Morning commute
            (12 * 60 + 30, 13 * 60 + 45),  # 12:30 - 13:45 Lunch break
            (17 * 60 + 45, 19 * 60 + 0),   # 17:45 - 19:00 Evening rush
            (20 * 60 + 45, 22 * 60 + 15),  # 20:45 - 22:15 Prime night scroll
        ]
        chosen_mins = [rng.randint(w_start, w_end) for w_start, w_end in peak_windows]
    else:
        window_span = max(target_n * 15, end_min - start_min)
        bucket_size = window_span / target_n
        jitter_max = max(0, int(bucket_size * 0.2))
        chosen_mins = []
        for i in range(target_n):
            center = start_min + int((i + 0.5) * bucket_size)
            jitter = rng.randint(-jitter_max, jitter_max) if jitter_max > 0 else 0
            slot_m = max(start_min, min(end_min, center + jitter))
            chosen_mins.append(slot_m)
        chosen_mins.sort()

    ready_videos = db.get_ready_videos(limit=60)
    genre_weights = db.get_genre_weights()
    used_ids: set[str] = {s["video_id"] for s in existing if s.get("video_id")}
    existing_indices = {int(s["slot_index"]) for s in existing}
    rows_to_insert: list[dict[str, Any]] = []

    for idx, mins in enumerate(chosen_mins):
        slot_index = idx + 1
        if slot_index in existing_indices:
            continue
        slot_local = now_local.replace(hour=mins // 60, minute=mins % 60, second=0, microsecond=0)
        slot_utc = slot_local.astimezone(timezone.utc)
        preferred_theme = "Midnight Indigo" if slot_index % 2 == 1 else "Emerald Obsidian"
        chosen_vid = _pick_weighted_video(
            ready_videos, genre_weights, used_ids, rng, preferred_theme=preferred_theme
        )
        if chosen_vid:
            used_ids.add(chosen_vid["id"])
        rows_to_insert.append(
            {
                "schedule_date": today_str,
                "slot_index": slot_index,
                "scheduled_for": slot_utc.isoformat(),
                "video_id": chosen_vid["id"] if chosen_vid else None,
                "status": "scheduled",
            }
        )

    if rows_to_insert:
        db.client.table("daily_schedule").upsert(
            rows_to_insert, on_conflict="schedule_date,slot_index"
        ).execute()
    return existing + rows_to_insert


def process_due_schedules(
    cfg: AppConfig,
    state: StateManager,
    db: SupabaseSync,
    auto_cfg: dict[str, Any],
) -> int:
    """Publish any due scheduled slots when master_autopilot_enabled is true."""
    if not db.enabled or not auto_cfg.get("master_autopilot_enabled", True):
        return 0

    slots = ensure_todays_schedule(db, auto_cfg)
    now_utc = datetime.now(timezone.utc)
    published_count = 0

    yt_auto = bool(auto_cfg.get("youtube_auto_publish", True))
    ig_auto = bool(auto_cfg.get("instagram_auto_publish", True))

    cfg.youtube_privacy = "public" if yt_auto else "private"
    cfg.enable_instagram_publish = ig_auto

    for slot in slots:
        if slot.get("status") != "scheduled":
            continue
        sched_dt = datetime.fromisoformat(str(slot["scheduled_for"]).replace("Z", "+00:00"))
        if now_utc < sched_dt:
            continue

        video_id = slot.get("video_id")
        if not video_id:
            ready = db.get_ready_videos(limit=1)
            if not ready:
                continue
            video_row = ready[0]
        else:
            res = db.client.table("videos").select("*").eq("id", video_id).limit(1).execute()
            if not res.data:
                continue
            video_row = res.data[0]

        if video_row.get("status") not in {"ready", "Rendered", "Private/Draft"}:
            continue

        game_id = video_row["game_id"]
        mp4_path = cfg.output_path / f"{game_id}.mp4"
        presigned = None
        if video_row.get("b2_key"):
            presigned = db.generate_b2_presigned_url(video_row["b2_key"], expires_in=3600)
        if not mp4_path.exists():
            dl_url = presigned or video_row.get("video_url")
            if dl_url:
                mp4_path.parent.mkdir(parents=True, exist_ok=True)
                r = requests.get(dl_url, timeout=60)
                r.raise_for_status()
                mp4_path.write_bytes(r.content)

        if not mp4_path.exists():
            continue

        meta = ViralMetadata(
            title=video_row.get("title", "Chess Short #Shorts"),
            description=video_row.get("description", ""),
            tags=video_row.get("tags") or [],
            instagram_caption=video_row.get("instagram_caption", ""),
            suggested_audio_mood=video_row.get("suggested_audio_mood", "High-Tempo Phonk"),
            roast_popup=video_row.get("roast_popup", ""),
            voiceover_intro="",
            voiceover_roast="",
            engagement_question=video_row.get("engagement_question", ""),
            source="scheduler",
        )
        up = upload_video(mp4_path, meta, cfg, presigned_url=presigned)
        now_iso = now_utc.isoformat()

        db.client.table("videos").update(
            {
                "youtube_video_id": up.youtube_video_id or video_row.get("youtube_video_id"),
                "instagram_media_id": up.instagram_media_id or video_row.get("instagram_media_id"),
                "facebook_video_id": up.facebook_video_id or video_row.get("facebook_video_id"),
                "status": "published" if (up.youtube_video_id or up.instagram_media_id or up.facebook_video_id) else video_row.get("status"),
                "published_at": now_iso,
                "updated_at": now_iso,
            }
        ).eq("game_id", game_id).execute()
        db.client.table("daily_schedule").update(
            {"status": "published", "video_id": video_row["id"], "published_at": now_iso}
        ).eq("id", slot["id"]).execute()

        if cfg.auto_delete_from_b2_after_publish and video_row.get("b2_key"):
            if db.delete_b2_object(video_row["b2_key"]):
                db.client.table("videos").update({"b2_key": None, "b2_size_bytes": 0}).eq("game_id", game_id).execute()

        state.increment_uploads_today()
        published_count += 1

    return published_count
