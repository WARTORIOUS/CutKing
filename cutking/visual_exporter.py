"""Real FFmpeg + Pillow visual compositing and motion export engine for CutKing v3.0."""

from __future__ import annotations

import json
import math
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from cutking.media import CREATE_NO_WINDOW
from cutking.models import Project

MIN_OUTPUT_WIDTH = 160
MIN_OUTPUT_HEIGHT = 120
ACTIVE_WORD_HIGHLIGHT = (250, 204, 21, 255)  # #FACC15 warm gold

_FONT_CACHE: dict[tuple[int, bool], Any] = {}


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _parse_hex_rgb(hex_color: str, fallback: tuple[int, int, int] = (0, 0, 0)) -> tuple[int, int, int]:
    raw = str(hex_color or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        return fallback
    try:
        return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))
    except ValueError:
        return fallback


def _load_font(size: int, bold: bool = True) -> Any:
    """Load a clean system sans-serif TrueType font with safe fallback."""
    from PIL import ImageFont

    px = max(8, int(round(size)))
    key = (px, bool(bold))
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached

    candidates: list[str] = (
        [
            "segoeuib.ttf",
            "arialbd.ttf",
            "DejaVuSans-Bold.ttf",
            "LiberationSans-Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "segoeui.ttf",
            "arial.ttf",
        ]
        if bold
        else [
            "segoeui.ttf",
            "arial.ttf",
            "DejaVuSans.ttf",
            "LiberationSans-Regular.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ]
    )
    font: Any = None
    for name in candidates:
        try:
            font = ImageFont.truetype(name, px)
            break
        except Exception:
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=px)
        except TypeError:
            font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def has_visual_edits(project: Project) -> bool:
    """Return True if the project requires visual compositing on export."""
    seq = getattr(project, "sequence", None)
    if seq is not None:
        if (
            int(seq.width or 0) > 0
            or int(seq.height or 0) > 0
            or int(seq.fps_num or 0) > 0
            or str(seq.fit_mode or "fit") != "fit"
        ):
            return True

    mt = getattr(project, "main_video_transform", None)
    if mt is not None:
        if (hasattr(mt, "is_default") and not mt.is_default()) or bool(getattr(mt, "keyframes", None)):
            return True

    for layer in (getattr(project, "visual_layers", None) or []):
        if getattr(layer, "visible", True) and getattr(layer, "clips", None):
            return True

    cb = getattr(project, "caption_burn", None)
    if cb is not None and bool(getattr(cb, "enabled", False)):
        if any(not w.cut for w in (getattr(project, "words", None) or [])):
            return True

    return False


def resolve_sequence_params(project: Project) -> tuple[int, int, int, int, float]:
    """Return (out_w, out_h, fps_num, fps_den, fps) with even dimensions >= 160x120."""
    media = project.media
    src_w = int(getattr(media, "width", 0) or 0)
    src_h = int(getattr(media, "height", 0) or 0)
    if src_w <= 0 or src_h <= 0:
        src_w, src_h = 1280, 720

    seq = getattr(project, "sequence", None)
    req_w = int(getattr(seq, "width", 0) or 0) if seq is not None else 0
    req_h = int(getattr(seq, "height", 0) or 0) if seq is not None else 0

    if req_w > 0 and req_h > 0:
        out_w, out_h = req_w, req_h
    elif req_w > 0:
        out_w = req_w
        out_h = int(round(req_w * (src_h / float(src_w))))
    elif req_h > 0:
        out_h = req_h
        out_w = int(round(req_h * (src_w / float(src_h))))
    else:
        out_w, out_h = src_w, src_h

    out_w = max(MIN_OUTPUT_WIDTH, out_w - (out_w % 2))
    out_h = max(MIN_OUTPUT_HEIGHT, out_h - (out_h % 2))

    seq_fps_num = int(getattr(seq, "fps_num", 0) or 0) if seq is not None else 0
    seq_fps_den = int(getattr(seq, "fps_den", 1) or 1) if seq is not None else 1
    if seq_fps_num > 0 and seq_fps_den > 0:
        fps_num, fps_den = seq_fps_num, seq_fps_den
    else:
        fps_num = int(getattr(media, "fps_num", 30) or 30)
        fps_den = int(getattr(media, "fps_den", 1) or 1)
        if fps_num <= 0 or fps_den <= 0:
            fps_num, fps_den = 30, 1

    return out_w, out_h, fps_num, fps_den, float(fps_num) / float(fps_den)


def apply_easing(u: float, easing: str) -> float:
    """Apply normalized [0, 1] easing curve matching visual_stage.js."""
    t = _clamp(u, 0.0, 1.0)
    mode = str(easing or "linear").strip().lower()
    if mode == "ease_in":
        return t * t * t
    if mode == "ease_out":
        inv = 1.0 - t
        return 1.0 - inv * inv * inv
    if mode == "ease_in_out":
        if t < 0.5:
            return 4.0 * t * t * t
        return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0
    if mode == "bounce":
        n1 = 7.5625
        d1 = 2.75
        if t < 1.0 / d1:
            return n1 * t * t
        if t < 2.0 / d1:
            x = t - 1.5 / d1
            return n1 * x * x + 0.75
        if t < 2.5 / d1:
            x = t - 2.25 / d1
            return n1 * x * x + 0.9375
        x = t - 2.625 / d1
        return n1 * x * x + 0.984375
    return t


def _kf_val(kf: Any, key: str, default: float) -> float:
    val = kf.get(key, default) if isinstance(kf, dict) else getattr(kf, key, default)
    return float(default if val is None else val)


def _kf_str(kf: Any, key: str, default: str) -> str:
    if isinstance(kf, dict):
        return str(kf.get(key, default) or default)
    return str(getattr(kf, key, default) or default)


def evaluate_keyframes(
    keyframes: list[Any],
    t_offset: float,
    defaults: dict[str, float],
) -> dict[str, float]:
    """Interpolate x, y, scale, rotation, opacity across keyframes sorted by time_offset_sec."""
    keys = ("x", "y", "scale", "rotation", "opacity")
    out = {k: float(defaults.get(k, 1.0 if k in ("scale", "opacity") else (0.5 if k in ("x", "y") else 0.0))) for k in keys}
    if not keyframes:
        return out

    ordered = sorted(keyframes, key=lambda kf: _kf_val(kf, "time_offset_sec", 0.0))
    t = float(t_offset)
    first = ordered[0]
    if t <= _kf_val(first, "time_offset_sec", 0.0):
        return {k: _kf_val(first, k, out[k]) for k in keys}

    last = ordered[-1]
    if t >= _kf_val(last, "time_offset_sec", 0.0):
        return {k: _kf_val(last, k, out[k]) for k in keys}

    for i in range(len(ordered) - 1):
        k0 = ordered[i]
        k1 = ordered[i + 1]
        t0 = _kf_val(k0, "time_offset_sec", 0.0)
        t1 = _kf_val(k1, "time_offset_sec", 0.0)
        if t0 <= t <= t1:
            span = t1 - t0
            if span <= 1e-9:
                return {k: _kf_val(k1, k, out[k]) for k in keys}
            u = (t - t0) / span
            easing = _kf_str(k0, "easing", "ease_in_out")
            e = apply_easing(u, easing)
            return {
                k: _kf_val(k0, k, out[k]) + (_kf_val(k1, k, out[k]) - _kf_val(k0, k, out[k])) * e
                for k in keys
            }

    return {k: _kf_val(last, k, out[k]) for k in keys}


def evaluate_main_transform(project: Project, t_edited: float) -> dict[str, Any]:
    """Evaluate V1 main video transform and color controls at edited timeline time."""
    mt = getattr(project, "main_video_transform", None)
    if mt is None:
        return {
            "x": 0.5,
            "y": 0.5,
            "scale": 1.0,
            "rotation": 0.0,
            "opacity": 1.0,
            "flip_h": False,
            "flip_v": False,
            "brightness": 1.0,
            "contrast": 1.0,
            "saturation": 1.0,
        }

    defaults = {
        "x": float(getattr(mt, "x", 0.5)),
        "y": float(getattr(mt, "y", 0.5)),
        "scale": float(getattr(mt, "scale", 1.0)),
        "rotation": float(getattr(mt, "rotation", 0.0)),
        "opacity": float(getattr(mt, "opacity", 1.0)),
    }
    kfs = getattr(mt, "keyframes", None) or []
    vals = evaluate_keyframes(kfs, max(0.0, float(t_edited)), defaults) if kfs else defaults

    return {
        "x": float(vals["x"]),
        "y": float(vals["y"]),
        "scale": _clamp(vals["scale"], 0.05, 5.0),
        "rotation": float(vals["rotation"]),
        "opacity": _clamp(vals["opacity"], 0.0, 1.0),
        "flip_h": bool(getattr(mt, "flip_h", False)),
        "flip_v": bool(getattr(mt, "flip_v", False)),
        "brightness": _clamp(getattr(mt, "brightness", 1.0), 0.2, 2.0),
        "contrast": _clamp(getattr(mt, "contrast", 1.0), 0.2, 2.0),
        "saturation": _clamp(getattr(mt, "saturation", 1.0), 0.0, 2.5),
    }


def evaluate_clip_state(clip: Any, t_edited: float) -> Optional[dict[str, Any]]:
    """Evaluate a visual clip's transform, motion preset, and transitions at t_edited."""
    start = float(getattr(clip, "start_sec", 0.0))
    dur = float(getattr(clip, "duration_sec", 0.0))
    t = float(t_edited)
    if dur <= 0.0 or t < start - 1e-6 or t > start + dur + 1e-6:
        return None

    local_t = _clamp(t - start, 0.0, dur)
    defaults = {
        "x": float(getattr(clip, "x", 0.5)),
        "y": float(getattr(clip, "y", 0.5)),
        "scale": float(getattr(clip, "scale", 0.45)),
        "rotation": float(getattr(clip, "rotation", 0.0)),
        "opacity": float(getattr(clip, "opacity", 1.0)),
    }
    kfs = getattr(clip, "keyframes", None) or []
    vals = evaluate_keyframes(kfs, local_t, defaults) if kfs else dict(defaults)

    x = float(vals["x"])
    y = float(vals["y"])
    scale = float(vals["scale"])
    rotation = float(vals["rotation"])
    opacity = float(vals["opacity"])

    # Motion preset modulation
    preset = str(getattr(clip, "motion_preset", "none") or "none").strip().lower()
    if preset == "ken_burns_in":
        u = local_t / max(dur, 1e-6)
        scale *= 1.0 + 0.18 * u
    elif preset == "ken_burns_pan":
        u = local_t / max(dur, 1e-6)
        scale *= 1.12
        x += (u - 0.5) * 0.08
    elif preset == "bounce_in":
        bdur = min(0.65, max(0.05, dur))
        if local_t < bdur:
            p = apply_easing(local_t / bdur, "bounce")
            scale *= 0.25 + 0.75 * p
            opacity *= min(1.0, local_t / min(0.18, bdur))
    elif preset == "gentle_float":
        y += math.sin(local_t * 2.0 * math.pi / 3.0) * 0.018
    elif preset == "pulse":
        scale *= 1.0 + 0.06 * math.sin(local_t * 2.0 * math.pi / 1.4)

    wipe_in_frac = 0.0
    wipe_out_frac = 0.0
    wipe_in_dir = "left"
    wipe_out_dir = "left"
    dip_black_alpha = 0.0
    dip_white_alpha = 0.0
    blur_px = 0.0

    # Transition In
    t_in = str(getattr(clip, "transition_in", "none") or "none").strip().lower()
    d_in = min(max(0.0, float(getattr(clip, "transition_in_sec", 0.5))), dur / 2.0)
    if t_in != "none" and d_in > 1e-6 and local_t < d_in:
        u = _clamp(local_t / d_in, 0.0, 1.0)
        e = apply_easing(u, "ease_out")
        rem = 1.0 - e
        if t_in == "fade":
            opacity *= e
        elif t_in == "dip_black":
            dip_black_alpha = max(dip_black_alpha, rem * 0.92)
            opacity *= min(1.0, u * 1.4)
        elif t_in == "dip_white":
            dip_white_alpha = max(dip_white_alpha, rem * 0.92)
            opacity *= min(1.0, u * 1.4)
        elif t_in == "slide_left":
            x += rem * 0.85
            opacity *= min(1.0, 0.25 + 0.75 * e)
        elif t_in == "slide_right":
            x -= rem * 0.85
            opacity *= min(1.0, 0.25 + 0.75 * e)
        elif t_in == "slide_up":
            y += rem * 0.85
            opacity *= min(1.0, 0.25 + 0.75 * e)
        elif t_in == "slide_down":
            y -= rem * 0.85
            opacity *= min(1.0, 0.25 + 0.75 * e)
        elif t_in == "zoom_in":
            scale *= 0.25 + 0.75 * e
            opacity *= e
        elif t_in == "zoom_out":
            scale *= 1.85 - 0.85 * e
            opacity *= e
        elif t_in == "spin_in":
            rotation += -180.0 * rem
            scale *= 0.35 + 0.65 * e
            opacity *= e
        elif t_in == "wipe_left":
            wipe_in_frac = rem
            wipe_in_dir = "left"
        elif t_in == "wipe_right":
            wipe_in_frac = rem
            wipe_in_dir = "right"
        elif t_in == "blur_dissolve":
            blur_px = max(blur_px, rem * 18.0)
            opacity *= e

    # Transition Out
    t_out = str(getattr(clip, "transition_out", "none") or "none").strip().lower()
    d_out = min(max(0.0, float(getattr(clip, "transition_out_sec", 0.5))), dur / 2.0)
    if t_out != "none" and d_out > 1e-6 and local_t > dur - d_out:
        u = _clamp((dur - local_t) / d_out, 0.0, 1.0)
        e = apply_easing(u, "ease_out")
        rem = 1.0 - e
        if t_out == "fade":
            opacity *= e
        elif t_out == "dip_black":
            dip_black_alpha = max(dip_black_alpha, rem * 0.92)
            opacity *= min(1.0, u * 1.4)
        elif t_out == "dip_white":
            dip_white_alpha = max(dip_white_alpha, rem * 0.92)
            opacity *= min(1.0, u * 1.4)
        elif t_out == "slide_left":
            x -= rem * 0.85
            opacity *= min(1.0, 0.25 + 0.75 * e)
        elif t_out == "slide_right":
            x += rem * 0.85
            opacity *= min(1.0, 0.25 + 0.75 * e)
        elif t_out == "slide_up":
            y -= rem * 0.85
            opacity *= min(1.0, 0.25 + 0.75 * e)
        elif t_out == "slide_down":
            y += rem * 0.85
            opacity *= min(1.0, 0.25 + 0.75 * e)
        elif t_out == "zoom_in":
            scale *= 1.85 - 0.85 * e
            opacity *= e
        elif t_out == "zoom_out":
            scale *= 0.25 + 0.75 * e
            opacity *= e
        elif t_out == "spin_in":
            rotation += 180.0 * rem
            scale *= 0.35 + 0.65 * e
            opacity *= e
        elif t_out == "wipe_left":
            wipe_out_frac = rem
            wipe_out_dir = "left"
        elif t_out == "wipe_right":
            wipe_out_frac = rem
            wipe_out_dir = "right"
        elif t_out == "blur_dissolve":
            blur_px = max(blur_px, rem * 18.0)
            opacity *= e

    return {
        "x": x,
        "y": y,
        "scale": _clamp(scale, 0.01, 10.0),
        "rotation": rotation,
        "opacity": _clamp(opacity, 0.0, 1.0),
        "flip_h": bool(getattr(clip, "flip_h", False)),
        "flip_v": bool(getattr(clip, "flip_v", False)),
        "wipe_in_frac": _clamp(wipe_in_frac, 0.0, 1.0),
        "wipe_out_frac": _clamp(wipe_out_frac, 0.0, 1.0),
        "wipe_in_dir": wipe_in_dir,
        "wipe_out_dir": wipe_out_dir,
        "dip_black_alpha": _clamp(dip_black_alpha, 0.0, 1.0),
        "dip_white_alpha": _clamp(dip_white_alpha, 0.0, 1.0),
        "blur_px": max(0.0, blur_px),
        "local_t": local_t,
        "dur": dur,
    }


def _probe_video_stream(media_path: Path) -> tuple[bool, int, int]:
    """Probe (has_video, width, height) of a media file using ffprobe."""
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height",
                "-of",
                "json",
                str(media_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            return (False, 0, 0)
        payload = json.loads(proc.stdout or "{}")
        streams = payload.get("streams") or []
        if not streams:
            return (False, 0, 0)
        w = int(streams[0].get("width") or 0)
        h = int(streams[0].get("height") or 0)
        if w <= 0 or h <= 0:
            return (False, 0, 0)
        return (True, w, h)
    except Exception:
        return (False, 0, 0)


def _drain_stream(stream: Any, bucket: list[bytes]) -> None:
    if stream is None:
        return
    try:
        while True:
            chunk = stream.read(8192)
            if not chunk:
                break
            bucket.append(chunk)
            if sum(len(b) for b in bucket) > 65536:
                del bucket[:-4]
    except Exception:
        pass


def _read_exact(stream: Any, n: int) -> bytes:
    """Read exactly n bytes from a pipe stream, or return b'' on EOF."""
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


class _VideoClipReader:
    """Lazy FFmpeg rawvideo rgb24 reader for video overlay clips."""

    def __init__(
        self,
        media_path: Path,
        trim_in_sec: float,
        fps_num: int,
        fps_den: int,
        max_w: int,
        max_h: int,
    ) -> None:
        self.media_path = media_path
        self.trim_in_sec = max(0.0, float(trim_in_sec))
        self.fps_num = max(1, int(fps_num))
        self.fps_den = max(1, int(fps_den))
        self.max_w = max(64, int(max_w))
        self.max_h = max(64, int(max_h))
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._err_thread: Optional[threading.Thread] = None
        self._err_bucket: list[bytes] = []
        self._width = 0
        self._height = 0
        self._frame_bytes = 0
        self._last_frame: Any = None
        self._eof = False

    def _open(self) -> bool:
        has_v, src_w, src_h = _probe_video_stream(self.media_path)
        if not has_v:
            self._eof = True
            return False

        scale = min(1.0, self.max_w / float(src_w), self.max_h / float(src_h))
        tw = max(2, int(round(src_w * scale)))
        th = max(2, int(round(src_h * scale)))
        tw -= tw % 2
        th -= th % 2
        self._width = tw
        self._height = th
        self._frame_bytes = tw * th * 3

        vf_parts = [f"fps={self.fps_num}/{self.fps_den}"]
        if tw != src_w or th != src_h:
            vf_parts.append(f"scale={tw}:{th}:flags=bilinear")

        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
        if self.trim_in_sec > 0.001:
            cmd.extend(["-ss", f"{self.trim_in_sec:.4f}"])
        cmd.extend(
            [
                "-i",
                str(self.media_path),
                "-an",
                "-vf",
                ",".join(vf_parts),
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "pipe:1",
            ]
        )
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=CREATE_NO_WINDOW,
            )
            self._err_thread = threading.Thread(
                target=_drain_stream,
                args=(self._proc.stderr, self._err_bucket),
                daemon=True,
            )
            self._err_thread.start()
            return True
        except Exception:
            self._eof = True
            return False

    def read_frame(self) -> Any:
        from PIL import Image

        if self._eof:
            return self._last_frame
        if self._proc is None and not self._open():
            return None
        assert self._proc is not None and self._proc.stdout is not None
        raw = _read_exact(self._proc.stdout, self._frame_bytes)
        if len(raw) < self._frame_bytes:
            self._eof = True
            self.close()
            return self._last_frame
        img = Image.frombytes("RGB", (self._width, self._height), raw).convert("RGBA")
        self._last_frame = img
        return img

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.stdout:
                    proc.stdout.close()
            except Exception:
                pass
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=3)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            else:
                try:
                    proc.wait(timeout=1)
                except Exception:
                    pass
        if self._err_thread is not None:
            self._err_thread.join(timeout=1)
            self._err_thread = None


def _fit_dimensions(src_w: int, src_h: int, dst_w: int, dst_h: int, mode: str) -> tuple[int, int]:
    """Compute target (w, h) for fit/fill/stretch."""
    if src_w <= 0 or src_h <= 0:
        return (dst_w, dst_h)
    if mode == "stretch":
        return (dst_w, dst_h)
    if mode == "fill":
        ratio = max(dst_w / float(src_w), dst_h / float(src_h))
    else:
        ratio = min(dst_w / float(src_w), dst_h / float(src_h))
    return (max(1, int(round(src_w * ratio))), max(1, int(round(src_h * ratio))))


def _render_blur_fill_background(src_img: Any, out_w: int, out_h: int) -> Any:
    """Render stationary blurred cover background matching visual_stage.js blur_fill."""
    from PIL import Image, ImageEnhance, ImageFilter

    sw, sh = src_img.size
    bleed = 1.08
    bw, bh = _fit_dimensions(sw, sh, out_w, out_h, "fill")
    bw = max(out_w, int(round(bw * bleed)))
    bh = max(out_h, int(round(bh * bleed)))
    bg_cover = src_img.resize((bw, bh), Image.Resampling.BILINEAR)
    left = (bw - out_w) // 2
    top = (bh - out_h) // 2
    bg_crop = bg_cover.crop((left, top, left + out_w, top + out_h))
    # Downscale 4x with radius=6 GaussianBlur (~24px logical blur) + subtle saturate(1.15)
    tiny_w = max(16, out_w // 4)
    tiny_h = max(16, out_h // 4)
    bg_small = bg_crop.resize((tiny_w, tiny_h), Image.Resampling.BILINEAR)
    bg_small = bg_small.filter(ImageFilter.GaussianBlur(radius=6))
    bg = bg_small.resize((out_w, out_h), Image.Resampling.BILINEAR)
    bg = ImageEnhance.Color(bg).enhance(1.15)
    dark = Image.new("RGB", (out_w, out_h), (0, 0, 0))
    return Image.blend(bg, dark, 0.12)


def _render_base_v1(
    src_img: Any,
    out_w: int,
    out_h: int,
    fit_mode: str,
    bg_rgb: tuple[int, int, int],
) -> Any:
    """Render source V1 RGB frame onto (out_w, out_h) RGB canvas according to fit_mode."""
    from PIL import Image

    sw, sh = src_img.size
    if fit_mode == "fit" and sw == out_w and sh == out_h:
        return src_img

    if fit_mode == "stretch":
        if sw == out_w and sh == out_h:
            return src_img
        return src_img.resize((out_w, out_h), Image.Resampling.LANCZOS)

    if fit_mode == "fill":
        rw, rh = _fit_dimensions(sw, sh, out_w, out_h, "fill")
        resized = src_img.resize((rw, rh), Image.Resampling.LANCZOS) if (rw, rh) != (sw, sh) else src_img
        left = (rw - out_w) // 2
        top = (rh - out_h) // 2
        return resized.crop((left, top, left + out_w, top + out_h))

    if fit_mode == "blur_fill":
        # Stationary blurred cover background + sharp centered fit foreground.
        bg = _render_blur_fill_background(src_img, out_w, out_h)
        fw, fh = _fit_dimensions(sw, sh, out_w, out_h, "fit")
        fg = src_img.resize((fw, fh), Image.Resampling.LANCZOS) if (fw, fh) != (sw, sh) else src_img
        bg.paste(fg, ((out_w - fw) // 2, (out_h - fh) // 2))
        return bg

    # Default: "fit" (letterbox/pillarbox with bg_rgb)
    fw, fh = _fit_dimensions(sw, sh, out_w, out_h, "fit")
    fg = src_img.resize((fw, fh), Image.Resampling.LANCZOS) if (fw, fh) != (sw, sh) else src_img
    canvas = Image.new("RGB", (out_w, out_h), bg_rgb)
    canvas.paste(fg, ((out_w - fw) // 2, (out_h - fh) // 2))
    return canvas


def _apply_color_adjust(img: Any, brightness: float, contrast: float, saturation: float) -> Any:
    from PIL import ImageEnhance

    out = img
    if abs(brightness - 1.0) > 1e-3:
        out = ImageEnhance.Brightness(out).enhance(brightness)
    if abs(contrast - 1.0) > 1e-3:
        out = ImageEnhance.Contrast(out).enhance(contrast)
    if abs(saturation - 1.0) > 1e-3:
        out = ImageEnhance.Color(out).enhance(saturation)
    return out


def _apply_main_transform(
    src_img: Any,
    state: dict[str, Any],
    out_w: int,
    out_h: int,
    fit_mode: str,
    bg_rgb: tuple[int, int, int],
) -> Any:
    """Apply fit_mode and V1 transform/color adjustments returning an RGBA canvas."""
    from PIL import Image

    is_geom_default = (
        abs(state["x"] - 0.5) < 1e-4
        and abs(state["y"] - 0.5) < 1e-4
        and abs(state["scale"] - 1.0) < 1e-4
        and abs(state["rotation"]) < 1e-3
        and abs(state["opacity"] - 1.0) < 1e-4
        and not state["flip_h"]
        and not state["flip_v"]
    )
    is_color_default = (
        abs(state["brightness"] - 1.0) < 1e-3
        and abs(state["contrast"] - 1.0) < 1e-3
        and abs(state["saturation"] - 1.0) < 1e-3
    )

    if is_geom_default and is_color_default:
        return _render_base_v1(src_img, out_w, out_h, fit_mode, bg_rgb).convert("RGBA")

    if fit_mode == "blur_fill":
        # Keep blurred cover background stationary filling the entire canvas while transforming
        # only the sharp fit foreground (exact parity with visual_stage.js).
        canvas = _render_blur_fill_background(src_img, out_w, out_h).convert("RGBA")
        sw, sh = src_img.size
        fw, fh = _fit_dimensions(sw, sh, out_w, out_h, "fit")
        fg_rgb = src_img.resize((fw, fh), Image.Resampling.LANCZOS) if (fw, fh) != (sw, sh) else src_img
        if not is_color_default:
            fg_rgb = _apply_color_adjust(fg_rgb, state["brightness"], state["contrast"], state["saturation"])
        if state["flip_h"]:
            fg_rgb = fg_rgb.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if state["flip_v"]:
            fg_rgb = fg_rgb.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        fg = fg_rgb.convert("RGBA")
        if abs(state["scale"] - 1.0) > 1e-3:
            nw = max(1, int(round(fw * state["scale"])))
            nh = max(1, int(round(fh * state["scale"])))
            fg = fg.resize((nw, nh), Image.Resampling.LANCZOS)
        if abs(state["rotation"]) > 1e-2:
            fg = fg.rotate(-state["rotation"], resample=Image.Resampling.BICUBIC, expand=True)
        if state["opacity"] < 0.999:
            r, g, b, a = fg.split()
            a = a.point(lambda p: int(round(p * state["opacity"])))
            fg = Image.merge("RGBA", (r, g, b, a))
        cx = int(round(state["x"] * out_w))
        cy = int(round(state["y"] * out_h))
        _alpha_composite_centered(canvas, fg, cx, cy)
        return canvas

    base = _render_base_v1(src_img, out_w, out_h, fit_mode, bg_rgb)
    if not is_color_default:
        base = _apply_color_adjust(base, state["brightness"], state["contrast"], state["saturation"])
    if state["flip_h"]:
        base = base.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if state["flip_v"]:
        base = base.transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    if is_geom_default:
        return base.convert("RGBA")

    fg = base.convert("RGBA")
    if abs(state["scale"] - 1.0) > 1e-3:
        nw = max(1, int(round(out_w * state["scale"])))
        nh = max(1, int(round(out_h * state["scale"])))
        fg = fg.resize((nw, nh), Image.Resampling.LANCZOS)

    if abs(state["rotation"]) > 1e-2:
        fg = fg.rotate(-state["rotation"], resample=Image.Resampling.BICUBIC, expand=True)

    if state["opacity"] < 0.999:
        r, g, b, a = fg.split()
        a = a.point(lambda p: int(round(p * state["opacity"])))
        fg = Image.merge("RGBA", (r, g, b, a))

    canvas = Image.new("RGBA", (out_w, out_h), (*bg_rgb, 255))
    cx = int(round(state["x"] * out_w))
    cy = int(round(state["y"] * out_h))
    px = cx - fg.width // 2
    py = cy - fg.height // 2
    canvas.alpha_composite(fg, (px, py))
    return canvas


def _apply_dip_tint(img_rgba: Any, rgb: tuple[int, int, int], alpha_frac: float) -> Any:
    from PIL import Image

    if alpha_frac <= 0.004:
        return img_rgba
    r, g, b, a = img_rgba.split()
    rgb_img = Image.merge("RGB", (r, g, b))
    tint = Image.new("RGB", img_rgba.size, rgb)
    blended = Image.blend(rgb_img, tint, _clamp(alpha_frac, 0.0, 1.0))
    br, bg_c, bb = blended.split()
    return Image.merge("RGBA", (br, bg_c, bb, a))


def _apply_wipe_mask(
    img_rgba: Any,
    wipe_in_frac: float,
    wipe_out_frac: float,
    wipe_in_dir: str,
    wipe_out_dir: str,
) -> Any:
    from PIL import Image, ImageDraw

    w, h = img_rgba.size
    if w <= 1 or h <= 1:
        return img_rgba
    hide_in = _clamp(wipe_in_frac, 0.0, 1.0)
    hide_out = _clamp(wipe_out_frac, 0.0, 1.0)
    if hide_in <= 0.001 and hide_out <= 0.001:
        return img_rgba

    left = 0
    right = w
    if hide_in > 0.001:
        cut_px = int(round(w * hide_in))
        if wipe_in_dir == "right":
            left = max(left, cut_px)
        else:
            right = min(right, w - cut_px)
    if hide_out > 0.001:
        cut_px = int(round(w * hide_out))
        if wipe_out_dir == "right":
            left = max(left, cut_px)
        else:
            right = min(right, w - cut_px)

    if right <= left:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))

    r, g, b, a = img_rgba.split()
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.rectangle([left, 0, right, h], fill=255)
    # Multiply existing alpha with wipe mask via ImageChops.
    from PIL import ImageChops

    new_a = ImageChops.multiply(a, mask)
    return Image.merge("RGBA", (r, g, b, new_a))


def _alpha_composite_centered(canvas: Any, overlay: Any, cx: int, cy: int) -> None:
    """Safely alpha-composite overlay centered at (cx, cy), clipping cleanly to canvas bounds."""
    cw, ch = canvas.size
    ow, oh = overlay.size
    dst_x = cx - ow // 2
    dst_y = cy - oh // 2

    src_x0 = max(0, -dst_x)
    src_y0 = max(0, -dst_y)
    src_x1 = min(ow, cw - dst_x)
    src_y1 = min(oh, ch - dst_y)
    if src_x1 <= src_x0 or src_y1 <= src_y0:
        return

    if src_x0 == 0 and src_y0 == 0 and src_x1 == ow and src_y1 == oh:
        canvas.alpha_composite(overlay, (dst_x, dst_y))
    else:
        cropped = overlay.crop((src_x0, src_y0, src_x1, src_y1))
        canvas.alpha_composite(cropped, (max(0, dst_x), max(0, dst_y)))


def _wrap_text_lines(draw: Any, text: str, font: Any, max_width: int, emoji_px: Optional[int] = None) -> list[str]:
    from cutking.captions import measure_rich_text

    lines: list[str] = []
    for para in str(text or "").splitlines() or [""]:
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for word in words[1:]:
            test = f"{cur} {word}"
            tw, _ = measure_rich_text(draw, test, font, emoji_px=emoji_px)
            if tw <= max_width:
                cur = test
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines or [""]


def _render_text_banner(clip: Any, out_w: int, out_h: int) -> Any:
    """Render a crisp anti-aliased RGBA rounded-pill text overlay with full-colour emojis."""
    from PIL import Image, ImageDraw
    from cutking.captions import draw_rich_text, measure_rich_text

    style = getattr(clip, "text_style", None) or {}
    text = str(getattr(clip, "text_content", "") or getattr(clip, "name", "") or "Text").strip() or "Text"
    res_scale = out_h / 720.0
    font_size = max(12, int(round(float(style.get("font_size", 48)) * res_scale)))
    color = _parse_hex_rgb(str(style.get("color", "#FFFFFF")), (255, 255, 255))
    bg_color = _parse_hex_rgb(str(style.get("bg_color", "#111118")), (17, 17, 24))
    bg_opacity = _clamp(float(style.get("bg_opacity", 0.72)), 0.0, 1.0)
    bold = bool(style.get("bold", True))
    align = str(style.get("align", "center") or "center").strip().lower()
    if align not in ("left", "center", "right"):
        align = "center"
    radius = max(0, int(round(float(style.get("border_radius", 14)) * res_scale)))

    font = _load_font(font_size, bold=bold)
    em_px = max(10, int(round(font_size * 0.96)))
    probe = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(probe)
    max_text_w = max(80, int(out_w * 0.86))
    lines = _wrap_text_lines(pdraw, text, font, max_text_w, emoji_px=em_px)

    line_sizes = [measure_rich_text(pdraw, ln if ln else " ", font, emoji_px=em_px) for ln in lines]
    line_widths = [sz[0] for sz in line_sizes]
    line_heights = [max(font_size, sz[1]) for sz in line_sizes]
    line_gap = max(4, int(round(font_size * 0.22)))

    pad_x = max(12, int(round(font_size * 0.52)))
    pad_y = max(8, int(round(font_size * 0.30)))
    content_w = max(line_widths) if line_widths else font_size
    content_h = sum(line_heights) + line_gap * max(0, len(lines) - 1)

    img_w = max(24, content_w + pad_x * 2)
    img_h = max(20, content_h + pad_y * 2)
    img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if bg_opacity > 0.01:
        bg_alpha = int(round(bg_opacity * 255))
        draw.rounded_rectangle(
            [0, 0, img_w - 1, img_h - 1],
            radius=min(radius, img_w // 2, img_h // 2),
            fill=(*bg_color, bg_alpha),
        )

    y_cur = pad_y
    for ln, lw, lh in zip(lines, line_widths, line_heights):
        if align == "left":
            x_cur = pad_x
        elif align == "right":
            x_cur = img_w - pad_x - lw
        else:
            x_cur = (img_w - lw) // 2
        draw_rich_text(img, x_cur, y_cur, ln, font, (*color, 255), emoji_px=em_px)
        y_cur += lh + line_gap

    return img


def _load_static_clip_image(clip: Any, out_w: int, out_h: int) -> Any:
    """Load and return an RGBA PIL Image for image, sticker, or text clips."""
    from PIL import Image

    kind = str(getattr(clip, "kind", "image") or "image").strip().lower()
    if kind == "text":
        return _render_text_banner(clip, out_w, out_h)

    path_str = str(getattr(clip, "media_path", "") or "").strip()
    target_path: Optional[Path] = Path(path_str) if path_str else None
    if target_path is not None and not target_path.is_file():
        target_path = None

    if kind == "sticker" and target_path is None:
        sticker_name = str(getattr(clip, "sticker_name", "") or "").strip()
        if sticker_name:
            try:
                from cutking.stickers import resolve_sticker_path

                target_path = resolve_sticker_path(sticker_name)
            except Exception:
                target_path = None

    if target_path is None or not target_path.is_file():
        return None
    if target_path.suffix.lower() == ".svg":
        return None

    try:
        with Image.open(target_path) as im:
            return im.convert("RGBA")
    except Exception:
        return None


def _build_caption_cues(project: Project, max_words: int) -> list[dict[str, Any]]:
    """Group retimed kept words into clean caption cues."""
    from cutking.editor import _retimed_words

    words = _retimed_words(project)
    if not words:
        return []
    limit = max(1, min(14, int(max_words or 6)))
    cues: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        if cur:
            gap = float(w["start"]) - float(cur[-1]["end"])
            prev_txt = str(cur[-1].get("text", "")).strip()
            end_punct = prev_txt.endswith((".", "?", "!")) and len(cur) >= 2
            if len(cur) >= limit or gap > 0.75 or end_punct:
                cues.append(
                    {
                        "start": float(cur[0]["start"]),
                        "end": float(cur[-1]["end"]),
                        "words": cur,
                    }
                )
                cur = []
        cur.append(w)
    if cur:
        cues.append(
            {
                "start": float(cur[0]["start"]),
                "end": float(cur[-1]["end"]),
                "words": cur,
            }
        )
    return cues


def _find_active_caption_cue(
    cues: list[dict[str, Any]],
    t_edited: float,
) -> tuple[Optional[int], Optional[int]]:
    """Return (cue_idx, active_word_idx) at t_edited, or (None, None)."""
    for ci, cue in enumerate(cues):
        if cue["start"] - 0.04 <= t_edited <= cue["end"] + 0.14:
            words = cue["words"]
            active_wi = len(words) - 1
            for wi, w in enumerate(words):
                if t_edited <= float(w["end"]) + 0.03:
                    active_wi = wi
                    break
            return (ci, active_wi)
        if cue["start"] > t_edited + 0.2:
            break
    return (None, None)


def _render_caption_pill(
    cue: dict[str, Any],
    active_word_idx: int,
    cb_cfg: Any,
    out_w: int,
    out_h: int,
) -> Any:
    """Render a burned-in caption cue pill with warm gold active-word highlight."""
    from PIL import Image, ImageDraw

    res_scale = out_h / 720.0
    font_size = max(14, int(round(float(getattr(cb_cfg, "font_size", 42) or 42) * res_scale)))
    font = _load_font(font_size, bold=True)
    text_rgb = _parse_hex_rgb(str(getattr(cb_cfg, "color", "#FFFFFF")), (255, 255, 255))
    bg_rgb = _parse_hex_rgb(str(getattr(cb_cfg, "bg_color", "#111118")), (17, 17, 24))
    bg_opacity = _clamp(float(getattr(cb_cfg, "bg_opacity", 0.72)), 0.0, 1.0)

    words = cue["words"]
    tokens = [str(w.get("text", "")).strip() for w in words]
    probe = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(probe)
    space_w = max(4, pdraw.textbbox((0, 0), " ", font=font)[2])
    token_widths = [pdraw.textbbox((0, 0), tok or " ", font=font)[2] for tok in tokens]
    total_w = sum(token_widths) + space_w * max(0, len(tokens) - 1)
    max_line_w = int(out_w * 0.88)

    # Wrap words onto lines if wider than 88% of canvas.
    lines: list[list[int]] = []
    cur_line: list[int] = []
    cur_w = 0
    for idx, tw in enumerate(token_widths):
        add_w = tw if not cur_line else (space_w + tw)
        if cur_line and cur_w + add_w > max_line_w:
            lines.append(cur_line)
            cur_line = [idx]
            cur_w = tw
        else:
            cur_line.append(idx)
            cur_w += add_w
    if cur_line:
        lines.append(cur_line)

    line_w_list = [
        sum(token_widths[i] for i in ln) + space_w * max(0, len(ln) - 1) for ln in lines
    ]
    sample_box = pdraw.textbbox((0, 0), "Ag", font=font)
    line_h = max(font_size, sample_box[3] - sample_box[1])
    line_gap = max(4, int(round(font_size * 0.24)))
    pad_x = max(14, int(round(font_size * 0.48)))
    pad_y = max(8, int(round(font_size * 0.26)))

    pill_w = min(out_w - 16, max(line_w_list) + pad_x * 2)
    pill_h = len(lines) * line_h + max(0, len(lines) - 1) * line_gap + pad_y * 2
    img = Image.new("RGBA", (pill_w, pill_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if bg_opacity > 0.01:
        pill_radius = min(max(4, int(round(12 * res_scale))), pill_h // 2)
        draw.rounded_rectangle(
            [0, 0, pill_w - 1, pill_h - 1],
            radius=pill_radius,
            fill=(*bg_rgb, int(round(bg_opacity * 255))),
        )

    y_cur = pad_y
    for ln, lw in zip(lines, line_w_list):
        x_cur = (pill_w - lw) // 2
        for idx in ln:
            tok = tokens[idx]
            tw = token_widths[idx]
            fill = ACTIVE_WORD_HIGHLIGHT if idx == active_word_idx else (*text_rgb, 255)
            draw.text((x_cur, y_cur - sample_box[1]), tok, font=font, fill=fill)
            x_cur += tw + space_w
        y_cur += line_h + line_gap

    return img


def render_visual_composition(
    src_media: Path,
    dst_media: Path,
    *,
    project: Project,
    out_fmt: str,
    expected_duration: float,
    hw_encoder: Optional[str] = None,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    progress_base: float = 84.0,
    progress_span: float = 14.5,
) -> None:
    """Composite V1 transforms, V2+ visual layers, transitions, and captions via FFmpeg pipes."""
    try:
        from PIL import Image, ImageFilter
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is required for visual compositing export. Install pillow>=10.0.0."
        ) from exc

    from cutking.exporter import _video_codec_args

    out_w, out_h, fps_num, fps_den, fps = resolve_sequence_params(project)
    seq = getattr(project, "sequence", None)
    fit_mode = str(getattr(seq, "fit_mode", "fit") or "fit").strip().lower()
    if fit_mode not in ("fit", "fill", "stretch", "blur_fill"):
        fit_mode = "fit"
    bg_rgb = _parse_hex_rgb(str(getattr(seq, "bg_color", "#000000") or "#000000"), (0, 0, 0))

    has_src_video, src_w, src_h = _probe_video_stream(src_media)
    if not has_src_video:
        src_w, src_h = out_w, out_h
    elif (
        seq is None
        or (int(getattr(seq, "width", 0) or 0) <= 0 and int(getattr(seq, "height", 0) or 0) <= 0)
    ):
        # Preserve actual pre-scaled src_media dimensions when sequence matches source.
        out_w = max(MIN_OUTPUT_WIDTH, src_w - (src_w % 2))
        out_h = max(MIN_OUTPUT_HEIGHT, src_h - (src_h % 2))
    frame_bytes_in = src_w * src_h * 3
    total_frames = max(1, int(round(max(0.05, float(expected_duration)) * fps)))

    # Collect visible layers bottom-to-top (visual_layers[0] = V2, visual_layers[1] = V3, ...)
    active_layers = [
        layer
        for layer in (getattr(project, "visual_layers", None) or [])
        if getattr(layer, "visible", True) and getattr(layer, "clips", None) and float(getattr(layer, "opacity", 1.0)) > 0.001
    ]

    # Cache static assets (images, stickers, text banners)
    static_cache: dict[str, Any] = {}
    video_clips_by_id: dict[str, Any] = {}
    for layer in active_layers:
        for clip in layer.clips:
            cid = str(getattr(clip, "id", ""))
            kind = str(getattr(clip, "kind", "image") or "image").strip().lower()
            if kind == "video":
                mpath = str(getattr(clip, "media_path", "") or "").strip()
                if mpath and Path(mpath).is_file():
                    video_clips_by_id[cid] = clip
            else:
                img = _load_static_clip_image(clip, out_w, out_h)
                if img is not None:
                    static_cache[cid] = img

    # Caption cues (v3.1 styled kinetic captions engine)
    from cutking.captions import (
        build_caption_cues,
        find_active_caption_cue,
        render_caption_overlay,
    )
    from cutking.editor import _retimed_words

    cb_cfg = getattr(project, "caption_burn", None)
    caption_enabled = bool(cb_cfg is not None and getattr(cb_cfg, "enabled", False))
    caption_motion = str(getattr(cb_cfg, "motion", "none") or "none").strip().lower() if caption_enabled else "none"
    caption_cues = (
        build_caption_cues(
            _retimed_words(project),
            mode=str(getattr(cb_cfg, "mode", "phrases") or "phrases"),
            max_words=int(getattr(cb_cfg, "max_words_per_cue", 5) or 5),
        )
        if caption_enabled
        else []
    )
    last_caption_key: Optional[tuple[int, int, int]] = None
    last_caption_img: Any = None
    last_caption_cx = out_w // 2
    last_caption_cy = int(round(out_h * 0.80))

    # Open decoder pipe for V1 (if source has video)
    dec_proc: Optional[subprocess.Popen[bytes]] = None
    dec_err_bucket: list[bytes] = []
    dec_err_thread: Optional[threading.Thread] = None
    if has_src_video:
        dec_cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src_media),
            "-an",
            "-vf",
            f"fps={fps_num}/{fps_den}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        dec_proc = subprocess.Popen(
            dec_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=CREATE_NO_WINDOW,
        )
        dec_err_thread = threading.Thread(
            target=_drain_stream,
            args=(dec_proc.stderr, dec_err_bucket),
            daemon=True,
        )
        dec_err_thread.start()

    # Open encoder pipe (reads composited rgb24 on stdin, copies audio from src_media)
    enc_cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{out_w}x{out_h}",
        "-r",
        f"{fps_num}/{fps_den}",
        "-i",
        "pipe:0",
        "-i",
        str(src_media),
        "-map",
        "0:v:0",
        "-map",
        "1:a?",
        "-c:a",
        "copy",
        *_video_codec_args(out_fmt, fps_num, fps_den, hw_encoder=hw_encoder),
        str(dst_media),
    ]
    enc_proc = subprocess.Popen(
        enc_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=CREATE_NO_WINDOW,
    )
    enc_err_bucket: list[bytes] = []
    enc_err_thread = threading.Thread(
        target=_drain_stream,
        args=(enc_proc.stderr, enc_err_bucket),
        daemon=True,
    )
    enc_err_thread.start()

    video_readers: dict[str, _VideoClipReader] = {}
    solid_bg_rgb = Image.new("RGB", (out_w, out_h), bg_rgb)

    if progress_cb is not None:
        progress_cb(progress_base, "Compositing visual layers...")

    try:
        assert enc_proc.stdin is not None
        frame_idx = 0
        last_src_rgb: Any = solid_bg_rgb

        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Export cancelled.")

            if dec_proc is not None and dec_proc.stdout is not None:
                raw = _read_exact(dec_proc.stdout, frame_bytes_in)
                if len(raw) < frame_bytes_in:
                    break
                src_rgb = Image.frombytes("RGB", (src_w, src_h), raw)
                last_src_rgb = src_rgb
            else:
                if frame_idx >= total_frames:
                    break
                src_rgb = last_src_rgb

            t_edited = frame_idx / fps

            # 1) Base V1 canvas + transform
            main_state = evaluate_main_transform(project, t_edited)
            canvas = _apply_main_transform(src_rgb, main_state, out_w, out_h, fit_mode, bg_rgb)

            # 2) Composite visual layers bottom-to-top
            active_video_ids_this_frame: set[str] = set()
            for layer in active_layers:
                layer_op = _clamp(float(getattr(layer, "opacity", 1.0)), 0.0, 1.0)
                for clip in layer.clips:
                    state = evaluate_clip_state(clip, t_edited)
                    if state is None:
                        continue
                    eff_op = state["opacity"] * layer_op
                    if eff_op <= 0.002 or state["scale"] <= 0.005:
                        continue

                    cid = str(getattr(clip, "id", ""))
                    kind = str(getattr(clip, "kind", "image") or "image").strip().lower()

                    if kind == "video":
                        active_video_ids_this_frame.add(cid)
                        reader = video_readers.get(cid)
                        if reader is None:
                            vclip = video_clips_by_id.get(cid)
                            if vclip is None:
                                continue
                            reader = _VideoClipReader(
                                Path(vclip.media_path),
                                trim_in_sec=float(getattr(vclip, "trim_in_sec", 0.0)),
                                fps_num=fps_num,
                                fps_den=fps_den,
                                max_w=out_w,
                                max_h=out_h,
                            )
                            video_readers[cid] = reader
                        base_ov = reader.read_frame()
                    else:
                        base_ov = static_cache.get(cid)

                    if base_ov is None:
                        continue

                    ov = base_ov
                    # Target base size relative to sequence canvas before clip scale.
                    if kind == "text":
                        tw = max(1, int(round(ov.width * state["scale"])))
                        th = max(1, int(round(ov.height * state["scale"])))
                    else:
                        c_fit = str(getattr(clip, "fit_mode", "fit") or "fit").strip().lower()
                        if c_fit not in ("fit", "fill", "stretch"):
                            c_fit = "fit"
                        bw, bh = _fit_dimensions(ov.width, ov.height, out_w, out_h, c_fit)
                        tw = max(1, int(round(bw * state["scale"])))
                        th = max(1, int(round(bh * state["scale"])))

                    if (tw, th) != ov.size:
                        ov = ov.resize((tw, th), Image.Resampling.LANCZOS)
                    if state["flip_h"]:
                        ov = ov.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                    if state["flip_v"]:
                        ov = ov.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                    if state["blur_px"] > 0.15:
                        scaled_blur = min(40.0, state["blur_px"] * (out_h / 720.0))
                        ov = ov.filter(ImageFilter.GaussianBlur(radius=scaled_blur))
                    if state["dip_black_alpha"] > 0.004:
                        ov = _apply_dip_tint(ov, (0, 0, 0), state["dip_black_alpha"])
                    if state["dip_white_alpha"] > 0.004:
                        ov = _apply_dip_tint(ov, (255, 255, 255), state["dip_white_alpha"])
                    if state["wipe_in_frac"] > 0.001 or state["wipe_out_frac"] > 0.001:
                        ov = _apply_wipe_mask(
                            ov,
                            state["wipe_in_frac"],
                            state["wipe_out_frac"],
                            state["wipe_in_dir"],
                            state["wipe_out_dir"],
                        )
                    if abs(state["rotation"]) > 1e-2:
                        ov = ov.rotate(-state["rotation"], resample=Image.Resampling.BICUBIC, expand=True)
                    if eff_op < 0.999:
                        r, g, b, a = ov.split()
                        a = a.point(lambda p: int(round(p * eff_op)))
                        ov = Image.merge("RGBA", (r, g, b, a))

                    cx = int(round(state["x"] * out_w))
                    cy = int(round(state["y"] * out_h))
                    _alpha_composite_centered(canvas, ov, cx, cy)

            # Close video overlay pipes once no longer active to keep RAM/handles low.
            stale_ids = [rid for rid in video_readers if rid not in active_video_ids_this_frame]
            for rid in stale_ids:
                reader = video_readers.pop(rid)
                reader.close()

            # 3) Burned-in kinetic captions (v3.1 engine)
            if caption_cues:
                ci, wi, w_prog = find_active_caption_cue(caption_cues, t_edited)
                if ci is not None and wi is not None:
                    if caption_motion == "none":
                        p_step = 30
                        q_prog = 1.0
                    else:
                        p_step = int(round(_clamp(w_prog, 0.0, 1.0) * 30.0))
                        q_prog = p_step / 30.0
                    ckey = (ci, wi, p_step)
                    if ckey != last_caption_key:
                        last_caption_img, last_caption_cx, last_caption_cy = render_caption_overlay(
                            caption_cues[ci], wi, q_prog, cb_cfg, out_w, out_h
                        )
                        last_caption_key = ckey
                    if last_caption_img is not None:
                        _alpha_composite_centered(canvas, last_caption_img, last_caption_cx, last_caption_cy)

            out_rgb = canvas.convert("RGB")
            try:
                enc_proc.stdin.write(out_rgb.tobytes())
            except BrokenPipeError:
                break

            frame_idx += 1
            if progress_cb is not None and (frame_idx % max(1, int(fps // 3)) == 0 or frame_idx == total_frames):
                frac = _clamp(frame_idx / float(max(1, total_frames)), 0.0, 1.0)
                pct = progress_base + progress_span * frac
                progress_cb(pct, f"Compositing visuals ({t_edited:.1f}s / {expected_duration:.1f}s)")

        try:
            enc_proc.stdin.close()
        except Exception:
            pass

        dec_rc = dec_proc.wait() if dec_proc is not None else 0
        enc_rc = enc_proc.wait()
        if dec_rc != 0:
            detail = b"".join(dec_err_bucket).decode("utf-8", "replace")[-1200:].strip()
            raise RuntimeError(f"Visual decode FFmpeg failed (exit {dec_rc}): {detail}")
        if enc_rc != 0:
            detail = b"".join(enc_err_bucket).decode("utf-8", "replace")[-1200:].strip()
            raise RuntimeError(f"Visual encode FFmpeg failed (exit {enc_rc}): {detail}")
    except Exception:
        try:
            if enc_proc.stdin and not enc_proc.stdin.closed:
                enc_proc.stdin.close()
        except Exception:
            pass
        for proc in (dec_proc, enc_proc):
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=4)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        raise
    finally:
        for reader in list(video_readers.values()):
            reader.close()
        video_readers.clear()
        if dec_err_thread is not None:
            dec_err_thread.join(timeout=2)
        enc_err_thread.join(timeout=2)
