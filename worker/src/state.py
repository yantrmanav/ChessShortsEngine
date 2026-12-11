"""Persistent state management in data/state.json and dual-palette themes."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ThemePalette:
    name: str
    bg: str
    light_square: str
    dark_square: str
    highlight_hex: str
    highlight_alpha: float
    text_primary: str
    text_secondary: str
    pill_bg: str
    pill_text: str
    eval_white: str
    eval_black: str


THEME_A = ThemePalette(
    name="Midnight Indigo",
    bg="#0F1115",
    light_square="#E2E8F0",
    dark_square="#3B5998",
    highlight_hex="#F59E0B",
    highlight_alpha=0.45,
    text_primary="#F8FAFC",
    text_secondary="#94A3B8",
    pill_bg="#1E293B",
    pill_text="#F59E0B",
    eval_white="#F1F5F9",
    eval_black="#1E293B",
)

THEME_B = ThemePalette(
    name="Emerald Obsidian",
    bg="#0D1310",
    light_square="#EAECE6",
    dark_square="#2E6F40",
    highlight_hex="#38BDF8",
    highlight_alpha=0.45,
    text_primary="#F0FDF4",
    text_secondary="#86EFAC",
    pill_bg="#14261C",
    pill_text="#38BDF8",
    eval_white="#F1F5F9",
    eval_black="#14261C",
)


class StateManager:
    """Tracks processed games, total_rendered_count, daily upload quota, and last user game time."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = state_path
        self._data: dict[str, Any] = self._load_json(
            state_path,
            default={
                "total_rendered_count": 0,
                "processed_games": {},
                "daily_uploads": {},
                "last_user_game_ts": 0.0,
            },
        )

    @staticmethod
    def _load_json(path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                for k, v in default.items():
                    data.setdefault(k, v)
                return data
        except (json.JSONDecodeError, OSError):
            return default

    def _save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)
        tmp.replace(self.state_path)

    def is_processed(self, game_id: str) -> bool:
        return game_id in self._data["processed_games"]

    def mark_processed(self, game_id: str, metadata: dict[str, Any] | None = None) -> None:
        self._data["processed_games"][game_id] = metadata or {}
        self._save()

    @property
    def total_rendered_count(self) -> int:
        return int(self._data.get("total_rendered_count", 0))

    def next_theme(self) -> ThemePalette:
        """Odd = Theme A (Midnight Indigo), Even = Theme B (Emerald Obsidian)."""
        next_idx = self.total_rendered_count + 1
        return THEME_A if next_idx % 2 == 1 else THEME_B

    def increment_rendered(self) -> int:
        new_count = self.total_rendered_count + 1
        self._data["total_rendered_count"] = new_count
        self._save()
        return new_count

    def record_user_game_seen(self, ts: float | None = None) -> None:
        self._data["last_user_game_ts"] = ts or datetime.now(timezone.utc).timestamp()
        self._save()

    def hours_since_last_user_game(self) -> float:
        last_ts = float(self._data.get("last_user_game_ts", 0.0))
        if last_ts <= 0:
            return 999.0
        now_ts = datetime.now(timezone.utc).timestamp()
        return max(0.0, (now_ts - last_ts) / 3600.0)

    def uploads_today(self) -> int:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return int(self._data.get("daily_uploads", {}).get(today, 0))

    def can_upload_today(self, max_per_day: int) -> bool:
        return self.uploads_today() < max_per_day

    def increment_uploads_today(self) -> int:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        daily = self._data.setdefault("daily_uploads", {})
        daily[today] = int(daily.get(today, 0)) + 1
        self._save()
        return daily[today]
