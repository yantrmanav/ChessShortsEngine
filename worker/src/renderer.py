"""1080x1920 60fps Pro-Edit Chess Renderer with Branding, Chaos Eval Bar & Checkmate Stamp."""

from __future__ import annotations

import io
import math
import subprocess
from pathlib import Path
from typing import Any

import chess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from src.analyzer import AnalyzedMove, GameAnalysis
from src.config import VideoConfig
from src.state import ThemePalette


PIECE_TO_FILENAME = {
    "P": "wP", "N": "wN", "B": "wB", "R": "wR", "Q": "wQ", "K": "wK",
    "p": "bP", "n": "bN", "b": "bB", "r": "bR", "q": "bQ", "k": "bK",
}
PIECE_VALUES = {"P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 0}


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex_to_rgba(hex_color: str, alpha: float) -> tuple[int, int, int, int]:
    r, g, b = _hex_to_rgb(hex_color)
    return r, g, b, int(max(0, min(255, round(alpha * 255))))


def _ease_in_out_cubic(t: float) -> float:
    """cubic-bezier(0.22, 1, 0.36, 1)-inspired snappy spring-ease curve."""
    t = max(0.0, min(1.0, t))
    # Approximate cubic-bezier(0.22, 1.0, 0.36, 1.0)
    return 1.0 - pow(1.0 - t, 3.2)


def _pop_spring(t: float) -> float:
    """Pop-in spring scale: 0 -> 1.15 -> 1.0."""
    t = max(0.0, min(1.0, t))
    if t < 0.65:
        return (t / 0.65) * 1.15
    return 1.15 - 0.15 * ((t - 0.65) / 0.35)


def _apply_25d_perspective(img: Image.Image, taper: float = 0.032) -> Image.Image:
    """Apply subtle 2.5D trapezoidal perspective tilt without losing square clarity."""
    w, h = img.size
    dx = w * taper
    # Map destination (w, h) back to source corners
    coeffs = _find_perspective_coeffs(
        [(dx, 0), (w - dx, 0), (w, h), (0, h)],
        [(0, 0), (w, 0), (w, h), (0, h)],
    )
    return img.transform((w, h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BILINEAR)


def _find_perspective_coeffs(dst_pts: list[tuple[float, float]], src_pts: list[tuple[float, float]]) -> list[float]:
    matrix = []
    for p1, p2 in zip(dst_pts, src_pts):
        matrix.append([p1[0], p1[1], 1, 0, 0, 0, -p2[0] * p1[0], -p2[0] * p1[1]])
        matrix.append([0, 0, 0, p1[0], p1[1], 1, -p2[1] * p1[0], -p2[1] * p1[1]])
    A = np.array(matrix, dtype=np.float64)
    B = np.array(src_pts, dtype=np.float64).reshape(8)
    res = np.linalg.lstsq(A, B, rcond=None)[0]
    return res.tolist()


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _rasterize_svg(svg_path: Path, width: int, height: int) -> Image.Image:
    svg_bytes = svg_path.read_bytes()
    try:
        import cairosvg

        png_bytes = cairosvg.svg2png(
            bytestring=svg_bytes, output_width=width, output_height=height
        )
        return Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    except (ImportError, OSError):
        pass

    import resvg_py

    png_bytes = resvg_py.svg_to_bytes(
        svg_string=svg_bytes.decode("utf-8"), width=width, height=height
    )
    return Image.open(io.BytesIO(png_bytes)).convert("RGBA")


class SpriteCache:
    def __init__(self, assets_dir: Path, square_size: int) -> None:
        self.assets_dir = assets_dir
        self.square_size = square_size
        self.pieces: dict[str, Image.Image] = {}
        self.piece_shadows: dict[str, Image.Image] = {}
        self.piece_glows: dict[str, Image.Image] = {}
        self.mini_pieces: dict[str, Image.Image] = {}
        self.badges: dict[str, Image.Image] = {}
        self.mascot: Image.Image | None = None
        self._load_all()

    def _load_all(self) -> None:
        piece_pad = int(self.square_size * 0.86)
        mini_size = 34
        for sym, fname in PIECE_TO_FILENAME.items():
            svg_path = self.assets_dir / "pieces" / f"{fname}.svg"
            if svg_path.exists():
                sp = _rasterize_svg(svg_path, piece_pad, piece_pad)
                self.pieces[sym] = sp
                # Pre-bake soft blurred drop shadow (blur=12px, opacity=0.35)
                alpha = sp.getchannel("A")
                shadow = Image.new("RGBA", sp.size, (0, 0, 0, 0))
                shadow_fill = Image.new("RGBA", sp.size, (0, 0, 0, 105))
                shadow.paste(shadow_fill, (0, 0), alpha)
                self.piece_shadows[sym] = shadow.filter(ImageFilter.GaussianBlur(radius=6))
                # Pre-bake 3D studio rim-glow aura for active/hero pieces
                glow = Image.new("RGBA", sp.size, (0, 0, 0, 0))
                glow_col = (125, 211, 252, 130) if sym.isupper() else (167, 243, 208, 110)
                glow.paste(Image.new("RGBA", sp.size, glow_col), (0, 0), alpha)
                self.piece_glows[sym] = glow.filter(ImageFilter.GaussianBlur(radius=8))
                self.mini_pieces[sym] = _rasterize_svg(svg_path, mini_size, mini_size)

        badge_map = {
            "!!": "brilliant",
            "!": "great",
            "?!": "inaccuracy",
            "?": "mistake",
            "??": "blunder",
            "#": "checkmate",
        }
        badge_size = int(self.square_size * 0.40)
        for badge_key, bname in badge_map.items():
            svg_path = self.assets_dir / "badges" / f"{bname}.svg"
            if svg_path.exists():
                self.badges[badge_key] = _rasterize_svg(svg_path, badge_size, badge_size)

        mascot_path = self.assets_dir / "mascot.png"
        if mascot_path.exists():
            raw = Image.open(mascot_path).convert("RGBA").resize((42, 42), Image.Resampling.LANCZOS)
            mask = Image.new("L", (42, 42), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, 41, 41], fill=255)
            raw.putalpha(mask)
            self.mascot = raw


def _square_to_board_xy(square: int, flip_board: bool, sq_size: int) -> tuple[float, float]:
    file_idx = chess.square_file(square)
    rank_idx = chess.square_rank(square)
    col = (7 - file_idx) if flip_board else file_idx
    row = rank_idx if flip_board else (7 - rank_idx)
    return col * sq_size, row * sq_size


def _draw_arrow(
    overlay: Image.Image,
    from_sq: int,
    to_sq: int,
    color_name: str,
    flip_board: bool,
    sq_size: int,
) -> None:
    draw = ImageDraw.Draw(overlay)
    fx, fy = _square_to_board_xy(from_sq, flip_board, sq_size)
    tx, ty = _square_to_board_xy(to_sq, flip_board, sq_size)
    x1, y1 = fx + sq_size / 2, fy + sq_size / 2
    x2, y2 = tx + sq_size / 2, ty + sq_size / 2

    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-3:
        return
    ux, uy = dx / length, dy / length
    head_len = sq_size * 0.34
    head_width = sq_size * 0.24
    shaft_width = max(10, int(sq_size * 0.12))

    sx2, sy2 = x2 - ux * (head_len * 0.75), y2 - uy * (head_len * 0.75)
    rgba = (34, 197, 94, 185) if color_name == "green" else (239, 68, 68, 185)
    draw.line([(x1, y1), (sx2, sy2)], fill=rgba, width=shaft_width)

    px, py = -uy, ux
    base_x, base_y = x2 - ux * head_len, y2 - uy * head_len
    draw.polygon(
        [
            (x2, y2),
            (base_x + px * head_width, base_y + py * head_width),
            (base_x - px * head_width, base_y - py * head_width),
        ],
        fill=rgba,
    )


def _compute_material_and_captures(board: chess.Board) -> tuple[int, list[str], list[str]]:
    starting = {"P": 8, "N": 2, "B": 2, "R": 2, "Q": 1, "p": 8, "n": 2, "b": 2, "r": 2, "q": 1}
    current: dict[str, int] = {k: 0 for k in starting}
    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if piece and piece.symbol() in current:
            current[piece.symbol()] += 1

    cap_w = [s for s in ("q", "r", "b", "n", "p") for _ in range(max(0, starting[s] - current[s]))]
    cap_b = [s for s in ("Q", "R", "B", "N", "P") for _ in range(max(0, starting[s] - current[s]))]
    w_mat = sum(current[s] * PIECE_VALUES[s] for s in ("P", "N", "B", "R", "Q"))
    b_mat = sum(current[s.lower()] * PIECE_VALUES[s] for s in ("P", "N", "B", "R", "Q"))
    return w_mat - b_mat, cap_w, cap_b


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for w in words:
        trial = f"{current} {w}".strip()
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = w
    if current:
        lines.append(current)
    return lines[:2]


class VideoRenderer:
    """Renders 1080x1920 60fps H.264 MP4s via Pillow + ffmpeg."""

    def __init__(
        self,
        video_cfg: VideoConfig,
        assets_dir: Path,
        theme: ThemePalette,
        channel_handle: str = "@moon.struckboy",
    ) -> None:
        self.cfg = video_cfg
        self.theme = theme
        self.channel_handle = channel_handle
        self.sq_size = video_cfg.board_size // 8
        self.sprites = SpriteCache(assets_dir, self.sq_size)
        bsize = video_cfg.board_size
        yy, xx = np.ogrid[: bsize * 2, : bsize * 2]
        dist2 = ((xx - bsize) ** 2 + (yy - bsize) ** 2) / ((self.sq_size * 2.8) ** 2)
        self._spot_kernel = np.exp(-0.65 * dist2).astype(np.float32)

        self.font_hook = _load_font(52, bold=True)
        self.font_pill = _load_font(28, bold=True)
        self.font_player = _load_font(32, bold=True)
        self.font_meta = _load_font(30, bold=True)
        self.font_watermark = _load_font(26, bold=True)
        self.font_banner = _load_font(56, bold=True)
        self.font_puzzle = _load_font(34, bold=True)
        self.font_roast = _load_font(36, bold=True)
        self.font_stamp = _load_font(26, bold=True)

        self.board_x = 90
        self.board_y = 430
        self.eval_x = 26
        self.eval_y = 430
        self.eval_w = video_cfg.eval_bar_width
        self.eval_h = video_cfg.board_size

    def _build_static_background(self, analysis: GameAnalysis, hook_title: str) -> Image.Image:
        bg_rgb = _hex_to_rgb(self.theme.bg)
        canvas = Image.new("RGBA", (self.cfg.width, self.cfg.height), (*bg_rgb, 255))
        draw = ImageDraw.Draw(canvas)

        clean_title = hook_title.replace("#Shorts", "").replace("#shorts", "").strip()

        # Format pill
        pill_text = analysis.game.format_pill
        pb = draw.textbbox((0, 0), pill_text, font=self.font_pill)
        pw, ph = (pb[2] - pb[0]) + 48, 48
        px, py = (self.cfg.width - pw) // 2, 126
        draw.rounded_rectangle([px, py, px + pw, py + ph], radius=24, fill=_hex_to_rgb(self.theme.pill_bg))
        draw.text((self.cfg.width // 2, py + ph // 2), pill_text, fill=_hex_to_rgb(self.theme.pill_text), font=self.font_pill, anchor="mm")

        # Hook title
        lines = _wrap_text(draw, clean_title, self.font_hook, self.cfg.width - 120)
        y_text = 225 if len(lines) == 1 else 205
        for line in lines:
            draw.text((self.cfg.width // 2, y_text), line, fill=_hex_to_rgb(self.theme.text_primary), font=self.font_hook, anchor="mm")
            y_text += 64

        # Top anonymous player ("Opponent")
        draw.text((self.board_x, self.board_y - 38), analysis.game.top_player_label, fill=_hex_to_rgb(self.theme.text_secondary), font=self.font_player, anchor="lm")

        # Bottom anonymous player ("You") + Mascot Avatar
        bottom_y = self.board_y + self.cfg.board_size + 42
        text_x = self.board_x
        if self.sprites.mascot is not None:
            canvas.alpha_composite(self.sprites.mascot, (self.board_x, bottom_y - 21))
            text_x += 54
        draw.text((text_x, bottom_y), analysis.game.bottom_player_label, fill=_hex_to_rgb(self.theme.text_primary), font=self.font_player, anchor="lm")

        # Subtle 2.5D board lip / extruded bottom bevel in theme's dark frame color
        dark_sq = _hex_to_rgb(self.theme.dark_square)
        lip_rgb = (max(0, dark_sq[0] // 2), max(0, dark_sq[1] // 2), max(0, dark_sq[2] // 2))
        draw.rectangle(
            [self.board_x, self.board_y + self.cfg.board_size, self.board_x + self.cfg.board_size, self.board_y + self.cfg.board_size + 14],
            fill=(*lip_rgb, 255),
        )

        # Subtle channel watermark centered just below the board
        if self.channel_handle:
            draw.text(
                (self.cfg.width // 2, self.board_y + self.cfg.board_size + 46),
                self.channel_handle,
                fill=_hex_to_rgba(self.theme.text_secondary, 0.45),
                font=self.font_watermark,
                anchor="mm",
            )

        rgb = canvas.convert("RGB")
        if self.cfg.enable_film_grain_vignette:
            arr = np.asarray(rgb, dtype=np.int16)
            # 2.5% subtle film grain
            rng = np.random.default_rng(7)
            grain = rng.integers(-6, 7, size=(self.cfg.height, self.cfg.width, 1), dtype=np.int16)
            # Soft outer radial vignette
            yy, xx = np.ogrid[: self.cfg.height, : self.cfg.width]
            dist = ((xx - self.cfg.width / 2) / (self.cfg.width * 0.65)) ** 2 + ((yy - self.cfg.height / 2) / (self.cfg.height * 0.6)) ** 2
            vig = np.clip(1.0 - 0.22 * np.clip(dist - 0.45, 0.0, 1.0), 0.72, 1.0)[..., None]
            arr = np.clip((arr * vig + grain), 0, 255).astype(np.uint8)
            return Image.fromarray(arr, mode="RGB")
        return rgb

    def _build_base_board(self, flip_board: bool = False) -> Image.Image:
        bsize = self.cfg.board_size
        board_img = Image.new("RGB", (bsize, bsize), (0, 0, 0))
        draw = ImageDraw.Draw(board_img)
        light_rgb = _hex_to_rgb(self.theme.light_square)
        dark_rgb = _hex_to_rgb(self.theme.dark_square)
        coord_font = _load_font(18, bold=True)
        files = "hgfedcba" if flip_board else "abcdefgh"
        ranks = "12345678" if flip_board else "87654321"
        for row in range(8):
            for col in range(8):
                is_light = (row + col) % 2 == 0
                color = light_rgb if is_light else dark_rgb
                inv_color = dark_rgb if is_light else light_rgb
                x0, y0 = col * self.sq_size, row * self.sq_size
                draw.rectangle([x0, y0, x0 + self.sq_size, y0 + self.sq_size], fill=color)
                if col == 0:
                    draw.text((x0 + 5, y0 + 4), ranks[row], fill=inv_color, font=coord_font)
                if row == 7:
                    draw.text((x0 + self.sq_size - 15, y0 + self.sq_size - 22), files[col], fill=inv_color, font=coord_font)
        return board_img

    def _draw_eval_bar(self, canvas: Image.Image, eval_cp: int, flip_board: bool, chaos_active: bool) -> None:
        clamped = max(-1000, min(1000, eval_cp))
        white_frac = 0.5 + 0.45 * math.tanh(clamped / 450.0)
        draw = ImageDraw.Draw(canvas)

        x0, y0 = self.eval_x, self.eval_y
        x1, y1 = x0 + self.eval_w, y0 + self.eval_h
        white_rgb = _hex_to_rgb(self.theme.eval_white)
        black_rgb = _hex_to_rgb(self.theme.eval_black)

        if not flip_board:
            split_y = int(y1 - white_frac * self.eval_h)
            draw.rectangle([x0, y0, x1, split_y], fill=(*black_rgb, 255))
            draw.rectangle([x0, split_y, x1, y1], fill=(*white_rgb, 255))
        else:
            split_y = int(y0 + white_frac * self.eval_h)
            draw.rectangle([x0, y0, x1, split_y], fill=(*white_rgb, 255))
            draw.rectangle([x0, split_y, x1, y1], fill=(*black_rgb, 255))

        if chaos_active:
            # Chaos Eval Bar: neon crimson (#FF2A55) glow
            draw.rectangle([x0 - 4, y0 - 4, x1 + 4, y1 + 4], outline=(255, 42, 85, 110), width=4)
            draw.rectangle([x0, y0, x1, y1], outline=(255, 42, 85, 255), width=4)
        else:
            draw.rectangle([x0, y0, x1, y1], outline=(100, 116, 139, 160), width=2)

        # Crisp live numeric eval readout inside the eval bar
        eval_val = eval_cp / 100.0
        if abs(eval_cp) >= 9000:
            eval_str = "M"
        else:
            eval_str = f"{abs(eval_val):.1f}" if abs(eval_val) < 10 else f"{int(abs(eval_val))}"
        eval_font = _load_font(15, bold=True)
        if eval_cp >= 0:
            txt_y = y0 + 18 if flip_board else y1 - 18
            txt_col = (15, 23, 42, 255)
        else:
            txt_y = y1 - 18 if flip_board else y0 + 18
            txt_col = (248, 250, 252, 255)
        draw.text(((x0 + x1) // 2, txt_y), eval_str, fill=txt_col, font=eval_font, anchor="mm")

    def _draw_bottom_hud(self, canvas: Image.Image, board: chess.Board, move_num: int, total_moves: int, flip_board: bool) -> None:
        draw = ImageDraw.Draw(canvas)
        mat_diff, cap_w, cap_b = _compute_material_and_captures(board)
        user_caps = cap_b if flip_board else cap_w
        opp_caps = cap_w if flip_board else cap_b
        user_adv = -mat_diff if flip_board else mat_diff

        hud_y = 1525
        x_cursor = self.board_x
        for sym in user_caps[:12]:
            sprite = self.sprites.mini_pieces.get(sym)
            if sprite:
                canvas.paste(sprite, (x_cursor, hud_y), sprite)
                x_cursor += 26
        if user_adv > 0:
            draw.text((x_cursor + 10, hud_y + 16), f"+{user_adv}", fill=_hex_to_rgb(self.theme.text_primary), font=self.font_meta, anchor="lm")

        if opp_caps or user_adv < 0:
            rx = self.board_x + self.cfg.board_size
            if user_adv < 0:
                draw.text((rx, hud_y + 16), f"+{-user_adv}", fill=_hex_to_rgb(self.theme.text_secondary), font=self.font_meta, anchor="rm")
                rx -= 58
            for sym in opp_caps[:10]:
                sprite = self.sprites.mini_pieces.get(sym)
                if sprite:
                    rx -= 26
                    canvas.paste(sprite, (rx, hud_y), sprite)

        draw.text((self.cfg.width // 2, 1650), f"Move {move_num} / {total_moves}", fill=_hex_to_rgb(self.theme.text_secondary), font=self.font_meta, anchor="mm")

    def _draw_checkmate_stamp(self, board_img: Image.Image, king_sq: int | None, flip_board: bool) -> Image.Image:
        """Overlay a tilted crown + CHECKMATE stamp over the defeated King square."""
        if king_sq is None:
            return board_img
        kx, ky = _square_to_board_xy(king_sq, flip_board, self.sq_size)
        cx, cy = int(kx + self.sq_size / 2), int(ky + self.sq_size / 2)

        stamp = Image.new("RGBA", (220, 110), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(stamp)
        # Crown polygon
        crown_pts = [(75, 42), (82, 16), (98, 32), (110, 10), (122, 32), (138, 16), (145, 42)]
        sdraw.polygon(crown_pts, fill=(250, 204, 21, 255), outline=(15, 23, 42, 255))
        # Pill
        sdraw.rounded_rectangle([12, 46, 208, 94], radius=18, fill=(239, 68, 68, 245), outline=(255, 255, 255, 240), width=3)
        sdraw.text((110, 70), "CHECKMATE", fill=(255, 255, 255, 255), font=self.font_stamp, anchor="mm")

        rotated = stamp.rotate(-12, resample=Image.Resampling.BICUBIC, expand=True)
        px = max(4, min(self.cfg.board_size - rotated.width - 4, cx - rotated.width // 2))
        py = max(4, min(self.cfg.board_size - rotated.height - 4, cy - rotated.height // 2))
        out = board_img.copy()
        out.paste(rotated, (px, py), rotated)
        return out

    def _render_board_frame(
        self,
        base_board: Image.Image,
        board: chess.Board,
        flip_board: bool,
        highlight_squares: tuple[int, int] | None,
        highlight_alpha_scale: float = 1.0,
        anim_move: AnalyzedMove | None = None,
        anim_progress: float = 1.0,
        tactical_arrow: tuple[int, int, str] | None = None,
        badge_info: tuple[int, str, float] | None = None,
        puzzle_pulse: float | None = None,
        puzzle_sq: int | None = None,
        shockwave_progress: float | None = None,
        shockwave_sq: int | None = None,
        check_king_sq: int | None = None,
        checker_sq: int | None = None,
        telegraph_sq: int | None = None,
        telegraph_pulse: float = 0.0,
        spotlight_sq: int | None = None,
        spotlight_strength: float = 0.20,
        zoom: float = 1.0,
        zoom_center_sq: int | None = None,
        zoom_center_xy: tuple[float, float] | None = None,
        perspective_taper: float = 0.0,
        checkmate_king_sq: int | None = None,
    ) -> Image.Image:
        board_img = base_board.copy()
        needs_overlay = (
            highlight_squares is not None
            or (puzzle_pulse is not None and puzzle_sq is not None)
            or (shockwave_progress is not None and shockwave_sq is not None)
            or check_king_sq is not None
            or (telegraph_sq is not None and telegraph_pulse > 0)
        )
        if needs_overlay:
            overlay = Image.new("RGBA", board_img.size, (0, 0, 0, 0))
            odraw = ImageDraw.Draw(overlay)
            if highlight_squares is not None:
                hl_rgba = _hex_to_rgba(self.theme.highlight_hex, self.theme.highlight_alpha * highlight_alpha_scale)
                for idx_sq, sq in enumerate(highlight_squares):
                    sx, sy = _square_to_board_xy(sq, flip_board, self.sq_size)
                    odraw.rectangle([sx, sy, sx + self.sq_size, sy + self.sq_size], fill=hl_rgba)
                    if idx_sq == 1:
                        # Subtle neon rim glow on destination square
                        rim_rgb = _hex_to_rgb(self.theme.pill_text)
                        odraw.rectangle(
                            [sx + 2, sy + 2, sx + self.sq_size - 2, sy + self.sq_size - 2],
                            outline=(*rim_rgb, int(190 * highlight_alpha_scale)),
                            width=4,
                        )

            if check_king_sq is not None and self.cfg.enable_check_pin_telegraph:
                kx, ky = _square_to_board_xy(check_king_sq, flip_board, self.sq_size)
                odraw.ellipse(
                    [kx + 4, ky + 4, kx + self.sq_size - 4, ky + self.sq_size - 4],
                    fill=(239, 68, 68, 125),
                    outline=(248, 113, 113, 235),
                    width=5,
                )

            if telegraph_sq is not None and telegraph_pulse > 0 and self.cfg.enable_check_pin_telegraph:
                tx, ty = _square_to_board_xy(telegraph_sq, flip_board, self.sq_size)
                tcx, tcy = tx + self.sq_size / 2, ty + self.sq_size / 2
                tr = self.sq_size * (0.44 + 0.06 * math.sin(telegraph_pulse * math.pi * 6))
                odraw.ellipse([tcx - tr, tcy - tr, tcx + tr, tcy + tr], outline=(249, 115, 22, 215), width=5)

            if puzzle_pulse is not None and puzzle_sq is not None:
                px, py = _square_to_board_xy(puzzle_sq, flip_board, self.sq_size)
                cx, cy = px + self.sq_size / 2, py + self.sq_size / 2
                radius = self.sq_size * (0.42 + 0.08 * math.sin(puzzle_pulse * math.pi * 4))
                ring_alpha = int(160 + 90 * abs(math.sin(puzzle_pulse * math.pi * 4)))
                odraw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=(250, 204, 21, ring_alpha), width=6)

            if shockwave_progress is not None and shockwave_sq is not None and self.cfg.enable_shockwave_and_shake:
                sx, sy = _square_to_board_xy(shockwave_sq, flip_board, self.sq_size)
                scx, scy = sx + self.sq_size / 2, sy + self.sq_size / 2
                scale_r = 0.4 + 0.9 * shockwave_progress
                sr = self.sq_size * 0.5 * scale_r
                s_alpha = int(220 * (1.0 - shockwave_progress))
                odraw.ellipse([scx - sr, scy - sr, scx + sr, scy + sr], outline=(255, 255, 255, s_alpha), width=6)

            board_img.paste(overlay, (0, 0), overlay)

        moving_dest = anim_move.to_square if (anim_move and anim_progress < 1.0) else None
        moving_src = anim_move.from_square if (anim_move and anim_progress < 1.0) else None

        for sq in chess.SQUARES:
            if sq == moving_src or sq == moving_dest:
                continue
            piece = board.piece_at(sq)
            if piece is None:
                continue
            sprite = self.sprites.pieces.get(piece.symbol())
            if sprite:
                sx, sy = _square_to_board_xy(sq, flip_board, self.sq_size)
                offset = (self.sq_size - sprite.width) // 2
                if self.cfg.enable_piece_lift_shadow:
                    sh = self.sprites.piece_shadows.get(piece.symbol())
                    if sh is not None:
                        sh_off = (self.sq_size - sh.width) // 2
                        board_img.paste(sh, (int(sx + sh_off), int(sy + sh_off + 4)), sh)
                board_img.paste(sprite, (int(sx + offset), int(sy + offset)), sprite)

        if anim_move is not None and anim_progress < 1.0:
            eased = _ease_in_out_cubic(anim_progress)
            fx, fy = _square_to_board_xy(anim_move.from_square, flip_board, self.sq_size)
            tx, ty = _square_to_board_xy(anim_move.to_square, flip_board, self.sq_size)
            cx, cy = fx + (tx - fx) * eased, fy + (ty - fy) * eased

            lift_sin = math.sin(math.pi * anim_progress)
            # Knight parabolic arc
            if anim_move.piece_symbol.upper() == "N" and self.cfg.enable_piece_lift_shadow:
                cy -= 28.0 * lift_sin

            sprite = self.sprites.pieces.get(anim_move.piece_symbol)
            if sprite:
                if self.cfg.enable_piece_lift_shadow:
                    lift_scale = 1.0 + 0.14 * lift_sin
                    glow = self.sprites.piece_glows.get(anim_move.piece_symbol)
                    if glow is not None:
                        gw = max(1, int(round(glow.width * lift_scale)))
                        gh = max(1, int(round(glow.height * lift_scale)))
                        gl_scaled = glow.resize((gw, gh), Image.Resampling.BILINEAR)
                        gl_off = (self.sq_size - gw) // 2
                        board_img.paste(gl_scaled, (int(cx + gl_off), int(cy + gl_off - 6 * lift_sin)), gl_scaled)
                    shadow = self.sprites.piece_shadows.get(anim_move.piece_symbol)
                    if shadow is not None:
                        sh_off = (self.sq_size - shadow.width) // 2
                        board_img.paste(shadow, (int(cx + sh_off), int(cy + sh_off + 6 + 8 * lift_sin)), shadow)
                    new_w = max(1, int(round(sprite.width * lift_scale)))
                    new_h = max(1, int(round(sprite.height * lift_scale)))
                    lifted = sprite.resize((new_w, new_h), Image.Resampling.BICUBIC)
                    offset = (self.sq_size - lifted.width) // 2
                    board_img.paste(lifted, (int(cx + offset), int(cy + offset - 6 * lift_sin)), lifted)
                else:
                    offset = (self.sq_size - sprite.width) // 2
                    board_img.paste(sprite, (int(cx + offset), int(cy + offset)), sprite)

        if check_king_sq is not None and checker_sq is not None and self.cfg.enable_check_pin_telegraph:
            chk_layer = Image.new("RGBA", board_img.size, (0, 0, 0, 0))
            _draw_arrow(chk_layer, checker_sq, check_king_sq, "red", flip_board, self.sq_size)
            board_img.paste(chk_layer, (0, 0), chk_layer)

        if tactical_arrow is not None:
            arrow_layer = Image.new("RGBA", board_img.size, (0, 0, 0, 0))
            _draw_arrow(arrow_layer, tactical_arrow[0], tactical_arrow[1], tactical_arrow[2], flip_board, self.sq_size)
            board_img.paste(arrow_layer, (0, 0), arrow_layer)

        if badge_info is not None:
            bsq, bkey, b_prog = badge_info
            bsprite = self.sprites.badges.get(bkey)
            if bsprite:
                pop = _pop_spring(b_prog)
                bw = max(1, int(round(bsprite.width * pop)))
                bh = max(1, int(round(bsprite.height * pop)))
                scaled_b = bsprite.resize((bw, bh), Image.Resampling.BILINEAR)
                bx, by = _square_to_board_xy(bsq, flip_board, self.sq_size)
                pos_x = max(0, min(self.cfg.board_size - bw, int(bx + self.sq_size - bw * 0.85)))
                pos_y = max(0, min(self.cfg.board_size - bh, int(by - bh * 0.15)))
                board_img.paste(scaled_b, (pos_x, pos_y), scaled_b)

        if checkmate_king_sq is not None:
            board_img = self._draw_checkmate_stamp(board_img, checkmate_king_sq, flip_board)

        if spotlight_strength > 0.01:
            bsize = self.cfg.board_size
            if spotlight_sq is not None:
                sx, sy = _square_to_board_xy(spotlight_sq, flip_board, self.sq_size)
                fx, fy = int(round(sx + self.sq_size / 2)), int(round(sy + self.sq_size / 2))
            else:
                fx, fy = bsize // 2, bsize // 2
            fx = max(0, min(bsize, fx))
            fy = max(0, min(bsize, fy))
            spot = self._spot_kernel[bsize - fy : 2 * bsize - fy, bsize - fx : 2 * bsize - fx]
            gain = (1.0 - spotlight_strength) + (spotlight_strength + 0.08) * spot
            b_arr = np.asarray(board_img, dtype=np.float32) * gain[..., None]
            board_img = Image.fromarray(np.clip(b_arr, 0, 255).astype(np.uint8), mode="RGB")

        if zoom > 1.001:
            bsize = self.cfg.board_size
            crop_w, crop_h = bsize / zoom, bsize / zoom
            if zoom_center_xy is not None:
                cx, cy = zoom_center_xy
            elif zoom_center_sq is not None:
                zx, zy = _square_to_board_xy(zoom_center_sq, flip_board, self.sq_size)
                cx, cy = zx + self.sq_size / 2, zy + self.sq_size / 2
                # Snap gently toward active 4x4 quadrant center so viewers keep spatial orientation
                if self.cfg.enable_smart_quadrant_zoom:
                    qx = bsize * (0.28 if cx < bsize / 2 else 0.72)
                    qy = bsize * (0.28 if cy < bsize / 2 else 0.72)
                    cx = 0.55 * qx + 0.45 * cx
                    cy = 0.55 * qy + 0.45 * cy
            else:
                cx, cy = bsize / 2, bsize / 2
            left = max(0.0, min(bsize - crop_w, cx - crop_w / 2))
            top = max(0.0, min(bsize - crop_h, cy - crop_h / 2))
            board_img = board_img.crop((left, top, left + crop_w, top + crop_h)).resize((bsize, bsize), Image.Resampling.BICUBIC)

        if perspective_taper > 0.002 and self.cfg.enable_25d_perspective:
            board_img = _apply_25d_perspective(board_img, taper=perspective_taper)

        return board_img

    def render_to_mp4(
        self,
        analysis: GameAnalysis,
        hook_title: str,
        output_mp4: Path,
        audio_wav_path: Path | None = None,
        roast_popup: str = "",
        flash_hook_text: str = "",
        cta_overlay: str = "",
    ) -> Path:
        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        static_bg = self._build_static_background(analysis, hook_title)
        base_board = self._build_base_board(flip_board=analysis.game.flip_board)

        fps = self.cfg.fps
        flip = analysis.game.flip_board
        total_moves = analysis.moves[-1].move_number if analysis.moves else 0

        has_audio = bool(audio_wav_path and audio_wav_path.exists())
        video_target = output_mp4.with_suffix(".video.mp4") if has_audio else output_mp4

        cmd = [
            "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24", "-s", f"{self.cfg.width}x{self.cfg.height}",
            "-r", str(fps), "-i", "-", "-an",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
            "-crf", "20",
        ]
        if not has_audio:
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(str(video_target))

        stderr_log = output_mp4.with_suffix(".ffmpeg.log")
        stderr_f = open(stderr_log, "wb")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=stderr_f)
        assert proc.stdin is not None

        static_bg_arr = np.asarray(static_bg, dtype=np.uint8)
        bg_rgb = _hex_to_rgb(self.theme.bg)
        hud_y0, hud_y1 = 1510, 1700
        hud_base = Image.fromarray(static_bg_arr[hud_y0:hud_y1, :], mode="RGB")

        total_play_frames = max(
            1,
            max(0, int(round(getattr(analysis, "flash_hook_sec", 0.0) * fps)))
            + sum(
                (max(1, int(round(m.freeze_before_sec * fps))) if m.freeze_before_sec > 0 else 0)
                + max(2, int(round(m.duration_sec * fps)))
                for m in analysis.moves
            )
            + max(1, int(round(analysis.end_hold_sec * fps))),
        )

        def compose_and_write(
            board_rgb: Image.Image,
            eval_cp: int,
            chaos_active: bool,
            board_obj: chess.Board,
            move_num: int,
            dx: int = 0,
            dy: int = 0,
            overlay_fn: Any = None,
            progress_frac: float = 0.0,
        ) -> None:
            frame_arr = static_bg_arr.copy()
            by0 = self.board_y + dy
            bx0 = self.board_x + dx
            b_arr = np.asarray(board_rgb, dtype=np.uint8)
            frame_arr[by0 : by0 + self.cfg.board_size, bx0 : bx0 + self.cfg.board_size] = b_arr

            # Sleek 5px retention progress bar along bottom edge of board
            if progress_frac > 0.0:
                prog_w = max(2, min(self.cfg.board_size, int(round(self.cfg.board_size * min(1.0, progress_frac)))))
                accent_rgb = _hex_to_rgb(self.theme.pill_text)
                pb_y0 = self.board_y + self.cfg.board_size
                frame_arr[pb_y0 : pb_y0 + 5, self.board_x : self.board_x + prog_w] = accent_rgb

            # Eval bar (tiny 48x968 region)
            ev_img = Image.new("RGB", (self.eval_w + 16, self.eval_h + 16), bg_rgb)
            clamped = max(-1000, min(1000, eval_cp))
            white_frac = 0.5 + 0.45 * math.tanh(clamped / 450.0)
            edraw = ImageDraw.Draw(ev_img)
            ex0, ey0, ex1, ey1 = 8, 8, 8 + self.eval_w, 8 + self.eval_h
            w_rgb, b_rgb = _hex_to_rgb(self.theme.eval_white), _hex_to_rgb(self.theme.eval_black)
            if not flip:
                sy = int(ey1 - white_frac * self.eval_h)
                edraw.rectangle([ex0, ey0, ex1, sy], fill=b_rgb)
                edraw.rectangle([ex0, sy, ex1, ey1], fill=w_rgb)
            else:
                sy = int(ey0 + white_frac * self.eval_h)
                edraw.rectangle([ex0, ey0, ex1, sy], fill=w_rgb)
                edraw.rectangle([ex0, sy, ex1, ey1], fill=b_rgb)
            if chaos_active:
                edraw.rectangle([ex0 - 4, ey0 - 4, ex1 + 4, ey1 + 4], outline=(255, 42, 85), width=4)
            else:
                edraw.rectangle([ex0, ey0, ex1, ey1], outline=(100, 116, 139), width=2)
            frame_arr[self.eval_y - 8 : self.eval_y + self.eval_h + 8, self.eval_x - 8 : self.eval_x + self.eval_w + 8] = np.asarray(ev_img, dtype=np.uint8)

            # Bottom HUD (tiny 1080x190 region)
            hud_img = hud_base.copy()
            hdraw = ImageDraw.Draw(hud_img)
            mat_diff, cap_w, cap_b = _compute_material_and_captures(board_obj)
            user_caps = cap_b if flip else cap_w
            opp_caps = cap_w if flip else cap_b
            user_adv = -mat_diff if flip else mat_diff
            hy = 15
            xc = self.board_x
            for sym in user_caps[:12]:
                sp = self.sprites.mini_pieces.get(sym)
                if sp:
                    hud_img.paste(sp, (xc, hy), sp)
                    xc += 26
            if user_adv > 0:
                hdraw.text((xc + 10, hy + 16), f"+{user_adv}", fill=_hex_to_rgb(self.theme.text_primary), font=self.font_meta, anchor="lm")
            if opp_caps or user_adv < 0:
                rx = self.board_x + self.cfg.board_size
                if user_adv < 0:
                    hdraw.text((rx, hy + 16), f"+{-user_adv}", fill=_hex_to_rgb(self.theme.text_secondary), font=self.font_meta, anchor="rm")
                    rx -= 58
                for sym in opp_caps[:10]:
                    sp = self.sprites.mini_pieces.get(sym)
                    if sp:
                        rx -= 26
                        hud_img.paste(sp, (rx, hy), sp)
            hdraw.text((self.cfg.width // 2, 140), f"Move {move_num} / {total_moves}", fill=_hex_to_rgb(self.theme.text_secondary), font=self.font_meta, anchor="mm")
            frame_arr[hud_y0:hud_y1, :] = np.asarray(hud_img, dtype=np.uint8)

            if overlay_fn is not None:
                pil_frame = Image.fromarray(frame_arr, mode="RGB")
                overlay_fn(pil_frame)
                proc.stdin.write(pil_frame.tobytes())
            else:
                proc.stdin.write(frame_arr.tobytes())

        board_before = chess.Board()
        prev_highlight: tuple[int, int] | None = None
        curr_eval = analysis.moves[0].eval_before_cp if analysis.moves else 0
        last_chaos = False
        shake_pattern = [(-6, 4), (6, -4), (-4, 2)]
        elapsed_frames = 0
        intro_badge_frames = int(1.5 * fps)
        eco_prefix = f"{analysis.game.eco_code} • " if analysis.game.eco_code else ""
        genre_label = analysis.video_genre.replace("_", " ").title()
        intro_badge_text = f"{eco_prefix}{analysis.game.opening_name} | {genre_label}"[:56]

        def _draw_intro_hook_badge(pil_f: Image.Image) -> None:
            fdraw = ImageDraw.Draw(pil_f, "RGBA")
            bw, bh = 860, 54
            bx = (self.cfg.width - bw) // 2
            by = self.board_y + 18
            fdraw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=27, fill=(15, 23, 42, 220), outline=(56, 189, 248, 220), width=2)
            fdraw.text((self.cfg.width // 2, by + bh // 2), intro_badge_text, fill=(248, 250, 252, 255), font=self.font_pill, anchor="mm")

        curr_zoom = 1.0
        curr_cam_x = self.cfg.board_size / 2
        curr_cam_y = self.cfg.board_size / 2

        try:
            # 0. Cold-Open Climax Flash Hook (In Media Res 0.0s - 1.35s) to stop the scroll
            flash_frames = max(0, int(round(getattr(analysis, "flash_hook_sec", 0.0) * fps)))
            if flash_frames > 0 and analysis.moves:
                f_idx = min(len(analysis.moves) - 1, max(0, getattr(analysis, "flash_hook_move_index", 0)))
                f_move = analysis.moves[f_idx]
                f_board = chess.Board(f_move.fen_before)
                f_banner = (flash_hook_text or "WAIT FOR THIS MOVE!").upper()[:36]
                f_zx, f_zy = _square_to_board_xy(f_move.from_square, flip, self.sq_size)
                f_tx = self.cfg.board_size * (0.28 if (f_zx + self.sq_size / 2) < self.cfg.board_size / 2 else 0.72)
                f_ty = self.cfg.board_size * (0.28 if (f_zy + self.sq_size / 2) < self.cfg.board_size / 2 else 0.72)

                def _draw_cold_open_overlay(pil_f: Image.Image) -> None:
                    fdraw = ImageDraw.Draw(pil_f, "RGBA")
                    bw, bh = 860, 74
                    bx = (self.cfg.width - bw) // 2
                    by = self.board_y + 24
                    fdraw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=34, fill=(15, 23, 42, 238), outline=(250, 204, 21, 255), width=4)
                    fdraw.text((self.cfg.width // 2, by + bh // 2), f_banner, fill=(250, 204, 21, 255), font=self.font_puzzle, anchor="mm")
                    sw, sh = 580, 52
                    sx = (self.cfg.width - sw) // 2
                    sy = self.board_y + self.cfg.board_size - 86
                    fdraw.rounded_rectangle([sx, sy, sx + sw, sy + sh], radius=24, fill=(239, 68, 68, 235), outline=(255, 255, 255, 230), width=3)
                    fdraw.text((self.cfg.width // 2, sy + sh // 2), "WATCH HOW IT HAPPENED >>", fill=(255, 255, 255, 255), font=self.font_pill, anchor="mm")

                for f in range(flash_frames):
                    t = f / flash_frames
                    f_zoom = 1.18 + 0.06 * math.sin(t * math.pi)
                    b_img = self._render_board_frame(
                        base_board, f_board, flip, (f_move.from_square, f_move.to_square),
                        puzzle_pulse=t, puzzle_sq=f_move.from_square,
                        spotlight_sq=f_move.from_square, spotlight_strength=0.46,
                        zoom=f_zoom, zoom_center_xy=(f_tx, f_ty),
                        perspective_taper=0.044,
                    )
                    compose_and_write(
                        b_img, f_move.eval_before_cp, True, f_board, f_move.move_number,
                        overlay_fn=_draw_cold_open_overlay, progress_frac=elapsed_frames / total_play_frames,
                    )
                    elapsed_frames += 1

            for m in analysis.moves:
                board_before = chess.Board(m.fen_before)
                board_after = chess.Board(m.fen_after)
                last_chaos = m.chaos_active

                if m.freeze_before_sec > 0:
                    freeze_frames = max(1, int(round(m.freeze_before_sec * fps)))
                    freeze_label = analysis.midgame_quiz_banner or "SPOT THE WINNING MOVE!"
                    def _draw_freeze_overlay(pil_f: Image.Image) -> None:
                        fdraw = ImageDraw.Draw(pil_f, "RGBA")
                        bw, bh = 660, 64
                        bx = (self.cfg.width - bw) // 2
                        by = self.board_y + 24
                        fdraw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=32, fill=(15, 23, 42, 230), outline=(250, 204, 21, 255), width=3)
                        fdraw.text((self.cfg.width // 2, by + bh // 2), freeze_label, fill=(250, 204, 21, 255), font=self.font_puzzle, anchor="mm")
                        if roast_popup:
                            rw, rh = 620, 64
                            rx = (self.cfg.width - rw) // 2
                            ry = self.board_y + self.cfg.board_size - 96
                            fdraw.rounded_rectangle([rx, ry, rx + rw, ry + rh], radius=24, fill=(239, 68, 68, 235), outline=(255, 255, 255, 230), width=3)
                            fdraw.text((self.cfg.width // 2, ry + rh // 2), roast_popup.upper(), fill=(255, 255, 255, 255), font=self.font_roast, anchor="mm")

                    zx, zy = _square_to_board_xy(m.from_square, flip, self.sq_size)
                    tx_cam = self.cfg.board_size * (0.28 if (zx + self.sq_size / 2) < self.cfg.board_size / 2 else 0.72)
                    ty_cam = self.cfg.board_size * (0.28 if (zy + self.sq_size / 2) < self.cfg.board_size / 2 else 0.72)
                    for f in range(freeze_frames):
                        t = f / freeze_frames
                        curr_zoom += (1.16 - curr_zoom) * 0.14
                        curr_cam_x += (tx_cam - curr_cam_x) * 0.14
                        curr_cam_y += (ty_cam - curr_cam_y) * 0.14
                        b_img = self._render_board_frame(
                            base_board, board_before, flip, prev_highlight,
                            puzzle_pulse=t, puzzle_sq=m.from_square,
                            spotlight_sq=m.from_square, spotlight_strength=0.45,
                            zoom=curr_zoom, zoom_center_xy=(curr_cam_x, curr_cam_y),
                            perspective_taper=0.032 + 0.022 * ((curr_zoom - 1.0) / 0.25),
                        )
                        compose_and_write(
                            b_img, m.eval_before_cp, m.chaos_active, board_before, m.move_number,
                            overlay_fn=_draw_freeze_overlay, progress_frac=elapsed_frames / total_play_frames,
                        )
                        elapsed_frames += 1

                move_frames = max(2, int(round(m.duration_sec * fps)))
                defending_king_sq: int | None = None
                if m.is_checkmate_approach:
                    defending_king_sq = board_after.king(board_after.turn)

                focus_sq = defending_king_sq if defending_king_sq is not None else m.to_square
                fx, fy = _square_to_board_xy(focus_sq, flip, self.sq_size)
                fcx, fcy = fx + self.sq_size / 2, fy + self.sq_size / 2
                if self.cfg.enable_smart_quadrant_zoom:
                    qx = self.cfg.board_size * (0.28 if fcx < self.cfg.board_size / 2 else 0.72)
                    qy = self.cfg.board_size * (0.28 if fcy < self.cfg.board_size / 2 else 0.72)
                    fcx = 0.55 * qx + 0.45 * fcx
                    fcy = 0.55 * qy + 0.45 * fcy

                if m.is_checkmate_approach:
                    target_zoom = 1.24
                    spot_str = 0.48
                elif m.camera_zoom_peak > 1.0:
                    target_zoom = min(1.25, max(1.16, m.camera_zoom_peak))
                    spot_str = 0.45
                elif m.is_check or m.is_capture:
                    target_zoom = 1.12
                    spot_str = 0.34
                else:
                    target_zoom = 1.0
                    fcx, fcy = self.cfg.board_size / 2, self.cfg.board_size / 2
                    spot_str = 0.18

                story_cue = getattr(m, "story_cue", "") if getattr(self.cfg, "enable_story_captions", True) else ""

                for f in range(move_frames):
                    t = (f + 1) / move_frames
                    # Spring-damped eval bar interpolation
                    target_eval = m.eval_before_cp + (m.eval_after_cp - m.eval_before_cp) * _ease_in_out_cubic(t)
                    curr_eval = int(curr_eval + (target_eval - curr_eval) * 0.35)
                    eval_flash = m.chaos_active or (m.eval_swing_cp >= 250 and t >= 0.4)

                    # Smooth zoom in / zoom out camera interpolation
                    curr_zoom += (target_zoom - curr_zoom) * 0.22
                    curr_cam_x += (fcx - curr_cam_x) * 0.22
                    curr_cam_y += (fcy - curr_cam_y) * 0.22
                    persp = 0.030 + 0.026 * min(1.0, max(0.0, (curr_zoom - 1.0) / 0.24))

                    shake_dx, shake_dy = 0, 0
                    if m.screen_shake and self.cfg.enable_shockwave_and_shake and f >= move_frames - 3:
                        s_idx = f - (move_frames - 3)
                        if 0 <= s_idx < len(shake_pattern):
                            shake_dx, shake_dy = shake_pattern[s_idx]

                    arrow = m.tactical_arrow if (m.tactical_arrow and t >= 0.45) else None
                    badge = (m.to_square, m.badge, min(1.0, (t - 0.60) / 0.35)) if (m.badge and t >= 0.60) else None
                    sw_prog = min(1.0, (t - 0.72) / 0.28) if (m.shockwave and t >= 0.72) else None
                    chk_k = board_after.king(board_after.turn) if (m.is_check and t >= 0.65) else None
                    chk_src = m.checker_square if (m.is_check and t >= 0.65) else None
                    tele_p = t / 0.45 if (m.telegraph_square is not None and t < 0.45) else 0.0

                    b_img = self._render_board_frame(
                        base_board, board_before, flip, (m.from_square, m.to_square),
                        highlight_alpha_scale=0.65 + 0.35 * t,
                        anim_move=m, anim_progress=t, tactical_arrow=arrow, badge_info=badge,
                        shockwave_progress=sw_prog, shockwave_sq=m.to_square if sw_prog is not None else None,
                        check_king_sq=chk_k, checker_sq=chk_src,
                        telegraph_sq=m.telegraph_square, telegraph_pulse=tele_p,
                        spotlight_sq=focus_sq, spotlight_strength=spot_str,
                        zoom=curr_zoom, zoom_center_xy=(curr_cam_x, curr_cam_y), perspective_taper=persp,
                    )

                    if story_cue:
                        def _draw_story_overlay(pil_f: Image.Image) -> None:
                            fdraw = ImageDraw.Draw(pil_f, "RGBA")
                            cw, ch = 560, 56
                            cx_box = (self.cfg.width - cw) // 2
                            cy_box = self.board_y + self.cfg.board_size - 78
                            col_fill = (239, 68, 68, 225) if m.classification == "blunder" else (16, 185, 129, 225) if m.classification in {"brilliant", "great", "checkmate"} else (15, 23, 42, 220)
                            fdraw.rounded_rectangle([cx_box, cy_box, cx_box + cw, cy_box + ch], radius=26, fill=col_fill, outline=(255, 255, 255, 220), width=3)
                            fdraw.text((self.cfg.width // 2, cy_box + ch // 2), story_cue.upper(), fill=(255, 255, 255, 255), font=self.font_pill, anchor="mm")
                        ov = _draw_story_overlay
                    elif elapsed_frames < flash_frames + intro_badge_frames:
                        ov = _draw_intro_hook_badge
                    else:
                        ov = None

                    compose_and_write(
                        b_img, curr_eval, eval_flash, board_after, m.move_number,
                        dx=shake_dx, dy=shake_dy, overlay_fn=ov, progress_frac=elapsed_frames / total_play_frames,
                    )
                    elapsed_frames += 1

                prev_highlight = (m.from_square, m.to_square)
                board_before = board_after

            end_frames = max(1, int(round(analysis.end_hold_sec * fps)))
            is_mate = analysis.result_banner == "CHECKMATE"
            final_king = board_before.king(board_before.turn) if is_mate else None
            final_zoom = 1.12 if is_mate else 1.0

            end_frame_img = static_bg.copy()
            b_img = self._render_board_frame(
                base_board, board_before, flip, prev_highlight,
                spotlight_sq=final_king, spotlight_strength=0.45 if is_mate else 0.22,
                zoom=final_zoom, zoom_center_sq=final_king,
                perspective_taper=0.045 if is_mate else 0.032,
                checkmate_king_sq=final_king,
            )
            end_frame_img.paste(b_img, (self.board_x, self.board_y))
            self._draw_eval_bar(end_frame_img, curr_eval, flip, last_chaos)
            self._draw_bottom_hud(end_frame_img, board_before, total_moves, total_moves, flip)

            fdraw = ImageDraw.Draw(end_frame_img, "RGBA")
            if not is_mate:
                bw, bh = 540, 110
                bx = (self.cfg.width - bw) // 2
                by = self.board_y + (self.cfg.board_size - bh) // 2
                fdraw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=28, fill=(15, 23, 42, 230), outline=_hex_to_rgb(self.theme.pill_text), width=4)
                fdraw.text((self.cfg.width // 2, by + bh // 2), analysis.result_banner, fill=(255, 255, 255, 255), font=self.font_banner, anchor="mm")

            # Loop-Back CTA Pill to drive Comments, Shares & >100% Loop Retention
            cta_text = (cta_overlay or "COMMENT IF YOU SAW IT!").upper()[:40]
            cw, ch = 760, 66
            cx_b = (self.cfg.width - cw) // 2
            cy_b = 1715
            fdraw.rounded_rectangle([cx_b, cy_b, cx_b + cw, cy_b + ch], radius=30, fill=_hex_to_rgb(self.theme.pill_bg), outline=_hex_to_rgb(self.theme.pill_text), width=3)
            fdraw.text((self.cfg.width // 2, cy_b + ch // 2), cta_text, fill=_hex_to_rgb(self.theme.pill_text), font=self.font_pill, anchor="mm")

            end_bytes = end_frame_img.tobytes()
            for _ in range(end_frames):
                proc.stdin.write(end_bytes)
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
                "-threads", "1",
                "-i", str(video_target),
                "-i", str(audio_wav_path),
                "-c:v", "copy", "-c:a", "aac", "-ac", "2", "-b:a", "192k",
                "-movflags", "+faststart", str(output_mp4),
            ]
            mux_res = subprocess.run(mux_cmd, capture_output=True, text=True)
            video_target.unlink(missing_ok=True)
            if mux_res.returncode != 0:
                raise RuntimeError(f"ffmpeg mux failed ({mux_res.returncode}):\n{mux_res.stderr}")

        return output_mp4
