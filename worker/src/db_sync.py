"""Supabase sync client for logging videos, reading dashboard settings, and metrics."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from src.config import AppConfig


class SupabaseSync:
    """Thin wrapper around supabase-py with graceful no-op when unconfigured."""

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
            res = self.client.table("videos").select("id").eq("game_id", game_id).limit(1).execute()
            return bool(res.data)
        except Exception:
            return False

    def get_total_rendered_count(self) -> int:
        if not self.client:
            return 0
        try:
            res = self.client.table("videos").select("id", count="exact").execute()
            return int(res.count or 0)
        except Exception:
            return 0

    def upload_video_to_storage(self, mp4_path: Any) -> str | None:
        if not self.client:
            return None
        try:
            from pathlib import Path

            p = Path(mp4_path)
            remote_name = p.name
            with open(p, "rb") as f:
                self.client.storage.from_("chess-videos").upload(
                    remote_name,
                    f,
                    file_options={"content-type": "video/mp4", "upsert": "true"},
                )
            return self.client.storage.from_("chess-videos").get_public_url(remote_name)
        except Exception as exc:
            print(f"[db_sync] storage upload failed: {exc}")
            return None

    def get_upload_requested_videos(self) -> list[dict[str, Any]]:
        if not self.client:
            return []
        try:
            res = (
                self.client.table("videos")
                .select("*")
                .eq("upload_requested", True)
                .execute()
            )
            return res.data or []
        except Exception:
            return []

    def upsert_video(self, payload: dict[str, Any]) -> None:
        if not self.client:
            return
        try:
            payload["updated_at"] = datetime.now(timezone.utc).isoformat()
            self.client.table("videos").upsert(payload, on_conflict="game_id").execute()
        except Exception as exc:
            print(f"[db_sync] upsert_video failed: {exc}")

    def get_settings(self) -> dict[str, Any]:
        if not self.client:
            return {}
        try:
            res = self.client.table("settings").select("*").eq("id", 1).limit(1).execute()
            rows = res.data or []
            return rows[0] if rows else {}
        except Exception as exc:
            print(f"[db_sync] get_settings failed: {exc}")
            return {}

    def clear_backlog_request(self) -> None:
        if not self.client:
            return
        try:
            self.client.table("settings").update(
                {"backlog_requested": False, "updated_at": datetime.now(timezone.utc).isoformat()}
            ).eq("id", 1).execute()
        except Exception as exc:
            print(f"[db_sync] clear_backlog_request failed: {exc}")

    def list_uploaded_videos(self) -> list[dict[str, Any]]:
        if not self.client:
            return []
        try:
            res = (
                self.client.table("videos")
                .select("*")
                .in_("status", ["Private/Draft", "Published"])
                .execute()
            )
            return res.data or []
        except Exception as exc:
            print(f"[db_sync] list_uploaded_videos failed: {exc}")
            return []

    def update_metrics(self, game_id: str, metrics: dict[str, Any]) -> None:
        if not self.client:
            return
        try:
            metrics["updated_at"] = datetime.now(timezone.utc).isoformat()
            self.client.table("videos").update(metrics).eq("game_id", game_id).execute()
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
