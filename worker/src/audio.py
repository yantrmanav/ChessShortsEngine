"""Sample-accurate SFX mixer + Edge-TTS voiceover with 45% SFX ducking."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from src.analyzer import GameAnalysis
from src.tts_engine import synthesize_tts_wav


SAMPLE_RATE = 44100


def _read_wav_mono(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if sampwidth == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0

    if n_channels > 1:
        data = data.reshape(-1, n_channels).mean(axis=1)

    if framerate != SAMPLE_RATE and len(data) > 0:
        old_idx = np.linspace(0, len(data) - 1, num=len(data))
        new_len = int(len(data) * SAMPLE_RATE / framerate)
        new_idx = np.linspace(0, len(data) - 1, num=max(1, new_len))
        data = np.interp(new_idx, old_idx, data).astype(np.float32)

    return data


def _write_wav_mono(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


def build_audio_track(
    analysis: GameAnalysis,
    assets_dir: Path,
    out_wav_path: Path,
    fps: int = 60,
    enable_voiceover: bool = True,
    hook_text: str = "",
    roast_text: str = "",
) -> Path:
    """Build SFX-only track + optional Edge-TTS voiceover (100% vol, SFX ducked to 45%)."""
    sounds_dir = assets_dir / "sounds"
    sfx_cache: dict[str, np.ndarray] = {}
    for name in ("move", "capture", "check", "castle", "game_end"):
        p = sounds_dir / f"{name}.wav"
        if p.exists():
            sfx_cache[name] = _read_wav_mono(p)

    total_frames = 0
    events: list[tuple[float, str]] = []
    for m in analysis.moves:
        if m.freeze_before_sec > 0:
            total_frames += max(1, int(round(m.freeze_before_sec * fps)))
        move_frames = max(2, int(round(m.duration_sec * fps)))
        total_frames += move_frames
        land_time_sec = (total_frames - 1) / fps

        if m.is_check:
            sfx_name = "check"
        elif m.is_castle:
            sfx_name = "castle"
        elif m.is_capture:
            sfx_name = "capture"
        else:
            sfx_name = "move"
        events.append((land_time_sec, sfx_name))

    events.append((total_frames / fps, "game_end"))
    total_frames += max(1, int(round(analysis.end_hold_sec * fps)))

    total_duration = total_frames / fps
    total_samples = max(1, int(round(total_duration * SAMPLE_RATE)))
    sfx_mix = np.zeros(total_samples, dtype=np.float32)

    for ts_sec, sfx_name in events:
        clip = sfx_cache.get(sfx_name)
        if clip is None or len(clip) == 0:
            continue
        start_idx = int(round(ts_sec * SAMPLE_RATE))
        if start_idx >= total_samples:
            continue
        end_idx = min(total_samples, start_idx + len(clip))
        sfx_mix[start_idx:end_idx] += clip[: end_idx - start_idx] * 0.85

    voice_mix = np.zeros(total_samples, dtype=np.float32)
    duck_mask = np.ones(total_samples, dtype=np.float32)

    if enable_voiceover:
        tts_placements: list[tuple[float, str]] = []
        if hook_text:
            tts_placements.append((0.2, hook_text))
        if roast_text and analysis.puzzle_timestamp_sec is not None:
            tts_placements.append((analysis.puzzle_timestamp_sec, roast_text))

        for idx, (ts_sec, text) in enumerate(tts_placements):
            tmp_wav = out_wav_path.with_suffix(f".tts{idx}.wav")
            samples = synthesize_tts_wav(text, tmp_wav, sample_rate=SAMPLE_RATE)
            if samples is None or len(samples) == 0:
                continue
            start_idx = int(round(ts_sec * SAMPLE_RATE))
            if start_idx >= total_samples:
                continue
            end_idx = min(total_samples, start_idx + len(samples))
            voice_mix[start_idx:end_idx] += samples[: end_idx - start_idx]
            duck_mask[start_idx:end_idx] = 0.45

    final_mix = sfx_mix * duck_mask + voice_mix
    peak = float(np.max(np.abs(final_mix))) if len(final_mix) > 0 else 0.0
    if peak > 0.95:
        final_mix = final_mix * (0.95 / peak)

    _write_wav_mono(out_wav_path, final_mix)
    return out_wav_path
