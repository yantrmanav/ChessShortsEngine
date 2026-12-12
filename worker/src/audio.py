"""4-Bus Audio & Mastering Engine: Round-Robin Foley, FX, Sidechain Ducking & -14 LUFS."""

from __future__ import annotations

import subprocess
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


def _place(bus: np.ndarray, clip: np.ndarray | None, ts_sec: float, gain: float = 1.0) -> None:
    if clip is None or len(clip) == 0:
        return
    start_idx = max(0, int(round(ts_sec * SAMPLE_RATE)))
    if start_idx >= len(bus):
        return
    end_idx = min(len(bus), start_idx + len(clip))
    bus[start_idx:end_idx] += clip[: end_idx - start_idx] * gain


def _apply_duck_region(duck: np.ndarray, start_sec: float, dur_sec: float, target_gain: float = 0.42) -> None:
    """Apply smooth -7.5dB ducking with 300ms recovery tail."""
    s_idx = max(0, int(round(start_sec * SAMPLE_RATE)))
    e_idx = min(len(duck), int(round((start_sec + dur_sec) * SAMPLE_RATE)))
    if s_idx >= len(duck):
        return
    duck[s_idx:e_idx] = np.minimum(duck[s_idx:e_idx], target_gain)
    rel_samples = int(0.30 * SAMPLE_RATE)
    r_end = min(len(duck), e_idx + rel_samples)
    if r_end > e_idx:
        ramp = np.linspace(target_gain, 1.0, r_end - e_idx, dtype=np.float32)
        duck[e_idx:r_end] = np.minimum(duck[e_idx:r_end], ramp)


def build_audio_track(
    analysis: GameAnalysis,
    assets_dir: Path,
    out_wav_path: Path,
    fps: int = 60,
    enable_voiceover: bool = True,
    hook_text: str = "",
    roast_text: str = "",
    enable_4bus_mastering: bool = True,
) -> Path:
    """Mix 4 buses (BGM, VO, FOLEY, FX) with round-robin foley, sidechain ducking & -14 LUFS."""
    sounds_dir = assets_dir / "sounds"
    sfx: dict[str, np.ndarray] = {}
    for p in sounds_dir.glob("*.wav"):
        sfx[p.stem] = _read_wav_mono(p)

    # Calculate exact frame-aligned duration
    total_frames = 0
    for m in analysis.moves:
        if m.freeze_before_sec > 0:
            total_frames += max(1, int(round(m.freeze_before_sec * fps)))
        total_frames += max(2, int(round(m.duration_sec * fps)))
    total_frames += max(1, int(round(analysis.end_hold_sec * fps)))

    total_duration = total_frames / fps
    total_samples = max(1, int(round(total_duration * SAMPLE_RATE)))

    # 4 separate buses
    bgm_bus = np.zeros(total_samples, dtype=np.float32)
    vo_bus = np.zeros(total_samples, dtype=np.float32)
    foley_bus = np.zeros(total_samples, dtype=np.float32)
    fx_bus = np.zeros(total_samples, dtype=np.float32)
    duck_env = np.ones(total_samples, dtype=np.float32)

    # Round-robin counters (never play same variation consecutively)
    move_idx = 0
    cap_idx = 0
    castle_idx = 0

    cursor_frames = 0
    for m in analysis.moves:
        if m.freeze_before_sec > 0:
            freeze_frames = max(1, int(round(m.freeze_before_sec * fps)))
            freeze_start = cursor_frames / fps
            # Countdown ticks for Archetype B (3s freeze)
            if analysis.video_archetype == "GUESS_THE_MOVE":
                for sec_off in (0.0, 1.0, 2.0):
                    if sec_off < m.freeze_before_sec:
                        _place(fx_bus, sfx.get("tick"), freeze_start + sec_off, gain=0.65)
            # Blunder riser leading into punishment
            if m.classification == "blunder":
                riser_ts = max(0.0, freeze_start + m.freeze_before_sec - 1.0)
                _place(fx_bus, sfx.get("blunder_riser"), riser_ts, gain=0.75)
                _apply_duck_region(duck_env, riser_ts, 1.0, target_gain=0.50)
            cursor_frames += freeze_frames

        move_frames = max(2, int(round(m.duration_sec * fps)))
        cursor_frames += move_frames
        land_sec = (cursor_frames - 1) / fps

        # Felt slide before landing on long-range R/B/Q moves
        if m.is_long_slide and "felt_slide" in sfx:
            _place(foley_bus, sfx["felt_slide"], max(0.0, land_sec - 0.11), gain=0.45)

        # Round-robin Foley selection
        if m.is_promotion and "promote" in sfx:
            _place(foley_bus, sfx["promote"], land_sec, gain=0.82)
        elif m.is_castle:
            castle_idx = (castle_idx % 2) + 1
            clip = sfx.get(f"castle_{castle_idx}")
            if clip is None:
                clip = sfx.get("castle")
            _place(foley_bus, clip, land_sec, gain=0.80)
        elif m.is_capture:
            cap_idx = (cap_idx % 4) + 1
            clip = sfx.get(f"capture_{cap_idx}")
            if clip is None:
                clip = sfx.get("capture")
            _place(foley_bus, clip, land_sec, gain=0.85)
        else:
            move_idx = (move_idx % 4) + 1
            clip = sfx.get(f"move_{move_idx}")
            if clip is None:
                clip = sfx.get("move")
            _place(foley_bus, clip, land_sec, gain=0.75)

        # Tactical & Emotional FX cues
        if m.classification == "checkmate":
            end_clip = sfx.get("checkmate_boom")
            if end_clip is None:
                end_clip = sfx.get("game_end")
            _place(fx_bus, end_clip, land_sec, gain=0.90)
            _apply_duck_region(duck_env, land_sec, 0.7, target_gain=0.42)
        elif m.classification == "blunder":
            _place(fx_bus, sfx.get("blunder_impact"), land_sec, gain=0.85)
            _apply_duck_region(duck_env, land_sec, 0.4, target_gain=0.45)
        elif m.classification in {"brilliant", "great"}:
            _place(fx_bus, sfx.get("brilliant_chime"), land_sec, gain=0.75)
        elif m.is_check:
            chk_clip = sfx.get("check_cue")
            if chk_clip is None:
                chk_clip = sfx.get("check")
            _place(fx_bus, chk_clip, land_sec, gain=0.75)

    # End game cue if not already checkmate
    if analysis.result_banner != "CHECKMATE":
        _place(fx_bus, sfx.get("game_end"), cursor_frames / fps, gain=0.80)

    # Voiceover bus + sidechain ducking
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
            _place(vo_bus, samples, ts_sec, gain=1.0)
            _apply_duck_region(duck_env, ts_sec, len(samples) / SAMPLE_RATE, target_gain=0.42)

    final_mix = (bgm_bus * duck_env) + (foley_bus * duck_env) + fx_bus + vo_bus
    peak = float(np.max(np.abs(final_mix))) if len(final_mix) > 0 else 0.0
    if peak > 0.95:
        final_mix = final_mix * (0.95 / peak)

    raw_wav = out_wav_path.with_suffix(".raw.wav")
    _write_wav_mono(raw_wav, final_mix)

    # -14 LUFS loudness normalization & -1dB true-peak limiter via ffmpeg
    if enable_4bus_mastering:
        cmd = [
            "ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-threads", "1",
            "-i", str(raw_wav),
            "-af", "loudnorm=I=-14:TP=-1.0:LRA=7",
            "-ar", str(SAMPLE_RATE), "-ac", "1",
            str(out_wav_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and out_wav_path.exists():
            raw_wav.unlink(missing_ok=True)
            return out_wav_path

    raw_wav.replace(out_wav_path)
    return out_wav_path
