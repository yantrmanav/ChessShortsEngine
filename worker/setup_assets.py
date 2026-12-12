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
        "inaccuracy": ("#EAB308", "?!"),
        "mistake": ("#F97316", "?"),
        "blunder": ("#EF4444", "??"),
        "checkmate": ("#F59E0B", "#"),
    }
    for name, (bg, label) in badges.items():
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            f'<circle cx="32" cy="32" r="29" fill="{bg}" stroke="#FFFFFF" stroke-width="4"/>'
            f'<text x="32" y="42" text-anchor="middle" font-family="Arial, sans-serif" '
            f'font-weight="bold" font-size="26" fill="#FFFFFF">{label}</text>'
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
    rng = np.random.default_rng(42)

    def wood_thud(freq: float, dur: float, decay: float, amp: float = 0.7, click_amp: float = 0.25) -> np.ndarray:
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        env = np.exp(-t * decay)
        tone = np.sin(2 * np.pi * freq * t * np.exp(-t * 9))
        overtone = 0.35 * np.sin(2 * np.pi * (freq * 2.15) * t) * np.exp(-t * (decay * 1.4))
        click = rng.normal(0, click_amp, len(t)) * np.exp(-t * 110)
        return (tone * env + overtone + click) * amp

    # 1. Round-robin wooden move & capture variations (+/- 4% pitch + filter warmth)
    pitch_mults = [0.96, 0.99, 1.02, 1.045]
    specs: dict[str, np.ndarray] = {}
    for i, pm in enumerate(pitch_mults, start=1):
        specs[f"move_{i}"] = wood_thud(185 * pm, 0.085, 44 + i * 2, 0.65, 0.22)
        cap_a = wood_thud(132 * pm, 0.125, 30 + i * 2, 0.88, 0.38)
        cap_b = wood_thud(310 * pm, 0.06, 70, 0.32, 0.15)
        cap_a[: len(cap_b)] += cap_b
        specs[f"capture_{i}"] = cap_a

    # Legacy aliases
    specs["move"] = specs["move_1"]
    specs["capture"] = specs["capture_1"]

    # Castles & promotion
    specs["castle_1"] = np.concatenate([specs["move_1"], np.zeros(int(sr * 0.032)), specs["move_3"]])
    specs["castle_2"] = np.concatenate([specs["move_2"], np.zeros(int(sr * 0.028)), specs["move_4"]])
    specs["castle"] = specs["castle_1"]

    t_prom = np.linspace(0, 0.24, int(sr * 0.24), endpoint=False)
    specs["promote"] = (
        0.55 * np.sin(2 * np.pi * 523.25 * t_prom) * np.exp(-t_prom * 14)
        + 0.45 * np.sin(2 * np.pi * 783.99 * t_prom) * np.exp(-t_prom * 11)
    )

    # Felt slide (110ms filtered noise sweep for long-range R/B/Q moves)
    t_slide = np.linspace(0, 0.11, int(sr * 0.11), endpoint=False)
    noise = rng.normal(0, 1.0, len(t_slide))
    # Simple moving-average low-pass for soft felt texture
    kernel = np.ones(18) / 18.0
    felt = np.convolve(noise, kernel, mode="same") * np.sin(np.pi * t_slide / 0.11) * 0.35
    specs["felt_slide"] = felt

    # Check cue: metallic ping + low sub-thump
    t_chk = np.linspace(0, 0.22, int(sr * 0.22), endpoint=False)
    ping = (0.5 * np.sin(2 * np.pi * 880 * t_chk) + 0.3 * np.sin(2 * np.pi * 1320 * t_chk)) * np.exp(-t_chk * 18)
    sub = 0.55 * np.sin(2 * np.pi * 95 * t_chk * np.exp(-t_chk * 6)) * np.exp(-t_chk * 16)
    specs["check_cue"] = ping + sub
    specs["check"] = specs["check_cue"]

    # Blunder: 1.0s rising sub-bass tension sweep + heavy dull impact drop
    t_rise = np.linspace(0, 1.0, sr, endpoint=False)
    freq_sweep = 45 + 115 * (t_rise ** 2)
    phase = 2 * np.pi * np.cumsum(freq_sweep) / sr
    specs["blunder_riser"] = np.sin(phase) * (t_rise ** 1.3) * 0.55

    t_imp = np.linspace(0, 0.38, int(sr * 0.38), endpoint=False)
    drop_f = 125 * np.exp(-t_imp * 7) + 38
    drop_phase = 2 * np.pi * np.cumsum(drop_f) / sr
    specs["blunder_impact"] = (np.sin(drop_phase) * np.exp(-t_imp * 7.5) + rng.normal(0, 0.15, len(t_imp)) * np.exp(-t_imp * 40)) * 0.85

    # Brilliant: clean harmonic chime + shimmer
    t_bri = np.linspace(0, 0.45, int(sr * 0.45), endpoint=False)
    specs["brilliant_chime"] = (
        0.45 * np.sin(2 * np.pi * 659.25 * t_bri) * np.exp(-t_bri * 8)
        + 0.35 * np.sin(2 * np.pi * 987.77 * t_bri) * np.exp(-t_bri * 7)
        + 0.28 * np.sin(2 * np.pi * 1318.51 * t_bri) * np.exp(-t_bri * 6)
    )

    # Checkmate: deep cinematic bass hit + 600ms reverb tail
    t_mate = np.linspace(0, 0.85, int(sr * 0.85), endpoint=False)
    boom = np.sin(2 * np.pi * (82 * np.exp(-t_mate * 4) + 36) * t_mate) * np.exp(-t_mate * 4.2) * 0.85
    tail = rng.normal(0, 0.18, len(t_mate)) * np.exp(-t_mate * 5.0)
    tail = np.convolve(tail, np.ones(24) / 24.0, mode="same")
    specs["checkmate_boom"] = boom + tail
    specs["game_end"] = specs["checkmate_boom"]

    # Countdown tick for Archetype B 3s freeze
    specs["tick"] = wood_thud(760, 0.045, 75, 0.45, 0.2)

    for name, wav_data in specs.items():
        target = sounds_dir / f"{name}.wav"
        _write_wav(target, wav_data, sr=sr)
    print(f"[setup] {len(specs)} Foley & tactical sound effects ready.")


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
