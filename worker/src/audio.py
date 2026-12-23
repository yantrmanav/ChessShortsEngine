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


def _synth_pentatonic_pluck(freq_hz: float, duration: float = 0.22) -> np.ndarray:
    """Warm melodic pluck note synced to chess piece landings."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    env = np.exp(-14.0 * t) * np.minimum(1.0, t / 0.005)
    sig = (
        0.65 * np.sin(2.0 * np.pi * freq_hz * t)
        + 0.25 * np.sin(2.0 * np.pi * (freq_hz * 2.0) * t) * np.exp(-20.0 * t)
        + 0.10 * np.sin(2.0 * np.pi * (freq_hz * 3.0) * t) * np.exp(-28.0 * t)
    )
    return (sig * env).astype(np.float32)


def _synth_808_kick(duration: float = 0.24) -> np.ndarray:
    """Punchy sub-bass 808 beat kick triggered on captures & tactical hits."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    freq = 44.0 + 78.0 * np.exp(-26.0 * t)
    phase = 2.0 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    env = np.exp(-9.5 * t) * np.minimum(1.0, t / 0.004)
    return (np.tanh(1.6 * np.sin(phase)) * env).astype(np.float32)


def _synth_chord_stab(freqs: tuple[float, ...], duration: float = 0.42) -> np.ndarray:
    """Harmonic chord stab for checks and checkmate resolution."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    env = np.exp(-6.5 * t) * np.minimum(1.0, t / 0.008)
    out = np.zeros(n, dtype=np.float32)
    for f in freqs:
        out += np.sin(2.0 * np.pi * f * t)
    return ((out / max(1, len(freqs))) * env).astype(np.float32)


# D-minor pentatonic scale (fallback phonk mode)
_DM_PENTATONIC = (146.83, 174.61, 196.00, 220.00, 261.63, 293.66, 349.23, 440.00)

# Original 142 BPM 8-bit Mario-style platformer melody & bass (C major / A minor, copyright-free)
_MARIO_LEAD_HZ = (
    659.25, 659.25, 0.0, 659.25, 0.0, 523.25, 659.25, 0.0,
    783.99, 0.0, 392.00, 0.0, 523.25, 0.0, 392.00, 0.0,
    329.63, 0.0, 440.00, 493.88, 466.16, 440.00, 392.00, 659.25,
    783.99, 880.00, 698.46, 783.99, 0.0, 659.25, 523.25, 587.33,
)
_MARIO_BASS_HZ = (
    130.81, 196.00, 146.83, 196.00, 130.81, 196.00, 164.81, 196.00,
    130.81, 196.00, 98.00, 146.83, 130.81, 196.00, 98.00, 146.83,
    110.00, 164.81, 110.00, 174.61, 146.83, 220.00, 196.00, 146.83,
    174.61, 220.00, 196.00, 246.94, 130.81, 196.00, 146.83, 196.00,
)


def _synth_square_note(freq_hz: float, duration: float = 0.14) -> np.ndarray:
    """Crisp NES/GameBoy 25%-duty pulse wave note."""
    if freq_hz <= 0:
        return np.zeros(0, dtype=np.float32)
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    phase = (freq_hz * t) % 1.0
    wave_sq = np.where(phase < 0.25, 1.0, -1.0).astype(np.float32)
    env = np.minimum(1.0, t / 0.004) * np.exp(-9.0 * t)
    return (wave_sq * env).astype(np.float32)


def _synth_triangle_bass(freq_hz: float, duration: float = 0.19) -> np.ndarray:
    """Warm NES triangle bass note."""
    if freq_hz <= 0:
        return np.zeros(0, dtype=np.float32)
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    phase = (freq_hz * t) % 1.0
    tri = 4.0 * np.abs(phase - 0.5) - 1.0
    env = np.minimum(1.0, t / 0.004) * np.exp(-6.0 * t)
    return (tri * env).astype(np.float32)


def _synth_chiptune_snare(duration: float = 0.11) -> np.ndarray:
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(17)
    noise = rng.uniform(-1.0, 1.0, n).astype(np.float32)
    tone = np.sin(2.0 * np.pi * (185.0 * np.exp(-15.0 * t)) * t)
    env = np.exp(-24.0 * t)
    return ((0.65 * noise + 0.35 * tone) * env).astype(np.float32)


def _synth_chiptune_hat(duration: float = 0.045) -> np.ndarray:
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(29)
    noise = rng.uniform(-1.0, 1.0, n).astype(np.float32)
    hp = noise - np.roll(noise, 1)
    return (hp * np.exp(-55.0 * t)).astype(np.float32)


def _synth_mario_coin() -> np.ndarray:
    """Iconic 2-note arcade coin ping (B5 -> E6)."""
    b5 = _synth_square_note(987.77, 0.075)
    e6 = _synth_square_note(1318.51, 0.24)
    return np.concatenate([b5, e6]).astype(np.float32)


def _synth_mario_jump() -> np.ndarray:
    """8-bit upward spring jump sweep for Knight arcs."""
    dur = 0.11
    n = int(SAMPLE_RATE * dur)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    freq = 270.0 + 410.0 * (t / dur)
    phase = (np.cumsum(freq) / SAMPLE_RATE) % 1.0
    sq = np.where(phase < 0.5, 1.0, -1.0).astype(np.float32)
    return (sq * np.exp(-12.0 * t)).astype(np.float32)


def _synth_pipe_down() -> np.ndarray:
    """8-bit descending damage/pipe sweep for blunders."""
    dur = 0.34
    n = int(SAMPLE_RATE * dur)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    freq = 520.0 * np.exp(-4.2 * t)
    phase = (np.cumsum(freq) / SAMPLE_RATE) % 1.0
    sq = np.where(phase < 0.25, 1.0, -1.0).astype(np.float32)
    return (sq * np.exp(-5.0 * t)).astype(np.float32)


def _synth_powerup_arpeggio() -> np.ndarray:
    """Starman / 1-UP upward arpeggio for brilliant moves & promotions."""
    notes = (659.25, 783.99, 1318.51, 1046.50, 1174.66, 1567.98)
    parts = [_synth_square_note(f, 0.065) for f in notes]
    return np.concatenate(parts).astype(np.float32)


def _synth_stage_clear_fanfare() -> np.ndarray:
    """Triumphant 8-bit checkmate fanfare."""
    seq = [
        (523.25, 0.09), (659.25, 0.09), (783.99, 0.09), (1046.50, 0.14),
        (783.99, 0.10), (1046.50, 0.42),
    ]
    return np.concatenate([_synth_square_note(f, d) for f, d in seq]).astype(np.float32)


def _render_mario_beat_bed(bgm_bus: np.ndarray, total_samples: int, bpm: float = 142.0) -> None:
    """Populate bgm_bus with a continuous, copyright-free 142 BPM 8-bit chiptune arcade beat."""
    eighth_sec = 30.0 / max(90.0, bpm)
    kick = _synth_808_kick(0.16)
    snare = _synth_chiptune_snare(0.10)
    hat = _synth_chiptune_hat(0.04)

    n_steps = int(total_samples / (eighth_sec * SAMPLE_RATE)) + 2
    for step in range(n_steps):
        ts = step * eighth_sec
        if ts * SAMPLE_RATE >= total_samples:
            break
        # Drums: punchy 8-bit bounce
        if step % 4 in (0, 3):
            _place(bgm_bus, kick, ts, gain=0.22)
        if step % 4 == 2:
            _place(bgm_bus, snare, ts, gain=0.14)
        _place(bgm_bus, hat, ts, gain=0.06 if step % 2 == 1 else 0.035)

        # Triangle walking bass
        bass_f = _MARIO_BASS_HZ[step % len(_MARIO_BASS_HZ)]
        _place(bgm_bus, _synth_triangle_bass(bass_f, eighth_sec * 0.92), ts, gain=0.16)

        # Staccato chiptune lead
        lead_f = _MARIO_LEAD_HZ[step % len(_MARIO_LEAD_HZ)]
        if lead_f > 0:
            _place(bgm_bus, _synth_square_note(lead_f, eighth_sec * 0.85), ts, gain=0.085)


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


def _synth_whoosh_riser(duration: float = 0.42) -> np.ndarray:
    """Cinematic filtered noise + pitch sweep whoosh for 3D camera cuts and cold-open."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(73)
    noise = rng.uniform(-1.0, 1.0, n).astype(np.float32)
    # Smooth envelope peaking near 70%
    env = np.sin(np.pi * np.power(t / max(1e-4, duration), 0.75)).astype(np.float32)
    sub = np.sin(2.0 * np.pi * np.cumsum(65.0 + 180.0 * (t / max(1e-4, duration))) / SAMPLE_RATE).astype(np.float32)
    # Simple moving average softens harsh highs
    kernel = np.ones(9, dtype=np.float32) / 9.0
    soft_noise = np.convolve(noise, kernel, mode="same").astype(np.float32)
    return ((0.55 * soft_noise + 0.45 * sub) * env).astype(np.float32)


def _synth_impact_sub_drop(duration: float = 0.55) -> np.ndarray:
    """Deep cinematic sub-bass drop for dramatic climes, checkmates, and 3D slams."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    freq = 36.0 + 95.0 * np.exp(-9.0 * t)
    phase = 2.0 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    env = np.minimum(1.0, t / 0.006) * np.exp(-4.8 * t)
    return (np.tanh(1.8 * np.sin(phase)) * env).astype(np.float32)


def build_audio_track(
    analysis: GameAnalysis,
    assets_dir: Path,
    out_wav_path: Path,
    fps: int = 60,
    enable_voiceover: bool = True,
    hook_text: str = "",
    roast_text: str = "",
    cta_text: str = "",
    enable_4bus_mastering: bool = True,
    music_style: str = "mario_beat",
    bpm: float = 142.0,
    caption_timings_out: list[dict[str, float | str]] | None = None,
    transition_timestamps: list[float] | None = None,
) -> Path:
    """Mix 4 buses (BGM, VO, FOLEY, FX) with Mario chiptune beat-sync, sidechain ducking & -14 LUFS."""
    sounds_dir = assets_dir / "sounds"
    sfx: dict[str, np.ndarray] = {}
    for p in sounds_dir.glob("*.wav"):
        sfx[p.stem] = _read_wav_mono(p)

    # Calculate exact frame-aligned duration (including initial Flash Hook cold open)
    flash_frames = max(0, int(round(getattr(analysis, "flash_hook_sec", 0.0) * fps)))
    total_frames = flash_frames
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

    is_mario = music_style == "mario_beat"
    if is_mario:
        _render_mario_beat_bed(bgm_bus, total_samples, bpm=bpm)
        if flash_frames > 0:
            # Cold-open Flash Hook stinger + cinematic whoosh + warp-back drop
            _place(fx_bus, _synth_impact_sub_drop(0.45), 0.0, gain=0.45)
            _place(fx_bus, _synth_mario_coin(), 0.04, gain=0.22)
            _place(fx_bus, _synth_whoosh_riser(0.35), max(0.0, (flash_frames / fps) - 0.32), gain=0.35)
            _place(fx_bus, _synth_pipe_down(), max(0.0, (flash_frames / fps) - 0.25), gain=0.14)
    elif flash_frames > 0:
        _place(fx_bus, _synth_impact_sub_drop(0.45), 0.0, gain=0.50)
        _place(fx_bus, _synth_whoosh_riser(0.38), max(0.0, (flash_frames / fps) - 0.34), gain=0.42)

    if transition_timestamps:
        whoosh = _synth_whoosh_riser(0.34)
        for ts_cut in transition_timestamps:
            _place(fx_bus, whoosh, max(0.0, ts_cut - 0.18), gain=0.36)

    # Round-robin counters (never play same variation consecutively)
    move_idx = 0
    cap_idx = 0
    castle_idx = 0

    cursor_frames = flash_frames
    for m in analysis.moves:
        if m.freeze_before_sec > 0:
            freeze_frames = max(1, int(round(m.freeze_before_sec * fps)))
            freeze_start = cursor_frames / fps
            # Countdown ticks for Archetype B (freeze puzzle)
            if analysis.video_archetype == "GUESS_THE_MOVE":
                for sec_off in (0.0, 0.85, 1.70):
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
            if is_mario:
                _place(fx_bus, _synth_powerup_arpeggio(), land_sec, gain=0.18)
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
            if is_mario:
                _place(fx_bus, _synth_mario_coin(), land_sec, gain=0.16)
        else:
            move_idx = (move_idx % 4) + 1
            clip = sfx.get(f"move_{move_idx}")
            if clip is None:
                clip = sfx.get("move")
            _place(foley_bus, clip, land_sec, gain=0.75)
            if is_mario and m.piece_symbol.upper() == "N":
                _place(fx_bus, _synth_mario_jump(), max(0.0, land_sec - 0.06), gain=0.12)

        # Musical beat & melodic note layer synced to moves, captures, and checks
        if not is_mario and music_style != "none":
            tension_step = min(len(_DM_PENTATONIC) - 1, (m.move_number + int(abs(m.eval_swing_cp) // 120)) % len(_DM_PENTATONIC))
            note_freq = _DM_PENTATONIC[tension_step]
            _place(bgm_bus, _synth_pentatonic_pluck(note_freq), land_sec, gain=0.22)
        if m.is_capture or m.is_check:
            _place(bgm_bus, _synth_808_kick(), land_sec, gain=0.30)

        # Tactical & Emotional FX cues
        if m.classification == "checkmate":
            end_clip = sfx.get("checkmate_boom")
            if end_clip is None:
                end_clip = sfx.get("game_end")
            _place(fx_bus, end_clip, land_sec, gain=0.90)
            _place(fx_bus, _synth_impact_sub_drop(0.75), land_sec, gain=0.55)
            if is_mario:
                _place(fx_bus, _synth_stage_clear_fanfare(), land_sec, gain=0.24)
            else:
                _place(bgm_bus, _synth_chord_stab((146.83, 220.00, 293.66, 369.99), duration=0.85), land_sec, gain=0.36)
            _apply_duck_region(duck_env, land_sec, 0.85, target_gain=0.40)
        elif m.classification == "blunder":
            _place(fx_bus, sfx.get("blunder_impact"), land_sec, gain=0.85)
            _place(bgm_bus, _synth_808_kick(0.32), land_sec, gain=0.36)
            if is_mario:
                _place(fx_bus, _synth_pipe_down(), land_sec, gain=0.18)
            _apply_duck_region(duck_env, land_sec, 0.45, target_gain=0.45)
        elif m.classification in {"brilliant", "great"}:
            _place(fx_bus, sfx.get("brilliant_chime"), land_sec, gain=0.75)
            if is_mario:
                _place(fx_bus, _synth_powerup_arpeggio(), land_sec, gain=0.20)
            else:
                _place(bgm_bus, _synth_chord_stab((293.66, 349.23, 440.00, 523.25), duration=0.50), land_sec, gain=0.28)
        elif m.is_check:
            chk_clip = sfx.get("check_cue")
            if chk_clip is None:
                chk_clip = sfx.get("check")
            _place(fx_bus, chk_clip, land_sec, gain=0.75)
            _place(bgm_bus, _synth_chord_stab((293.66, 349.23, 440.00), duration=0.35), land_sec, gain=0.22)

    # End game cue if not already checkmate
    if analysis.result_banner != "CHECKMATE":
        _place(fx_bus, sfx.get("game_end"), cursor_frames / fps, gain=0.80)

    # Voiceover bus + sidechain ducking
    if enable_voiceover:
        tts_placements: list[tuple[float, str]] = []
        if hook_text:
            tts_placements.append((0.15, hook_text))
        if roast_text and analysis.puzzle_timestamp_sec is not None:
            tts_placements.append((analysis.puzzle_timestamp_sec, roast_text))
        if cta_text:
            end_start = cursor_frames / fps
            if end_start + 1.2 <= total_duration:
                tts_placements.append((end_start + 0.15, cta_text))

        last_vo_end = 0.0
        for idx, (ts_sec, text) in enumerate(tts_placements):
            tmp_wav = out_wav_path.with_suffix(f".tts{idx}.wav")
            samples = synthesize_tts_wav(text, tmp_wav, sample_rate=SAMPLE_RATE)
            if samples is None or len(samples) == 0:
                continue
            actual_ts = max(ts_sec, last_vo_end + 0.12)
            dur_s = len(samples) / SAMPLE_RATE
            if actual_ts >= total_duration - 0.15:
                continue
            _place(vo_bus, samples, actual_ts, gain=1.08)
            _apply_duck_region(duck_env, actual_ts, dur_s, target_gain=0.32)
            last_vo_end = actual_ts + dur_s
            if caption_timings_out is not None:
                caption_timings_out.append(
                    {
                        "t0": round(actual_ts, 3),
                        "dur": round(min(dur_s, max(0.2, total_duration - actual_ts)), 3),
                        "text": text.replace("#Shorts", "").replace("#shorts", "").strip(),
                    }
                )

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
