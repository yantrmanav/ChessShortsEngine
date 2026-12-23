"""Main CLI & 24/7 worker loop for ChessShortsEngine."""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.analytics_worker import run_analytics_sync
from src.analyzer import GameAnalysis, analyze_game
from src.audio import build_audio_track
from src.config import AppConfig, load_config
from src.db_sync import SupabaseSync
from src.fetcher import (
    AnonymizedGame,
    _build_anonymized_game,
    fetch_all_archive_games,
    fetch_backlog_games,
    fetch_chesscom_latest,
    fetch_gm_fallback_games,
    fetch_lichess_games,
    fetch_live_games,
    load_pgn_file,
)
from src.metadata_gen import generate_metadata
from src.notifier import send_render_notification
from src.renderer import VideoRenderer
from src.scheduler import process_due_schedules, sync_missing_platforms
from src.state import StateManager
from src.uploader import UploadResult, upload_video


def _safe_slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", text).strip("_")
    return slug[:64] or "chess_short"


def process_game(
    game: AnonymizedGame,
    cfg: AppConfig,
    state: StateManager,
    db: SupabaseSync,
    pre_analysis: GameAnalysis | None = None,
    no_upload: bool = False,
    no_notify: bool = False,
    preserve_theme: str | None = None,
) -> Path | None:
    from src.state import THEME_A, THEME_B

    t_start = time.perf_counter()
    stockfish_path = cfg.resolve_stockfish_path()
    cfg.video.target_min_duration = cfg.min_video_seconds
    cfg.video.target_max_duration = min(cfg.video.target_max_duration, cfg.max_video_seconds)
    analysis = pre_analysis or analyze_game(
        game=game,
        engine_cfg=cfg.engine,
        video_cfg=cfg.video,
        stockfish_path=stockfish_path,
        min_eval_swing_to_render=cfg.min_eval_swing_to_render,
    )

    if not analysis.is_exciting:
        print(f"[filter] Skipping dull game {game.game_id} (max_swing={analysis.summary_json['max_eval_swing_cp']}cp)")
        state.mark_processed(game.game_id, {"skipped": True, "reason": "dull"})
        db.update_video_status(game.game_id, "skipped")
        return None

    if state.total_rendered_count == 0 and db.enabled:
        remote_count = db.get_total_rendered_count()
        if remote_count > 0:
            state._data["total_rendered_count"] = remote_count
    if preserve_theme == THEME_A.name:
        theme = THEME_A
    elif preserve_theme == THEME_B.name:
        theme = THEME_B
    else:
        theme = state.next_theme()
    meta = generate_metadata(
        analysis.summary_json,
        groq_api_key=cfg.groq_api_key,
        openrouter_api_key=cfg.openrouter_api_key,
    )
    if cfg.audio.music_style == "mario_beat":
        meta.suggested_audio_mood = "8-Bit Mario Beat"
    print(f"[engine] Rendering {game.game_id} | Theme: {theme.name} | Title: {meta.title}")

    # Broadcast "rendering" status to Supabase so Dashboard UI shows live progress
    db.upsert_video(
        {
            "game_id": game.game_id,
            "pgn_hash": game.pgn_hash,
            "pgn_text": game.pgn_text,
            "platform": game.platform,
            "opening_name": game.opening_name,
            "eco_code": game.eco_code,
            "video_genre": analysis.video_genre,
            "excitement_score": analysis.excitement_score,
            "theme": theme.name,
            "title": meta.title,
            "description": meta.description,
            "tags": meta.tags,
            "instagram_caption": meta.instagram_caption,
            "suggested_audio_mood": meta.suggested_audio_mood,
            "roast_popup": meta.roast_popup,
            "engagement_question": meta.engagement_question,
            "user_won": game.user_won,
            "status": "rendering",
        }
    )

    out_dir = cfg.output_path
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = _safe_slug(game.game_id)
    mp4_path = out_dir / f"{stem}.mp4"
    json_path = out_dir / f"{stem}.json"
    wav_path = out_dir / f"{stem}.tmp.wav"

    try:
        build_audio_track(
            analysis=analysis,
            assets_dir=cfg.assets_dir,
            out_wav_path=wav_path,
            fps=cfg.video.fps,
            enable_voiceover=cfg.enable_voiceover,
            hook_text=meta.voiceover_intro,
            roast_text=meta.voiceover_roast,
            cta_text=meta.cta_overlay,
            enable_4bus_mastering=cfg.audio.enable_4bus_mastering,
            music_style=cfg.audio.music_style,
            bpm=cfg.audio.bpm,
        )
        renderer = VideoRenderer(
            cfg.video,
            cfg.assets_dir,
            theme,
            channel_handle=cfg.channel_handle,
        )
        renderer.render_to_mp4(
            analysis=analysis,
            hook_title=meta.title,
            output_mp4=mp4_path,
            audio_wav_path=wav_path,
            roast_popup=meta.roast_popup,
            flash_hook_text=meta.flash_hook_text,
            cta_overlay=meta.cta_overlay,
        )
    finally:
        wav_path.unlink(missing_ok=True)

    generation_time_sec = round(time.perf_counter() - t_start, 2)

    # Save metadata JSON alongside MP4
    json_payload = {
        "game_id": game.game_id,
        "platform": game.platform,
        "theme": theme.name,
        "generation_time_sec": generation_time_sec,
        "video_duration_sec": round(analysis.total_duration_sec, 2),
        "summary": analysis.summary_json,
        **meta.to_dict(),
    }
    json_path.write_text(json.dumps(json_payload, indent=2), encoding="utf-8")

    # Upload MP4 to Private Backblaze B2 (or Supabase fallback)
    storage_info = db.upload_video_to_storage(mp4_path, game.game_id)
    presigned_url = (
        db.generate_b2_presigned_url(storage_info["b2_key"], expires_in=3600)
        if storage_info.get("b2_key")
        else storage_info.get("video_url")
    )

    # Upload if allowed and within daily quota
    upload_res = UploadResult(status="ready")
    if not no_upload and state.can_upload_today(cfg.max_uploads_per_day):
        upload_res = upload_video(mp4_path, meta, cfg, presigned_url=presigned_url)
        if upload_res.youtube_video_id or upload_res.instagram_media_id:
            state.increment_uploads_today()
            if upload_res.status == "Published":
                upload_res.status = "published"
        else:
            upload_res.status = "ready"

    count = state.increment_rendered()
    state.mark_processed(
        game.game_id,
        {
            "rendered_at": datetime.now(timezone.utc).isoformat(),
            "theme": theme.name,
            "video_index": count,
            "status": upload_res.status,
            "mp4": str(mp4_path),
        },
    )

    db.upsert_video(
        {
            "game_id": game.game_id,
            "pgn_hash": game.pgn_hash,
            "pgn_text": game.pgn_text,
            "platform": game.platform,
            "opening_name": game.opening_name,
            "eco_code": game.eco_code,
            "video_genre": analysis.video_genre,
            "excitement_score": analysis.excitement_score,
            "theme": theme.name,
            "title": meta.title,
            "description": meta.description,
            "tags": meta.tags,
            "instagram_caption": meta.instagram_caption,
            "suggested_audio_mood": meta.suggested_audio_mood,
            "roast_popup": meta.roast_popup,
            "engagement_question": meta.engagement_question,
            "user_won": game.user_won,
            "status": upload_res.status,
            "youtube_video_id": upload_res.youtube_video_id,
            "instagram_media_id": upload_res.instagram_media_id,
            "facebook_video_id": upload_res.facebook_video_id,
            "video_url": storage_info.get("video_url"),
            "b2_key": storage_info.get("b2_key"),
            "b2_size_bytes": storage_info.get("b2_size_bytes", 0),
            "storage_provider": storage_info.get("storage_provider", "b2"),
            "upload_requested": False,
            "generation_time_sec": generation_time_sec,
            "video_duration_sec": round(analysis.total_duration_sec, 2),
            "published_at": datetime.now(timezone.utc).isoformat()
            if upload_res.status in {"Private/Draft", "Published", "published"}
            else None,
        }
    )

    if cfg.notifications.enabled and not no_notify:
        send_render_notification(
            mp4_path, meta.title, meta.suggested_audio_mood, upload_res.status
        )

    print(f"[done] #{count} {mp4_path.name} ({upload_res.status}) in {generation_time_sec}s", flush=True)
    return mp4_path


def run_backlog(
    cfg: AppConfig,
    state: StateManager,
    db: SupabaseSync,
    limit: int,
    no_upload: bool,
    no_notify: bool,
) -> int:
    is_seen = lambda gid: state.is_processed(gid) or db.is_processed(gid)
    games = fetch_backlog_games(
        cfg.lichess_username, cfg.chesscom_username, limit, is_seen
    )
    print(f"[backlog] Found {len(games)} unprocessed games. Scoring excitement with Stockfish...")
    scored: list[tuple[int, AnonymizedGame, GameAnalysis]] = []
    sf_path = cfg.resolve_stockfish_path()

    for g in games:
        try:
            an = analyze_game(g, cfg.engine, cfg.video, sf_path, cfg.min_eval_swing_to_render)
            if an.is_exciting:
                scored.append((an.excitement_score, g, an))
            else:
                state.mark_processed(g.game_id, {"skipped": True, "reason": "dull"})
        except Exception as exc:
            print(f"[backlog] Error analyzing {g.game_id}: {exc}")

    scored.sort(key=lambda item: item[0], reverse=True)
    rendered = 0
    for _, g, an in scored[: cfg.max_uploads_per_day]:
        if process_game(g, cfg, state, db, pre_analysis=an, no_upload=no_upload, no_notify=no_notify):
            rendered += 1
    return rendered


def _process_requested_upload(
    row: dict[str, Any],
    cfg: AppConfig,
    state: StateManager,
    db: SupabaseSync,
    no_notify: bool,
) -> None:
    """Download MP4 from video_url if needed and upload to YouTube/Instagram."""
    import requests as _req
    from src.metadata_gen import ViralMetadata

    game_id = row["game_id"]
    # Clear upload_requested immediately so a transient failure never loops duplicate uploads
    db.upsert_video({"game_id": game_id, "upload_requested": False})

    mp4_path = cfg.output_path / f"{_safe_slug(game_id)}.mp4"
    presigned = None
    if row.get("b2_key"):
        presigned = db.generate_b2_presigned_url(row["b2_key"], expires_in=3600)
    if not mp4_path.exists():
        dl_url = presigned or row.get("video_url")
        if dl_url:
            mp4_path.parent.mkdir(parents=True, exist_ok=True)
            r = _req.get(dl_url, timeout=60)
            r.raise_for_status()
            mp4_path.write_bytes(r.content)

    if not mp4_path.exists():
        raise FileNotFoundError(f"No local MP4 or video_url for {game_id}")

    meta = ViralMetadata(
        title=row.get("title", "Chess Short #Shorts"),
        description=row.get("description", ""),
        tags=row.get("tags") or [],
        instagram_caption=row.get("instagram_caption", ""),
        suggested_audio_mood=row.get("suggested_audio_mood", "High-Tempo Phonk"),
        roast_popup=row.get("roast_popup", ""),
        voiceover_intro="",
        voiceover_roast="",
        engagement_question=row.get("engagement_question", ""),
        source="db",
    )
    upload_res = upload_video(
        mp4_path,
        meta,
        cfg,
        presigned_url=presigned,
        skip_yt=bool(row.get("youtube_video_id")),
        skip_ig=bool(row.get("instagram_media_id")),
        skip_fb=bool(row.get("facebook_video_id")),
    )
    db.upsert_video(
        {
            "game_id": game_id,
            "youtube_video_id": upload_res.youtube_video_id or row.get("youtube_video_id"),
            "instagram_media_id": upload_res.instagram_media_id or row.get("instagram_media_id"),
            "facebook_video_id": upload_res.facebook_video_id or row.get("facebook_video_id"),
            "status": upload_res.status if (upload_res.youtube_video_id or upload_res.instagram_media_id or upload_res.facebook_video_id) else row.get("status", "ready"),
            "upload_requested": False,
            "published_at": datetime.now(timezone.utc).isoformat()
            if (upload_res.youtube_video_id or upload_res.instagram_media_id or upload_res.facebook_video_id)
            else row.get("published_at"),
        }
    )
    if upload_res.youtube_video_id or upload_res.instagram_media_id:
        state.increment_uploads_today()
        if cfg.notifications.enabled and not no_notify:
            send_render_notification(mp4_path, meta.title, meta.suggested_audio_mood, upload_res.status)
    print(f"[upload_queue] Processed {game_id} -> {upload_res.status}", flush=True)


def ingest_archive_to_queue(cfg: AppConfig, db: SupabaseSync, max_lichess: int = 2000, max_chesscom_months: int = 36) -> int:
    """Index up to 4,000+ historical games into Supabase with status='queued'."""
    if not db.enabled:
        return 0
    games = fetch_all_archive_games(
        cfg.lichess_username,
        cfg.chesscom_username,
        max_lichess=max_lichess,
        max_chesscom_months=max_chesscom_months,
    )
    rows = [
        {
            "game_id": g.game_id,
            "pgn_hash": g.pgn_hash,
            "pgn_text": g.pgn_text,
            "platform": g.platform,
            "opening_name": g.opening_name,
            "eco_code": g.eco_code,
            "user_won": g.user_won,
            "title": f"{g.opening_name} ({g.format_pill}) #Shorts"[:55],
            "status": "queued",
        }
        for g in games
    ]
    total_inserted = 0
    for i in range(0, len(rows), 200):
        total_inserted += db.batch_insert_queued_games(rows[i : i + 200])
    print(f"[archive] Indexed {total_inserted} new games into Supabase queue.", flush=True)
    return total_inserted


def run_live_cycle(
    cfg: AppConfig,
    state: StateManager,
    db: SupabaseSync,
    no_upload: bool,
    no_notify: bool,
) -> int:
    db.update_worker_heartbeat("running")
    cycle_started = time.perf_counter()
    try:
        db.recover_stale_rendering(stale_minutes=20)
        remote_settings = db.get_settings()
        auto_cfg = db.get_automation_settings()
        if remote_settings:
            cfg.max_uploads_per_day = int(remote_settings.get("max_uploads_per_day", cfg.max_uploads_per_day))
            cfg.min_eval_swing_to_render = int(remote_settings.get("min_eval_swing_to_render", cfg.min_eval_swing_to_render))
            if remote_settings.get("backlog_requested"):
                db.clear_backlog_request()
                ingest_archive_to_queue(cfg, db)

        # 1. Process any dashboard "Push" requests
        if not no_upload:
            for req_row in db.get_upload_requested_videos():
                try:
                    _process_requested_upload(req_row, cfg, state, db, no_notify)
                except Exception as exc:
                    print(f"[upload_queue] Failed {req_row.get('game_id')}: {exc}")

        # 1b. Backfill at most 1 partially-published video per cycle so IG/YT/FB stay in sync without burst spam
        if not no_upload:
            sync_missing_platforms(cfg, db, auto_cfg, max_per_run=1)
        db.cleanup_published_b2(min_age_hours=0.0)

        # Check Dashboard Pause/Resume Rendering toggle + 9.2 GB B2 free-tier safety guard
        rendering_paused = bool(auto_cfg.get("rendering_paused", False))
        if not rendering_paused and db.enabled and db.get_b2_total_bytes() >= int(9.2 * 1024**3):
            rendering_paused = True
            print("[b2_guard] Backblaze B2 usage >= 9.2 GB / 10 GB; pausing new renders until 30h cleanup frees space.")

        # 2. Check latest live/monthly games first so newly played games appear within minutes
        is_seen = lambda gid: state.is_processed(gid) or db.is_processed(gid)
        games = fetch_live_games(cfg.lichess_username, cfg.chesscom_username, is_seen)
        rendered = 0
        if games:
            state.record_user_game_seen()
            if rendering_paused:
                # Never lose newly played games while paused; queue them safely for Resume
                queued_rows = [
                    {
                        "game_id": g.game_id,
                        "pgn_hash": g.pgn_hash,
                        "pgn_text": g.pgn_text,
                        "platform": g.platform,
                        "opening_name": g.opening_name,
                        "eco_code": g.eco_code,
                        "theme": "Midnight Indigo" if (i % 2 == 0) else "Emerald Obsidian",
                        "title": f"{g.opening_name} ({g.format_pill}) #Shorts"[:55],
                        "description": "#chess #chessshorts #checkmate",
                        "tags": ["chess", "chess shorts", "checkmate"],
                        "instagram_caption": "",
                        "suggested_audio_mood": "High-Tempo Phonk",
                        "roast_popup": "",
                        "engagement_question": "",
                        "user_won": g.user_won,
                        "status": "queued",
                    }
                    for i, g in enumerate(games)
                ]
                db.batch_insert_queued_games(queued_rows)
                print(f"[render_pause] Rendering paused; queued {len(queued_rows)} new live game(s) without rendering.")
            else:
                for g in games:
                    if bool(db.get_automation_settings().get("rendering_paused", False)):
                        rendering_paused = True
                        print("[render_pause] Paused via Dashboard UI; stopping cleanly after active render.")
                        break
                    try:
                        if process_game(g, cfg, state, db, no_upload=True, no_notify=no_notify):
                            rendered += 1
                    except Exception as exc:
                        print(f"[error] Failed {g.game_id}: {exc}")

        # 3. Pull up to render_batch_size queued games from the 4,000+ backlog (330s soft budget)
        batch_size = int(auto_cfg.get("render_batch_size") or cfg.render_batch_size)
        if rendering_paused:
            print("[render_pause] Batch rendering paused via Dashboard UI (already-rendered videos will still publish on schedule).")
        else:
            for q_row in db.get_queued_videos(limit=batch_size):
                if bool(db.get_automation_settings().get("rendering_paused", False)):
                    rendering_paused = True
                    print("[render_pause] Paused via Dashboard UI; completed in-flight video cleanly and stopped queue.")
                    break
                if (time.perf_counter() - cycle_started) > 330.0:
                    print("[batch] Reached 330s soft time budget; remaining queued games stay queued for next run.")
                    break
                gid = q_row["game_id"]
                if not db.claim_video_for_rendering(gid):
                    continue
                pgn_text = q_row.get("pgn_text") or ""
                if not pgn_text:
                    db.update_video_status(gid, "failed")
                    continue
                g_obj = _build_anonymized_game(
                    game_id=gid,
                    platform=q_row.get("platform", "lichess"),
                    pgn_text=pgn_text,
                    user_names=[cfg.lichess_username, cfg.chesscom_username],
                    opening_hint=q_row.get("opening_name", ""),
                )
                if g_obj is None:
                    db.update_video_status(gid, "skipped")
                    continue
                try:
                    if process_game(g_obj, cfg, state, db, no_upload=True, no_notify=no_notify):
                        rendered += 1
                except Exception as exc:
                    print(f"[batch] Failed {gid}: {exc}")
                    db.update_video_status(gid, "failed")

        # 4. Run deterministic 6h peak auto-scheduler
        if not no_upload:
            process_due_schedules(cfg, state, db, auto_cfg)

        # 4b. Background upgrade up to 2 un-uploaded ready videos to Mario-Beat + Flash-Hook v2
        if not rendering_paused and rendered == 0 and (time.perf_counter() - cycle_started) < 200.0:
            upgrade_existing_ready_videos(cfg, state, db, limit=2, no_notify=no_notify)

        # 4c. Delete B2 files immediately once ALL 3 platforms (YT + IG + FB) are confirmed published
        db.cleanup_published_b2(min_age_hours=0.0)

        # 5. GM Fallback Feed if user hasn't played in 24h, queue is empty, and not paused
        if (
            not rendering_paused
            and rendered == 0
            and cfg.enable_gm_fallback
            and state.hours_since_last_user_game() >= 24.0
            and state.can_upload_today(cfg.max_uploads_per_day)
        ):
            try:
                for g in fetch_gm_fallback_games("blitz", limit=3):
                    if not is_seen(g.game_id):
                        if process_game(g, cfg, state, db, no_upload=no_upload, no_notify=no_notify):
                            rendered += 1
                            break
            except Exception as exc:
                print(f"[gm_fallback] Warning: {exc}")

        return rendered
    finally:
        final_paused = bool(db.get_automation_settings().get("rendering_paused", False)) if db.enabled else False
        db.update_worker_heartbeat("paused" if final_paused else "idle")


def run_test_latest(
    cfg: AppConfig,
    state: StateManager,
    db: SupabaseSync,
    no_notify: bool,
) -> Path | None:
    """Fetch recent existing games from Lichess/Chess.com and render 1 test video immediately."""
    candidates: list[AnonymizedGame] = []
    for fn, user in (
        (lambda u: fetch_lichess_games(u, limit=5), cfg.lichess_username),
        (fetch_chesscom_latest, cfg.chesscom_username),
    ):
        if not user:
            continue
        try:
            candidates.extend(fn(user))
        except Exception as exc:
            print(f"[test-latest] Warning fetching {user}: {exc}")

    if not candidates and cfg.enable_gm_fallback:
        candidates.extend(fetch_gm_fallback_games("blitz", limit=3))

    if not candidates:
        print("[test-latest] No games found.")
        return None

    sf_path = cfg.resolve_stockfish_path()
    best_game: AnonymizedGame | None = None
    best_analysis: GameAnalysis | None = None
    best_score = -1

    for g in candidates:
        try:
            an = analyze_game(g, cfg.engine, cfg.video, sf_path, cfg.min_eval_swing_to_render)
            if an.excitement_score > best_score:
                best_score = an.excitement_score
                best_game = g
                best_analysis = an
            if an.is_exciting:
                break
        except Exception as exc:
            print(f"[test-latest] Error analyzing {g.game_id}: {exc}")

    if best_game is None or best_analysis is None:
        return None

    best_analysis.is_exciting = True  # Always render the selected test game
    return process_game(
        best_game,
        cfg,
        state,
        db,
        pre_analysis=best_analysis,
        no_upload=True,
        no_notify=no_notify,
    )


def upgrade_existing_ready_videos(
    cfg: AppConfig,
    state: StateManager,
    db: SupabaseSync,
    limit: int = 10,
    no_notify: bool = True,
) -> int:
    """Re-render upcoming unposted ready videos in-place with Mario-Beat + Flash-Hook v2 hooks."""
    if not db.enabled:
        return 0

    rows = (
        db.client.table("videos")
        .select("*")
        .in_("status", ["ready", "Rendered"])
        .is_("youtube_video_id", "null")
        .is_("instagram_media_id", "null")
        .is_("facebook_video_id", "null")
        .neq("suggested_audio_mood", "8-Bit Mario Beat")
        .order("excitement_score", desc=True)
        .limit(limit)
        .execute()
    ).data or []

    upgraded = 0
    for row in rows:
        gid = row["game_id"]
        pgn_text = row.get("pgn_text") or ""
        if not pgn_text:
            continue
        g_obj = _build_anonymized_game(
            game_id=gid,
            platform=row.get("platform", "lichess"),
            pgn_text=pgn_text,
            user_names=[cfg.lichess_username, cfg.chesscom_username],
            opening_hint=row.get("opening_name", ""),
        )
        if g_obj is None:
            continue
        try:
            old_filter = cfg.min_eval_swing_to_render
            cfg.min_eval_swing_to_render = 0
            res = process_game(
                g_obj,
                cfg,
                state,
                db,
                no_upload=True,
                no_notify=no_notify,
                preserve_theme=row.get("theme"),
            )
            cfg.min_eval_swing_to_render = old_filter
            if res:
                db.client.table("videos").update({"suggested_audio_mood": "8-Bit Mario Beat"}).eq("game_id", gid).execute()
                upgraded += 1
        except Exception as exc:
            print(f"[upgrade-v2] Failed {gid}: {exc}")
    if upgraded:
        print(f"[upgrade-v2] Upgraded {upgraded} upcoming unposted video(s) to Mario-Beat v2.")
    return upgraded


def main() -> None:
    parser = argparse.ArgumentParser(description="ChessShortsEngine 24/7 Worker")
    parser.add_argument("--config", type=str, default=None)
    parser.add_argument("--mode", choices=["live", "backlog", "ingest-all", "upgrade-ready"], default="live")
    parser.add_argument("--limit", type=int, default=100, help="Max games for backlog/upgrade-ready mode")
    parser.add_argument("--once", action="store_true", help="Run a single cycle and exit")
    parser.add_argument("--test-latest", action="store_true", help="Render 1 test video from existing games immediately")
    parser.add_argument("--pgn", type=str, default=None, help="Render a local PGN file")
    parser.add_argument("--no-upload", action="store_true", help="Skip YouTube/Instagram uploads")
    parser.add_argument("--no-notify", action="store_true", help="Skip desktop notifications")
    args = parser.parse_args()

    cfg = load_config(args.config)
    state = StateManager(cfg.state_path)
    db = SupabaseSync(cfg)

    if args.test_latest:
        run_test_latest(cfg, state, db, args.no_notify)
        return

    if args.pgn:
        g = load_pgn_file(args.pgn, cfg.lichess_username, cfg.chesscom_username)
        process_game(g, cfg, state, db, no_upload=args.no_upload, no_notify=args.no_notify)
        return

    if args.mode == "ingest-all":
        ingest_archive_to_queue(cfg, db)
        return

    if args.mode == "upgrade-ready":
        upgrade_existing_ready_videos(cfg, state, db, limit=args.limit, no_notify=args.no_notify)
        return

    if args.mode == "backlog":
        run_backlog(cfg, state, db, args.limit, args.no_upload, args.no_notify)
        return

    if args.once:
        run_live_cycle(cfg, state, db, args.no_upload, args.no_notify)
        run_analytics_sync(cfg, db)
        return

    print(f"[worker] Live mode active ({cfg.lichess_username} / {cfg.chesscom_username}), polling every {cfg.poll_interval_seconds}s")
    last_analytics = 0.0
    while True:
        run_live_cycle(cfg, state, db, args.no_upload, args.no_notify)
        now = time.time()
        if now - last_analytics >= 6 * 3600:
            run_analytics_sync(cfg, db)
            last_analytics = now
        time.sleep(max(15, cfg.poll_interval_seconds))


if __name__ == "__main__":
    main()
