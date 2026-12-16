"""Supabase & Backblaze B2 (ca-east-006) sync client for ChessShortsEngine."""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import AppConfig


def _get_b2_config() -> tuple[str, str, str, str, str]:
    endpoint = os.getenv("B2_ENDPOINT_URL", "").strip()
    region = os.getenv("B2_REGION", "").strip()
    if not region and endpoint:
        m = re.search(r"s3\.([a-z0-9-]+)\.backblazeb2\.com", endpoint)
        if m:
            region = m.group(1)
    region = region or "ca-east-006"
    key_id = os.getenv("B2_KEY_ID", "").strip()
    app_key = (os.getenv("B2_APPLICATION_KEY", "") or os.getenv("B2_BUCKET_KEY", "")).strip()
    bucket = os.getenv("B2_BUCKET_NAME", "").strip()
    return endpoint, region, key_id, app_key, bucket


def _make_b2_client() -> tuple[Any, str] | tuple[None, str]:
    endpoint, region, key_id, app_key, bucket = _get_b2_config()
    if not (endpoint and key_id and app_key and bucket):
        return None, ""
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=key_id,
        aws_secret_access_key=app_key,
        config=Config(signature_version="s3v4"),
    )
    return client, bucket


class SupabaseSync:
    """Handles Supabase DB sync + Private Backblaze B2 video storage."""

    def __init__(self, cfg: AppConfig) -> None:
        self.client: Any = None
        if cfg.supabase_url and cfg.supabase_service_role_key:
            try:
                from supabase import create_client

                self.client = create_client(cfg.supabase_url, cfg.supabase_service_role_key)
            except Exception as exc:
                print(f"[db_sync] Supabase init skipped: {exc}")

    @property
    def enabled(self) -> bool:
        return self.client is not None

    def is_processed(self, game_id: str) -> bool:
        if not self.client:
            return False
        try:
            res = (
                self.client.table("videos")
                .select("id,status")
                .eq("game_id", game_id)
                .limit(1)
                .execute()
            )
            if not res.data:
                return False
            return res.data[0].get("status") != "queued"
        except Exception:
            return False

    def get_total_rendered_count(self) -> int:
        if not self.client:
            return 0
        try:
            res = (
                self.client.table("videos")
                .select("id", count="exact")
                .neq("status", "queued")
                .execute()
            )
            return int(res.count or 0)
        except Exception:
            return 0

    def upload_video_to_storage(self, mp4_path: Path, game_id: str) -> dict[str, Any]:
        """Upload MP4 to private Backblaze B2 (videos/<game_id>.mp4), falling back to Supabase Storage."""
        p = Path(mp4_path)
        size_bytes = p.stat().st_size if p.exists() else 0
        b2_client, bucket = _make_b2_client()
        if b2_client and bucket:
            b2_key = f"videos/{game_id}.mp4"
            try:
                b2_client.upload_file(
                    str(p),
                    bucket,
                    b2_key,
                    ExtraArgs={"ContentType": "video/mp4"},
                )
                return {
                    "b2_key": b2_key,
                    "b2_size_bytes": size_bytes,
                    "storage_provider": "b2",
                    "video_url": None,
                }
            except Exception as exc:
                print(f"[db_sync] B2 upload failed ({exc}); falling back to Supabase Storage.")

        if not self.client:
            return {"b2_key": None, "b2_size_bytes": size_bytes, "storage_provider": "local", "video_url": None}
        try:
            remote_name = p.name
            with open(p, "rb") as f:
                self.client.storage.from_("chess-videos").upload(
                    remote_name,
                    f,
                    file_options={"content-type": "video/mp4", "upsert": "true"},
                )
            url = self.client.storage.from_("chess-videos").get_public_url(remote_name)
            return {
                "b2_key": None,
                "b2_size_bytes": size_bytes,
                "storage_provider": "supabase",
                "video_url": url,
            }
        except Exception as exc:
            print(f"[db_sync] Supabase storage upload failed: {exc}")
            return {"b2_key": None, "b2_size_bytes": size_bytes, "storage_provider": "local", "video_url": None}

    @staticmethod
    def generate_b2_presigned_url(b2_key: str, expires_in: int = 3600) -> str | None:
        b2_client, bucket = _make_b2_client()
        if not b2_client or not bucket or not b2_key:
            return None
        try:
            return b2_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": b2_key},
                ExpiresIn=expires_in,
            )
        except Exception as exc:
            print(f"[db_sync] B2 presign failed: {exc}")
            return None

    @staticmethod
    def delete_b2_object(b2_key: str) -> bool:
        b2_client, bucket = _make_b2_client()
        if not b2_client or not bucket or not b2_key:
            return False
        try:
            b2_client.delete_object(Bucket=bucket, Key=b2_key)
            return True
        except Exception as exc:
            print(f"[db_sync] B2 delete failed: {exc}")
            return False

    def cleanup_published_b2(self, min_age_hours: float = 0.0) -> int:
        """Delete B2 files strictly ONLY when published to ALL 3 platforms (YT+IG+FB)."""
        if not self.client:
            return 0
        from datetime import timedelta

        cutoff_iso = (datetime.now(timezone.utc) - timedelta(hours=max(0.0, min_age_hours))).isoformat()
        deleted = 0
        offset = 0
        while True:
            try:
                q = (
                    self.client.table("videos")
                    .select("id,game_id,b2_key,youtube_video_id,instagram_media_id,facebook_video_id,published_at,status")
                    .in_("status", ["published", "Published"])
                    .not_.is_("b2_key", "null")
                    .not_.is_("youtube_video_id", "null")
                    .not_.is_("instagram_media_id", "null")
                    .not_.is_("facebook_video_id", "null")
                )
                if min_age_hours > 0:
                    q = q.lte("published_at", cutoff_iso)
                res = q.range(offset, offset + 499).execute()
            except Exception as exc:
                print(f"[cleanup_b2] Query failed: {exc}")
                break

            rows = res.data or []
            if not rows:
                break
            for row in rows:
                b2_key = str(row.get("b2_key") or "").strip()
                yt_id = str(row.get("youtube_video_id") or "").strip()
                ig_id = str(row.get("instagram_media_id") or "").strip()
                fb_id = str(row.get("facebook_video_id") or "").strip()
                if not (b2_key and yt_id and ig_id and fb_id):
                    continue
                if self.delete_b2_object(b2_key):
                    try:
                        self.client.table("videos").update(
                            {
                                "b2_key": None,
                                "b2_size_bytes": 0,
                                "storage_provider": "pruned",
                                "updated_at": datetime.now(timezone.utc).isoformat(),
                            }
                        ).eq("id", row["id"]).execute()
                        deleted += 1
                    except Exception:
                        pass
            if len(rows) < 500:
                break
            offset += 500
        if deleted:
            print(f"[cleanup_b2] Deleted {deleted} B2 video(s) confirmed across YT+IG+FB.")
        return deleted

    def get_partially_published_with_b2(self, limit: int = 20) -> list[dict[str, Any]]:
        """Find published rows that still have a B2 MP4 and are missing YT, IG, or FB."""
        if not self.client:
            return []
        try:
            res = (
                self.client.table("videos")
                .select("*")
                .in_("status", ["published", "Published"])
                .not_.is_("b2_key", "null")
                .or_("youtube_video_id.is.null,instagram_media_id.is.null,facebook_video_id.is.null")
                .order("published_at", desc=True)
                .limit(limit)
                .execute()
            )
            return res.data or []
        except Exception as exc:
            print(f"[db_sync] get_partially_published_with_b2 failed: {exc}")
            return []

    def get_b2_total_bytes(self) -> int:
        if not self.client:
            return 0
        total = 0
        offset = 0
        while True:
            try:
                res = (
                    self.client.table("videos")
                    .select("b2_size_bytes")
                    .not_.is_("b2_key", "null")
                    .range(offset, offset + 999)
                    .execute()
                )
            except Exception:
                break
            rows = res.data or []
            if not rows:
                break
            total += sum(int(r.get("b2_size_bytes") or 0) for r in rows)
            if len(rows) < 1000:
                break
            offset += 1000
        return total

    def batch_insert_queued_games(self, rows: list[dict[str, Any]]) -> int:
        if not self.client or not rows:
            return 0
        try:
            # Upsert with ignore_duplicates so existing rendered/ready/published rows are untouched
            res = (
                self.client.table("videos")
                .upsert(rows, on_conflict="game_id", ignore_duplicates=True)
                .execute()
            )
            return len(res.data or [])
        except Exception as exc:
            print(f"[db_sync] batch_insert_queued_games failed: {exc}")
            return 0

    def get_queued_videos(self, limit: int = 5) -> list[dict[str, Any]]:
        if not self.client:
            return []
        try:
            res = (
                self.client.table("videos")
                .select("*")
                .eq("status", "queued")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return res.data or []
        except Exception as exc:
            print(f"[db_sync] get_queued_videos failed: {exc}")
            return []

    def claim_video_for_rendering(self, game_id: str) -> bool:
        """Atomically transition queued -> rendering to prevent overlapping worker collisions."""
        if not self.client:
            return True
        try:
            res = (
                self.client.table("videos")
                .update({"status": "rendering", "updated_at": datetime.now(timezone.utc).isoformat()})
                .eq("game_id", game_id)
                .eq("status", "queued")
                .execute()
            )
            return bool(res.data)
        except Exception:
            return False

    def recover_stale_rendering(self, stale_minutes: int = 20) -> int:
        """Reset rows stuck in 'rendering' (e.g. after timeout/crash) back to 'queued'."""
        if not self.client:
            return 0
        try:
            from datetime import timedelta

            cutoff = (datetime.now(timezone.utc) - timedelta(minutes=stale_minutes)).isoformat()
            res = (
                self.client.table("videos")
                .update({"status": "queued", "updated_at": datetime.now(timezone.utc).isoformat()})
                .eq("status", "rendering")
                .lt("updated_at", cutoff)
                .execute()
            )
            count = len(res.data or [])
            if count:
                print(f"[db_sync] Recovered {count} stale 'rendering' rows -> 'queued'.")
            return count
        except Exception as exc:
            print(f"[db_sync] recover_stale_rendering failed: {exc}")
            return 0

    def get_ready_videos(self, limit: int = 5000) -> list[dict[str, Any]]:
        if not self.client:
            return []
        try:
            out: list[dict[str, Any]] = []
            page_size = 1000
            offset = 0
            while offset < limit:
                batch = min(page_size, limit - offset)
                res = (
                    self.client.table("videos")
                    .select("*")
                    .in_("status", ["ready", "Rendered"])
                    .order("excitement_score", desc=True)
                    .range(offset, offset + batch - 1)
                    .execute()
                )
                rows = res.data or []
                if not rows:
                    break
                out.extend(rows)
                if len(rows) < batch:
                    break
                offset += batch
            return out
        except Exception:
            return []

    def get_genre_weights(self) -> dict[str, float]:
        """Compute average views per genre so scheduler boosts top-performing genres."""
        if not self.client:
            return {}
        try:
            res = (
                self.client.table("videos")
                .select("video_genre,views,engagement_rate")
                .eq("status", "published")
                .execute()
            )
            totals: dict[str, list[float]] = {}
            for row in res.data or []:
                g = row.get("video_genre") or "CHAOS_BLUNDER"
                score = float(row.get("views") or 0) * (1.0 + float(row.get("engagement_rate") or 0))
                totals.setdefault(g, []).append(score)
            return {g: (sum(vals) / len(vals)) for g, vals in totals.items() if vals}
        except Exception:
            return {}

    def upsert_video(self, payload: dict[str, Any]) -> None:
        if not self.client:
            return
        try:
            gid = str(payload.get("game_id") or "")
            if not payload.get("platform") and gid:
                payload["platform"] = "lichess" if gid.startswith("lichess_") else "chesscom"
            payload["updated_at"] = datetime.now(timezone.utc).isoformat()
            if gid and "title" not in payload:
                self.client.table("videos").update(payload).eq("game_id", gid).execute()
                return
            self.client.table("videos").upsert(payload, on_conflict="game_id").execute()
        except Exception as exc:
            print(f"[db_sync] upsert_video failed: {exc}")

    def update_video_status(self, game_id: str, status: str) -> None:
        if not self.client:
            return
        try:
            self.client.table("videos").update(
                {"status": status, "updated_at": datetime.now(timezone.utc).isoformat()}
            ).eq("game_id", game_id).execute()
        except Exception as exc:
            print(f"[db_sync] update_video_status failed: {exc}")

    def get_settings(self) -> dict[str, Any]:
        if not self.client:
            return {}
        try:
            res = self.client.table("settings").select("*").eq("id", 1).limit(1).execute()
            return res.data[0] if res.data else {}
        except Exception:
            return {}

    def get_automation_settings(self) -> dict[str, Any]:
        if not self.client:
            return {}
        try:
            res = self.client.table("automation_settings").select("*").eq("id", 1).limit(1).execute()
            return res.data[0] if res.data else {}
        except Exception:
            return {}

    def update_worker_heartbeat(self, status_text: str) -> None:
        if not self.client:
            return
        try:
            self.client.table("automation_settings").update(
                {
                    "last_worker_heartbeat": datetime.now(timezone.utc).isoformat(),
                    "last_worker_status": status_text,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            ).eq("id", 1).execute()
        except Exception:
            pass

    def clear_backlog_request(self) -> None:
        if not self.client:
            return
        try:
            self.client.table("settings").update(
                {"backlog_requested": False, "updated_at": datetime.now(timezone.utc).isoformat()}
            ).eq("id", 1).execute()
        except Exception:
            pass

    def get_upload_requested_videos(self) -> list[dict[str, Any]]:
        if not self.client:
            return []
        try:
            res = self.client.table("videos").select("*").eq("upload_requested", True).execute()
            return res.data or []
        except Exception:
            return []

    def list_uploaded_videos(self) -> list[dict[str, Any]]:
        if not self.client:
            return []
        try:
            res = (
                self.client.table("videos")
                .select("*")
                .in_("status", ["Private/Draft", "Published", "published"])
                .execute()
            )
            return res.data or []
        except Exception:
            return []

    def update_metrics(self, game_id: str, video_uuid: str | None, metrics: dict[str, Any]) -> None:
        if not self.client:
            return
        try:
            now_iso = datetime.now(timezone.utc).isoformat()
            metrics["updated_at"] = now_iso
            metrics["last_metrics_sync"] = now_iso
            self.client.table("videos").update(metrics).eq("game_id", game_id).execute()
            if video_uuid:
                self.client.table("video_metrics_history").insert(
                    {
                        "video_id": video_uuid,
                        "views": metrics.get("views", 0),
                        "likes": metrics.get("likes", 0),
                        "comments": metrics.get("comments", 0),
                        "shares": metrics.get("shares", 0),
                        "engagement_rate": metrics.get("engagement_rate", 0.0),
                    }
                ).execute()
        except Exception as exc:
            print(f"[db_sync] update_metrics failed: {exc}")

    def log_title_refresh(
        self,
        video_uuid: str,
        youtube_video_id: str,
        old_title: str,
        new_title: str,
        views_at_refresh: int,
    ) -> None:
        if not self.client:
            return
        try:
            self.client.table("title_refreshes").insert(
                {
                    "video_id": video_uuid,
                    "youtube_video_id": youtube_video_id,
                    "old_title": old_title,
                    "new_title": new_title,
                    "views_at_refresh": views_at_refresh,
                }
            ).execute()
            self.client.table("videos").update(
                {
                    "title": new_title,
                    "title_refreshed": True,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            ).eq("id", video_uuid).execute()
        except Exception as exc:
            print(f"[db_sync] log_title_refresh failed: {exc}")
