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
from src.uploader import upload_to_facebook, upload_to_youtube, upload_video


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

    # 6-hour spaced peak engagement windows (03:00 US/EU prime, 09:00 Morning, 15:00 Afternoon, 21:00 Night)
    if target_n == 4:
        peak_windows = [
            (3 * 60, 3 * 60),
            (9 * 60, 9 * 60),
            (15 * 60, 15 * 60),
            (21 * 60, 21 * 60),
        ]
        chosen_mins = [w_start for w_start, _ in peak_windows]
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


def _fetch_all_schedule_rows(db: SupabaseSync) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        batch = (
            db.client.table("daily_schedule")
            .select("id,schedule_date,slot_index,scheduled_for,video_id,status")
            .order("scheduled_for", desc=True)
            .range(offset, offset + 999)
            .execute()
        ).data or []
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < 1000:
            break
        offset += 1000
    return rows


def schedule_all_ready_videos(
    db: SupabaseSync,
    auto_cfg: dict[str, Any],
    reset_pending: bool = False,
    first_slot_local: datetime | None = None,
) -> int:
    """Schedule ALL unscheduled ready videos at 6-hour peak slots, alternating Blue/Green themes."""
    if not db.enabled:
        return 0

    tz_name = str(auto_cfg.get("timezone") or "Asia/Kolkata")
    tz = ZoneInfo(tz_name)
    now_local = datetime.now(tz)

    if reset_pending:
        db.client.table("daily_schedule").delete().eq("status", "scheduled").execute()

    ready_videos = db.get_ready_videos(limit=5000)
    if not ready_videos:
        return 0

    sched_rows = _fetch_all_schedule_rows(db)
    already_scheduled_ids = {r["video_id"] for r in sched_rows if r.get("video_id")}
    used_keys: set[tuple[str, int]] = {
        (str(r["schedule_date"]), int(r["slot_index"])) for r in sched_rows
    }
    unscheduled = [v for v in ready_videos if v["id"] not in already_scheduled_ids]
    if not unscheduled:
        return 0

    # Peak 6-hour global engagement windows (03:00 US/EU prime, 09:00 Morning, 15:00 Afternoon, 21:00 Night IST)
    peak_hours = (3, 9, 15, 21)
    if first_slot_local is not None:
        cursor = first_slot_local.astimezone(tz)
    elif sched_rows:
        last_dt = datetime.fromisoformat(str(sched_rows[0]["scheduled_for"]).replace("Z", "+00:00")).astimezone(tz)
        cursor = max(now_local + timedelta(minutes=2), last_dt + timedelta(hours=6))
        aligned_hour = next((h for h in peak_hours if h >= cursor.hour and (h > cursor.hour or cursor.minute == 0)), None)
        if aligned_hour is None:
            cursor = (cursor + timedelta(days=1)).replace(hour=3, minute=0, second=0, microsecond=0)
        else:
            cursor = cursor.replace(hour=aligned_hour, minute=0, second=0, microsecond=0)
    else:
        cursor = now_local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        aligned_hour = next((h for h in peak_hours if h >= cursor.hour), None)
        if aligned_hour is None:
            cursor = (cursor + timedelta(days=1)).replace(hour=3, minute=0, second=0, microsecond=0)
        else:
            cursor = cursor.replace(hour=aligned_hour, minute=0, second=0, microsecond=0)

    # Start alternating opposite to last published video (Midnight Indigo -> Emerald Obsidian first)
    blues = [v for v in unscheduled if v.get("theme") == "Midnight Indigo"]
    greens = [v for v in unscheduled if v.get("theme") != "Midnight Indigo"]
    want_blue = False
    ordered: list[dict[str, Any]] = []
    while blues or greens:
        if want_blue and blues:
            ordered.append(blues.pop(0))
        elif not want_blue and greens:
            ordered.append(greens.pop(0))
        elif blues:
            ordered.append(blues.pop(0))
        elif greens:
            ordered.append(greens.pop(0))
        want_blue = not want_blue

    to_insert: list[dict[str, Any]] = []
    for vid in ordered:
        d_str = cursor.strftime("%Y-%m-%d")
        slot_index = peak_hours.index(cursor.hour) + 1 if cursor.hour in peak_hours else ((cursor.hour // 6) + 1)
        while (d_str, slot_index) in used_keys:
            slot_index += 1
        used_keys.add((d_str, slot_index))
        to_insert.append(
            {
                "schedule_date": d_str,
                "slot_index": slot_index,
                "scheduled_for": cursor.astimezone(timezone.utc).isoformat(),
                "video_id": vid["id"],
                "status": "scheduled",
            }
        )
        cursor = cursor + timedelta(hours=6)

    for i in range(0, len(to_insert), 200):
        db.client.table("daily_schedule").upsert(
            to_insert[i : i + 200], on_conflict="schedule_date,slot_index"
        ).execute()
    return len(to_insert)


def _prepare_mp4_and_meta(
    cfg: AppConfig,
    db: SupabaseSync,
    video_row: dict[str, Any],
) -> tuple[Path | None, str | None, ViralMetadata]:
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
    return (mp4_path if mp4_path.exists() else None), presigned, meta


def pre_schedule_yt_fb_horizon(
    cfg: AppConfig,
    db: SupabaseSync,
    auto_cfg: dict[str, Any],
    max_per_run: int = 4,
) -> int:
    """Pre-upload next upcoming slots to YouTube (publishAt) and Facebook Page (scheduled_publish_time)."""
    if not db.enabled:
        return 0
    yt_auto = bool(auto_cfg.get("youtube_auto_publish", True))
    if not yt_auto:
        return 0

    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc + timedelta(minutes=12)
    upcoming = (
        db.client.table("daily_schedule")
        .select("id,scheduled_for,video_id")
        .eq("status", "scheduled")
        .gt("scheduled_for", cutoff_utc.isoformat())
        .order("scheduled_for", desc=False)
        .limit(12)
        .execute()
    ).data or []

    scheduled_count = 0
    for slot in upcoming:
        if scheduled_count >= max_per_run:
            break
        vid_uuid = slot.get("video_id")
        if not vid_uuid:
            continue
        res = db.client.table("videos").select("*").eq("id", vid_uuid).limit(1).execute()
        if not res.data:
            continue
        video_row = res.data[0]
        if video_row.get("status") not in {"ready", "Rendered", "Private/Draft"}:
            continue
        need_yt = bool(cfg.enable_youtube_upload and not video_row.get("youtube_video_id"))
        need_fb = bool(cfg.enable_facebook_upload and not video_row.get("facebook_video_id"))
        if not need_yt and not need_fb:
            continue

        sched_dt = datetime.fromisoformat(str(slot["scheduled_for"]).replace("Z", "+00:00"))
        sched_iso = sched_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        sched_unix = int(sched_dt.timestamp())

        mp4_path, presigned, meta = _prepare_mp4_and_meta(cfg, db, video_row)
        if not mp4_path:
            continue

        updates: dict[str, Any] = {}
        if need_yt:
            try:
                yt_id = upload_to_youtube(mp4_path, meta, cfg, publish_at=sched_iso)
                if yt_id:
                    updates["youtube_video_id"] = yt_id
                    print(f"[pre_schedule] YT scheduled {video_row['game_id']} -> {yt_id} at {sched_iso}")
            except Exception as exc:
                print(f"[pre_schedule] YT failed for {video_row['game_id']}: {exc}")
                cfg.enable_youtube_upload = False
                # Do not pre-schedule FB alone when YT is unavailable; keep all 3 platforms aligned
                break

        if need_fb and (not need_yt or updates.get("youtube_video_id")):
            try:
                fb_id = upload_to_facebook(mp4_path, meta, cfg, presigned_url=presigned, scheduled_publish_time=sched_unix)
                if fb_id:
                    updates["facebook_video_id"] = fb_id
                    print(f"[pre_schedule] FB scheduled {video_row['game_id']} -> {fb_id} at {sched_iso}")
            except Exception as exc:
                print(f"[pre_schedule] FB failed for {video_row['game_id']}: {exc}")

        if updates:
            updates["updated_at"] = datetime.now(timezone.utc).isoformat()
            db.client.table("videos").update(updates).eq("game_id", video_row["game_id"]).execute()
            scheduled_count += 1

    return scheduled_count


def sync_missing_platforms(
    cfg: AppConfig,
    db: SupabaseSync,
    auto_cfg: dict[str, Any],
    max_per_run: int = 1,
) -> int:
    """Backfill missing YT/IG/FB uploads on published videos so all 3 platforms have every video."""
    if not db.enabled:
        return 0

    rows = db.get_partially_published_with_b2(limit=max_per_run * 2)
    if not rows:
        return 0

    yt_auto = bool(auto_cfg.get("youtube_auto_publish", True))
    ig_auto = bool(auto_cfg.get("instagram_auto_publish", True))
    cfg.youtube_privacy = "public" if yt_auto else "private"
    cfg.enable_instagram_publish = ig_auto

    synced = 0
    for row in rows:
        if synced >= max_per_run:
            break
        has_yt = bool(row.get("youtube_video_id"))
        has_ig = bool(row.get("instagram_media_id"))
        has_fb = bool(row.get("facebook_video_id"))
        if has_yt and has_ig and has_fb:
            continue

        mp4_path, presigned, meta = _prepare_mp4_and_meta(cfg, db, row)
        if not mp4_path:
            continue

        tried_yt = not has_yt and cfg.enable_youtube_upload
        up = upload_video(
            mp4_path,
            meta,
            cfg,
            presigned_url=presigned,
            skip_yt=has_yt or not cfg.enable_youtube_upload,
            skip_ig=has_ig or not cfg.enable_instagram_upload,
            skip_fb=has_fb or not cfg.enable_facebook_upload,
        )
        if tried_yt and not up.youtube_video_id:
            # YouTube upload failed (likely daily limit/quota); avoid retrying YT in remaining rows this run
            cfg.enable_youtube_upload = False
        updates: dict[str, Any] = {}
        if up.youtube_video_id:
            updates["youtube_video_id"] = up.youtube_video_id
        if up.instagram_media_id:
            updates["instagram_media_id"] = up.instagram_media_id
        if up.facebook_video_id:
            updates["facebook_video_id"] = up.facebook_video_id
        if updates:
            updates["updated_at"] = datetime.now(timezone.utc).isoformat()
            db.client.table("videos").update(updates).eq("game_id", row["game_id"]).execute()
            synced += 1
            print(f"[sync_platforms] Backfilled {row['game_id']}: {list(updates.keys())}")

    if synced > 0:
        db.cleanup_published_b2(min_age_hours=0.0)
    return synced


def process_due_schedules(
    cfg: AppConfig,
    state: StateManager,
    db: SupabaseSync,
    auto_cfg: dict[str, Any],
) -> int:
    """Publish strictly 1 due slot per 6h peak window (with 4h anti-burst cooldown and 12h catch-up)."""
    if not db.enabled or not auto_cfg.get("master_autopilot_enabled", True):
        return 0

    now_utc = datetime.now(timezone.utc)
    catchup_cutoff = (now_utc - timedelta(hours=12)).isoformat()

    # Handle slots older than 12h without abandoning IG/B2:
    # - If already posted natively on YT/FB, mark published so sync_missing_platforms backfills IG
    # - If never uploaded anywhere, reset its video to ready & let schedule_all_ready_videos re-slot it
    try:
        old_due = (
            db.client.table("daily_schedule")
            .select("id,video_id,scheduled_for")
            .eq("status", "scheduled")
            .lt("scheduled_for", catchup_cutoff)
            .execute()
        ).data or []
        for s_row in old_due:
            v_id = s_row.get("video_id")
            v_data = None
            if v_id:
                vres = db.client.table("videos").select("id,youtube_video_id,instagram_media_id,facebook_video_id,status").eq("id", v_id).limit(1).execute()
                v_data = vres.data[0] if vres.data else None
            if v_data and (v_data.get("youtube_video_id") or v_data.get("facebook_video_id") or v_data.get("instagram_media_id")):
                db.client.table("daily_schedule").update(
                    {"status": "published", "published_at": s_row["scheduled_for"]}
                ).eq("id", s_row["id"]).execute()
                if str(v_data.get("status") or "").lower() != "published":
                    db.client.table("videos").update(
                        {"status": "published", "published_at": s_row["scheduled_for"], "updated_at": now_utc.isoformat()}
                    ).eq("id", v_data["id"]).execute()
            else:
                db.client.table("daily_schedule").delete().eq("id", s_row["id"]).execute()
    except Exception as exc:
        print(f"[scheduler] Old slot reconciliation warning: {exc}")

    schedule_all_ready_videos(db, auto_cfg)

    # Anti-burst cooldown: never publish two scheduled slots within 2.5 hours of each other (supports 3h intervals)
    try:
        last_pub = (
            db.client.table("daily_schedule")
            .select("published_at")
            .eq("status", "published")
            .not_.is_("published_at", "null")
            .order("published_at", desc=True)
            .limit(1)
            .execute()
        ).data or []
        if last_pub:
            last_dt = datetime.fromisoformat(str(last_pub[0]["published_at"]).replace("Z", "+00:00"))
            if (now_utc - last_dt).total_seconds() < 2.5 * 3600:
                print(f"[scheduler] Cooldown active ({last_dt.isoformat()}); skipping immediate publish.")
                pre_schedule_yt_fb_horizon(cfg, db, auto_cfg, max_per_run=4)
                return 0
    except Exception:
        pass

    slots = (
        db.client.table("daily_schedule")
        .select("*")
        .eq("status", "scheduled")
        .gte("scheduled_for", catchup_cutoff)
        .lte("scheduled_for", now_utc.isoformat())
        .order("scheduled_for", desc=False)
        .limit(1)
        .execute()
    ).data or []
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
        mp4_path, presigned, meta = _prepare_mp4_and_meta(cfg, db, video_row)
        if not mp4_path:
            continue

        up = upload_video(
            mp4_path,
            meta,
            cfg,
            presigned_url=presigned,
            skip_yt=bool(video_row.get("youtube_video_id")),
            skip_ig=bool(video_row.get("instagram_media_id")),
            skip_fb=bool(video_row.get("facebook_video_id")),
        )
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

        state.increment_uploads_today()
        published_count += 1

    pre_schedule_yt_fb_horizon(cfg, db, auto_cfg, max_per_run=4)
    return published_count
