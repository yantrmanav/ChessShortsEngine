"""Unit & end-to-end tests for ChessShortsEngine worker."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from src.analyzer import analyze_game
from src.audio import build_audio_track
from src.config import EngineConfig, VideoConfig, load_config
from src.fetcher import _build_anonymized_game
from src.metadata_gen import generate_metadata
from src.renderer import VideoRenderer
from src.state import THEME_A, THEME_B, StateManager


SAMPLE_PGN_BLACK_WIN = """[Event "Rated Blitz game"]
[Site "https://lichess.org/test123"]
[White "SomeOpponent123"]
[Black "saivamshi_02"]
[Result "0-1"]
[WhiteElo "1520"]
[BlackElo "1565"]
[TimeControl "180+0"]
[Opening "Italian Game"]
[Termination "Normal"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Nd4 4. Nxe5 Qg5 5. Nxf7 Qxg2 6. Rf1 Qxe4+ 7. Be2 Nf3# 0-1
"""


def test_state_alternating_themes(tmp_path: Path) -> None:
    sm = StateManager(tmp_path / "state.json")
    assert sm.total_rendered_count == 0
    assert sm.next_theme().name == THEME_A.name
    sm.increment_rendered()
    assert sm.next_theme().name == THEME_B.name
    sm.increment_rendered()
    assert sm.next_theme().name == THEME_A.name
    assert sm.can_upload_today(3)
    sm.increment_uploads_today()
    assert sm.uploads_today() == 1


def test_fetcher_anonymization_and_flip() -> None:
    game = _build_anonymized_game(
        game_id="lichess_test123",
        platform="lichess",
        pgn_text=SAMPLE_PGN_BLACK_WIN,
        user_names=["saivamshi_02", "sai2935"],
        speed_hint="blitz",
    )
    assert game is not None
    assert game.user_color == "black"
    assert game.flip_board is True
    assert "saivamshi_02" not in game.pgn_text.lower()
    assert "someopponent123" not in game.pgn_text.lower()
    assert game.top_player_label == "Opponent (1520)"
    assert game.bottom_player_label == "You (1565)"
    assert game.format_pill == "3+0 Blitz"


def test_metadata_fallback() -> None:
    summary = {
        "opening_name": "Italian Game",
        "total_moves": 7,
        "biggest_blunder_move": 4,
        "blunder_maker": "opponent",
        "max_eval_swing_cp": 650,
        "comeback": False,
        "result": "CHECKMATE",
        "user_won": True,
        "time_control": "3+0 Blitz",
    }
    meta = generate_metadata(summary, groq_api_key="")
    assert meta.source == "fallback"
    assert meta.title.endswith("#Shorts")
    assert len(meta.title) <= 55
    assert len(meta.tags) == 15
    assert len(meta.roast_popup.split()) <= 5
    assert "?" in meta.engagement_question


def test_end_to_end_render(tmp_path: Path) -> None:
    cfg = load_config()
    stockfish_path = cfg.resolve_stockfish_path()
    game = _build_anonymized_game(
        game_id="test_blackburne",
        platform="local",
        pgn_text=SAMPLE_PGN_BLACK_WIN,
        user_names=[cfg.chesscom_username, cfg.lichess_username],
        speed_hint="blitz",
    )
    assert game is not None

    engine_cfg = EngineConfig(stockfish_path=stockfish_path, depth=8, threads=1, hash_mb=64)
    video_cfg = VideoConfig(fps=15)
    analysis = analyze_game(game, engine_cfg, video_cfg, stockfish_path, min_eval_swing_to_render=150)
    assert analysis.result_banner == "CHECKMATE"
    assert analysis.is_exciting is True
    assert len(analysis.moves) == 14

    meta = generate_metadata(analysis.summary_json, groq_api_key="")
    wav_path = tmp_path / "audio.wav"
    mp4_path = tmp_path / "video.mp4"

    build_audio_track(
        analysis=analysis,
        assets_dir=cfg.assets_dir,
        out_wav_path=wav_path,
        fps=video_cfg.fps,
        enable_voiceover=False,
    )
    assert wav_path.exists() and wav_path.stat().st_size > 1000

    renderer = VideoRenderer(video_cfg, cfg.assets_dir, THEME_A, channel_handle="@ChessShortsEngine")
    renderer.render_to_mp4(
        analysis,
        meta.title,
        mp4_path,
        audio_wav_path=wav_path,
        roast_popup=meta.roast_popup,
    )
    assert mp4_path.exists() and mp4_path.stat().st_size > 10000

    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,codec_name", "-of", "json", str(mp4_path),
        ],
        capture_output=True, text=True, check=True,
    )
    streams = json.loads(probe.stdout)["streams"]
    assert streams[0]["width"] == 1080
    assert streams[0]["height"] == 1920
    assert streams[0]["codec_name"] == "h264"
