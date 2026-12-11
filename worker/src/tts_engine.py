"""Free AI Voiceover using edge-tts (en-US-ChristopherNeural, +12% rate)."""

from __future__ import annotations

import asyncio
import subprocess
import wave
from pathlib import Path

import numpy as np


DEFAULT_VOICE = "en-US-ChristopherNeural"
DEFAULT_RATE = "+12%"


async def _synthesize_async(text: str, out_mp3: Path, voice: str, rate: str) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(out_mp3))


def synthesize_tts_wav(
    text: str,
    out_wav: Path,
    sample_rate: int = 44100,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
) -> np.ndarray | None:
    """Synthesize text to a mono float32 numpy array via edge-tts + ffmpeg."""
    clean = text.replace("#Shorts", "").replace("#shorts", "").strip()
    if not clean:
        return None

    tmp_mp3 = out_wav.with_suffix(".tts.mp3")
    try:
        asyncio.run(_synthesize_async(clean, tmp_mp3, voice=voice, rate=rate))
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(tmp_mp3),
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            "-f",
            "wav",
            str(out_wav),
        ]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if res.returncode != 0 or not out_wav.exists():
            return None

        with wave.open(str(out_wav), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    except Exception as exc:
        print(f"[tts_engine] edge-tts unavailable ({exc}); skipping voiceover.")
        return None
    finally:
        tmp_mp3.unlink(missing_ok=True)
        out_wav.unlink(missing_ok=True)
