"""Stage-1 Critical Gate: 10-minute (600s, 30 fps) real-pipeline A/V sync & fade test.

Generates a real 600.0-second 30 fps MP4 combining:
- Real spoken English phrases synthesized with Windows System.Speech.Synthesis
  containing natural fillers ("um", "uh", "basically", "you know", "kind of")
  and varied pauses (0.25s, 0.50s, 1.20s, 1.80s).
- Synchronized A/V sync anchors every 15.0 seconds (frame 150 inside each block:
  5.0s, 20.0s, ..., 590.0s): a crisp 1-frame full-yellow flash paired with a
  simultaneous 40 ms 2000 Hz tone burst inside a continuous kept 250 Hz anchor bed.

Runs the full CutKing pipeline:
1. probe_media + SHA-256 baseline of source file
2. transcribe_media locally via faster-whisper (tiny.en, word_timestamps=True)
3. detect/propose/apply cuts with Natural profile
4. export_media MP4 at fade_ms=20 and fade_ms=100 (exercises >60 segment chunking!)
5. Verify source SHA-256 untouched, |v_dur - a_dur| < 50 ms, EVERY sync anchor
   (including start, middle, and end) has |audio_t - video_t| < 45 ms, and
   interior cut points have smooth fade-out/fade-in envelopes with no step clicks.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from scipy.io import wavfile

from cutking.editor import (
    apply_proposed_cuts,
    cut_range,
    export_transcript,
    propose_cuts,
)
from cutking.exporter import _quantize_frame_indices, export_media
from cutking.media import compute_rms_envelope, extract_audio_wav, probe_media
from cutking.models import EditSettings, Project
from cutking.profiles import get_profile
from cutking.transcribe import transcribe_media

from tests.conftest import (
    extract_pcm_mono,
    generate_speech_wav,
    run_cmd,
    sha256_file,
    stream_durations,
)

BLOCK_SEC = 15.0
NUM_BLOCKS = 40
TOTAL_SEC = BLOCK_SEC * NUM_BLOCKS  # 600.0 s
FPS = 30
WIDTH = 320
HEIGHT = 180
SAMPLE_RATE = 48000
ANCHOR_OFFSET_SEC = 5.0  # Frame 150 inside every 15s block
BEEP_FREQ_HZ = 2000.0
BEEP_DUR_SEC = 0.040


def _load_wav_mono_resampled(wav_path: Path, target_sr: int = SAMPLE_RATE) -> np.ndarray:
    """Decode any WAV file to mono float32 at target_sr via ffmpeg."""
    proc = run_cmd(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(wav_path),
            "-ac",
            "1",
            "-ar",
            str(target_sr),
            "-f",
            "f32le",
            "-",
        ]
    )
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def _trim_silence_edges(samples: np.ndarray, threshold: float = 0.008) -> np.ndarray:
    """Trim leading/trailing digital silence from a synthesized phrase."""
    idx = np.where(np.abs(samples) > threshold)[0]
    if idx.size == 0:
        return samples
    pad = int(0.02 * SAMPLE_RATE)
    lo = max(0, int(idx[0]) - pad)
    hi = min(len(samples), int(idx[-1]) + pad)
    return samples[lo:hi]


def _normalize_peak(samples: np.ndarray, peak: float = 0.55) -> np.ndarray:
    mx = float(np.max(np.abs(samples))) if samples.size else 0.0
    if mx > 1e-6:
        return (samples * (peak / mx)).astype(np.float32)
    return samples.astype(np.float32)


def _place(buf: np.ndarray, clip: np.ndarray, start_sec: float) -> float:
    """Mix clip into buf starting at start_sec; return end time in seconds."""
    s = int(round(start_sec * SAMPLE_RATE))
    if s >= len(buf):
        return float(len(buf)) / SAMPLE_RATE
    e = min(len(buf), s + len(clip))
    n = e - s
    if n > 0:
        buf[s:e] = np.clip(buf[s:e] + clip[:n], -0.98, 0.98)
    return float(e) / SAMPLE_RATE


def _build_10min_source_mp4(work_dir: Path) -> Path:
    """Build deterministic 600.0s 30fps MP4 with SAPI speech, pauses, fillers, and sync anchors."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = work_dir / "source_10min_sync.mp4"
    if out_mp4.exists() and out_mp4.stat().st_size > 100_000:
        return out_mp4

    phrase_texts = {
        "a": "Welcome back, um, today we are basically testing real video editing sync.",
        "b": "Listen right here.",
        "c": "Uh, you know, that marker keeps the timeline kind of rock solid.",
        "d": "Let us check the next pause right after this sentence.",
    }
    phrases: dict[str, np.ndarray] = {}
    for key, text in phrase_texts.items():
        raw_wav = work_dir / f"sapi_{key}.wav"
        generate_speech_wav(text, raw_wav, voice_index=0)
        pcm = _load_wav_mono_resampled(raw_wav, SAMPLE_RATE)
        phrases[key] = _normalize_peak(_trim_silence_edges(pcm), peak=0.52)

    # Build a single 15.0-second (720,000 sample) audio block.
    block_samples = int(round(BLOCK_SEC * SAMPLE_RATE))
    block = np.zeros(block_samples, dtype=np.float32)

    # Phrase A near start, clipped neatly so it ends before 3.3s leaving a 0.50s pause.
    max_a = int(3.0 * SAMPLE_RATE)
    a_end = _place(block, phrases["a"][:max_a], 0.05)

    # 0.50s pause (deliberately just under Natural's 0.55s min_silence_sec).
    b_start = max(a_end + 0.50, 3.55)
    b_clip = phrases["b"][: max(1, int((4.60 - b_start) * SAMPLE_RATE))]
    _place(block, b_clip, b_start)

    # Continuous loud anchor bed across [4.60s, 5.40s] so silence/filler cuts NEVER remove it.
    bed_s = int(round(4.60 * SAMPLE_RATE))
    bed_e = int(round(5.40 * SAMPLE_RATE))
    bed_t = np.arange(bed_e - bed_s, dtype=np.float64) / SAMPLE_RATE
    bed_env = np.ones_like(bed_t)
    ramp = int(0.015 * SAMPLE_RATE)
    bed_env[:ramp] = np.linspace(0.0, 1.0, ramp)
    bed_env[-ramp:] = np.linspace(1.0, 0.0, ramp)
    bed_wave = (0.16 * np.sin(2.0 * np.pi * 250.0 * bed_t) * bed_env).astype(np.float32)
    block[bed_s:bed_e] = np.clip(block[bed_s:bed_e] + bed_wave, -0.98, 0.98)

    # Exact 40 ms 2000 Hz sync beep starting at ANCHOR_OFFSET_SEC (5.000s = frame 150).
    beep_s = int(round(ANCHOR_OFFSET_SEC * SAMPLE_RATE))
    beep_n = int(round(BEEP_DUR_SEC * SAMPLE_RATE))
    beep_t = np.arange(beep_n, dtype=np.float64) / SAMPLE_RATE
    beep_env = np.ones_like(beep_t)
    b_ramp = int(0.002 * SAMPLE_RATE)
    beep_env[:b_ramp] = np.linspace(0.0, 1.0, b_ramp)
    beep_env[-b_ramp:] = np.linspace(1.0, 0.0, b_ramp)
    beep_wave = (0.72 * np.sin(2.0 * np.pi * BEEP_FREQ_HZ * beep_t) * beep_env).astype(np.float32)
    block[beep_s : beep_s + beep_n] = np.clip(block[beep_s : beep_s + beep_n] + beep_wave, -0.98, 0.98)

    # 1.20s silence gap [5.40s, 6.60s] -> WILL be cut by Natural!
    c_start = 6.60
    max_c = int(3.20 * SAMPLE_RATE)
    c_end = _place(block, phrases["c"][:max_c], c_start)

    # 0.25s natural short pause (NOT cut by Natural).
    d_start = c_end + 0.25
    max_d = max(1, int((12.90 - d_start) * SAMPLE_RATE))
    _place(block, phrases["d"][:max_d], d_start)

    # Trailing [12.90s, 15.00s] = 2.10s silence gap -> WILL be cut by Natural!
    # Tile 40 blocks into exact 600.0s WAV (28,800,000 samples).
    full_audio = np.tile(block, NUM_BLOCKS)
    wav_path = work_dir / "source_10min_audio.wav"
    pcm16 = np.clip(full_audio * 32767.0, -32768, 32767).astype(np.int16)
    wavfile.write(str(wav_path), SAMPLE_RATE, pcm16)

    # Build a single 15.0s (450 frames) video block with bright yellow flash at frame 150.
    anchor_frame = int(round(ANCHOR_OFFSET_SEC * FPS))
    seg_video = work_dir / "block_15s.mp4"
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x141e3c:s={WIDTH}x{HEIGHT}:r={FPS}:d={BLOCK_SEC}",
            "-vf",
            f"drawbox=x=0:y=0:w=iw:h=ih:color=0xffff00:t=fill:enable='eq(n\\,{anchor_frame})'",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "18",
            "-g",
            str(FPS),
            "-keyint_min",
            str(FPS),
            "-sc_threshold",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-frames:v",
            str(int(round(BLOCK_SEC * FPS))),
            "-an",
            str(seg_video),
        ]
    )

    # Concat 40 identical 15s closed-GOP blocks cleanly with stream copy + mux 600s audio.
    concat_txt = work_dir / "blocks_concat.txt"
    escaped = seg_video.as_posix().replace("'", "'\\''")
    concat_txt.write_text("\n".join(f"file '{escaped}'" for _ in range(NUM_BLOCKS)) + "\n", encoding="utf-8")

    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-i",
            str(wav_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            "-t",
            f"{TOTAL_SEC:.3f}",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
    )
    return out_mp4


def _detect_yellow_flash_times(video_path: Path, fps: float = float(FPS)) -> list[float]:
    """Detect all bright-yellow flash frame timestamps in seconds (frame start PTS)."""
    # Scale down to 16x9 RGB for super-fast decoding of entire edited video.
    w, h = 16, 9
    frame_bytes = w * h * 3
    proc = run_cmd(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"scale={w}:{h}",
            "-an",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ]
    )
    raw = np.frombuffer(proc.stdout, dtype=np.uint8)
    n_frames = raw.size // frame_bytes
    frames = raw[: n_frames * frame_bytes].reshape((n_frames, h * w, 3))
    means = frames.mean(axis=1)  # (n_frames, 3) RGB
    is_flash = (means[:, 0] > 170.0) & (means[:, 1] > 170.0) & (means[:, 2] < 90.0)

    # Collapse contiguous flash frames (should be 1 frame each) into center timestamp.
    times: list[float] = []
    padded = np.concatenate(([False], is_flash, [False]))
    changes = np.diff(padded.astype(np.int8))
    starts = np.where(changes == 1)[0]
    ends = np.where(changes == -1)[0]
    for s_idx, e_idx in zip(starts, ends):
        mid_frame = 0.5 * (s_idx + (e_idx - 1))
        times.append(float(mid_frame) / fps)
    return times


def _detect_beep_times(audio_path: Path, sample_rate: int = SAMPLE_RATE) -> list[float]:
    """Detect all 40 ms 2000 Hz sync beep onset timestamps via quadrature demodulation."""
    pcm = extract_pcm_mono(audio_path, sample_rate=sample_rate).astype(np.float64)
    t = np.arange(pcm.size, dtype=np.float64) / sample_rate
    # Compute complex envelope at 2000 Hz smoothed over a 10 ms moving average.
    mix_i = pcm * np.cos(2.0 * np.pi * BEEP_FREQ_HZ * t)
    mix_q = pcm * np.sin(2.0 * np.pi * BEEP_FREQ_HZ * t)
    win = int(round(0.010 * sample_rate))
    kernel = np.ones(win, dtype=np.float64) / win
    # Downsample envelope every 48 samples (1 ms) using cumulative sums for speed.
    hop = max(1, sample_rate // 1000)  # 1 ms resolution
    cs_i = np.concatenate(([0.0], np.cumsum(mix_i)))
    cs_q = np.concatenate(([0.0], np.cumsum(mix_q)))
    idx = np.arange(0, pcm.size - win, hop)
    env_i = (cs_i[idx + win] - cs_i[idx]) / win
    env_q = (cs_q[idx + win] - cs_q[idx]) / win
    env = 2.0 * np.hypot(env_i, env_q)  # ~0.72 during beep

    peak_ref = float(np.max(env)) if env.size else 0.0
    if peak_ref < 0.15:
        return []
    thresh = max(0.25, peak_ref * 0.45)
    above = env > thresh

    padded = np.concatenate(([False], above, [False]))
    changes = np.diff(padded.astype(np.int8))
    starts = np.where(changes == 1)[0]
    ends = np.where(changes == -1)[0]

    times: list[float] = []
    for s_ms, e_ms in zip(starts, ends):
        dur_ms = e_ms - s_ms
        if dur_ms < 15:
            continue
        # Center of the 40ms beep (minus half beep duration = beep onset = frame start).
        center_sec = ((s_ms + e_ms) * 0.5) * (hop / sample_rate) + (win * 0.5 / sample_rate)
        onset_sec = center_sec - (BEEP_DUR_SEC * 0.5)
        times.append(float(onset_sec))
    return times


def _measure_fade_around_cuts(
    exported_mp4: Path,
    frame_segments: list[tuple[int, int]],
    fps: float,
    fade_ms: float,
) -> list[dict[str, float]]:
    """Measure PCM amplitude right at interior cut boundaries and adjacent shoulders."""
    pcm = extract_pcm_mono(exported_mp4, sample_rate=SAMPLE_RATE)
    # Build exact output timeline timestamps of interior junctions.
    cum_frames = 0
    junctions: list[float] = []
    for idx, (sf, ef) in enumerate(frame_segments[:-1]):
        cum_frames += ef - sf
        junctions.append(cum_frames / fps)

    def _rms_window(t0: float, t1: float) -> float:
        s0 = max(0, int(round(t0 * SAMPLE_RATE)))
        s1 = min(pcm.size, int(round(t1 * SAMPLE_RATE)))
        if s1 <= s0:
            return 0.0
        seg = pcm[s0:s1]
        return float(np.sqrt(np.mean(seg.astype(np.float64) ** 2)))

    def _max_step(t0: float, t1: float) -> float:
        s0 = max(0, int(round(t0 * SAMPLE_RATE)))
        s1 = min(pcm.size, int(round(t1 * SAMPLE_RATE)))
        if s1 - s0 < 2:
            return 0.0
        return float(np.max(np.abs(np.diff(pcm[s0:s1]))))

    # Pick junctions that have the highest shoulder energy (so fade checks aren't trivial silence).
    candidates = []
    for t_cut in junctions:
        left_sh = _rms_window(t_cut - 0.14, t_cut - 0.04)
        right_sh = _rms_window(t_cut + 0.04, t_cut + 0.14)
        energy = max(left_sh, right_sh)
        candidates.append((energy, t_cut, left_sh, right_sh))
    candidates.sort(key=lambda x: x[0], reverse=True)

    results: list[dict[str, float]] = []
    for energy, t_cut, left_sh, right_sh in candidates[:5]:
        center_rms = _rms_window(t_cut - 0.002, t_cut + 0.002)
        step = _max_step(t_cut - 0.005, t_cut + 0.005)
        results.append(
            {
                "t_cut": round(t_cut, 4),
                "fade_ms": fade_ms,
                "splice_rms": round(center_rms, 6),
                "left_shoulder_rms": round(left_sh, 6),
                "right_shoulder_rms": round(right_sh, 6),
                "shoulder_energy": round(energy, 6),
                "max_step": round(step, 6),
            }
        )
    return results


def test_10min_full_pipeline_sync_and_fades(tmp_media_dir: Path) -> None:
    """Full end-to-end 10-minute talking-head CutKing sync, drift, and fade verification."""
    work_dir = tmp_media_dir / "ten_min_sync"
    src_mp4 = _build_10min_source_mp4(work_dir)

    # 1. Probe source + record SHA-256 baseline.
    src_sha_before = sha256_file(src_mp4)
    media = probe_media(src_mp4)
    assert media.has_video and media.has_audio
    assert abs(media.duration - TOTAL_SEC) < 0.15, f"Expected ~600s source, got {media.duration}"
    assert abs(media.fps - FPS) < 0.05

    # Check source itself has exact 40 anchors (sanity check before editing).
    src_flashes = _detect_yellow_flash_times(src_mp4, media.fps)
    src_beeps = _detect_beep_times(src_mp4)
    assert len(src_flashes) == NUM_BLOCKS, f"Expected {NUM_BLOCKS} source flashes, got {len(src_flashes)}"
    assert len(src_beeps) == NUM_BLOCKS, f"Expected {NUM_BLOCKS} source beeps, got {len(src_beeps)}"

    # 2. Extract 16kHz WAV, compute RMS envelope, and transcribe with faster-whisper locally.
    wav_16k = work_dir / "source_10min_16k.wav"
    extract_audio_wav(src_mp4, wav_16k, sample_rate=16000)
    rms_db, rms_ts = compute_rms_envelope(wav_16k, hop_ms=10.0)
    assert rms_db.size > 10000

    words, lang, device_used = transcribe_media(wav_16k, model_name="tiny.en")
    assert len(words) > 200, f"Expected real spoken transcript (>200 words), got {len(words)}"
    assert lang == "en"
    assert device_used

    # 3. Build Project using Natural profile, propose cuts & apply them.
    nat_profile = get_profile("Natural")
    assert nat_profile is not None
    settings = EditSettings.from_dict(nat_profile["settings"])
    project = Project(
        name="10min_sync_test",
        source_path=str(src_mp4),
        media=media,
        model_name="tiny.en",
        language=lang,
        device_used=device_used,
        words=words,
        settings=settings,
    )

    proposals = propose_cuts(project, rms_db=(rms_db, rms_ts), hop_ms=10.0)
    assert len(proposals) > 30, f"Expected many silence/filler proposals, got {len(proposals)}"
    applied = apply_proposed_cuts(project)
    assert len(applied) > 30

    # Ensure no sync anchor [block*15 + 4.90, block*15 + 5.15] was accidentally cut.
    kept_before_manual = project.kept_segments()
    for blk in range(NUM_BLOCKS):
        anchor_t = blk * BLOCK_SEC + ANCHOR_OFFSET_SEC
        inside_kept = any(s <= anchor_t and anchor_t + BEEP_DUR_SEC <= e for s, e in kept_before_manual)
        assert inside_kept, f"Anchor {blk} at {anchor_t:.2f}s was cut by Natural profile!"

    # Also add 3 explicit interior manual cuts right inside loud 250Hz anchor beds
    # (away from the beep!) so fade-out/fade-in envelopes are guaranteed measurable on loud audio.
    for blk in (2, 19, 37):
        t0 = blk * BLOCK_SEC + 4.72
        cut_range(project, t0, t0 + 0.10, label="Loud fade probe cut")

    kept = project.kept_segments()
    frame_segs = _quantize_frame_indices(kept, media.fps_num, media.fps_den, media.duration)
    assert len(frame_segs) > 60, (
        f"Expected >60 kept segments to exercise chunked exporter, got {len(frame_segs)}"
    )

    # Sanity-check retimed transcript export on full 10-min project.
    srt_text = export_transcript(project, "srt")
    assert "-->" in srt_text

    # 4. Export MP4 with fade_ms=20 and fade_ms=100.
    out_20 = work_dir / "export_10min_fade20.mp4"
    out_100 = work_dir / "export_10min_fade100.mp4"
    export_media(project, out_20, fmt="mp4", resolution="original", fade_ms=20.0)
    export_media(project, out_100, fmt="mp4", resolution="original", fade_ms=100.0)

    # 5a. Original source SHA-256 unchanged byte-for-byte.
    src_sha_after = sha256_file(src_mp4)
    assert src_sha_after == src_sha_before, "Source 10-min MP4 was modified!"

    # 5b. Check |video_duration - audio_duration| < 0.050s AND sync drift < 0.045s on BOTH exports.
    summary_lines = [
        f"whisper_model=tiny.en device={device_used} words={len(words)}",
        f"src_duration={media.duration:.3f}s cuts_applied={len(applied)+3} kept_segments={len(frame_segs)} edited_est={project.total_edited_duration():.3f}s",
    ]
    for label, mp4_path, fade_ms in (("fade20", out_20, 20.0), ("fade100", out_100, 100.0)):
        durs = stream_durations(mp4_path)
        va_diff = abs(durs["video"] - durs["audio"])
        assert va_diff < 0.050, (
            f"{label}: |v_dur - a_dur| = {va_diff*1000:.2f} ms >= 50 ms "
            f"(video={durs['video']:.4f}, audio={durs['audio']:.4f})"
        )

        flashes = _detect_yellow_flash_times(mp4_path, durs["fps"] or FPS)
        beeps = _detect_beep_times(mp4_path)
        assert len(flashes) == NUM_BLOCKS, f"{label}: expected {NUM_BLOCKS} flash anchors, got {len(flashes)}"
        assert len(beeps) == NUM_BLOCKS, f"{label}: expected {NUM_BLOCKS} beep anchors, got {len(beeps)}"

        diffs_ms = [(b - f) * 1000.0 for f, b in zip(flashes, beeps)]
        max_abs_ms = max(abs(d) for d in diffs_ms)
        start_ms = diffs_ms[0]
        mid_ms = diffs_ms[len(diffs_ms) // 2]
        end_ms = diffs_ms[-1]

        assert max_abs_ms < 45.0, (
            f"{label}: sync drift exceeded 45 ms! max={max_abs_ms:.2f} ms "
            f"(start={start_ms:+.2f} ms, mid={mid_ms:+.2f} ms, end={end_ms:+.2f} ms)"
        )

        fade_stats = _measure_fade_around_cuts(mp4_path, frame_segs, media.fps, fade_ms)
        assert len(fade_stats) >= 3
        for st in fade_stats[:3]:
            assert st["shoulder_energy"] > 0.05, f"{label}: expected loud shoulder energy for {st}"
            # Smooth fade must suppress splice-point energy far below shoulder energy and avoid full-scale click.
            assert st["splice_rms"] < st["shoulder_energy"] * 0.35, (
                f"{label}: splice RMS not attenuated at {st}"
            )
            assert st["max_step"] < 0.25, f"{label}: harsh step click detected at {st}"

        top3 = fade_stats[:3]
        fade_summary = ", ".join(
            f"@{s['t_cut']:.2f}s(splice={s['splice_rms']:.4f},sh={s['shoulder_energy']:.4f},step={s['max_step']:.4f})"
            for s in top3
        )
        summary_lines.append(
            f"{label}: v_dur={durs['video']:.4f}s a_dur={durs['audio']:.4f}s "
            f"|v-a|={va_diff*1000:.2f}ms "
            f"drift(start/mid/end/max)={start_ms:+.2f}/{mid_ms:+.2f}/{end_ms:+.2f}/{max_abs_ms:.2f}ms "
            f"fades=[{fade_summary}]"
        )

    print("\n=== 10-MINUTE SYNC GATE METRICS ===")
    for line in summary_lines:
        print(line)
