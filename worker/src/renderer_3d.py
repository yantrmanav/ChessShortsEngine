"""Three.js + Playwright Pure 3D & Hybrid 3D Chess Video Renderer.

Supports two visual tiers while strictly preserving alternating brand palettes
(Midnight Indigo & Emerald Obsidian):
  - mode="pure3d": Full 1080x1920 Three.js PBR 3D Staunton pieces, UnrealBloom,
    dynamic camera choreography, flying captured debris, sparks, shockwaves,
    chromatic aberration, kinetic VO captions, and checkmate crown slam.
  - mode="hybrid": Seamless cinematic fusion — Three.js 3D sweeps for the 0.0s
    Cold-Open Hook, Turning-Point/Freeze Climax, and Final Checkmate Orbit,
    matched to the pixel via topdownBlend into upgraded 2.5D + OpenCV bloom/spark
    VFX gameplay with synced kinetic captions in between.
"""

from __future__ import annotations

import functools
import http.server
import math
import socketserver
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from src.analyzer import AnalyzedMove, GameAnalysis
from src.config import VideoConfig
from src.metadata_gen import ViralMetadata
from src.renderer import (
    VideoRenderer,
    _compute_material_and_captures,
    _ease_in_out_cubic,
    _hex_to_rgb,
    _load_font,
    _square_to_board_xy,
)
from src.state import ThemePalette


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class _AssetHTTPServer:
    """Serves worker/assets/ over localhost so ES modules & textures load cleanly."""

    def __init__(self, assets_dir: Path) -> None:
        self.assets_dir = assets_dir
        self._httpd: socketserver.TCPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    def __enter__(self) -> "_AssetHTTPServer":
        handler = functools.partial(_QuietHandler, directory=str(self.assets_dir))
        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None


def _build_piece_timeline(analysis: GameAnalysis, fps: int) -> dict[str, Any]:
    """Build deterministic frame-indexed timeline with persistent piece IDs for scene3d.js."""
    board = chess.Board()
    piece_ids: dict[int, int] = {}
    next_id = 1
    for sq in chess.SQUARES:
        if board.piece_at(sq) is not None:
            piece_ids[sq] = next_id
            next_id += 1

    def snapshot(b: chess.Board, ids: dict[int, int]) -> list[list[Any]]:
        out: list[list[Any]] = []
        for sq in chess.SQUARES:
            p = b.piece_at(sq)
            if p is not None:
                pid = ids.get(sq)
                if pid is None:
                    nonlocal next_id
                    pid = next_id
                    ids[sq] = pid
                    next_id += 1
                out.append([pid, p.symbol(), sq])
        return out

    flash_frames = max(0, int(round(getattr(analysis, "flash_hook_sec", 1.35) * fps)))
    cursor = flash_frames
    moves_payload: list[dict[str, Any]] = []

    flash_idx = min(max(0, getattr(analysis, "flash_hook_move_index", 0)), max(0, len(analysis.moves) - 1))
    intro_pieces: list[list[Any]] | None = None
    intro_focus: int | None = None
    intro_eval: int = 0
    roast_t: float | None = None

    for idx, m in enumerate(analysis.moves):
        # Synchronize board if game starts mid-PGN (rare) or verify FEN
        if idx == 0 and m.fen_before and board.board_fen() != chess.Board(m.fen_before).board_fen():
            board = chess.Board(m.fen_before)
            piece_ids.clear()
            for sq in chess.SQUARES:
                if board.piece_at(sq) is not None:
                    piece_ids[sq] = next_id
                    next_id += 1

        pieces_before = snapshot(board, piece_ids)
        if idx == flash_idx:
            intro_pieces = pieces_before
            intro_focus = m.from_square
            intro_eval = m.eval_before_cp

        move_obj = chess.Move.from_uci(m.uci)
        mover_piece = board.piece_at(move_obj.from_square)
        mover_sym = mover_piece.symbol() if mover_piece else m.piece_symbol
        mover_id = piece_ids.get(move_obj.from_square)
        if mover_id is None:
            mover_id = next_id
            next_id += 1

        promo_sym: str | None = None
        if move_obj.promotion:
            p_ch = chess.piece_symbol(move_obj.promotion)
            promo_sym = p_ch.upper() if m.is_white else p_ch.lower()

        movers: list[dict[str, Any]] = [
            {
                "id": mover_id,
                "sym": mover_sym,
                "from": move_obj.from_square,
                "to": move_obj.to_square,
                "promo": promo_sym,
            }
        ]

        # Capture detection (including en passant)
        cap_info: dict[str, Any] | None = None
        if board.is_en_passant(move_obj):
            ep_sq = chess.square(chess.square_file(move_obj.to_square), chess.square_rank(move_obj.from_square))
            ep_piece = board.piece_at(ep_sq)
            ep_id = piece_ids.pop(ep_sq, None)
            if ep_piece is not None and ep_id is not None:
                cap_info = {"id": ep_id, "sym": ep_piece.symbol(), "sq": ep_sq}
        elif board.is_capture(move_obj):
            cap_piece = board.piece_at(move_obj.to_square)
            cap_id = piece_ids.pop(move_obj.to_square, None)
            if cap_piece is not None and cap_id is not None:
                cap_info = {"id": cap_id, "sym": cap_piece.symbol(), "sq": move_obj.to_square}

        # Castling rook movement
        if board.is_castling(move_obj):
            rank = chess.square_rank(move_obj.from_square)
            if chess.square_file(move_obj.to_square) > chess.square_file(move_obj.from_square):
                r_from, r_to = chess.square(7, rank), chess.square(5, rank)
            else:
                r_from, r_to = chess.square(0, rank), chess.square(3, rank)
            r_piece = board.piece_at(r_from)
            r_id = piece_ids.pop(r_from, None)
            if r_piece is not None and r_id is not None:
                movers.append({"id": r_id, "sym": r_piece.symbol(), "from": r_from, "to": r_to, "promo": None})
                piece_ids[r_to] = r_id

        piece_ids.pop(move_obj.from_square, None)
        piece_ids[move_obj.to_square] = mover_id
        board.push(move_obj)

        freeze_frames = max(1, int(round(m.freeze_before_sec * fps))) if m.freeze_before_sec > 0 else 0
        move_frames = max(2, int(round(m.duration_sec * fps)))
        fs = cursor
        s = cursor + freeze_frames
        e = s + move_frames
        cursor = e

        if freeze_frames > 0 and roast_t is None:
            roast_t = round((s / fps) - 0.15, 3)

        king_sq = board.king(board.turn) if m.is_check else None
        arrow_arr = [m.tactical_arrow[0], m.tactical_arrow[1], m.tactical_arrow[2]] if m.tactical_arrow else None

        moves_payload.append(
            {
                "ply": m.ply,
                "num": m.move_number,
                "fs": fs,
                "s": s,
                "e": e,
                "from": m.from_square,
                "to": m.to_square,
                "focus": m.from_square,
                "cls": m.classification,
                "badge": m.badge,
                "eb": m.eval_before_cp,
                "ea": m.eval_after_cp,
                "swing": m.eval_swing_cp,
                "check": m.is_check,
                "kingSq": king_sq,
                "checker": m.checker_square,
                "arrow": arrow_arr,
                "chaos": m.chaos_active,
                "story": (m.story_cue or "").upper(),
                "pieces": pieces_before,
                "movers": movers,
                "cap": cap_info,
            }
        )

    end_frames = max(1, int(round(analysis.end_hold_sec * fps)))
    total_frames = cursor + end_frames
    final_pieces = snapshot(board, piece_ids)

    if intro_pieces is None:
        intro_pieces = final_pieces
    if roast_t is None and moves_payload:
        # Place roast sticker on the highest-swing move
        peak_m = max(moves_payload, key=lambda x: x["swing"])
        roast_t = round(peak_m["s"] / fps, 3)

    return {
        "introFrames": flash_frames,
        "introPieces": intro_pieces,
        "introFocus": intro_focus,
        "introEval": intro_eval,
        "finalPieces": final_pieces,
        "moves": moves_payload,
        "endFrames": end_frames,
        "totalFrames": total_frames,
        "totalSec": round(total_frames / fps, 4),
        "roastT": roast_t,
    }


def _build_camera_and_windows(
    timeline: dict[str, Any],
    analysis: GameAnalysis,
    fps: int,
    mode: str,
) -> tuple[list[dict[str, Any]], list[list[float]]]:
    """Choreograph 3D camera moves and define Hybrid 3D splice windows."""
    moves = timeline["moves"]
    total_sec = timeline["totalSec"]
    intro_sec = timeline["introFrames"] / fps

    cam_events: list[dict[str, Any]] = []
    if intro_sec > 0.05:
        cam_events.append(
            {
                "kind": "intro",
                "t0": 0.0,
                "t1": intro_sec,
                "sq": timeline["introFocus"],
                "str": 1.0,
                "dir": 1,
                "rin": 0.05,
                "rout": 0.35,
            }
        )

    # Identify key turning point & climax moments
    flip_dir = 1
    windows: list[list[float]] = []
    if intro_sec > 0.05:
        windows.append([0.0, round(intro_sec + 0.35, 3)])

    climax_candidates: list[dict[str, Any]] = []
    for idx, m in enumerate(moves):
        t_fs = m["fs"] / fps
        t_s = m["s"] / fps
        t_e = m["e"] / fps
        if m["s"] > m["fs"]:
            cam_events.append(
                {
                    "kind": "freeze",
                    "t0": t_fs,
                    "t1": t_e + 0.35,
                    "sq": m["to"],
                    "str": 1.0,
                    "dir": flip_dir,
                    "rin": 0.32,
                    "rout": 0.42,
                }
            )
            climax_candidates.append(m)
            flip_dir *= -1
        elif m["cls"] == "checkmate":
            cam_events.append(
                {
                    "kind": "mate",
                    "t0": max(intro_sec, t_s - 0.35),
                    "t1": total_sec,
                    "sq": m["kingSq"] if m["kingSq"] is not None else m["to"],
                    "str": 1.0,
                    "dir": flip_dir,
                    "rin": 0.40,
                    "rout": 0.25,
                }
            )
        elif m["cls"] in ("brilliant", "great") or (m["cls"] == "blunder" and m["swing"] >= 350):
            kind = "blunder" if m["cls"] == "blunder" else "brilliant"
            cam_events.append(
                {
                    "kind": kind,
                    "t0": max(intro_sec, t_s - 0.15),
                    "t1": t_e + 0.30,
                    "sq": m["to"],
                    "str": 0.88,
                    "dir": flip_dir,
                    "rin": 0.28,
                    "rout": 0.38,
                }
            )
            flip_dir *= -1
        elif m["cap"] is not None or m["check"]:
            cam_events.append(
                {
                    "kind": "capture",
                    "t0": t_s,
                    "t1": t_e + 0.15,
                    "sq": m["to"],
                    "str": 0.65,
                    "dir": flip_dir,
                    "rin": 0.22,
                    "rout": 0.28,
                }
            )

    if moves:
        last_m = moves[-1]
        end_start = last_m["s"] / fps
        if last_m["cls"] != "checkmate":
            cam_events.append(
                {
                    "kind": "end",
                    "t0": max(intro_sec, end_start - 0.30),
                    "t1": total_sec,
                    "sq": last_m["to"],
                    "str": 0.92,
                    "dir": 1,
                    "rin": 0.40,
                    "rout": 0.20,
                }
            )

    if mode == "hybrid" and moves:
        # Window 2: Primary freeze/turning point climax
        if climax_candidates:
            c0 = climax_candidates[0]
            w_start = max(intro_sec + 0.45, (c0["fs"] / fps) - 0.35)
            w_end = min(total_sec, (c0["e"] / fps) + 0.85)
            windows.append([round(w_start, 3), round(w_end, 3)])
        else:
            peak_m = max(moves, key=lambda x: x["swing"])
            w_start = max(intro_sec + 0.45, (peak_m["s"] / fps) - 0.45)
            w_end = min(total_sec, (peak_m["e"] / fps) + 0.90)
            windows.append([round(w_start, 3), round(w_end, 3)])

        # Window 3: Final climax + Checkmate/End Orbit + CTA
        final_start = max(intro_sec + 0.6, (moves[-1]["s"] / fps) - 0.85)
        windows.append([round(final_start, 3), round(total_sec, 3)])

        # Merge overlapping or nearly-touching windows (< 0.8s gap)
        windows.sort(key=lambda w: w[0])
        merged: list[list[float]] = []
        for w in windows:
            if not merged or w[0] > merged[-1][1] + 0.80:
                merged.append(w)
            else:
                merged[-1][1] = max(merged[-1][1], w[1])
        windows = merged

    return cam_events, windows


def _draw_kinetic_caption_pil(
    pil_img: Image.Image,
    captions: list[dict[str, Any]],
    t: float,
    font: ImageFont.ImageFont,
    y_center: int = 1610,
) -> None:
    """Draw 3-word punchy kinetic subtitles with glowing active yellow word on 2.5D frames."""
    active: dict[str, Any] | None = None
    for c in captions:
        if c["t0"] <= t <= c["t0"] + c["dur"] + 0.14:
            active = c
            break
    if active is None:
        return
    words = [w for w in str(active["text"]).split() if w]
    if not words:
        return
    per = (max(0.15, float(active["dur"])) * 0.95) / len(words)
    wi = max(0, min(len(words) - 1, int((t - float(active["t0"])) / max(1e-4, per))))
    g0 = (wi // 3) * 3
    chunk = words[g0 : g0 + 3]

    draw = ImageDraw.Draw(pil_img, "RGBA")
    widths = []
    for w in chunk:
        bb = draw.textbbox((0, 0), w, font=font, stroke_width=5)
        widths.append(bb[2] - bb[0])
    gap = 20
    total_w = sum(widths) + gap * max(0, len(chunk) - 1)
    x = (pil_img.width - total_w) // 2

    for k, w in enumerate(chunk):
        idx_w = g0 + k
        if idx_w > wi:
            x += widths[k] + gap
            continue
        is_cur = idx_w == wi
        fill = (250, 204, 21, 255) if is_cur else (255, 255, 255, 255)
        draw.text(
            (x, y_center),
            w,
            fill=fill,
            font=font,
            anchor="lm",
            stroke_width=6,
            stroke_fill=(8, 10, 14, 255),
        )
        x += widths[k] + gap


def _apply_opencv_vfx(
    frame_rgb: np.ndarray,
    spark_origin_xy: tuple[int, int] | None = None,
    spark_age: float | None = None,
    spark_color_rgb: tuple[int, int, int] = (250, 204, 21),
    bloom_strength: float = 0.22,
    flash_alpha: float = 0.0,
) -> np.ndarray:
    """Fast OpenCV studio VFX pass for 2.5D middle frames: soft bloom + impact sparks + cut flash."""
    out = frame_rgb

    # 1. Additive spark burst particles around capture/check/blunder square
    if spark_origin_xy is not None and spark_age is not None and 0.0 <= spark_age <= 0.45:
        ox, oy = spark_origin_xy
        fade = max(0.0, 1.0 - spark_age / 0.45)
        overlay = np.zeros_like(out)
        rng_local = np.random.default_rng(ox * 31 + oy * 17)
        n_sparks = 36
        angles = rng_local.uniform(0.0, 2.0 * np.pi, n_sparks)
        speeds = rng_local.uniform(140.0, 520.0, n_sparks)
        radii = rng_local.integers(3, 8, n_sparks)
        for ang, spd, rad in zip(angles, speeds, radii):
            px = int(ox + math.cos(ang) * spd * spark_age)
            py = int(oy + math.sin(ang) * spd * spark_age + 420.0 * spark_age * spark_age)
            if 0 <= px < out.shape[1] and 0 <= py < out.shape[0]:
                col = tuple(int(c * fade) for c in spark_color_rgb)
                cv2.circle(overlay, (px, py), int(rad), col, -1, lineType=cv2.LINE_AA)
        glow = cv2.GaussianBlur(overlay, (0, 0), sigmaX=7)
        out = cv2.add(out, cv2.addWeighted(overlay, 0.9, glow, 0.85, 0))

    # 2. Subtle cinema highlight bloom (downsampled Gaussian for high speed)
    if bloom_strength > 0.01:
        small = cv2.resize(out, (270, 480), interpolation=cv2.INTER_AREA)
        bright = np.where(small > 185, small - 185, 0).astype(np.uint8)
        blur = cv2.GaussianBlur(bright, (0, 0), sigmaX=9)
        bloom_full = cv2.resize(blur, (out.shape[1], out.shape[0]), interpolation=cv2.INTER_LINEAR)
        out = cv2.addWeighted(out, 1.0, bloom_full, bloom_strength, 0)

    # 3. Seamless transition cut flash
    if flash_alpha > 0.01:
        white = np.full_like(out, 255)
        out = cv2.addWeighted(out, 1.0 - flash_alpha, white, flash_alpha, 0)

    return out


def _in_any_window(t: float, windows: list[list[float]]) -> bool:
    for a, z in windows:
        if a <= t <= z:
            return True
    return False


def _hybrid_flash_alpha(t: float, windows: list[list[float]], total_sec: float) -> float:
    wf = 0.0
    for a, z in windows:
        if a > 0.05 and abs(t - a) < 0.06:
            wf = max(wf, 0.35 * (1.0 - abs(t - a) / 0.06))
        if z < total_sec - 0.05 and abs(t - z) < 0.06:
            wf = max(wf, 0.35 * (1.0 - abs(t - z) / 0.06))
    return wf


def _launch_chromium_webgl(playwright: Any) -> tuple[Any, str]:
    """Launch Chromium preferring hardware GPU on Windows with automatic SwiftShader fallback."""
    candidates = [
        ("gpu-d3d11", ["--use-gl=angle", "--use-angle=d3d11", "--ignore-gpu-blocklist"]),
        ("swiftshader", ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]),
    ]
    last_err: Exception | None = None
    for backend_name, args in candidates:
        try:
            browser = playwright.chromium.launch(headless=True, args=args)
            page = browser.new_page(viewport={"width": 64, "height": 64})
            ok = page.evaluate(
                "() => { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); }"
            )
            page.close()
            if ok:
                return browser, backend_name
            browser.close()
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Failed to launch Chromium with WebGL: {last_err}")


@dataclass
class Render3DStats:
    output_mp4: Path
    mode: str
    backend: str
    fps: int
    total_frames: int
    threejs_frames: int
    vfx_25d_frames: int
    duration_sec: float
    render_time_sec: float


class ThreeDRenderer:
    """Renders 1080x1920 Pure 3D or Hybrid 3D+2.5D VFX MP4s via Three.js + Playwright + OpenCV + FFmpeg."""

    def __init__(
        self,
        video_cfg: VideoConfig,
        assets_dir: Path,
        theme: ThemePalette,
        channel_handle: str = "@moon.struckboy",
        render_fps: int = 30,
    ) -> None:
        self.cfg = video_cfg
        self.assets_dir = assets_dir
        self.theme = theme
        self.channel_handle = channel_handle
        self.render_fps = render_fps

    def _theme_payload(self) -> dict[str, str]:
        # Distinct secondary accent so Blue theme glows Cyan+Amber and Green theme glows Emerald+Sky
        accent2 = "#38BDF8" if "Indigo" in self.theme.name else "#34D399"
        return {
            "name": self.theme.name,
            "bg": self.theme.bg,
            "light": self.theme.light_square,
            "dark": self.theme.dark_square,
            "highlight": self.theme.highlight_hex,
            "accent": self.theme.pill_text,
            "accent2": accent2,
        }

    def render_to_mp4(
        self,
        analysis: GameAnalysis,
        meta: ViralMetadata,
        output_mp4: Path,
        audio_wav_path: Path | None = None,
        mode: str = "pure3d",
        captions: list[dict[str, Any]] | None = None,
        pack_overrides: dict[str, Any] | None = None,
    ) -> Render3DStats:
        from playwright.sync_api import sync_playwright

        t0 = time.perf_counter()
        fps = self.render_fps
        output_mp4.parent.mkdir(parents=True, exist_ok=True)

        timeline = _build_piece_timeline(analysis, fps=fps)
        cam_events, windows = _build_camera_and_windows(timeline, analysis, fps=fps, mode=mode)
        total_frames = timeline["totalFrames"]
        total_sec = timeline["totalSec"]

        clean_title = meta.title.replace("#Shorts", "").replace("#shorts", "").strip()
        eco_prefix = f"<b>{analysis.game.eco_code}</b> • " if analysis.game.eco_code else ""
        genre_nice = analysis.video_genre.replace("_", " ").title()

        pack: dict[str, Any] = {
            "format_pill": analysis.game.format_pill.upper(),
            "screen_title": clean_title,
            "chip_html": f"{eco_prefix}{analysis.game.opening_name} • <b>{genre_nice}</b>",
            "freeze_label": analysis.midgame_quiz_banner or "SPOT THE WINNING MOVE! 👀",
            "flash_main": (meta.flash_hook_text or "WAIT FOR THIS MOVE!").upper(),
            "flash_sub": "WATCH HOW IT HAPPENED ⤵",
            "roast": (meta.roast_popup or "BRO HUNG EVERYTHING").upper(),
            "stamp": analysis.result_banner,
            "stamp_icon": "👑" if analysis.result_banner == "CHECKMATE" else "⚡",
            "cta": (meta.cta_overlay or "COMMENT IF YOU SAW IT 👇").upper(),
            "opp_label": analysis.game.top_player_label,
            "you_label": analysis.game.bottom_player_label,
        }
        if pack_overrides:
            pack.update(pack_overrides)

        scene_cfg: dict[str, Any] = {
            "fps": fps,
            "mode": mode,
            "flip": analysis.game.flip_board,
            "pixelRatio": 1,
            "theme": self._theme_payload(),
            "totalMoves": analysis.moves[-1].move_number if analysis.moves else 0,
            "totalFrames": total_frames,
            "totalSec": total_sec,
            "introFrames": timeline["introFrames"],
            "introPieces": timeline["introPieces"],
            "introFocus": timeline["introFocus"],
            "introEval": timeline["introEval"],
            "finalPieces": timeline["finalPieces"],
            "moves": timeline["moves"],
            "roastT": timeline["roastT"],
            "cam": {
                "baseDist": 22.8,
                "baseEl": 0.94,
                "baseTz": 0.35,
                "topDist": 23.23,
            },
            "camEvents": cam_events,
            "windows": windows,
            "pack": pack,
            "captions": captions or [],
            "handle": self.channel_handle,
        }

        has_audio = bool(audio_wav_path and audio_wav_path.exists())
        video_target = output_mp4.with_suffix(".video.mp4") if has_audio else output_mp4

        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24", "-s", f"{self.cfg.width}x{self.cfg.height}",
            "-r", str(fps), "-i", "-", "-an",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "19",
        ]
        if not has_audio:
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(str(video_target))

        stderr_log = output_mp4.with_suffix(".ffmpeg.log")
        stderr_f = open(stderr_log, "wb")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=stderr_f)
        assert proc.stdin is not None

        three_count = 0
        vfx25_count = 0
        backend = "unknown"

        # Prepare 2.5D VFX renderer for hybrid non-3D frames
        r25: VideoRenderer | None = None
        static_bg_arr: np.ndarray | None = None
        base_board: Image.Image | None = None
        hud_base: Image.Image | None = None
        caption_font = _load_font(56, bold=True)
        bg_rgb = _hex_to_rgb(self.theme.bg)
        hud_y0, hud_y1 = 1510, 1700
        if mode == "hybrid":
            r25 = VideoRenderer(self.cfg, self.assets_dir, self.theme, channel_handle=self.channel_handle)
            static_bg = r25._build_static_background(analysis, clean_title)
            static_bg_arr = np.asarray(static_bg, dtype=np.uint8)
            base_board = r25._build_base_board(flip_board=analysis.game.flip_board)
            hud_base = Image.fromarray(static_bg_arr[hud_y0:hud_y1, :], mode="RGB")

        # Precompute lookup map from frame index -> move index / state for hybrid 2.5D
        moves_tl = timeline["moves"]
        total_moves = analysis.moves[-1].move_number if analysis.moves else 0
        shake_pattern = [(-6, 4), (6, -4), (-4, 2)]

        def render_25d_frame(frame_idx: int) -> np.ndarray:
            assert r25 is not None and static_bg_arr is not None and base_board is not None and hud_base is not None
            t_sec = frame_idx / fps
            flip = analysis.game.flip_board
            # Find active move
            k = 0
            for j, mt in enumerate(moves_tl):
                if frame_idx >= mt["fs"]:
                    k = j
                else:
                    break
            mt = moves_tl[k]
            m: AnalyzedMove = analysis.moves[k]
            prev_hl = (analysis.moves[k - 1].from_square, analysis.moves[k - 1].to_square) if k > 0 else None
            board_before = chess.Board(m.fen_before)
            board_after = chess.Board(m.fen_after)

            is_freeze = frame_idx < mt["s"]
            if is_freeze:
                fp = (frame_idx - mt["fs"]) / max(1, mt["s"] - mt["fs"])
                b_img = r25._render_board_frame(
                    base_board, board_before, flip, prev_hl,
                    puzzle_pulse=fp, puzzle_sq=m.from_square,
                    spotlight_sq=m.from_square, spotlight_strength=0.42,
                    zoom=1.14, zoom_center_sq=m.from_square,
                    perspective_taper=0.040,
                )
                cur_ev = m.eval_before_cp
                ev_flash = m.chaos_active
                dx = dy = 0
                board_hud = board_before
                spark_xy = None
                spark_age = None
                spark_col = (250, 204, 21)
            else:
                move_len = max(2, mt["e"] - mt["s"])
                f_local = frame_idx - mt["s"]
                prog = min(1.0, (f_local + 1) / move_len)
                cur_ev = int(m.eval_before_cp + (m.eval_after_cp - m.eval_before_cp) * _ease_in_out_cubic(prog))
                ev_flash = m.chaos_active or (m.eval_swing_cp >= 250 and prog >= 0.4)
                arrow = m.tactical_arrow if (m.tactical_arrow and prog >= 0.40) else None
                badge = (m.to_square, m.badge, min(1.0, (prog - 0.55) / 0.35)) if (m.badge and prog >= 0.55) else None
                sw_p = min(1.0, (prog - 0.70) / 0.30) if (m.shockwave and prog >= 0.70) else None
                chk_k = board_after.king(board_after.turn) if (m.is_check and prog >= 0.65) else None
                chk_src = m.checker_square if (m.is_check and prog >= 0.65) else None
                zoom_val = 1.14 if (m.is_capture or m.is_check or m.eval_swing_cp >= 250) else 1.02
                b_img = r25._render_board_frame(
                    base_board, board_before, flip, (m.from_square, m.to_square),
                    highlight_alpha_scale=0.65 + 0.35 * prog,
                    anim_move=m, anim_progress=prog, tactical_arrow=arrow, badge_info=badge,
                    shockwave_progress=sw_p, shockwave_sq=m.to_square if sw_p is not None else None,
                    check_king_sq=chk_k, checker_sq=chk_src,
                    spotlight_sq=m.to_square, spotlight_strength=0.32 if (m.is_capture or m.is_check) else 0.16,
                    zoom=zoom_val, zoom_center_sq=m.to_square,
                    perspective_taper=0.036,
                )
                dx = dy = 0
                if m.screen_shake and f_local >= move_len - 3:
                    s_idx = f_local - (move_len - 3)
                    if 0 <= s_idx < len(shake_pattern):
                        dx, dy = shake_pattern[s_idx]
                board_hud = board_after if prog >= 0.95 else board_before

                # Impact sparks on landing & trailing 0.4s after previous impact
                spark_xy = None
                spark_age = None
                spark_col = (250, 204, 21)
                for j_chk in range(max(0, k - 1), k + 1):
                    mj = analysis.moves[j_chk]
                    if mj.is_capture or mj.is_check or mj.classification in ("blunder", "brilliant", "great", "checkmate"):
                        dt_land = (frame_idx - (moves_tl[j_chk]["e"] - 1)) / fps
                        if 0.0 <= dt_land <= 0.42:
                            sx, sy = _square_to_board_xy(mj.to_square, flip, r25.sq_size)
                            spark_xy = (int(r25.board_x + sx + r25.sq_size / 2), int(r25.board_y + sy + r25.sq_size / 2))
                            spark_age = dt_land
                            if mj.classification == "blunder":
                                spark_col = (255, 59, 59)
                            elif mj.classification in ("brilliant", "great"):
                                spark_col = (34, 211, 238)
                            else:
                                spark_col = _hex_to_rgb(self.theme.pill_text)

            frame_arr = static_bg_arr.copy()
            by0, bx0 = r25.board_y + dy, r25.board_x + dx
            frame_arr[by0 : by0 + self.cfg.board_size, bx0 : bx0 + self.cfg.board_size] = np.asarray(b_img, dtype=np.uint8)

            # Progress bar
            prog_w = max(2, min(self.cfg.board_size, int(round(self.cfg.board_size * (frame_idx / max(1, total_frames - 1))))))
            frame_arr[r25.board_y + self.cfg.board_size : r25.board_y + self.cfg.board_size + 6, r25.board_x : r25.board_x + prog_w] = _hex_to_rgb(self.theme.pill_text)

            # Eval bar
            ev_img = Image.new("RGB", (r25.eval_w + 16, r25.eval_h + 16), bg_rgb)
            clamped = max(-1000, min(1000, cur_ev))
            white_frac = 0.5 + 0.45 * math.tanh(clamped / 450.0)
            edraw = ImageDraw.Draw(ev_img)
            ex0, ey0, ex1, ey1 = 8, 8, 8 + r25.eval_w, 8 + r25.eval_h
            w_rgb, b_rgb = _hex_to_rgb(self.theme.eval_white), _hex_to_rgb(self.theme.eval_black)
            if not flip:
                sy_ev = int(ey1 - white_frac * r25.eval_h)
                edraw.rectangle([ex0, ey0, ex1, sy_ev], fill=b_rgb)
                edraw.rectangle([ex0, sy_ev, ex1, ey1], fill=w_rgb)
            else:
                sy_ev = int(ey0 + white_frac * r25.eval_h)
                edraw.rectangle([ex0, ey0, ex1, sy_ev], fill=w_rgb)
                edraw.rectangle([ex0, sy_ev, ex1, ey1], fill=b_rgb)
            edraw.rectangle([ex0 - (4 if ev_flash else 0), ey0 - (4 if ev_flash else 0), ex1 + (4 if ev_flash else 0), ey1 + (4 if ev_flash else 0)], outline=(255, 42, 85) if ev_flash else (100, 116, 139), width=4 if ev_flash else 2)
            frame_arr[r25.eval_y - 8 : r25.eval_y + r25.eval_h + 8, r25.eval_x - 8 : r25.eval_x + r25.eval_w + 8] = np.asarray(ev_img, dtype=np.uint8)

            # Bottom HUD
            hud_img = hud_base.copy()
            hdraw = ImageDraw.Draw(hud_img)
            mat_diff, cap_w, cap_b = _compute_material_and_captures(board_hud)
            user_caps = cap_b if flip else cap_w
            user_adv = -mat_diff if flip else mat_diff
            xc = r25.board_x
            for sym in user_caps[:12]:
                sp = r25.sprites.mini_pieces.get(sym)
                if sp:
                    hud_img.paste(sp, (xc, 15), sp)
                    xc += 26
            if user_adv > 0:
                hdraw.text((xc + 10, 31), f"+{user_adv}", fill=_hex_to_rgb(self.theme.text_primary), font=r25.font_meta, anchor="lm")
            hdraw.text((self.cfg.width // 2, 140), f"Move {m.move_number} / {total_moves}", fill=_hex_to_rgb(self.theme.text_secondary), font=r25.font_meta, anchor="mm")
            frame_arr[hud_y0:hud_y1, :] = np.asarray(hud_img, dtype=np.uint8)

            # Story cue + kinetic subtitles
            pil_f = Image.fromarray(frame_arr, mode="RGB")
            if m.story_cue:
                fdraw = ImageDraw.Draw(pil_f, "RGBA")
                cw, ch = 560, 56
                cx_box = (self.cfg.width - cw) // 2
                cy_box = r25.board_y + self.cfg.board_size - 78
                col_fill = (239, 68, 68, 228) if m.classification == "blunder" else (16, 185, 129, 228) if m.classification in {"brilliant", "great", "checkmate"} else (15, 23, 42, 225)
                fdraw.rounded_rectangle([cx_box, cy_box, cx_box + cw, cy_box + ch], radius=26, fill=col_fill, outline=(255, 255, 255, 230), width=3)
                fdraw.text((self.cfg.width // 2, cy_box + ch // 2), m.story_cue.upper(), fill=(255, 255, 255, 255), font=r25.font_pill, anchor="mm")
            if captions:
                _draw_kinetic_caption_pil(pil_f, captions, t_sec, caption_font, y_center=1765)

            rgb = np.asarray(pil_f, dtype=np.uint8)
            wf = _hybrid_flash_alpha(t_sec, windows, total_sec)
            return _apply_opencv_vfx(rgb, spark_origin_xy=spark_xy, spark_age=spark_age, spark_color_rgb=spark_col, bloom_strength=0.22, flash_alpha=wf)

        try:
            with _AssetHTTPServer(self.assets_dir) as srv:
                url = f"http://127.0.0.1:{srv.port}/three/scene3d.html"
                with sync_playwright() as p:
                    browser, backend = _launch_chromium_webgl(p)
                    page = browser.new_page(viewport={"width": self.cfg.width, "height": self.cfg.height})
                    page_errors: list[str] = []
                    page.on("pageerror", lambda err: page_errors.append(str(err)))
                    page.goto(url, wait_until="networkidle")
                    page.wait_for_function("() => window.sceneModuleLoaded === true", timeout=15000)
                    page.evaluate("(cfg) => window.initScene(cfg)", scene_cfg)
                    if page_errors:
                        raise RuntimeError(f"Three.js init error: {page_errors[0]}")

                    print(f"[renderer_3d] Rendering {output_mp4.name} | mode={mode} | backend={backend} | {total_frames} frames @ {fps}fps", flush=True)

                    for frame_idx in range(total_frames):
                        t_sec = frame_idx / fps
                        use_3d = (mode == "pure3d") or _in_any_window(t_sec, windows)
                        if use_3d:
                            page.evaluate("(idx) => window.renderFrame(idx)", frame_idx)
                            jpg_bytes = page.screenshot(type="jpeg", quality=94)
                            arr_bgr = cv2.imdecode(np.frombuffer(jpg_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
                            rgb = cv2.cvtColor(arr_bgr, cv2.COLOR_BGR2RGB)
                            proc.stdin.write(rgb.tobytes())
                            three_count += 1
                        else:
                            rgb = render_25d_frame(frame_idx)
                            proc.stdin.write(rgb.tobytes())
                            vfx25_count += 1

                        if (frame_idx + 1) % max(1, fps * 4) == 0 or frame_idx + 1 == total_frames:
                            elapsed = time.perf_counter() - t0
                            print(f"  [{output_mp4.name}] {frame_idx + 1}/{total_frames} frames ({elapsed:.1f}s)", flush=True)

                    if page_errors:
                        print(f"[renderer_3d] Page warnings: {page_errors[:3]}", flush=True)
                    browser.close()
        finally:
            proc.stdin.close()
            rc = proc.wait()
            stderr_f.close()
            stderr_out = stderr_log.read_text(encoding="utf-8", errors="replace") if stderr_log.exists() else ""
            stderr_log.unlink(missing_ok=True)
            if rc != 0:
                video_target.unlink(missing_ok=True)
                raise RuntimeError(f"ffmpeg failed ({rc}):\n{stderr_out}")

        if has_audio and audio_wav_path is not None:
            mux_cmd = [
                "ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                "-i", str(video_target),
                "-i", str(audio_wav_path),
                "-c:v", "copy", "-c:a", "aac", "-ac", "2", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart", str(output_mp4),
            ]
            mux_res = subprocess.run(mux_cmd, capture_output=True, text=True)
            video_target.unlink(missing_ok=True)
            if mux_res.returncode != 0:
                raise RuntimeError(f"ffmpeg mux failed ({mux_res.returncode}):\n{mux_res.stderr}")

        render_time = round(time.perf_counter() - t0, 2)
        return Render3DStats(
            output_mp4=output_mp4,
            mode=mode,
            backend=backend,
            fps=fps,
            total_frames=total_frames,
            threejs_frames=three_count,
            vfx_25d_frames=vfx25_count,
            duration_sec=round(total_sec, 2),
            render_time_sec=render_time,
        )
