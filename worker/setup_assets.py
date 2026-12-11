"""Setup script for worker assets (SVG pieces, badges, mascot, SFX, ffmpeg & Stockfish)."""

from __future__ import annotations

import argparse
import io
import platform
import shutil
import subprocess
import wave
import zipfile
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw


ROOT_DIR = Path(__file__).resolve().parent
ASSETS_DIR = ROOT_DIR / "assets"
BIN_DIR = ROOT_DIR / "bin"

LICHESS_PIECE_URL = (
    "https://raw.githubusercontent.com/lichess-org/lila/master/public/piece/cburnett/{name}.svg"
)
PIECE_NAMES = ["wP", "wN", "wB", "wR", "wQ", "wK", "bP", "bN", "bB", "bR", "bQ", "bK"]
STOCKFISH_API_URL = "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"


def setup_directories() -> None:
    for sub in ("pieces", "badges", "sounds"):
        (ASSETS_DIR / sub).mkdir(parents=True, exist_ok=True)
    for d in ("output", "data", "credentials"):
        (ROOT_DIR / d).mkdir(parents=True, exist_ok=True)


def download_pieces() -> None:
    pieces_dir = ASSETS_DIR / "pieces"
    for name in PIECE_NAMES:
        target = pieces_dir / f"{name}.svg"
        if target.exists() and target.stat().st_size > 100:
            continue
        resp = requests.get(LICHESS_PIECE_URL.format(name=name), timeout=15)
        resp.raise_for_status()
        target.write_bytes(resp.content)
    print("[setup] SVG chess pieces ready.")


def create_badges() -> None:
    badges_dir = ASSETS_DIR / "badges"
    badges = {
        "brilliant": ("#06B6D4", "!!"),
        "great": ("#22C55E", "!"),
        "blunder": ("#EF4444", "??"),
    }
    for name, (bg, label) in badges.items():
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            f'<circle cx="32" cy="32" r="29" fill="{bg}" stroke="#FFFFFF" stroke-width="4"/>'
            f'<text x="32" y="41" text-anchor="middle" font-family="Arial, sans-serif" '
            f'font-weight="bold" font-size="28" fill="#FFFFFF">{label}</text>'
            f"</svg>\n"
        )
        (badges_dir / f"{name}.svg").write_text(svg, encoding="utf-8")
    print("[setup] SVG badges ready.")


def create_mascot() -> None:
    mascot_path = ASSETS_DIR / "mascot.png"
    if mascot_path.exists():
        return
    img = Image.new("RGBA", (128, 128), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse([6, 6, 122, 122], fill=(59, 89, 152, 255), outline=(245, 158, 11, 255), width=6)
    crown = [(34, 84), (38, 46), (52, 64), (64, 34), (76, 64), (90, 46), (94, 84)]
    draw.polygon(crown, fill=(250, 204, 21, 255), outline=(15, 23, 42, 255))
    draw.rectangle([34, 88, 94, 98], fill=(250, 204, 21, 255))
    img.save(mascot_path)
    print("[setup] Mascot avatar ready.")


def _write_wav(path: Path, samples: np.ndarray, sr: int = 44100) -> None:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def generate_sfx() -> None:
    sounds_dir = ASSETS_DIR / "sounds"
    sr = 44100

    def thud(freq: float, dur: float, decay: float, amp: float = 0.7) -> np.ndarray:
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        env = np.exp(-t * decay)
        tone = np.sin(2 * np.pi * freq * t * np.exp(-t * 8))
        click = np.random.default_rng(42).normal(0, 0.25, len(t)) * np.exp(-t * 90)
        return (tone * env + click) * amp

    specs = {
        "move": thud(190, 0.08, 45, 0.65),
        "capture": thud(130, 0.12, 32, 0.85),
        "check": np.concatenate([thud(520, 0.07, 30, 0.6), thud(780, 0.12, 22, 0.7)]),
        "castle": np.concatenate([thud(190, 0.07, 45, 0.6), np.zeros(int(sr * 0.03)), thud(220, 0.08, 45, 0.65)]),
        "game_end": np.concatenate([thud(440, 0.12, 18, 0.6), thud(554, 0.12, 18, 0.6), thud(659, 0.28, 10, 0.75)]),
    }
    for name, wav_data in specs.items():
        target = sounds_dir / f"{name}.wav"
        if not target.exists():
            _write_wav(target, wav_data, sr=sr)
    print("[setup] Sound effects ready.")


def verify_ffmpeg() -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found in PATH.")
    res = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True)
    print(f"[setup] Found {res.stdout.splitlines()[0]}")


def verify_or_install_stockfish() -> None:
    if shutil.which("stockfish"):
        print(f"[setup] Found stockfish in PATH: {shutil.which('stockfish')}")
        return
    local_exe = BIN_DIR / ("stockfish.exe" if platform.system() == "Windows" else "stockfish")
    if local_exe.exists():
        print(f"[setup] Found local stockfish: {local_exe}")
        return
    if platform.system() != "Windows":
        raise RuntimeError("stockfish not found in PATH.")

    BIN_DIR.mkdir(parents=True, exist_ok=True)
    rel_resp = requests.get(STOCKFISH_API_URL, timeout=15)
    rel_resp.raise_for_status()
    dl_url = next(
        (
            a["browser_download_url"]
            for a in rel_resp.json().get("assets", [])
            if "windows-x86-64" in a.get("name", "").lower() and a.get("name", "").lower().endswith(".zip")
        ),
        None,
    )
    if not dl_url:
        raise RuntimeError("Could not locate Windows Stockfish release asset.")
    resp = requests.get(dl_url, timeout=60)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        exe_members = [m for m in zf.namelist() if m.lower().endswith(".exe")]
        with zf.open(exe_members[0]) as src_f, open(local_exe, "wb") as dst_f:
            shutil.copyfileobj(src_f, dst_f)
    print(f"[setup] Installed Stockfish to {local_exe}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-stockfish-download", action="store_true")
    args = parser.parse_args()

    setup_directories()
    download_pieces()
    create_badges()
    create_mascot()
    generate_sfx()
    verify_ffmpeg()
    if not args.skip_stockfish_download:
        verify_or_install_stockfish()


if __name__ == "__main__":
    main()
