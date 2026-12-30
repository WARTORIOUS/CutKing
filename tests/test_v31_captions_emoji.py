"""Tests for CutKing v3.1 Captions Studio, full-colour emoji rendering, safe zones, and word edit API."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from cutking import captions, exporter
from cutking.models import (
    CaptionBurnConfig,
    MediaInfo,
    Project,
    SequenceSettings,
    VisualClip,
    VisualLayer,
    Word,
)
from cutking.server import create_app


def _make_video(
    path: Path,
    *,
    width: int = 360,
    height: int = 640,
    fps: int = 30,
    dur: float = 3.0,
    color: str = "0x0d1b3e",
    tone_hz: float = 440.0,
) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={width}x{height}:r={fps}:d={dur}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={tone_hz}:duration={dur}:sample_rate=48000",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-shortest",
        str(path),
    ]
    subprocess.run(cmd, check=True)
    return path


def _ffprobe(path: Path) -> dict:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        text=True,
    )
    return json.loads(out)


def _extract_frame_rgb(video_path: Path, t_sec: float, save_to: Path | None = None) -> np.ndarray:
    out_png = save_to if save_to is not None else video_path.with_name(f"{video_path.stem}_{int(round(t_sec * 1000))}.png")
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{t_sec:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                str(out_png),
            ],
            check=True,
        )
        with Image.open(out_png) as im:
            return np.asarray(im.convert("RGB"), dtype=np.int16)
    finally:
        if save_to is None:
            out_png.unlink(missing_ok=True)


def _count_colourful_pixels(rgb: np.ndarray, *, min_sat: int = 70, min_val: int = 80) -> int:
    cmax = np.max(rgb, axis=2)
    cmin = np.min(rgb, axis=2)
    sat = cmax - cmin
    return int(np.sum((sat >= min_sat) & (cmax >= min_val)))


def _count_distinct_hue_buckets(rgb_rgba: np.ndarray, *, alpha_min: int = 128, min_sat: int = 50) -> int:
    """Count populated 30-degree hue buckets among saturated opaque pixels."""
    mask = rgb_rgba[:, :, 3] >= alpha_min
    pts = rgb_rgba[mask][:, :3].astype(np.float32)
    if pts.size == 0:
        return 0
    r, g, b = pts[:, 0], pts[:, 1], pts[:, 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin
    sat_mask = (delta >= min_sat) & (cmax >= 60)
    if not np.any(sat_mask):
        return 0
    r, g, b, cmax, delta = r[sat_mask], g[sat_mask], b[sat_mask], cmax[sat_mask], delta[sat_mask]
    hue = np.zeros_like(r)
    rm = cmax == r
    gm = (cmax == g) & (~rm)
    bm = (~rm) & (~gm)
    hue[rm] = ((g[rm] - b[rm]) / delta[rm]) % 6.0
    hue[gm] = ((b[gm] - r[gm]) / delta[gm]) + 2.0
    hue[bm] = ((r[bm] - g[bm]) / delta[bm]) + 4.0
    buckets = np.floor(hue * 2.0).astype(np.int32)  # 12 buckets (30 deg each)
    return int(len(np.unique(buckets)))


def test_caption_burn_config_v30_backward_compatibility() -> None:
    """Old v3.0 dicts without preset/bg_enabled load cleanly with bg_enabled=True & preset='clean'."""
    old_v30 = {
        "enabled": True,
        "font_size": 44,
        "color": "#FFFFFF",
        "bg_color": "#111118",
        "bg_opacity": 0.72,
        "y_pos": 0.84,
        "max_words_per_cue": 5,
    }
    cfg = CaptionBurnConfig.from_dict(old_v30)
    assert cfg.enabled is True
    assert cfg.preset == "clean"
    assert cfg.bg_enabled is True
    assert cfg.font_size == 44
    assert abs(cfg.bg_opacity - 0.72) < 1e-4
    assert abs(cfg.y_pos - 0.84) < 1e-4
    assert cfg.max_words_per_cue == 5

    # Round-trip keeps v3.1 fields intact.
    as_dict = cfg.to_dict()
    for key in (
        "enabled",
        "preset",
        "mode",
        "font_family",
        "font_size",
        "uppercase",
        "color",
        "highlight_mode",
        "active_color",
        "active_bg_color",
        "motion",
        "x_pos",
        "y_pos",
        "max_words_per_cue",
        "outline_width",
        "outline_color",
        "glow_strength",
        "glow_color",
        "shadow_strength",
        "bg_enabled",
        "bg_color",
        "bg_opacity",
        "bg_style",
        "line_spacing",
        "opacity",
        "rotation",
        "safe_zone_profile",
    ):
        assert key in as_dict, f"Missing CaptionBurnConfig key: {key}"

    # Old dict with bg_opacity == 0 should NOT force bg_enabled=True.
    old_transparent = {"enabled": True, "bg_opacity": 0.0}
    cfg_t = CaptionBurnConfig.from_dict(old_transparent)
    assert cfg_t.bg_enabled is False

    # Explicit v3.1 dict with bg_enabled=False and preset="hormozi" must respect explicit values.
    explicit = {"enabled": True, "preset": "hormozi", "bg_enabled": False, "bg_opacity": 0.72}
    cfg_e = CaptionBurnConfig.from_dict(explicit)
    assert cfg_e.preset == "hormozi"
    assert cfg_e.bg_enabled is False


def test_split_text_emoji_runs_handles_zwj_variation_and_skin_tones() -> None:
    """split_text_emoji_runs cleanly separates mixed text, emojis, VS-16, skin tones, ZWJ, and flags."""
    sample = "Hello 🔥 world ❤️👑👍🏽"
    runs = captions.split_text_emoji_runs(sample)
    assert runs, "Expected non-empty runs"

    # Reconcatenating runs must preserve original text exactly.
    assert "".join(seg for seg, _ in runs) == sample

    text_segs = [seg for seg, is_em in runs if not is_em]
    emoji_segs = [seg for seg, is_em in runs if is_em]
    assert "".join(text_segs) == "Hello  world "
    combined_emoji = "".join(emoji_segs)
    for glyph in ("🔥", "❤️", "👑", "👍🏽"):
        assert glyph in combined_emoji, f"Expected {glyph!r} in emoji runs: {emoji_segs}"

    # ZWJ sequence, flag, and keycap should stay classified as emoji runs.
    complex_sample = "Dev \U0001f468\u200d\U0001f4bb UK \U0001f1ec\U0001f1e7 Key 1\ufe0f\u20e3 ✨"
    complex_runs = captions.split_text_emoji_runs(complex_sample)
    assert "".join(seg for seg, _ in complex_runs) == complex_sample
    complex_emoji = "".join(seg for seg, is_em in complex_runs if is_em)
    assert "\U0001f468\u200d\U0001f4bb" in complex_emoji
    assert "\U0001f1ec\U0001f1e7" in complex_emoji
    assert "✨" in complex_emoji
    # Ensure emoji runs do not swallow surrounding ASCII letters.
    for seg, is_em in complex_runs:
        if is_em:
            assert not any(ch.isalpha() for ch in seg), f"ASCII letter leaked into emoji run: {seg!r}"


@pytest.mark.parametrize("emoji_char", ["🔥", "❤️", "👑", "😂", "🚀", "✨"])
def test_pillow_draw_rich_text_renders_full_colour_emojis(emoji_char: str) -> None:
    """draw_rich_text renders real multi-colour non-transparent pixels (not blank or monochrome tofu)."""
    font = captions.load_caption_font("impact", 48, bold=True)
    canvas = Image.new("RGBA", (180, 120), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    w, h = captions.measure_rich_text(draw, emoji_char, font)
    assert w > 12 and h > 12, f"Bad measured box for {emoji_char}: {(w, h)}"

    captions.draw_rich_text(
        canvas,
        24,
        24,
        emoji_char,
        font,
        (255, 255, 255, 255),
        stroke_width=0,
    )
    arr = np.asarray(canvas, dtype=np.int16)
    opaque_mask = arr[:, :, 3] >= 128
    opaque_count = int(np.sum(opaque_mask))
    assert opaque_count > 120, f"{emoji_char}: too few opaque pixels ({opaque_count})"

    # Must contain colourful non-white/non-grey pixels (proves colour emoji font, not monochrome tofu).
    pts = arr[opaque_mask][:, :3]
    sat = np.max(pts, axis=1) - np.min(pts, axis=1)
    colourful = int(np.sum(sat >= 45))
    assert colourful > 60, f"{emoji_char}: expected colourful pixels, got {colourful}/{opaque_count}"

    # Verify warm orange/red/gold/blue hues are actually present rather than pure white/grey.
    r_mean = float(np.mean(pts[:, 0]))
    g_mean = float(np.mean(pts[:, 1]))
    b_mean = float(np.mean(pts[:, 2]))
    assert max(abs(r_mean - g_mean), abs(r_mean - b_mean), abs(g_mean - b_mean)) > 15.0 or (
        _count_distinct_hue_buckets(arr) >= 2
    ), f"{emoji_char}: channels look monochrome ({r_mean:.1f}, {g_mean:.1f}, {b_mean:.1f})"


def test_render_caption_overlay_all_key_presets_and_emoji_colours() -> None:
    """render_caption_overlay handles hormozi/rapid/ribbon/slant and produces colour emoji pixels."""
    words = [
        Word(id=1, text="Every", start=0.1, end=0.5),
        Word(id=2, text="🔥", start=0.55, end=0.95),
        Word(id=3, text="law", start=1.0, end=1.4),
        Word(id=4, text="❤️", start=1.45, end=1.9),
        Word(id=5, text="casts", start=1.95, end=2.35),
        Word(id=6, text="👑", start=2.4, end=2.8),
    ]

    # Hormozi with emoji phrase
    hormozi_cfg = CaptionBurnConfig.from_dict(
        {
            **captions.CAPTION_PRESETS["hormozi"],
            "enabled": True,
            "preset": "hormozi",
            "motion": "pop",
            "x_pos": 0.50,
            "y_pos": 0.78,
            "max_words_per_cue": 6,
        }
    )
    cues = captions.build_caption_cues(words, mode=hormozi_cfg.mode, max_words=hormozi_cfg.max_words_per_cue)
    assert len(cues) >= 1
    img, cx, cy = captions.render_caption_overlay(cues[0], 1, 0.8, hormozi_cfg, 360, 640)
    assert img is not None and img.width > 40 and img.height > 20
    assert 0 <= cx <= 360 and 0 <= cy <= 640
    arr = np.asarray(img, dtype=np.int16)
    warm_mask = (arr[:, :, 3] >= 128) & (arr[:, :, 0] > 180) & (arr[:, :, 2] < 120)
    assert int(np.sum(warm_mask)) > 20, "Expected warm orange/red/gold pixels from emoji in caption overlay"

    # Rapid 1-word mode, Ribbon, and Slant must render cleanly without errors.
    for preset_id in ("rapid", "ribbon", "slant"):
        p_cfg = CaptionBurnConfig.from_dict(
            {
                **captions.CAPTION_PRESETS[preset_id],
                "enabled": True,
                "preset": preset_id,
                "x_pos": 0.50,
                "y_pos": 0.76,
            }
        )
        p_cues = captions.build_caption_cues(words, mode=p_cfg.mode, max_words=p_cfg.max_words_per_cue)
        assert p_cues
        if preset_id == "rapid":
            assert all(len(c["words"]) == 1 for c in p_cues), "one_word mode must yield 1 word per cue"
        o_img, ocx, ocy = captions.render_caption_overlay(p_cues[0], 0, 0.5, p_cfg, 360, 640)
        assert o_img is not None and o_img.width > 20 and o_img.height > 16
        assert 0 <= ocx <= 360 and 0 <= ocy <= 640


def test_real_ffmpeg_export_emoji_captions_and_title_overlay(tmp_path: Path) -> None:
    """Real FFmpeg 360x640 vertical export preserves colourful emoji captions and Title overlay emojis."""
    src = _make_video(tmp_path / "vert_bg.mp4", width=360, height=640, fps=30, dur=3.0, color="0x0f1f3d")
    out = tmp_path / "v31_emoji_export.mp4"

    hormozi_style = dict(captions.CAPTION_PRESETS["hormozi"])
    hormozi_style.update(
        {
            "enabled": True,
            "preset": "hormozi",
            "motion": "pop",
            "font_size": 46,
            "x_pos": 0.50,
            "y_pos": 0.72,
            "max_words_per_cue": 6,
        }
    )

    proj = Project(
        source_path=str(src),
        media=MediaInfo(
            path=str(src),
            width=360,
            height=640,
            fps_num=30,
            fps_den=1,
            fps=30.0,
            duration=3.0,
            has_video=True,
            has_audio=True,
        ),
        words=[
            Word(id=1, text="Every", start=0.05, end=0.50),
            Word(id=2, text="🔥", start=0.55, end=1.00),
            Word(id=3, text="law", start=1.05, end=1.45),
            Word(id=4, text="❤️", start=1.50, end=1.95),
            Word(id=5, text="casts", start=2.00, end=2.40),
            Word(id=6, text="👑", start=2.45, end=2.90),
        ],
        sequence=SequenceSettings(width=360, height=640, fps_num=30, fps_den=1, fit_mode="fit"),
        caption_burn=CaptionBurnConfig.from_dict(hormozi_style),
        visual_layers=[
            VisualLayer(
                name="Titles V2",
                clips=[
                    VisualClip(
                        kind="text",
                        name="Emoji Title",
                        text_content="Boom 🚀",
                        start_sec=0.0,
                        duration_sec=3.0,
                        x=0.50,
                        y=0.28,
                        scale=1.0,
                        text_style={
                            "font_size": 48,
                            "color": "#FFFFFF",
                            "bg_color": "#111827",
                            "bg_opacity": 0.65,
                            "outline_width": 3,
                            "outline_color": "#000000",
                        },
                    )
                ],
            )
        ],
    )

    exporter.export_media(proj, out, fmt="mp4", use_gpu=False)
    info = _ffprobe(out)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (vs["width"], vs["height"]) == (360, 640)

    save_frame_env = os.environ.get("CUTKING_QA_SAVE_FRAME")
    save_path = Path(save_frame_env) if save_frame_env else None
    frame = _extract_frame_rgb(out, 0.85, save_to=save_path)
    assert frame.shape == (640, 360, 3)

    # Background is dark blue (R~15, G~31, B~61).
    # Caption region around y=0.72 must have colourful non-background pixels (active green + warm emoji hues).
    cap_band = frame[int(640 * 0.60) : int(640 * 0.86), 10:350, :]
    cap_warm = int(np.sum((cap_band[:, :, 0] > 165) & (cap_band[:, :, 2] < 130)))
    cap_green = int(np.sum((cap_band[:, :, 1] > 150) & (cap_band[:, :, 0] < 140) & (cap_band[:, :, 2] < 150)))
    assert cap_warm > 20, f"Expected warm emoji pixels in exported caption band, got {cap_warm}"
    assert cap_green > 20 or _count_colourful_pixels(cap_band, min_sat=80) > 80, (
        "Expected colourful active highlight/emoji pixels in exported caption band"
    )

    # Title overlay region around y=0.28 must have warm/red/orange emoji pixels from 🚀.
    title_band = frame[int(640 * 0.16) : int(640 * 0.40), 20:340, :]
    title_warm = int(np.sum((title_band[:, :, 0] > 160) & (title_band[:, :, 0] - title_band[:, :, 2] > 60)))
    assert title_warm > 15, f"Expected colourful rocket emoji pixels in title region, got {title_warm}"

    # Verify rapid (one_word), ribbon, and slant exports run cleanly via render_visual_composition.
    for preset_id in ("rapid", "ribbon", "slant"):
        p_style = dict(captions.CAPTION_PRESETS[preset_id])
        p_style.update({"enabled": True, "preset": preset_id, "x_pos": 0.50, "y_pos": 0.72})
        proj.caption_burn = CaptionBurnConfig.from_dict(p_style)
        out_p = tmp_path / f"export_{preset_id}.mp4"
        exporter.export_media(proj, out_p, fmt="mp4", use_gpu=False)
        assert out_p.is_file() and out_p.stat().st_size > 1000
        p_info = _ffprobe(out_p)
        p_vs = next(s for s in p_info["streams"] if s["codec_type"] == "video")
        assert (p_vs["width"], p_vs["height"]) == (360, 640)


def test_safe_zone_geometry_all_profiles_and_auto_switching() -> None:
    """Verify exact normalized safe zone coords including TikTok stepped right edge & auto switching."""
    tol = 1e-4

    # all_posts (portrait 1080x1920): x 40..920, y 252..1470
    sz = captions.resolve_safe_zone("all_posts", 1080, 1920)
    assert sz["enabled"] is True and sz["resolved_profile"] == "all_posts"
    assert abs(sz["left"] - 40 / 1080) < tol
    assert abs(sz["right"] - 920 / 1080) < tol
    assert abs(sz["top"] - 252 / 1920) < tol
    assert abs(sz["bottom"] - 1470 / 1920) < tol

    # all_strict: x 120..780, y 288..1248
    sz = captions.resolve_safe_zone("all_strict", 1080, 1920)
    assert sz["enabled"] is True and sz["resolved_profile"] == "all_strict"
    assert abs(sz["left"] - 120 / 1080) < tol
    assert abs(sz["right"] - 780 / 1080) < tol
    assert abs(sz["top"] - 288 / 1920) < tol
    assert abs(sz["bottom"] - 1248 / 1920) < tol

    # tiktok: top 240, bottom 660 -> y bottom 1260; left 120; right 120 (960) above y=840, 300 (780) at/below y=840
    tk = captions.resolve_safe_zone("tiktok", 1080, 1920)
    assert tk["enabled"] is True and tk["resolved_profile"] == "tiktok"
    assert abs(tk["left"] - 120 / 1080) < tol
    assert abs(tk["top"] - 240 / 1920) < tol
    assert abs(tk["bottom"] - (1.0 - 660 / 1920)) < tol
    poly = tk["polygon"]
    assert len(poly) >= 6, f"Expected stepped polygon for TikTok, got {poly}"
    step_y = 840 / 1920
    assert abs(tk["step_y"] - step_y) < tol
    assert abs(tk["right_lower"] - (1.0 - 300 / 1080)) < tol
    right_upper = max(pt[0] for pt in poly if pt[1] <= step_y - 1e-4)
    # Points at step_y include the stepped-out corner [960, 840], so check strictly below step_y.
    right_lower = max(pt[0] for pt in poly if pt[1] >= step_y + 1e-4)
    assert abs(right_upper - (1.0 - 120 / 1080)) < tol
    assert abs(right_lower - (1.0 - 300 / 1080)) < tol

    # reels: top 269, bottom 672, left 65, right 65
    rl = captions.resolve_safe_zone("reels", 1080, 1920)
    assert abs(rl["left"] - 65 / 1080) < tol
    assert abs(rl["right"] - (1.0 - 65 / 1080)) < tol
    assert abs(rl["top"] - 269 / 1920) < tol
    assert abs(rl["bottom"] - (1.0 - 672 / 1920)) < tol

    # shorts: top 288, bottom 672, left 48, right 192
    sh = captions.resolve_safe_zone("shorts", 1080, 1920)
    assert abs(sh["left"] - 48 / 1080) < tol
    assert abs(sh["right"] - (1.0 - 192 / 1080)) < tol
    assert abs(sh["top"] - 288 / 1920) < tol
    assert abs(sh["bottom"] - (1.0 - 672 / 1920)) < tol

    # landscape_16_9: x 0.05..0.95, y 0.05..0.88
    ls = captions.resolve_safe_zone("landscape_16_9", 1920, 1080)
    assert abs(ls["left"] - 0.05) < tol
    assert abs(ls["right"] - 0.95) < tol
    assert abs(ls["top"] - 0.05) < tol
    assert abs(ls["bottom"] - 0.88) < tol

    # square_1_1: x 0.06..0.94, y 0.06..0.86
    sq = captions.resolve_safe_zone("square_1_1", 1080, 1080)
    assert abs(sq["left"] - 0.06) < tol
    assert abs(sq["right"] - 0.94) < tol
    assert abs(sq["top"] - 0.06) < tol
    assert abs(sq["bottom"] - 0.86) < tol

    # auto switches portrait -> all_posts, landscape -> landscape_16_9, square -> square_1_1
    assert captions.resolve_safe_zone("auto", 1080, 1920)["resolved_profile"] == "all_posts"
    assert captions.resolve_safe_zone("auto", 1920, 1080)["resolved_profile"] == "landscape_16_9"
    assert captions.resolve_safe_zone("auto", 1080, 1080)["resolved_profile"] == "square_1_1"
    assert captions.resolve_safe_zone("off", 1080, 1920)["enabled"] is False


def test_word_edit_api_and_captions_catalog(tmp_path: Path) -> None:
    """PATCH /api/words/{word_id} updates text cleanly with undo/redo, and /api/captions/catalog works."""
    src = _make_video(tmp_path / "words_test.mp4", width=320, height=180, dur=2.0)
    app = create_app()
    client = TestClient(app)

    r_open = client.post("/api/project/open", json={"path": str(src), "auto_transcribe": False})
    assert r_open.status_code == 200, r_open.text

    # Seed words directly on the active project state (same pattern used by other unit tests).
    proj = app.state.cutking.project
    assert proj is not None, "Could not locate active Project for seeding test words"
    proj.words = [
        Word(id=1, text="Hello", start=0.1, end=0.5),
        Word(id=2, text="world", start=0.6, end=1.0),
    ]

    # Catalog endpoint exposes all 16 presets, 12 fonts, and safe zones.
    r_cat = client.get("/api/captions/catalog")
    assert r_cat.status_code == 200, r_cat.text
    cat = r_cat.json()
    assert len(cat["presets"]) == 16
    assert len(cat["fonts"]) == 12
    assert "safe_zones" in cat and len(cat["safe_zones"]) >= 7

    # PATCH /api/words/{word_id} updates word text cleanly and supports emojis.
    r_patch = client.patch("/api/words/2", json={"text": "world 🔥❤️"})
    assert r_patch.status_code == 200, r_patch.text
    p_after = r_patch.json()
    w2 = next(w for w in p_after["words"] if w["id"] == 2)
    assert w2["text"] == "world 🔥❤️"

    # Undo reverts word text; Redo restores it.
    r_undo = client.post("/api/edit/undo")
    assert r_undo.status_code == 200, r_undo.text
    w2_undo = next(w for w in r_undo.json()["words"] if w["id"] == 2)
    assert w2_undo["text"] == "world"

    r_redo = client.post("/api/edit/redo")
    assert r_redo.status_code == 200, r_redo.text
    w2_redo = next(w for w in r_redo.json()["words"] if w["id"] == 2)
    assert w2_redo["text"] == "world 🔥❤️"

    # Non-existent word returns 404.
    r_404 = client.patch("/api/words/9999", json={"text": "nope"})
    assert r_404.status_code == 404
