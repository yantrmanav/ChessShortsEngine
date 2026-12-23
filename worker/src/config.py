"""Configuration loader for ChessShortsEngine."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parent.parent


@dataclass
class EngineConfig:
    stockfish_path: str = "stockfish"
    depth: int = 15
    threads: int = 2
    hash_mb: int = 128


@dataclass
class PathsConfig:
    state_file: str = "data/state.json"
    output_dir: str = "output"
    credentials_file: str = "credentials/client_secrets.json"
    youtube_token_file: str = "credentials/youtube_token.json"


@dataclass
class VideoConfig:
    width: int = 1080
    height: int = 1920
    fps: int = 60
    board_size: int = 960
    eval_bar_width: int = 40
    target_min_duration: float = 18.0
    target_max_duration: float = 28.0
    music_volume: float = 0.18
    enable_flash_hook_intro: bool = True
    enable_story_captions: bool = True
    enable_25d_perspective: bool = True
    enable_piece_lift_shadow: bool = True
    enable_shockwave_and_shake: bool = True
    enable_check_pin_telegraph: bool = True
    enable_film_grain_vignette: bool = True
    enable_smart_quadrant_zoom: bool = True


@dataclass
class AudioConfig:
    music_style: str = "mario_beat"  # "mario_beat", "phonk_pluck", "none"
    bpm: float = 142.0
    enable_beat_sync: bool = True
    enable_round_robin_foley: bool = True
    enable_4bus_mastering: bool = True
    target_lufs: float = -14.0
    true_peak_db: float = -1.0


@dataclass
class NotificationsConfig:
    enabled: bool = True


@dataclass
class AppConfig:
    lichess_username: str = "saivamshi_02"
    chesscom_username: str = "sai2935"
    poll_interval_seconds: int = 60
    max_uploads_per_day: int = 24
    min_eval_swing_to_render: int = 150
    youtube_privacy: str = "private"
    enable_youtube_upload: bool = True
    enable_instagram_upload: bool = True
    enable_instagram_publish: bool = False
    enable_facebook_upload: bool = True
    enable_voiceover: bool = True
    enable_gm_fallback: bool = True
    auto_delete_from_b2_after_publish: bool = False
    render_batch_size: int = 15
    channel_handle: str = "@moon.struckboy"
    min_video_seconds: float = 18.0
    max_video_seconds: float = 40.0

    engine: EngineConfig = field(default_factory=EngineConfig)
    paths: PathsConfig = field(default_factory=PathsConfig)
    video: VideoConfig = field(default_factory=VideoConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    notifications: NotificationsConfig = field(default_factory=NotificationsConfig)

    groq_api_key: str = ""
    openrouter_api_key: str = ""
    ig_user_id: str = ""
    ig_access_token: str = ""
    fb_page_id: str = ""
    fb_access_token: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    root_dir: Path = ROOT_DIR

    @property
    def output_path(self) -> Path:
        p = Path(self.paths.output_dir)
        return p if p.is_absolute() else self.root_dir / p

    @property
    def state_path(self) -> Path:
        p = Path(self.paths.state_file)
        return p if p.is_absolute() else self.root_dir / p

    @property
    def credentials_path(self) -> Path:
        p = Path(self.paths.credentials_file)
        return p if p.is_absolute() else self.root_dir / p

    @property
    def youtube_token_path(self) -> Path:
        p = Path(self.paths.youtube_token_file)
        return p if p.is_absolute() else self.root_dir / p

    @property
    def assets_dir(self) -> Path:
        return self.root_dir / "assets"

    def resolve_stockfish_path(self) -> str:
        configured = self.engine.stockfish_path
        if os.path.isabs(configured) and os.path.exists(configured):
            return configured
        for candidate in (
            self.root_dir / "bin" / "stockfish.exe",
            self.root_dir / "bin" / "stockfish",
        ):
            if candidate.exists():
                return str(candidate)
        return configured


def _merge_dataclass(cls: type, data: dict[str, Any] | None) -> Any:
    if not data:
        return cls()
    valid = {f for f in cls.__dataclass_fields__}
    return cls(**{k: v for k, v in data.items() if k in valid})


def load_config(config_path: str | Path | None = None) -> AppConfig:
    load_dotenv(ROOT_DIR / ".env")
    # Fallback to dashboard/.env if keys are stored there
    dashboard_env = ROOT_DIR.parent / "dashboard" / ".env"
    if dashboard_env.exists():
        load_dotenv(dashboard_env, override=False)
    path = Path(config_path) if config_path else ROOT_DIR / "config.yaml"
    raw: dict[str, Any] = {}
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

    return AppConfig(
        lichess_username=str(raw.get("lichess_username", "saivamshi_02")),
        chesscom_username=str(raw.get("chesscom_username", "sai2935")),
        poll_interval_seconds=int(raw.get("poll_interval_seconds", 60)),
        max_uploads_per_day=int(raw.get("max_uploads_per_day", 3)),
        min_eval_swing_to_render=int(raw.get("min_eval_swing_to_render", 150)),
        youtube_privacy=str(raw.get("youtube_privacy", "private")),
        enable_youtube_upload=bool(raw.get("enable_youtube_upload", True)),
        enable_instagram_upload=bool(raw.get("enable_instagram_upload", True)),
        enable_instagram_publish=bool(raw.get("enable_instagram_publish", False)),
        enable_facebook_upload=bool(raw.get("enable_facebook_upload", True)),
        enable_voiceover=bool(raw.get("enable_voiceover", True)),
        enable_gm_fallback=bool(raw.get("enable_gm_fallback", True)),
        auto_delete_from_b2_after_publish=bool(raw.get("auto_delete_from_b2_after_publish", False)),
        render_batch_size=int(raw.get("render_batch_size", 15)),
        channel_handle=str(raw.get("channel_handle", "@moon.struckboy")),
        min_video_seconds=float(raw.get("min_video_seconds", 18.0)),
        max_video_seconds=float(raw.get("max_video_seconds", 40.0)),
        engine=_merge_dataclass(EngineConfig, raw.get("engine")),
        paths=_merge_dataclass(PathsConfig, raw.get("paths")),
        video=_merge_dataclass(VideoConfig, raw.get("video")),
        audio=_merge_dataclass(AudioConfig, raw.get("audio")),
        notifications=_merge_dataclass(NotificationsConfig, raw.get("notifications")),
        groq_api_key=(os.getenv("GROQ_API_KEY", "") or os.getenv("GROQ_API_KEYS", "")).strip(),
        openrouter_api_key=(os.getenv("OPENROUTER_API_KEY", "") or os.getenv("OPENROUTER_API_KEYS", "")).strip(),
        ig_user_id=os.getenv("IG_USER_ID", "").strip(),
        ig_access_token=os.getenv("IG_ACCESS_TOKEN", "").strip(),
        fb_page_id=os.getenv("FB_PAGE_ID", "").strip() or "1613675895152191",
        fb_access_token=(os.getenv("FB_ACCESS_TOKEN", "") or os.getenv("IG_ACCESS_TOKEN", "")).strip(),
        supabase_url=os.getenv("SUPABASE_URL", "").strip(),
        supabase_service_role_key=(
            os.getenv("SUPABASE_KEY", "").strip()
            or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        ),
        root_dir=ROOT_DIR,
    )
