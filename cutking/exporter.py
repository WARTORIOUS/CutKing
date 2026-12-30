"""Zero-drift FFmpeg media exporter with NVENC GPU encoding and audio peak normalisation."""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from cutking.mastering import build_mastering_ffmpeg_filters
from cutking.media import CREATE_NO_WINDOW, has_ffmpeg
from cutking.models import AudioLayer, Project, VALID_AUDIO_NORM_MODES, merge_intervals

OUTPUT_SAMPLE_RATE = 48000
CHUNK_SEGMENT_LIMIT = 60

VIDEO_FORMATS = {"mp4", "webm"}
AUDIO_FORMATS = {"wav", "mp3", "m4a"}
SUPPORTED_FORMATS = VIDEO_FORMATS | AUDIO_FORMATS

RESOLUTION_HEIGHTS = {
    "original": None,
    "4k": 2160,
    "2160p": 2160,
    "1080p": 1080,
    "720p": 720,
}

_NVENC_CACHE: Optional[bool] = None
_NVENC_LOCK = threading.Lock()
_VT_CACHE: Optional[bool] = None
_VT_LOCK = threading.Lock()
_LAST_ENCODER_USED: str = "libx264"
_LAST_FALLBACK_NOTICE: Optional[str] = None
_MAX_VOL_RE = re.compile(r"max_volume:\s*(-?[0-9]+(?:\.[0-9]+)?|-inf)\s*dB", re.IGNORECASE)


def has_nvenc() -> bool:
    """Probe whether ffmpeg can encode H.264 via NVIDIA NVENC (cached per process)."""
    global _NVENC_CACHE
    with _NVENC_LOCK:
        if _NVENC_CACHE is not None:
            return _NVENC_CACHE
        if not has_ffmpeg():
            _NVENC_CACHE = False
            return False
        try:
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=320x240:d=0.1",
                    "-c:v",
                    "h264_nvenc",
                    "-f",
                    "null",
                    "-",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=CREATE_NO_WINDOW,
            )
            _NVENC_CACHE = proc.returncode == 0
        except Exception:
            _NVENC_CACHE = False
        return _NVENC_CACHE


def has_videotoolbox() -> bool:
    """Probe whether ffmpeg can encode H.264 via Apple VideoToolbox (macOS only, cached)."""
    global _VT_CACHE
    if sys.platform != "darwin":
        return False
    with _VT_LOCK:
        if _VT_CACHE is not None:
            return _VT_CACHE
        if not has_ffmpeg():
            _VT_CACHE = False
            return False
        try:
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=320x240:d=0.1",
                    "-c:v",
                    "h264_videotoolbox",
                    "-f",
                    "null",
                    "-",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=CREATE_NO_WINDOW,
            )
            _VT_CACHE = proc.returncode == 0
        except Exception:
            _VT_CACHE = False
        return _VT_CACHE


def detect_hw_video_encoder() -> Optional[str]:
    """Return the preferred available hardware H.264 encoder, or None for CPU libx264."""
    if has_nvenc():
        return "h264_nvenc"
    if has_videotoolbox():
        return "h264_videotoolbox"
    return None


def get_last_encoder_used() -> str:
    """Return the video encoder actually used by the most recent export_media call."""
    return _LAST_ENCODER_USED


def get_last_fallback_notice() -> Optional[str]:
    """Return plain-English GPU-to-CPU fallback notice from the most recent export, if any."""
    return _LAST_FALLBACK_NOTICE


def default_output_path(source_path: str | Path, fmt: str = "mp4") -> Path:
    """Return <stem>.cutking.<ext>, auto-numbering if that file already exists."""
    src = Path(source_path).expanduser().resolve()
    ext = str(fmt or "mp4").strip().lower().lstrip(".")
    candidate = src.with_name(f"{src.stem}.cutking.{ext}")
    if not candidate.exists():
        return candidate
    idx = 2
    while True:
        numbered = src.with_name(f"{src.stem}.cutking-{idx}.{ext}")
        if not numbered.exists():
            return numbered
        idx += 1


def compute_fade_duration(seg_duration: float, fade_ms: float) -> float:
    """Clamp per-boundary fade duration so short segments never over-fade."""
    f_ms = max(0.0, min(150.0, float(fade_ms)))
    if f_ms <= 0.0 or seg_duration <= 0.0:
        return 0.0
    return min(f_ms / 1000.0, float(seg_duration) / 2.2)


def _quantize_frame_indices(
    segments: list[tuple[float, float]],
    fps_num: int,
    fps_den: int,
    max_duration: float,
) -> list[tuple[int, int]]:
    num = int(fps_num or 30)
    den = int(fps_den or 1)
    if num <= 0 or den <= 0:
        num, den = 30, 1
    fps = num / den
    max_frame = int(math.floor(max_duration * fps + 1e-6)) if max_duration > 0.0 else None

    raw_frames: list[tuple[int, int]] = []
    for s, e in segments:
        sf = max(0, int(round(float(s) * fps)))
        ef = max(0, int(round(float(e) * fps)))
        if max_frame is not None:
            sf = min(sf, max_frame)
            ef = min(ef, max_frame)
        if ef > sf:
            raw_frames.append((sf, ef))

    if not raw_frames:
        return []

    raw_frames.sort(key=lambda pair: (pair[0], pair[1]))
    merged: list[tuple[int, int]] = [raw_frames[0]]
    for sf, ef in raw_frames[1:]:
        psf, pef = merged[-1]
        if sf <= pef:
            merged[-1] = (psf, max(pef, ef))
        else:
            merged.append((sf, ef))

    return [(sf, ef) for sf, ef in merged if (ef - sf) >= 2]


def quantize_segments(
    segments: list[tuple[float, float]],
    fps_num: int,
    fps_den: int,
    max_duration: float,
) -> list[tuple[float, float]]:
    """Snap [start, end] segments to exact integer video frame boundaries."""
    num = int(fps_num or 30)
    den = int(fps_den or 1)
    if num <= 0 or den <= 0:
        num, den = 30, 1
    fps = num / den
    frames = _quantize_frame_indices(segments, num, den, max_duration)
    return [(sf / fps, ef / fps) for sf, ef in frames]


def _build_filter_complex(
    frame_segments: list[tuple[int, int]],
    total_count: int,
    global_offset: int,
    fps_num: int,
    fps_den: int,
    include_video: bool,
    include_audio: bool,
    fade_ms: float,
    scale_height: Optional[int],
) -> tuple[str, list[str]]:
    """Build an FFmpeg filter_complex graph with sample-exact A/V trim and fades."""
    n = len(frame_segments)
    fps = fps_num / fps_den
    lines: list[str] = []

    if include_video:
        if n == 1:
            lines.append("[0:v]format=yuv420p[vsrc0]")
        else:
            outs = "".join(f"[vsrc{i}]" for i in range(n))
            lines.append(f"[0:v]format=yuv420p,split={n}{outs}")

    if include_audio:
        base_audio = (
            f"[0:a]aresample={OUTPUT_SAMPLE_RATE}:async=1:first_pts=0,"
            "aformat=sample_fmts=fltp:channel_layouts=stereo,"
            "asetpts=N/SR/TB"
        )
        if n == 1:
            lines.append(f"{base_audio}[asrc0]")
        else:
            outs = "".join(f"[asrc{i}]" for i in range(n))
            lines.append(f"{base_audio},asplit={n}{outs}")

    concat_inputs: list[str] = []
    for i, (sf, ef) in enumerate(frame_segments):
        global_idx = global_offset + i
        seg_dur = (ef - sf) / fps
        if include_video:
            lines.append(
                f"[vsrc{i}]trim=start_frame={sf}:end_frame={ef},setpts=PTS-STARTPTS[v{i}]"
            )
            concat_inputs.append(f"[v{i}]")
        if include_audio:
            s_samp = int(round((sf * fps_den / fps_num) * OUTPUT_SAMPLE_RATE))
            e_samp = int(round((ef * fps_den / fps_num) * OUTPUT_SAMPLE_RATE))
            if e_samp <= s_samp:
                e_samp = s_samp + 1
            chain = [
                f"atrim=start_sample={s_samp}:end_sample={e_samp}",
                "asetpts=PTS-STARTPTS",
            ]
            fade_sec = compute_fade_duration(seg_dur, fade_ms)
            if fade_sec >= 0.001:
                if global_idx > 0:
                    chain.append(f"afade=t=in:st=0:d={fade_sec:.6f}:curve=qsin")
                if global_idx < total_count - 1:
                    fade_out_st = max(0.0, seg_dur - fade_sec)
                    chain.append(
                        f"afade=t=out:st={fade_out_st:.6f}:d={fade_sec:.6f}:curve=qsin"
                    )
            lines.append(f"[asrc{i}]{','.join(chain)}[a{i}]")
            concat_inputs.append(f"[a{i}]")

    maps: list[str] = []
    if include_video and include_audio:
        lines.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=1[vcat][aout]")
        if scale_height is not None:
            lines.append(f"[vcat]scale=-2:{scale_height}:flags=lanczos[vout]")
            maps.extend(["-map", "[vout]"])
        else:
            maps.extend(["-map", "[vcat]"])
        maps.extend(["-map", "[aout]"])
    elif include_video:
        lines.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=0[vcat]")
        if scale_height is not None:
            lines.append(f"[vcat]scale=-2:{scale_height}:flags=lanczos[vout]")
            maps.extend(["-map", "[vout]"])
        else:
            maps.extend(["-map", "[vcat]"])
    elif include_audio:
        lines.append(f"{''.join(concat_inputs)}concat=n={n}:v=0:a=1[aout]")
        maps.extend(["-map", "[aout]"])

    return ";\n".join(lines), maps


def _video_codec_args(
    fmt: str,
    fps_num: int,
    fps_den: int,
    *,
    intermediate: bool = False,
    use_nvenc: bool = False,
    hw_encoder: Optional[str] = None,
) -> list[str]:
    eff_hw = hw_encoder if hw_encoder is not None else ("h264_nvenc" if use_nvenc else None)
    if eff_hw == "h264_nvenc" and fmt == "mp4":
        if intermediate:
            return [
                "-c:v",
                "h264_nvenc",
                "-preset",
                "p1",
                "-rc",
                "vbr",
                "-cq",
                "12",
                "-b:v",
                "0",
                "-pix_fmt",
                "yuv420p",
                "-r",
                f"{fps_num}/{fps_den}",
            ]
        return [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p4",
            "-rc",
            "vbr",
            "-cq",
            "19",
            "-b:v",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-r",
            f"{fps_num}/{fps_den}",
            "-movflags",
            "+faststart",
        ]
    if eff_hw == "h264_videotoolbox" and fmt == "mp4":
        args = [
            "-c:v",
            "h264_videotoolbox",
            "-q:v",
            "80" if intermediate else "65",
            "-pix_fmt",
            "yuv420p",
            "-r",
            f"{fps_num}/{fps_den}",
        ]
        if not intermediate:
            args.extend(["-movflags", "+faststart"])
        return args
    if intermediate:
        return [
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "10",
            "-pix_fmt",
            "yuv420p",
            "-r",
            f"{fps_num}/{fps_den}",
        ]
    if fmt == "webm":
        return [
            "-c:v",
            "libvpx-vp9",
            "-crf",
            "30",
            "-b:v",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-r",
            f"{fps_num}/{fps_den}",
        ]
    return [
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-r",
        f"{fps_num}/{fps_den}",
        "-movflags",
        "+faststart",
    ]


def _audio_codec_args(fmt: str, intermediate: bool = False) -> list[str]:
    if intermediate:
        return ["-c:a", "pcm_s16le", "-ar", str(OUTPUT_SAMPLE_RATE), "-ac", "2"]
    if fmt == "wav":
        return ["-c:a", "pcm_s16le", "-ar", str(OUTPUT_SAMPLE_RATE), "-ac", "2"]
    if fmt == "mp3":
        return ["-c:a", "libmp3lame", "-b:a", "192k", "-ar", str(OUTPUT_SAMPLE_RATE), "-ac", "2"]
    if fmt == "webm":
        return ["-c:a", "libopus", "-b:a", "128k", "-ar", str(OUTPUT_SAMPLE_RATE), "-ac", "2"]
    return ["-c:a", "aac", "-b:a", "192k", "-ar", str(OUTPUT_SAMPLE_RATE), "-ac", "2"]


def _measure_volumedetect_peak_db(media_path: Path) -> Optional[float]:
    """Measure exact max_volume peak in dBFS of a rendered audio/video file."""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(media_path),
            "-vn",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    output = (proc.stderr or "") + "\n" + (proc.stdout or "")
    match = _MAX_VOL_RE.search(output)
    if not match:
        return None
    raw = match.group(1).lower()
    if raw == "-inf":
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _build_audio_norm_filter(
    mode: str,
    target_db: float,
    measured_peak_db: Optional[float],
) -> Optional[str]:
    if mode == "off":
        return None
    if mode == "loudnorm":
        return "loudnorm=I=-14:TP=-1.0:LRA=11"
    if mode == "adjust_gain":
        clamped = max(-24.0, min(24.0, float(target_db)))
        return f"volume={clamped:.2f}dB"
    if mode in ("normalize_peaks", "normalize_max"):
        if measured_peak_db is None:
            return None
        target = max(-24.0, min(0.0, float(target_db)))
        gain_db = target - measured_peak_db
        target_lin = max(0.001, min(1.0, 10.0 ** (target / 20.0)))
        if mode == "normalize_peaks":
            return (
                f"volume={gain_db:.2f}dB,"
                f"alimiter=limit={target_lin:.6f}:attack=5:release=50:level=disabled"
            )
        return f"volume={gain_db:.2f}dB"
    return None


def _run_ffmpeg(
    cmd: list[str],
    expected_duration: float,
    progress_cb: Optional[Callable[[float, str], None]],
    progress_base: float,
    progress_span: float,
    label: str,
    cancel_event: Optional[threading.Event],
) -> None:
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    stderr_lines: list[str] = []

    def _drain_stderr() -> None:
        if proc.stderr is None:
            return
        for line in proc.stderr:
            stderr_lines.append(line)
            if len(stderr_lines) > 200:
                del stderr_lines[:-200]

    err_thread = threading.Thread(target=_drain_stderr, daemon=True)
    err_thread.start()

    try:
        if proc.stdout is not None:
            for raw in proc.stdout:
                if cancel_event is not None and cancel_event.is_set():
                    proc.terminate()
                    proc.wait(timeout=5)
                    raise RuntimeError("Export cancelled.")
                line = raw.strip()
                if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                    val_str = line.split("=", 1)[1].strip()
                    if val_str.isdigit() and expected_duration > 0.0 and progress_cb is not None:
                        t_sec = int(val_str) / 1_000_000.0
                        frac = max(0.0, min(1.0, t_sec / expected_duration))
                        pct = progress_base + progress_span * frac
                        progress_cb(pct, f"{label} ({t_sec:.1f}s / {expected_duration:.1f}s)")
        ret = proc.wait()
    finally:
        err_thread.join(timeout=2)

    if ret != 0:
        detail = "".join(stderr_lines)[-1500:].strip()
        raise RuntimeError(f"FFmpeg failed (exit {ret}): {detail}")


def _apply_audio_norm_postpass(
    src_media: Path,
    dst_media: Path,
    *,
    out_fmt: str,
    include_video: bool,
    norm_mode: str,
    norm_target_db: float,
    expected_duration: float,
    progress_cb: Optional[Callable[[float, str], None]],
    cancel_event: Optional[threading.Event],
) -> None:
    """Apply audio normalisation after concat while stream-copying video (zero A/V drift)."""
    measured_peak: Optional[float] = None
    if norm_mode in ("normalize_peaks", "normalize_max"):
        if progress_cb is not None:
            progress_cb(88.0, "Measuring audio peak amplitude...")
        measured_peak = _measure_volumedetect_peak_db(src_media)

    af_chain = _build_audio_norm_filter(norm_mode, norm_target_db, measured_peak)
    if not af_chain:
        shutil.move(str(src_media), str(dst_media))
        return

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-progress",
        "pipe:1",
        "-nostats",
        "-i",
        str(src_media),
        "-map",
        "0",
    ]
    if include_video:
        cmd.extend(["-c:v", "copy"])
        if out_fmt == "mp4":
            cmd.extend(["-movflags", "+faststart"])
    else:
        cmd.append("-vn")
    cmd.extend(["-af", af_chain])
    cmd.extend(_audio_codec_args(out_fmt))
    cmd.append(str(dst_media))

    _run_ffmpeg(
        cmd,
        expected_duration=expected_duration,
        progress_cb=progress_cb,
        progress_base=90.0,
        progress_span=8.0,
        label="Normalizing audio",
        cancel_event=cancel_event,
    )


def _map_beeps_to_output_timeline(
    source_beeps: list[tuple[float, float]],
    frame_segments: list[tuple[int, int]],
    fps_num: int,
    fps_den: int,
) -> list[tuple[float, float]]:
    """Map source [start, end] beep intervals onto the cut/concatenated output timeline."""
    if not source_beeps or not frame_segments:
        return []
    fps = (float(fps_num) / float(fps_den)) if (fps_num > 0 and fps_den > 0) else 30.0
    mapped: list[tuple[float, float]] = []
    out_cursor = 0.0
    for sf, ef in frame_segments:
        seg_s = sf / fps
        seg_e = ef / fps
        seg_dur = max(0.0, seg_e - seg_s)
        for bs, be in source_beeps:
            ov_s = max(seg_s, float(bs))
            ov_e = min(seg_e, float(be))
            if ov_e > ov_s + 1e-4:
                mapped.append((out_cursor + (ov_s - seg_s), out_cursor + (ov_e - seg_s)))
        out_cursor += seg_dur
    return merge_intervals(mapped, gap_tol=0.005)


def _apply_censor_beeps_postpass(
    src_media: Path,
    dst_media: Path,
    *,
    beep_intervals: list[tuple[float, float]],
    out_fmt: str,
    include_video: bool,
    beep_frequency_hz: float,
    beep_volume_db: float,
    beep_attack_ms: float,
    beep_release_ms: float,
    expected_duration: float,
    progress_cb: Optional[Callable[[float, str], None]],
    cancel_event: Optional[threading.Event],
) -> None:
    """Replace audio inside `beep_intervals` with a smooth sine censor beep while stream-copying video."""
    if not beep_intervals:
        shutil.move(str(src_media), str(dst_media))
        return

    is_silence = float(beep_frequency_hz) <= 0.0
    if progress_cb is not None:
        if is_silence:
            progress_cb(91.0, f"Muting {len(beep_intervals)} interval(s)...")
        else:
            progress_cb(91.0, f"Applying {len(beep_intervals)} censor beep(s)...")

    measured_peak = _measure_volumedetect_peak_db(src_media)
    ref_peak_db = measured_peak if measured_peak is not None else -6.0
    beep_db = max(-24.0, min(-3.0, ref_peak_db + float(beep_volume_db)))
    beep_amp = 0.0 if is_silence else float(10.0 ** (beep_db / 20.0))

    freq_hz = 0.0 if is_silence else max(300.0, min(3000.0, float(beep_frequency_hz)))
    attack_sec = max(0.001, min(0.050, float(beep_attack_ms) / 1000.0))
    release_sec = max(0.001, min(0.060, float(beep_release_ms) / 1000.0))
    sr = OUTPUT_SAMPLE_RATE
    chunk_frames = sr  # 1.0s stereo float32 chunks
    bytes_per_frame = 2 * 4  # stereo float32
    chunk_bytes = chunk_frames * bytes_per_frame

    dec_cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src_media),
        "-vn",
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ar",
        str(sr),
        "-ac",
        "2",
        "pipe:1",
    ]
    enc_cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src_media),
        "-f",
        "f32le",
        "-ar",
        str(sr),
        "-ac",
        "2",
        "-i",
        "pipe:0",
    ]
    if include_video:
        enc_cmd.extend(["-map", "0:v", "-map", "1:a", "-c:v", "copy"])
        if out_fmt == "mp4":
            enc_cmd.extend(["-movflags", "+faststart"])
    else:
        enc_cmd.extend(["-map", "1:a", "-vn"])
    enc_cmd.extend(_audio_codec_args(out_fmt))
    enc_cmd.append(str(dst_media))

    dec_proc = subprocess.Popen(
        dec_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=CREATE_NO_WINDOW,
    )
    enc_proc = subprocess.Popen(
        enc_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=CREATE_NO_WINDOW,
    )

    dec_err: list[bytes] = []
    enc_err: list[bytes] = []

    def _drain_bytes(stream: Any, bucket: list[bytes]) -> None:
        if stream is None:
            return
        try:
            data = stream.read()
            if data:
                bucket.append(data)
        except Exception:
            pass

    t_dec = threading.Thread(target=_drain_bytes, args=(dec_proc.stderr, dec_err), daemon=True)
    t_enc = threading.Thread(target=_drain_bytes, args=(enc_proc.stderr, enc_err), daemon=True)
    t_dec.start()
    t_enc.start()

    try:
        idx0 = 0
        assert dec_proc.stdout is not None and enc_proc.stdin is not None
        while True:
            if cancel_event is not None and cancel_event.is_set():
                dec_proc.terminate()
                enc_proc.terminate()
                raise RuntimeError("Export cancelled.")
            raw = dec_proc.stdout.read(chunk_bytes)
            if not raw:
                break
            usable = (len(raw) // bytes_per_frame) * bytes_per_frame
            if usable <= 0:
                break
            n_frames = usable // bytes_per_frame
            t_start = idx0 / sr
            t_end = (idx0 + n_frames) / sr

            # Only allocate DSP arrays when a beep overlaps this chunk.
            nearby = [
                (bs, be)
                for bs, be in beep_intervals
                if be >= (t_start - release_sec - 0.002) and bs <= (t_end + attack_sec + 0.002)
            ]
            if not nearby:
                enc_proc.stdin.write(raw[:usable])
            else:
                pcm = np.frombuffer(raw[:usable], dtype=np.float32).reshape(n_frames, 2).copy()
                t = (idx0 + np.arange(n_frames, dtype=np.float64)) / sr
                duck_gain = np.ones(n_frames, dtype=np.float32)
                beep_env = np.zeros(n_frames, dtype=np.float32)

                for bs, be in nearby:
                    dur = max(1e-4, be - bs)
                    att = min(attack_sec, 0.5 * dur)
                    rel = min(release_sec, 0.5 * dur)

                    # Dialogue ducking: raised-cosine ramp down into bs, 0 during [bs, be], raised-cosine up after be
                    local_duck = np.ones(n_frames, dtype=np.float32)
                    in_mask = (t >= bs) & (t <= be)
                    if np.any(in_mask):
                        local_duck[in_mask] = 0.0

                    pre_s = bs - attack_sec
                    pre_mask = (t >= pre_s) & (t < bs)
                    if np.any(pre_mask):
                        u = np.clip((t[pre_mask] - pre_s) / attack_sec, 0.0, 1.0)
                        local_duck[pre_mask] = (0.5 * (1.0 + np.cos(np.pi * u))).astype(np.float32)

                    post_e = be + release_sec
                    post_mask = (t > be) & (t <= post_e)
                    if np.any(post_mask):
                        u = np.clip((t[post_mask] - be) / release_sec, 0.0, 1.0)
                        local_duck[post_mask] = (0.5 * (1.0 - np.cos(np.pi * u))).astype(np.float32)

                    duck_gain = np.minimum(duck_gain, local_duck)

                    if is_silence:
                        continue
                    # Sine beep envelope inside [bs, be] with raised-cosine attack and release
                    if np.any(in_mask):
                        tb = t[in_mask]
                        env = np.ones(tb.shape[0], dtype=np.float64)
                        if att > 1e-6:
                            ua = np.clip((tb - bs) / att, 0.0, 1.0)
                            env = np.minimum(env, 0.5 * (1.0 - np.cos(np.pi * ua)))
                        if rel > 1e-6:
                            ur = np.clip((be - tb) / rel, 0.0, 1.0)
                            env = np.minimum(env, 0.5 * (1.0 - np.cos(np.pi * ur)))
                        beep_env[in_mask] = np.maximum(beep_env[in_mask], env.astype(np.float32))

                if is_silence:
                    pcm[:, 0] = np.clip(pcm[:, 0] * duck_gain, -0.999, 0.999)
                    pcm[:, 1] = np.clip(pcm[:, 1] * duck_gain, -0.999, 0.999)
                else:
                    tone = (np.sin(2.0 * np.pi * freq_hz * t) * beep_amp).astype(np.float32) * beep_env
                    pcm[:, 0] = np.clip(pcm[:, 0] * duck_gain + tone, -0.999, 0.999)
                    pcm[:, 1] = np.clip(pcm[:, 1] * duck_gain + tone, -0.999, 0.999)
                enc_proc.stdin.write(pcm.tobytes())

            idx0 += n_frames
            if expected_duration > 0.0 and progress_cb is not None:
                frac = max(0.0, min(1.0, (idx0 / sr) / expected_duration))
                label = "Muting audio" if is_silence else "Applying censor beeps"
                progress_cb(91.0 + 7.5 * frac, f"{label} ({idx0 / sr:.1f}s)")

        enc_proc.stdin.close()
        dec_rc = dec_proc.wait()
        enc_rc = enc_proc.wait()
    except Exception:
        try:
            if enc_proc.stdin and not enc_proc.stdin.closed:
                enc_proc.stdin.close()
        except Exception:
            pass
        if dec_proc.poll() is None:
            dec_proc.terminate()
        if enc_proc.poll() is None:
            enc_proc.terminate()
        dec_proc.wait(timeout=5)
        enc_proc.wait(timeout=5)
        raise
    finally:
        t_dec.join(timeout=2)
        t_enc.join(timeout=2)

    if dec_rc != 0:
        msg = b"".join(dec_err).decode("utf-8", "replace")[-1200:].strip()
        raise RuntimeError(f"FFmpeg beep decode failed (exit {dec_rc}): {msg}")
    if enc_rc != 0:
        msg = b"".join(enc_err).decode("utf-8", "replace")[-1200:].strip()
        raise RuntimeError(f"FFmpeg beep encode failed (exit {enc_rc}): {msg}")


def _active_multitrack_info(
    project: Project,
    include_main_audio: bool,
) -> tuple[bool, bool, list[AudioLayer]]:
    """Return (needs_multitrack_postpass, main_active, active_extra_layers)."""
    any_solo = bool(getattr(project, "main_audio_solo", False)) or any(
        l.solo for l in (project.audio_layers or [])
    )
    main_muted = bool(getattr(project, "main_audio_muted", False))
    main_active = include_main_audio and (not main_muted) and (not any_solo or project.main_audio_solo)
    active_layers: list[AudioLayer] = []
    for layer in (project.audio_layers or []):
        if layer.muted:
            continue
        if any_solo and not layer.solo:
            continue
        valid_clips = [
            c
            for c in layer.clips
            if c.media_path and Path(c.media_path).is_file() and c.effective_duration() > 0.02
        ]
        if valid_clips:
            active_layers.append(layer)
    main_master_on = bool(
        include_main_audio
        and getattr(project, "main_mastering", None) is not None
        and project.main_mastering.enabled
    )
    needs_postpass = bool(active_layers) or main_master_on or (include_main_audio and (main_muted or any_solo))
    return needs_postpass, main_active, active_layers


def _mix_multitrack_audio_postpass(
    src_media: Path,
    dst_media: Path,
    *,
    project: Project,
    main_active: bool,
    active_layers: list[AudioLayer],
    out_fmt: str,
    include_video: bool,
    include_main_audio: bool,
    expected_duration: float,
    tmp_dir: Path,
    progress_cb: Optional[Callable[[float, str], None]],
    cancel_event: Optional[threading.Event],
) -> None:
    """Mix edited A1 audio with independent extra sound layers and per-layer Gain + Mastering."""
    if progress_cb is not None:
        progress_cb(93.0, "Mixing audio layers & applying mastering…")

    cmd: list[str] = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-progress",
        "pipe:1",
        "-nostats",
        "-i",
        str(src_media),
    ]

    filter_lines: list[str] = []
    sr = OUTPUT_SAMPLE_RATE
    dur = max(0.05, float(expected_duration))

    # Main A1 branch
    if include_main_audio:
        main_chain = [f"aresample={sr}", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
        if not main_active:
            main_chain.append("volume=0")
        elif getattr(project, "main_mastering", None) is not None and project.main_mastering.enabled:
            main_chain.extend(build_mastering_ffmpeg_filters(project.main_mastering))
        filter_lines.append(f"[0:a]{','.join(main_chain)}[a_main]")
    else:
        filter_lines.append(
            f"anullsrc=r={sr}:cl=stereo,atrim=0:{dur:.6f},asetpts=PTS-STARTPTS[a_main]"
        )

    layer_labels: list[str] = []
    next_input_idx = 1

    for li, layer in enumerate(active_layers):
        valid_clips = [
            c
            for c in layer.clips
            if c.media_path and Path(c.media_path).is_file() and c.effective_duration() > 0.02
        ]
        if not valid_clips:
            continue

        clip_labels: list[str] = []
        measured_peaks: list[float] = []
        for ci, clip in enumerate(valid_clips):
            clip_path = Path(clip.media_path).expanduser().resolve()
            cmd.extend(["-i", str(clip_path)])
            in_idx = next_input_idx
            next_input_idx += 1

            if layer.audio_norm_mode in ("normalize_peaks", "normalize_max"):
                if clip.peak_db is not None:
                    measured_peaks.append(float(clip.peak_db))
                else:
                    pk = _measure_volumedetect_peak_db(clip_path)
                    if pk is not None:
                        measured_peaks.append(pk)

            trim_in = max(0.0, float(clip.trim_in_sec))
            trim_out = float(clip.trim_out_sec if clip.trim_out_sec > trim_in else clip.duration_sec)
            if trim_out <= trim_in + 0.01:
                continue
            eff_dur = max(0.01, trim_out - trim_in)

            chain = [
                f"aresample={sr}",
                "aformat=sample_fmts=fltp:channel_layouts=stereo",
                f"atrim=start={trim_in:.6f}:end={trim_out:.6f}",
                "asetpts=PTS-STARTPTS",
            ]
            fi = min(eff_dur * 0.45, max(0.0, float(clip.fade_in_ms) / 1000.0))
            fo = min(eff_dur * 0.45, max(0.0, float(clip.fade_out_ms) / 1000.0))
            if fi >= 0.002:
                chain.append(f"afade=t=in:st=0:d={fi:.6f}:curve=qsin")
            if fo >= 0.002:
                chain.append(f"afade=t=out:st={max(0.0, eff_dur - fo):.6f}:d={fo:.6f}:curve=qsin")
            delay_ms = int(round(max(0.0, float(clip.start_sec)) * 1000.0))
            if delay_ms > 0:
                chain.append(f"adelay={delay_ms}|{delay_ms}")

            lbl = f"[lc_{li}_{ci}]"
            filter_lines.append(f"[{in_idx}:a]{','.join(chain)}{lbl}")
            clip_labels.append(lbl)

        if not clip_labels:
            continue

        post_chain: list[str] = []
        layer_peak = max(measured_peaks) if measured_peaks else None
        norm_filter = _build_audio_norm_filter(
            layer.audio_norm_mode, layer.audio_norm_target_db, layer_peak
        )
        if norm_filter:
            post_chain.append(norm_filter)
        if layer.mastering and layer.mastering.enabled:
            post_chain.extend(build_mastering_ffmpeg_filters(layer.mastering))

        out_lbl = f"[a_layer_{li}]"
        if len(clip_labels) == 1:
            if post_chain:
                filter_lines.append(f"{clip_labels[0]}{','.join(post_chain)}{out_lbl}")
            else:
                filter_lines.append(f"{clip_labels[0]}anull{out_lbl}")
        else:
            joined = "".join(clip_labels)
            if post_chain:
                filter_lines.append(
                    f"{joined}amix=inputs={len(clip_labels)}:duration=longest:dropout_transition=0:normalize=0,"
                    f"{','.join(post_chain)}{out_lbl}"
                )
            else:
                filter_lines.append(
                    f"{joined}amix=inputs={len(clip_labels)}:duration=longest:dropout_transition=0:normalize=0{out_lbl}"
                )
        layer_labels.append(out_lbl)

    if layer_labels:
        all_inputs = "[a_main]" + "".join(layer_labels)
        total_in = 1 + len(layer_labels)
        filter_lines.append(
            f"{all_inputs}amix=inputs={total_in}:duration=first:dropout_transition=0:normalize=0,"
            f"atrim=0:{dur:.6f},asetpts=PTS-STARTPTS,"
            "alimiter=limit=0.988:attack=5:release=50:level=disabled[aout]"
        )
    else:
        filter_lines.append(f"[a_main]atrim=0:{dur:.6f},asetpts=PTS-STARTPTS[aout]")

    script_file = tmp_dir / "multitrack_mix.ffscript"
    script_file.write_text(";\n".join(filter_lines), encoding="utf-8")

    cmd.extend(["-filter_complex_script", str(script_file)])
    if include_video:
        cmd.extend(["-map", "0:v", "-map", "[aout]", "-c:v", "copy"])
        if out_fmt == "mp4":
            cmd.extend(["-movflags", "+faststart"])
    else:
        cmd.extend(["-map", "[aout]", "-vn"])
    cmd.extend(_audio_codec_args(out_fmt))
    cmd.append(str(dst_media))

    _run_ffmpeg(
        cmd,
        expected_duration=expected_duration,
        progress_cb=progress_cb,
        progress_base=93.0,
        progress_span=6.0,
        label="Mixing layers",
        cancel_event=cancel_event,
    )


def export_media(
    project: Project,
    output_path: str | Path,
    fmt: str = "mp4",
    resolution: str = "original",
    fade_ms: Optional[float] = None,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    use_gpu: Optional[bool] = None,
    audio_norm_mode: Optional[str] = None,
    audio_norm_target_db: Optional[float] = None,
) -> Path:
    """Export edited video or audio using frame-quantized segments and optional NVENC GPU."""
    global _LAST_ENCODER_USED, _LAST_FALLBACK_NOTICE
    _LAST_FALLBACK_NOTICE = None
    if not has_ffmpeg():
        raise RuntimeError("ffmpeg is not installed or not found on PATH.")
    if not project.source_path:
        raise ValueError("Project has no source media path.")

    src = Path(project.source_path).expanduser().resolve()
    dst = Path(output_path).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"Source media not found: {src}")
    if dst == src:
        raise ValueError("Output path cannot overwrite the source media file.")

    out_fmt = str(fmt or "mp4").strip().lower().lstrip(".")
    if out_fmt not in SUPPORTED_FORMATS:
        raise ValueError(
            f"Unsupported export format '{fmt}'. Choose from: {', '.join(sorted(SUPPORTED_FORMATS))}."
        )

    res_key = str(resolution or "original").strip().lower()
    if res_key not in RESOLUTION_HEIGHTS:
        raise ValueError(f"Unsupported resolution '{resolution}'.")
    scale_height = RESOLUTION_HEIGHTS[res_key]

    eff_fade_ms = (
        float(project.settings.fade_ms)
        if fade_ms is None
        else max(0.0, min(150.0, float(fade_ms)))
    )
    eff_use_gpu = bool(project.settings.use_gpu if use_gpu is None else use_gpu)
    eff_norm_mode = str(
        project.settings.audio_norm_mode if audio_norm_mode is None else audio_norm_mode
    ).strip().lower()
    if eff_norm_mode not in VALID_AUDIO_NORM_MODES:
        eff_norm_mode = "off"
    eff_norm_target_db = float(
        project.settings.audio_norm_target_db
        if audio_norm_target_db is None
        else audio_norm_target_db
    )
    if eff_norm_mode == "adjust_gain":
        eff_norm_target_db = max(-24.0, min(24.0, eff_norm_target_db))
    else:
        eff_norm_target_db = max(-24.0, min(0.0, eff_norm_target_db))

    is_audio_only = out_fmt in AUDIO_FORMATS
    include_video = (not is_audio_only) and bool(project.media.has_video)
    include_audio = bool(project.media.has_audio)
    apply_multitrack, main_active, active_layers = _active_multitrack_info(project, include_audio)
    if is_audio_only and not include_audio and not active_layers:
        raise ValueError("Source media has no audio stream to export.")
    if not include_video and not include_audio and not active_layers:
        raise ValueError("Source media has neither video nor audio streams.")

    apply_norm = include_audio and eff_norm_mode != "off"

    fps_num = int(project.media.fps_num or 30)
    fps_den = int(project.media.fps_den or 1)
    if fps_num <= 0 or fps_den <= 0:
        fps_num, fps_den = 30, 1
    fps = fps_num / fps_den

    raw_kept = project.kept_segments()
    frame_segments = _quantize_frame_indices(
        raw_kept, fps_num, fps_den, float(project.media.duration or 0.0)
    )
    if not frame_segments:
        raise ValueError("Nothing left to export after applying cuts.")

    source_beeps = project.active_beep_intervals() if include_audio else []
    mapped_beeps = (
        _map_beeps_to_output_timeline(source_beeps, frame_segments, fps_num, fps_den)
        if include_audio and source_beeps
        else []
    )
    apply_beeps = include_audio and bool(mapped_beeps)
    from cutking import visual_exporter

    apply_visuals = include_video and visual_exporter.has_visual_edits(project)
    has_audio_postpass = apply_norm or apply_beeps or apply_multitrack
    has_postpass = has_audio_postpass or apply_visuals
    seq_cfg = getattr(project, "sequence", None)
    seq_has_explicit_size = bool(
        seq_cfg is not None
        and (int(getattr(seq_cfg, "width", 0) or 0) > 0 or int(getattr(seq_cfg, "height", 0) or 0) > 0)
    )
    eff_scale_height = None if (apply_visuals and seq_has_explicit_size) else (scale_height if include_video else None)

    total_frames = sum(ef - sf for sf, ef in frame_segments)
    total_expected_dur = total_frames / fps

    hw_enc = (
        detect_hw_video_encoder()
        if (include_video and out_fmt == "mp4" and eff_use_gpu)
        else None
    )

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="cutking_export_"))

    def _render_once(active_hw_enc: Optional[str]) -> None:
        nonlocal dst
        total_segs = len(frame_segments)
        pre_norm_target = (tmp_dir / f"pre_post.{out_fmt}") if has_postpass else dst
        render_span = 84.0 if has_postpass else 96.0

        if total_segs <= CHUNK_SEGMENT_LIMIT:
            script_text, maps = _build_filter_complex(
                frame_segments=frame_segments,
                total_count=total_segs,
                global_offset=0,
                fps_num=fps_num,
                fps_den=fps_den,
                include_video=include_video,
                include_audio=include_audio,
                fade_ms=eff_fade_ms,
                scale_height=eff_scale_height,
            )
            script_file = tmp_dir / "filter_complex.ffscript"
            script_file.write_text(script_text, encoding="utf-8")

            cmd = [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                str(src),
                "-filter_complex_script",
                str(script_file),
                *maps,
            ]
            if include_video:
                cmd.extend(
                    _video_codec_args(out_fmt, fps_num, fps_den, hw_encoder=active_hw_enc)
                )
            else:
                cmd.append("-vn")
            if include_audio:
                cmd.extend(_audio_codec_args(out_fmt, intermediate=apply_norm and out_fmt == "wav"))
            else:
                cmd.append("-an")
            cmd.append(str(pre_norm_target))

            if progress_cb is not None:
                if active_hw_enc == "h264_nvenc":
                    enc_label = "NVENC GPU"
                elif active_hw_enc == "h264_videotoolbox":
                    enc_label = "VideoToolbox GPU"
                else:
                    enc_label = "CPU" if include_video else "audio"
                progress_cb(
                    2.0,
                    f"Exporting {total_segs} segment(s) ({enc_label}) to {dst.name}...",
                )
            _run_ffmpeg(
                cmd,
                expected_duration=total_expected_dur,
                progress_cb=progress_cb,
                progress_base=2.0,
                progress_span=render_span,
                label="Exporting",
                cancel_event=cancel_event,
            )
        else:
            chunks = [
                frame_segments[i : i + CHUNK_SEGMENT_LIMIT]
                for i in range(0, total_segs, CHUNK_SEGMENT_LIMIT)
            ]
            chunk_paths: list[Path] = []
            offset = 0
            chunk_ext = "mkv" if include_video else "wav"
            chunk_budget = 70.0 if has_postpass else 78.0

            for c_idx, chunk in enumerate(chunks):
                chunk_dur = sum(ef - sf for sf, ef in chunk) / fps
                script_text, maps = _build_filter_complex(
                    frame_segments=chunk,
                    total_count=total_segs,
                    global_offset=offset,
                    fps_num=fps_num,
                    fps_den=fps_den,
                    include_video=include_video,
                    include_audio=include_audio,
                    fade_ms=eff_fade_ms,
                    scale_height=eff_scale_height,
                )
                script_file = tmp_dir / f"chunk_{c_idx}.ffscript"
                script_file.write_text(script_text, encoding="utf-8")
                chunk_out = tmp_dir / f"chunk_{c_idx}.{chunk_ext}"

                cmd = [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-progress",
                    "pipe:1",
                    "-nostats",
                    "-i",
                    str(src),
                    "-filter_complex_script",
                    str(script_file),
                    *maps,
                ]
                if include_video:
                    cmd.extend(
                        _video_codec_args(
                            out_fmt,
                            fps_num,
                            fps_den,
                            intermediate=True,
                            hw_encoder=active_hw_enc,
                        )
                    )
                else:
                    cmd.append("-vn")
                if include_audio:
                    cmd.extend(_audio_codec_args(out_fmt, intermediate=True))
                else:
                    cmd.append("-an")
                cmd.append(str(chunk_out))

                base = 2.0 + chunk_budget * (c_idx / len(chunks))
                span = chunk_budget / len(chunks)
                _run_ffmpeg(
                    cmd,
                    expected_duration=chunk_dur,
                    progress_cb=progress_cb,
                    progress_base=base,
                    progress_span=span,
                    label=f"Rendering chunk {c_idx + 1}/{len(chunks)}",
                    cancel_event=cancel_event,
                )
                chunk_paths.append(chunk_out)
                offset += len(chunk)

            concat_list = tmp_dir / "concat.txt"
            list_lines = []
            for cp in chunk_paths:
                escaped = cp.as_posix().replace("'", "'\\''")
                list_lines.append(f"file '{escaped}'")
            concat_list.write_text("\n".join(list_lines) + "\n", encoding="utf-8")

            final_cmd = [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-progress",
                "pipe:1",
                "-nostats",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
            ]
            if include_video:
                final_cmd.extend(
                    _video_codec_args(out_fmt, fps_num, fps_den, hw_encoder=active_hw_enc)
                )
            else:
                final_cmd.append("-vn")
            if include_audio:
                final_cmd.extend(_audio_codec_args(out_fmt))
            else:
                final_cmd.append("-an")
            final_cmd.append(str(pre_norm_target))

            _run_ffmpeg(
                final_cmd,
                expected_duration=total_expected_dur,
                progress_cb=progress_cb,
                progress_base=2.0 + chunk_budget,
                progress_span=(86.0 - chunk_budget) if has_postpass else 18.0,
                label="Finalizing output",
                cancel_event=cancel_event,
            )

        cur_media = pre_norm_target
        if apply_norm:
            norm_target = (
                (tmp_dir / f"post_norm.{out_fmt}")
                if (apply_beeps or apply_multitrack or apply_visuals)
                else dst
            )
            _apply_audio_norm_postpass(
                cur_media,
                norm_target,
                out_fmt=out_fmt,
                include_video=include_video,
                norm_mode=eff_norm_mode,
                norm_target_db=eff_norm_target_db,
                expected_duration=total_expected_dur,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )
            cur_media = norm_target

        if apply_beeps:
            beep_target = (
                (tmp_dir / f"post_beep.{out_fmt}")
                if (apply_multitrack or apply_visuals)
                else dst
            )
            _apply_censor_beeps_postpass(
                cur_media,
                beep_target,
                beep_intervals=mapped_beeps,
                out_fmt=out_fmt,
                include_video=include_video,
                beep_frequency_hz=float(project.settings.beep_frequency_hz),
                beep_volume_db=float(project.settings.beep_volume_db),
                beep_attack_ms=float(project.settings.beep_attack_ms),
                beep_release_ms=float(project.settings.beep_release_ms),
                expected_duration=total_expected_dur,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )
            cur_media = beep_target

        if apply_multitrack:
            mix_target = (tmp_dir / f"post_mix.{out_fmt}") if apply_visuals else dst
            _mix_multitrack_audio_postpass(
                cur_media,
                mix_target,
                project=project,
                main_active=main_active,
                active_layers=active_layers,
                out_fmt=out_fmt,
                include_video=include_video,
                include_main_audio=include_audio,
                expected_duration=total_expected_dur,
                tmp_dir=tmp_dir,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )
            cur_media = mix_target

        if apply_visuals:
            vis_base = 94.0 if has_audio_postpass else 86.0
            vis_span = 5.5 if has_audio_postpass else 13.0
            visual_exporter.render_visual_composition(
                cur_media,
                dst,
                project=project,
                out_fmt=out_fmt,
                expected_duration=total_expected_dur,
                hw_encoder=active_hw_enc,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
                progress_base=vis_base,
                progress_span=vis_span,
            )

    try:
        used_hw_enc = hw_enc
        try:
            _render_once(hw_enc)
        except RuntimeError as exc:
            if not hw_enc or "cancelled" in str(exc).lower():
                raise
            used_hw_enc = None
            _LAST_FALLBACK_NOTICE = (
                "GPU video encoding was unavailable — exported cleanly using CPU instead."
            )
            if progress_cb is not None:
                progress_cb(3.0, _LAST_FALLBACK_NOTICE)
            _render_once(None)

        if not include_video:
            _LAST_ENCODER_USED = "audio-only"
        elif used_hw_enc:
            _LAST_ENCODER_USED = used_hw_enc
        elif out_fmt == "webm":
            _LAST_ENCODER_USED = "libvpx-vp9"
        else:
            _LAST_ENCODER_USED = "libx264"

        if progress_cb is not None:
            progress_cb(100.0, f"Exported {dst.name}")
        return dst
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
