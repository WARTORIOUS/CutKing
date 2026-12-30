"""CutKing v3.1 captions catalog, safe zones, cross-platform emoji renderer, and overlay engine."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, features as _pil_features

_HAS_RAQM = bool(_pil_features.check("raqm"))

VALID_CAPTION_MODES: tuple[str, ...] = ("phrases", "one_word")
VALID_CAPTION_HIGHLIGHT_MODES: tuple[str, ...] = ("colour", "pill", "none")
VALID_CAPTION_MOTIONS: tuple[str, ...] = (
    "none",
    "fade",
    "slide_up",
    "pop",
    "zoom_in",
    "blur_rise",
    "blur_grow",
)
VALID_CAPTION_BG_STYLES: tuple[str, ...] = ("pill", "ribbon", "slant", "stripe")
VALID_SAFE_ZONE_PROFILES: tuple[str, ...] = (
    "auto",
    "all_posts",
    "all_strict",
    "tiktok",
    "reels",
    "shorts",
    "landscape_16_9",
    "square_1_1",
    "off",
)

# Ordered catalog of 12 cross-platform OS fonts (zero new pip dependencies).
CAPTION_FONTS: dict[str, dict[str, Any]] = {
    "system": {
        "id": "system",
        "label": "System Clean",
        "css_stack": "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
        "windows": ["segoeuib.ttf", "arialbd.ttf", "segoeui.ttf", "arial.ttf"],
        "windows_regular": ["segoeui.ttf", "arial.ttf", "segoeuib.ttf"],
        "macos": [
            "/System/Library/Fonts/SFNS.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        ],
        "linux": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
            "LiberationSans-Bold.ttf",
        ],
    },
    "impact": {
        "id": "impact",
        "label": "Impact",
        "css_stack": "Impact, 'Arial Black', 'Haettenschweiler', sans-serif",
        "windows": ["impact.ttf", "ariblk.ttf", "arialbd.ttf"],
        "windows_regular": ["impact.ttf", "ariblk.ttf", "arialbd.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/Impact.ttf",
            "/System/Library/Fonts/Supplemental/Arial Black.ttf",
        ],
        "linux": [
            "/usr/share/fonts/truetype/msttcorefonts/Impact.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
    "arial_black": {
        "id": "arial_black",
        "label": "Arial Black",
        "css_stack": "'Arial Black', 'Arial Bold', Arial, Helvetica, sans-serif",
        "windows": ["ariblk.ttf", "arialbd.ttf", "impact.ttf"],
        "windows_regular": ["ariblk.ttf", "arialbd.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/Arial Black.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        ],
        "linux": [
            "/usr/share/fonts/truetype/msttcorefonts/Arial_Black.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
    "segoe_black": {
        "id": "segoe_black",
        "label": "Segoe Black",
        "css_stack": "'Segoe UI Black', 'Arial Black', 'Segoe UI', sans-serif",
        "windows": ["seguibl.ttf", "segoeuib.ttf", "ariblk.ttf"],
        "windows_regular": ["seguibl.ttf", "segoeuib.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/Arial Black.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ],
        "linux": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
    "bahnschrift": {
        "id": "bahnschrift",
        "label": "Bahnschrift",
        "css_stack": "Bahnschrift, 'DIN Alternate', 'Segoe UI', sans-serif",
        "windows": ["bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf"],
        "windows_regular": ["bahnschrift.ttf", "segoeui.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ],
        "linux": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSansNarrow-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
    "trebuchet": {
        "id": "trebuchet",
        "label": "Trebuchet",
        "css_stack": "'Trebuchet MS', 'Segoe UI', sans-serif",
        "windows": ["trebucbd.ttf", "trebuc.ttf", "segoeuib.ttf"],
        "windows_regular": ["trebuc.ttf", "trebucbd.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/Trebuchet MS Bold.ttf",
            "/System/Library/Fonts/Supplemental/Trebuchet MS.ttf",
        ],
        "linux": [
            "/usr/share/fonts/truetype/msttcorefonts/Trebuchet_MS_Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
    "georgia": {
        "id": "georgia",
        "label": "Georgia",
        "css_stack": "Georgia, 'Times New Roman', serif",
        "windows": ["georgiab.ttf", "georgia.ttf"],
        "windows_regular": ["georgia.ttf", "georgiab.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
            "/System/Library/Fonts/Supplemental/Georgia.ttf",
        ],
        "linux": [
            "/usr/share/fonts/truetype/msttcorefonts/Georgia_Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "DejaVuSerif-Bold.ttf",
        ],
    },
    "comic": {
        "id": "comic",
        "label": "Comic",
        "css_stack": "'Comic Sans MS', 'Marker Felt', 'Chalkboard SE', cursive",
        "windows": ["comicbd.ttf", "comic.ttf"],
        "windows_regular": ["comic.ttf", "comicbd.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/Comic Sans MS Bold.ttf",
            "/System/Library/Fonts/MarkerFelt.ttc",
        ],
        "linux": [
            "/usr/share/fonts/truetype/msttcorefonts/Comic_Sans_MS_Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
    "consolas": {
        "id": "consolas",
        "label": "Consolas",
        "css_stack": "Consolas, 'Menlo', 'DejaVu Sans Mono', monospace",
        "windows": ["consolab.ttf", "consola.ttf"],
        "windows_regular": ["consola.ttf", "consolab.ttf"],
        "macos": [
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
        ],
        "linux": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
            "DejaVuSansMono-Bold.ttf",
        ],
    },
    "ink_free": {
        "id": "ink_free",
        "label": "Ink Free",
        "css_stack": "'Ink Free', 'Bradley Hand', 'Segoe Print', cursive",
        "windows": ["Inkfree.ttf", "segoeprb.ttf", "segoepr.ttf"],
        "windows_regular": ["Inkfree.ttf", "segoepr.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf",
            "/System/Library/Fonts/Noteworthy.ttc",
        ],
        "linux": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
    "script": {
        "id": "script",
        "label": "Script",
        "css_stack": "'Segoe Script', 'Snell Roundhand', 'Brush Script MT', cursive",
        "windows": ["segoescb.ttf", "segoeprb.ttf", "segoepr.ttf"],
        "windows_regular": ["segoescb.ttf", "segoepr.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/SnellRoundhand.ttc",
            "/System/Library/Fonts/Supplemental/Brush Script.ttf",
        ],
        "linux": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
    "arial": {
        "id": "arial",
        "label": "Arial",
        "css_stack": "Arial, Helvetica, sans-serif",
        "windows": ["arialbd.ttf", "arial.ttf"],
        "windows_regular": ["arial.ttf", "arialbd.ttf"],
        "macos": [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
        ],
        "linux": [
            "/usr/share/fonts/truetype/msttcorefonts/Arial_Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "LiberationSans-Bold.ttf",
        ],
    },
}

VALID_CAPTION_FONT_FAMILIES: tuple[str, ...] = tuple(CAPTION_FONTS.keys())


def _base_preset_fields() -> dict[str, Any]:
    return {
        "mode": "phrases",
        "font_family": "impact",
        "font_size": 48,
        "uppercase": False,
        "color": "#FFFFFF",
        "highlight_mode": "colour",
        "active_color": "#22C55E",
        "active_bg_color": "#7C3AED",
        "motion": "pop",
        "x_pos": 0.50,
        "y_pos": 0.80,
        "max_words_per_cue": 5,
        "outline_width": 0.0,
        "outline_color": "#000000",
        "glow_strength": 0.0,
        "glow_color": "#38BDF8",
        "shadow_strength": 0.0,
        "bg_enabled": False,
        "bg_color": "#111118",
        "bg_opacity": 0.72,
        "bg_style": "pill",
        "line_spacing": 1.22,
        "opacity": 1.0,
        "rotation": 0.0,
        "safe_zone_profile": "auto",
    }


def _make_preset(preset_id: str, label: str, **overrides: Any) -> dict[str, Any]:
    data = _base_preset_fields()
    data.update(overrides)
    data["id"] = preset_id
    data["preset"] = preset_id
    data["label"] = label
    return data


CAPTION_PRESETS: dict[str, dict[str, Any]] = {
    "hormozi": _make_preset(
        "hormozi",
        "Hormozi",
        font_family="impact",
        font_size=52,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#22C55E",
        motion="pop",
        outline_width=6.0,
        outline_color="#000000",
        shadow_strength=5.0,
        bg_enabled=False,
    ),
    "beast": _make_preset(
        "beast",
        "Beast",
        font_family="arial_black",
        font_size=56,
        uppercase=True,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#FACC15",
        motion="pop",
        outline_width=7.0,
        outline_color="#000000",
        shadow_strength=6.0,
        bg_enabled=False,
    ),
    "minimal": _make_preset(
        "minimal",
        "Minimal",
        font_family="system",
        font_size=40,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#E2E8F0",
        motion="fade",
        outline_width=2.0,
        outline_color="#000000",
        shadow_strength=4.0,
        bg_enabled=False,
    ),
    "clean": _make_preset(
        "clean",
        "Clean",
        font_family="system",
        font_size=42,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#FACC15",
        motion="none",
        outline_width=0.0,
        shadow_strength=0.0,
        bg_enabled=True,
        bg_color="#111118",
        bg_opacity=0.72,
        bg_style="pill",
    ),
    "karaoke": _make_preset(
        "karaoke",
        "Karaoke",
        font_family="segoe_black",
        font_size=48,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#38BDF8",
        motion="slide_up",
        outline_width=4.0,
        outline_color="#0B1220",
        shadow_strength=0.0,
        bg_enabled=False,
    ),
    "pop_pill": _make_preset(
        "pop_pill",
        "Pop Pill",
        font_family="segoe_black",
        font_size=46,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="pill",
        active_color="#FFFFFF",
        active_bg_color="#7C3AED",
        motion="pop",
        outline_width=3.0,
        outline_color="#000000",
        shadow_strength=0.0,
        bg_enabled=False,
    ),
    "neon": _make_preset(
        "neon",
        "Neon",
        font_family="script",
        font_size=50,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#F472B6",
        motion="blur_grow",
        outline_width=2.0,
        outline_color="#3B0764",
        glow_strength=14.0,
        glow_color="#38BDF8",
        shadow_strength=0.0,
        bg_enabled=False,
    ),
    "marker": _make_preset(
        "marker",
        "Marker",
        font_family="ink_free",
        font_size=50,
        uppercase=True,
        color="#FDE047",
        highlight_mode="colour",
        active_color="#FB923C",
        motion="slide_up",
        outline_width=4.0,
        outline_color="#111118",
        shadow_strength=0.0,
        bg_enabled=False,
    ),
    "rapid": _make_preset(
        "rapid",
        "Rapid 1-Word",
        mode="one_word",
        font_family="impact",
        font_size=64,
        uppercase=True,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#FACC15",
        motion="pop",
        outline_width=6.0,
        outline_color="#000000",
        shadow_strength=6.0,
        bg_enabled=False,
    ),
    "blocks": _make_preset(
        "blocks",
        "Blocks",
        font_family="arial_black",
        font_size=48,
        uppercase=True,
        color="#FFFFFF",
        highlight_mode="pill",
        active_color="#FFFFFF",
        active_bg_color="#06B6D4",
        motion="pop",
        outline_width=4.0,
        outline_color="#000000",
        shadow_strength=0.0,
        bg_enabled=False,
    ),
    "loud": _make_preset(
        "loud",
        "Loud",
        font_family="arial_black",
        font_size=54,
        uppercase=True,
        color="#0F172A",
        highlight_mode="colour",
        active_color="#DC2626",
        motion="zoom_in",
        outline_width=0.0,
        shadow_strength=0.0,
        bg_enabled=True,
        bg_color="#86EFAC",
        bg_opacity=0.95,
        bg_style="pill",
    ),
    "modern": _make_preset(
        "modern",
        "Modern",
        font_family="trebuchet",
        font_size=44,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#FEF08A",
        motion="fade",
        outline_width=0.0,
        shadow_strength=0.0,
        bg_enabled=True,
        bg_color="#EA580C",
        bg_opacity=0.96,
        bg_style="pill",
    ),
    "outline": _make_preset(
        "outline",
        "Outline",
        font_family="segoe_black",
        font_size=50,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#FACC15",
        motion="blur_rise",
        outline_width=7.0,
        outline_color="#000000",
        shadow_strength=0.0,
        bg_enabled=False,
    ),
    "ribbon": _make_preset(
        "ribbon",
        "Ribbon",
        font_family="bahnschrift",
        font_size=42,
        uppercase=False,
        color="#0F172A",
        highlight_mode="colour",
        active_color="#2563EB",
        motion="slide_up",
        outline_width=0.0,
        shadow_strength=0.0,
        bg_enabled=True,
        bg_color="#E0F2FE",
        bg_opacity=0.92,
        bg_style="ribbon",
    ),
    "slant": _make_preset(
        "slant",
        "Slant",
        font_family="segoe_black",
        font_size=46,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#FDE047",
        motion="pop",
        outline_width=0.0,
        shadow_strength=0.0,
        bg_enabled=True,
        bg_color="#7C3AED",
        bg_opacity=0.96,
        bg_style="slant",
        rotation=-4.0,
    ),
    "stripe": _make_preset(
        "stripe",
        "Stripe",
        font_family="system",
        font_size=44,
        uppercase=False,
        color="#FFFFFF",
        highlight_mode="colour",
        active_color="#FDE047",
        motion="fade",
        outline_width=0.0,
        shadow_strength=0.0,
        bg_enabled=True,
        bg_color="#2563EB",
        bg_opacity=0.96,
        bg_style="stripe",
    ),
}


def _rect_polygon(left: float, top: float, right: float, bottom: float) -> list[list[float]]:
    return [
        [round(left, 6), round(top, 6)],
        [round(right, 6), round(top, 6)],
        [round(right, 6), round(bottom, 6)],
        [round(left, 6), round(bottom, 6)],
    ]


# Exact normalized safe zones anchored on 1080x1920 vertical canvas and aspect defaults.
SAFE_ZONE_PROFILES: dict[str, dict[str, Any]] = {
    "auto": {
        "id": "auto",
        "label": "Auto (Match Aspect)",
        "enabled": True,
        "description": "Automatically selects All Posts (9:16), Landscape (16:9), or Square (1:1).",
    },
    "all_posts": {
        "id": "all_posts",
        "label": "All Posts (9:16)",
        "enabled": True,
        "left": 40.0 / 1080.0,
        "right": 920.0 / 1080.0,
        "top": 252.0 / 1920.0,
        "bottom": 1470.0 / 1920.0,
        "polygon": _rect_polygon(40.0 / 1080.0, 252.0 / 1920.0, 920.0 / 1080.0, 1470.0 / 1920.0),
    },
    "all_strict": {
        "id": "all_strict",
        "label": "All Strict (9:16)",
        "enabled": True,
        "left": 120.0 / 1080.0,
        "right": 780.0 / 1080.0,
        "top": 288.0 / 1920.0,
        "bottom": 1248.0 / 1920.0,
        "polygon": _rect_polygon(120.0 / 1080.0, 288.0 / 1920.0, 780.0 / 1080.0, 1248.0 / 1920.0),
    },
    "tiktok": {
        "id": "tiktok",
        "label": "TikTok",
        "enabled": True,
        "left": 120.0 / 1080.0,
        "right": (1080.0 - 120.0) / 1080.0,
        "top": 240.0 / 1920.0,
        "bottom": (1920.0 - 660.0) / 1920.0,
        "step_y": 840.0 / 1920.0,
        "right_lower": (1080.0 - 300.0) / 1080.0,
        "polygon": [
            [round(120.0 / 1080.0, 6), round(240.0 / 1920.0, 6)],
            [round(960.0 / 1080.0, 6), round(240.0 / 1920.0, 6)],
            [round(960.0 / 1080.0, 6), round(840.0 / 1920.0, 6)],
            [round(780.0 / 1080.0, 6), round(840.0 / 1920.0, 6)],
            [round(780.0 / 1080.0, 6), round(1260.0 / 1920.0, 6)],
            [round(120.0 / 1080.0, 6), round(1260.0 / 1920.0, 6)],
        ],
    },
    "reels": {
        "id": "reels",
        "label": "Instagram Reels",
        "enabled": True,
        "left": 65.0 / 1080.0,
        "right": (1080.0 - 65.0) / 1080.0,
        "top": 269.0 / 1920.0,
        "bottom": (1920.0 - 672.0) / 1920.0,
        "polygon": _rect_polygon(65.0 / 1080.0, 269.0 / 1920.0, 1015.0 / 1080.0, 1248.0 / 1920.0),
    },
    "shorts": {
        "id": "shorts",
        "label": "YouTube Shorts",
        "enabled": True,
        "left": 48.0 / 1080.0,
        "right": (1080.0 - 192.0) / 1080.0,
        "top": 288.0 / 1920.0,
        "bottom": (1920.0 - 672.0) / 1920.0,
        "polygon": _rect_polygon(48.0 / 1080.0, 288.0 / 1920.0, 888.0 / 1080.0, 1248.0 / 1920.0),
    },
    "landscape_16_9": {
        "id": "landscape_16_9",
        "label": "Landscape (16:9)",
        "enabled": True,
        "left": 0.05,
        "right": 0.95,
        "top": 0.05,
        "bottom": 0.88,
        "polygon": _rect_polygon(0.05, 0.05, 0.95, 0.88),
    },
    "square_1_1": {
        "id": "square_1_1",
        "label": "Square (1:1)",
        "enabled": True,
        "left": 0.06,
        "right": 0.94,
        "top": 0.06,
        "bottom": 0.86,
        "polygon": _rect_polygon(0.06, 0.06, 0.94, 0.86),
    },
    "off": {
        "id": "off",
        "label": "Off",
        "enabled": False,
    },
}


def resolve_safe_zone(profile: str, width: int, height: int) -> dict[str, Any]:
    """Resolve a safe-zone profile for a frame size (width, height)."""
    w = max(1, int(width or 1))
    h = max(1, int(height or 1))
    req = str(profile or "auto").strip().lower()
    if req not in SAFE_ZONE_PROFILES:
        req = "auto"

    if req == "off":
        return {
            "profile": "off",
            "resolved_profile": "off",
            "label": "Off",
            "enabled": False,
            "left": 0.0,
            "right": 1.0,
            "top": 0.0,
            "bottom": 1.0,
            "polygon": _rect_polygon(0.0, 0.0, 1.0, 1.0),
            "px": {
                "left": 0,
                "right": w,
                "top": 0,
                "bottom": h,
                "width": w,
                "height": h,
                "polygon": [[0, 0], [w, 0], [w, h], [0, h]],
            },
        }

    if req == "auto":
        if h > w:
            resolved_id = "all_posts"
        elif w > h:
            resolved_id = "landscape_16_9"
        else:
            resolved_id = "square_1_1"
    else:
        resolved_id = req

    spec = SAFE_ZONE_PROFILES[resolved_id]
    left = float(spec["left"])
    right = float(spec["right"])
    top = float(spec["top"])
    bottom = float(spec["bottom"])
    polygon = [list(pt) for pt in spec["polygon"]]

    px_left = int(round(left * w))
    px_right = int(round(right * w))
    px_top = int(round(top * h))
    px_bottom = int(round(bottom * h))
    out: dict[str, Any] = {
        "profile": req,
        "resolved_profile": resolved_id,
        "label": str(spec["label"]),
        "enabled": True,
        "left": round(left, 6),
        "right": round(right, 6),
        "top": round(top, 6),
        "bottom": round(bottom, 6),
        "polygon": polygon,
        "px": {
            "left": px_left,
            "right": px_right,
            "top": px_top,
            "bottom": px_bottom,
            "width": max(0, px_right - px_left),
            "height": max(0, px_bottom - px_top),
            "polygon": [[int(round(px * w)), int(round(py * h))] for px, py in polygon],
        },
    }
    if "step_y" in spec:
        out["step_y"] = round(float(spec["step_y"]), 6)
        out["right_lower"] = round(float(spec["right_lower"]), 6)
    return out


def get_captions_catalog() -> dict[str, Any]:
    """Return JSON-serializable catalog for GET /api/captions/catalog."""
    fonts_out: list[dict[str, Any]] = []
    for fid, info in CAPTION_FONTS.items():
        fonts_out.append(
            {
                "id": fid,
                "label": info["label"],
                "css_stack": info["css_stack"],
            }
        )
    safe_zones_out: list[dict[str, Any]] = []
    for sid, info in SAFE_ZONE_PROFILES.items():
        entry: dict[str, Any] = {
            "id": sid,
            "label": info["label"],
            "enabled": bool(info["enabled"]),
        }
        for key in ("description", "left", "right", "top", "bottom", "step_y", "right_lower", "polygon"):
            if key in info:
                entry[key] = info[key]
        safe_zones_out.append(entry)

    return {
        "presets": [dict(p) for p in CAPTION_PRESETS.values()],
        "fonts": fonts_out,
        "safe_zones": safe_zones_out,
    }


# ---------------------------------------------------------------------------
# Font & Emoji Loading
# ---------------------------------------------------------------------------

_CAPTION_FONT_CACHE: dict[tuple[str, int, bool], Any] = {}
_EMOJI_FONT_CACHE: dict[int, tuple[Any, bool, int]] = {}  # px -> (font, is_bitmap_strike, loaded_px)
_EMOJI_INFO_CHECKED = False
_EMOJI_PATH: Optional[str] = None
_EMOJI_IS_BITMAP = False
_EMOJI_STRIKE_PX = 109


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _parse_hex_rgb(hex_color: str, fallback: tuple[int, int, int] = (255, 255, 255)) -> tuple[int, int, int]:
    raw = str(hex_color or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        return fallback
    try:
        return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))
    except ValueError:
        return fallback


def _font_candidates(font_family: str, bold: bool = True) -> list[str]:
    key = str(font_family or "system").strip().lower()
    spec = CAPTION_FONTS.get(key) or CAPTION_FONTS["system"]
    if sys.platform == "darwin":
        primary = list(spec.get("macos", []))
        rest = list(spec.get("linux", [])) + list(spec.get("windows", []))
    elif sys.platform.startswith("linux"):
        primary = list(spec.get("linux", []))
        rest = list(spec.get("windows", [])) + list(spec.get("macos", []))
    else:
        win_key = "windows" if bold else "windows_regular"
        primary = list(spec.get(win_key, spec.get("windows", [])))
        rest = list(spec.get("macos", [])) + list(spec.get("linux", []))

    seen: set[str] = set()
    out: list[str] = []
    for cand in primary + rest + [
        "segoeuib.ttf",
        "arialbd.ttf",
        "segoeui.ttf",
        "arial.ttf",
        "DejaVuSans-Bold.ttf",
        "LiberationSans-Bold.ttf",
    ]:
        if cand and cand not in seen:
            seen.add(cand)
            out.append(cand)
    return out


def load_caption_font(font_family: str, size_px: int, bold: bool = True) -> Any:
    """Load an OS caption font with caching and cross-platform fallbacks."""
    key_family = str(font_family or "system").strip().lower()
    if key_family not in CAPTION_FONTS:
        key_family = "system"
    px = max(8, int(round(size_px)))
    cache_key = (key_family, px, bool(bold))
    cached = _CAPTION_FONT_CACHE.get(cache_key)
    if cached is not None:
        return cached

    font: Any = None
    for cand in _font_candidates(key_family, bold=bold):
        try:
            font = ImageFont.truetype(cand, px)
            break
        except Exception:
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=px)
        except TypeError:
            font = ImageFont.load_default()
    _CAPTION_FONT_CACHE[cache_key] = font
    return font


def _detect_emoji_font_spec() -> tuple[Optional[str], bool, int]:
    """Return (font_candidate, is_bitmap_strike, native_strike_px)."""
    global _EMOJI_INFO_CHECKED, _EMOJI_PATH, _EMOJI_IS_BITMAP, _EMOJI_STRIKE_PX
    if _EMOJI_INFO_CHECKED:
        return (_EMOJI_PATH, _EMOJI_IS_BITMAP, _EMOJI_STRIKE_PX)

    if sys.platform == "darwin":
        candidates = [
            ("/System/Library/Fonts/Apple Color Emoji.ttc", True, 160),
            ("seguiemj.ttf", False, 0),
            ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", True, 109),
        ]
    elif sys.platform.startswith("linux"):
        candidates = [
            ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", True, 109),
            ("/usr/share/fonts/noto/NotoColorEmoji.ttf", True, 109),
            ("/usr/share/fonts/truetype/ancient-scripts/Symbola_hint.ttf", False, 0),
            ("seguiemj.ttf", False, 0),
        ]
    else:
        candidates = [
            ("seguiemj.ttf", False, 0),
            ("C:\\Windows\\Fonts\\seguiemj.ttf", False, 0),
            ("/System/Library/Fonts/Apple Color Emoji.ttc", True, 160),
            ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", True, 109),
        ]

    for cand, is_bitmap, default_strike in candidates:
        if not is_bitmap:
            try:
                ImageFont.truetype(cand, 32)
                _EMOJI_PATH = cand
                _EMOJI_IS_BITMAP = False
                _EMOJI_STRIKE_PX = 0
                break
            except Exception:
                continue
        else:
            if not Path(cand).is_file():
                continue
            strike_tries = [default_strike, 160, 137, 128, 109, 96, 64, 48, 32, 20]
            found_strike = 0
            for st in strike_tries:
                if st <= 0:
                    continue
                try:
                    ImageFont.truetype(cand, st)
                    found_strike = st
                    break
                except Exception:
                    continue
            if found_strike > 0:
                _EMOJI_PATH = cand
                _EMOJI_IS_BITMAP = True
                _EMOJI_STRIKE_PX = found_strike
                break

    _EMOJI_INFO_CHECKED = True
    return (_EMOJI_PATH, _EMOJI_IS_BITMAP, _EMOJI_STRIKE_PX)


def load_emoji_font(size_px: int) -> Any:
    """Load the OS colour emoji font for size_px (vector on Windows, strike fallback on macOS/Linux)."""
    px = max(8, int(round(size_px)))
    cached = _EMOJI_FONT_CACHE.get(px)
    if cached is not None:
        return cached[0]

    cand, is_bitmap, strike_px = _detect_emoji_font_spec()
    font: Any = None
    loaded_px = px
    if cand is not None:
        if is_bitmap:
            for st in (px, strike_px, 160, 137, 128, 109, 96, 64, 48, 32):
                if st <= 0:
                    continue
                try:
                    font = ImageFont.truetype(cand, st)
                    loaded_px = st
                    break
                except Exception:
                    continue
        else:
            try:
                font = ImageFont.truetype(cand, px)
                loaded_px = px
            except Exception:
                font = None

    if font is None:
        return None
    _EMOJI_FONT_CACHE[px] = (font, is_bitmap, loaded_px)
    return font


def _get_emoji_font_meta(size_px: int) -> tuple[Any, bool, int]:
    px = max(8, int(round(size_px)))
    cached = _EMOJI_FONT_CACHE.get(px)
    if cached is not None:
        return cached
    font = load_emoji_font(px)
    if font is None:
        return (None, False, px)
    return _EMOJI_FONT_CACHE[px]


# ---------------------------------------------------------------------------
# Emoji Run Splitting & Rich Mixed Text/Emoji Rendering
# ---------------------------------------------------------------------------

def _is_regional_indicator(cp: int) -> bool:
    return 0x1F1E6 <= cp <= 0x1F1FF


def _is_skin_tone(cp: int) -> bool:
    return 0x1F3FB <= cp <= 0x1F3FF


def _is_emoji_base(cp: int) -> bool:
    if 0x1F300 <= cp <= 0x1FAFF:
        return True
    if 0x2600 <= cp <= 0x27BF:
        return True
    if 0x2300 <= cp <= 0x23FF:
        return True
    if cp in (0x2B50, 0x2B55, 0x203C, 0x2049, 0x2122, 0x2139):
        return True
    return False


def _is_keycap_base(ch: str) -> bool:
    return ch in "0123456789#*"


def split_text_emoji_runs(text: str) -> list[tuple[str, bool]]:
    """Split text into contiguous (substring, is_emoji) runs."""
    s = str(text or "")
    if not s:
        return []

    runs: list[tuple[str, bool]] = []
    buf: list[str] = []
    buf_is_emoji: Optional[bool] = None

    def _emit(chunk: str, is_em: bool) -> None:
        nonlocal buf_is_emoji
        if not chunk:
            return
        if buf_is_emoji == is_em:
            buf.append(chunk)
        else:
            if buf and buf_is_emoji is not None:
                runs.append(("".join(buf), buf_is_emoji))
            buf.clear()
            buf.append(chunk)
            buf_is_emoji = is_em

    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        cp = ord(ch)

        # 1) Keycap sequence: [0-9#*]\uFE0F?\u20E3
        if _is_keycap_base(ch):
            if i + 1 < n and ord(s[i + 1]) == 0x20E3:
                _emit(s[i : i + 2], True)
                i += 2
                continue
            if i + 2 < n and ord(s[i + 1]) == 0xFE0F and ord(s[i + 2]) == 0x20E3:
                _emit(s[i : i + 3], True)
                i += 3
                continue

        # 2) Regional indicator flag pair
        if _is_regional_indicator(cp):
            if i + 1 < n and _is_regional_indicator(ord(s[i + 1])):
                _emit(s[i : i + 2], True)
                i += 2
                continue
            _emit(ch, True)
            i += 1
            continue

        # 3) Standard emoji cluster (base + optional VS16/skin tone + ZWJ chains)
        if _is_emoji_base(cp):
            j = i + 1
            while j < n:
                ncp = ord(s[j])
                if ncp == 0xFE0F or ncp == 0xFE0E or _is_skin_tone(ncp):
                    j += 1
                elif ncp == 0x200D and j + 1 < n:
                    j += 2  # consume ZWJ + joined base character
                else:
                    break
            _emit(s[i:j], True)
            i = j
            continue

        # 4) Stray variation selector / ZWJ attached to previous emoji run
        if cp == 0xFE0F or cp == 0x200D:
            if buf_is_emoji is True:
                _emit(ch, True)
            # drop orphan variation selector on plain text
            i += 1
            continue

        _emit(ch, False)
        i += 1

    if buf and buf_is_emoji is not None:
        runs.append(("".join(buf), buf_is_emoji))
    return runs


def _prepare_emoji_text_for_font(emoji_text: str, is_bitmap: bool) -> str:
    # Without HarfBuzz/raqm, Pillow measures U+FE0F as a full blank glyph width and draws
    # U+200D (ZWJ) as a visible placeholder mark on seguiemj.ttf. Stripping both when raqm
    # is unavailable removes the huge gap on ❤️/✨️ and the stray ZWJ mark on 👨‍💻.
    if not is_bitmap and not _HAS_RAQM:
        return emoji_text.replace("\ufe0f", "").replace("\u200d", "")
    return emoji_text


def _infer_font_px(font: Any, emoji_px: Optional[int] = None) -> int:
    if emoji_px is not None and emoji_px > 0:
        return max(8, int(round(emoji_px)))
    size = getattr(font, "size", None)
    if isinstance(size, (int, float)) and size > 0:
        return max(8, int(round(float(size))))
    return 32


def _line_vertical_metrics(draw: ImageDraw.ImageDraw, font: Any, px: int) -> tuple[int, int]:
    """Return (top_offset, line_height) for clean text/emoji vertical alignment."""
    try:
        box = draw.textbbox((0, 0), "Ag", font=font)
        top_off = int(box[1])
        line_h = max(px, int(box[3] - box[1]))
        return (top_off, line_h)
    except Exception:
        return (0, px)


def _render_emoji_run_rgba(emoji_text: str, target_px: int) -> tuple[Optional[Image.Image], int]:
    """Render an emoji run onto a tight RGBA image scaled to target_px height."""
    efont, is_bitmap, loaded_px = _get_emoji_font_meta(target_px)
    if efont is None:
        return (None, 0)

    clean = _prepare_emoji_text_for_font(emoji_text, is_bitmap=is_bitmap)
    if not clean:
        return (None, 0)

    scale = 1.0 if (not is_bitmap or loaded_px <= 0) else (target_px / float(loaded_px))
    render_px = loaded_px if is_bitmap else target_px
    pad = max(6, int(round(render_px * 0.25)))
    probe = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(probe)
    try:
        bb = pdraw.textbbox((0, 0), clean, font=efont)
    except Exception:
        return (None, 0)

    adv_w = max(render_px // 2, int(math.ceil(bb[2] - min(0, bb[0]))))
    raw_h = max(render_px, int(math.ceil(bb[3] - min(0, bb[1]))))
    scratch_w = max(16, adv_w + pad * 2)
    scratch_h = max(16, raw_h + pad * 2)
    scratch = Image.new("RGBA", (scratch_w, scratch_h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(scratch)
    draw_x = pad - min(0, int(bb[0]))
    draw_y = pad - min(0, int(bb[1]))
    try:
        # NEVER pass stroke_width > 0 with embedded_color=True!
        sdraw.text((draw_x, draw_y), clean, font=efont, embedded_color=True)
    except TypeError:
        sdraw.text((draw_x, draw_y), clean, font=efont, fill=(255, 255, 255, 255))
    except Exception:
        return (None, 0)

    ink = scratch.getbbox()
    if ink is None:
        return (None, max(1, int(round(adv_w * scale))))

    cropped = scratch.crop(ink)
    if is_bitmap and abs(scale - 1.0) > 0.02:
        nw = max(1, int(round(cropped.width * scale)))
        nh = max(1, int(round(cropped.height * scale)))
        cropped = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    elif cropped.height > int(round(target_px * 1.18)):
        ratio = (target_px * 1.06) / float(cropped.height)
        nw = max(1, int(round(cropped.width * ratio)))
        nh = max(1, int(round(cropped.height * ratio)))
        cropped = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

    final_adv = max(cropped.width, int(round(adv_w * scale)))
    return (cropped, final_adv)


def _measure_emoji_advance(draw: ImageDraw.ImageDraw, emoji_text: str, target_px: int) -> int:
    efont, is_bitmap, loaded_px = _get_emoji_font_meta(target_px)
    if efont is None:
        return 0
    clean = _prepare_emoji_text_for_font(emoji_text, is_bitmap=is_bitmap)
    if not clean:
        return 0
    scale = 1.0 if (not is_bitmap or loaded_px <= 0) else (target_px / float(loaded_px))
    try:
        bb = draw.textbbox((0, 0), clean, font=efont)
        raw_w = max(0, bb[2] - min(0, bb[0]))
        return max(1, int(round(raw_w * scale)))
    except Exception:
        return target_px


def measure_rich_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: Any,
    emoji_px: Optional[int] = None,
) -> tuple[int, int]:
    """Measure (width, height) of mixed plain text and full-colour emoji runs."""
    px = _infer_font_px(font, emoji_px)
    em_px = max(8, int(round(emoji_px if emoji_px is not None else px * 0.98)))
    _, base_h = _line_vertical_metrics(draw, font, px)
    s = str(text or "")
    if not s:
        return (0, base_h)

    total_w = 0
    has_emoji = False
    for chunk, is_em in split_text_emoji_runs(s):
        if is_em:
            em_adv = _measure_emoji_advance(draw, chunk, em_px)
            if em_adv > 0:
                total_w += em_adv
                has_emoji = True
                continue
        try:
            bb = draw.textbbox((0, 0), chunk, font=font)
            total_w += max(0, int(round(bb[2] - min(0, bb[0]))))
        except Exception:
            total_w += len(chunk) * max(1, px // 2)

    out_h = max(base_h, em_px) if has_emoji else base_h
    return (total_w, out_h)


def draw_rich_text(
    canvas: Image.Image,
    x: float,
    y: float,
    text: str,
    font: Any,
    fill_rgba: tuple[int, int, int, int],
    stroke_width: int = 0,
    stroke_fill: Optional[tuple[int, int, int, int]] = None,
    emoji_px: Optional[int] = None,
) -> int:
    """Draw mixed text + full-colour emoji runs onto canvas at (x, y) top-left.

    Text runs use fill_rgba + optional stroke_width/stroke_fill.
    Emoji runs are rendered in full colour with embedded_color=True and NEVER stroked.
    Returns total horizontal advance width drawn in pixels.
    """
    s = str(text or "")
    if not s:
        return 0

    draw = ImageDraw.Draw(canvas)
    px = _infer_font_px(font, emoji_px)
    em_px = max(8, int(round(emoji_px if emoji_px is not None else px * 0.98)))
    top_off, line_h = _line_vertical_metrics(draw, font, px)
    sw = max(0, int(round(stroke_width)))
    sf = stroke_fill if (sw > 0 and stroke_fill is not None) else None
    cur_x = float(x)
    text_draw_y = float(y) - top_off
    line_center_y = float(y) + line_h * 0.5

    for chunk, is_em in split_text_emoji_runs(s):
        if is_em:
            em_img, em_adv = _render_emoji_run_rgba(chunk, em_px)
            if em_img is not None:
                paste_x = int(round(cur_x + max(0, (em_adv - em_img.width) * 0.5)))
                paste_y = int(round(line_center_y - em_img.height * 0.5))
                if fill_rgba[3] < 255:
                    er, eg, eb, ea = em_img.split()
                    af = fill_rgba[3] / 255.0
                    ea = ea.point(lambda p: int(round(p * af)))
                    em_img = Image.merge("RGBA", (er, eg, eb, ea))
                _safe_alpha_composite(canvas, em_img, paste_x, paste_y)
                cur_x += em_adv
                continue

        # Plain text run
        kwargs: dict[str, Any] = {"font": font, "fill": fill_rgba}
        if sw > 0 and sf is not None:
            kwargs["stroke_width"] = sw
            kwargs["stroke_fill"] = sf
        draw.text((cur_x, text_draw_y), chunk, **kwargs)
        try:
            bb = draw.textbbox((0, 0), chunk, font=font)
            cur_x += max(0, int(round(bb[2] - min(0, bb[0]))))
        except Exception:
            cur_x += len(chunk) * max(1, px // 2)

    return int(round(cur_x - float(x)))


def _safe_alpha_composite(dst: Image.Image, src: Image.Image, x: int, y: int) -> None:
    dw, dh = dst.size
    sw, sh = src.size
    sx0 = max(0, -x)
    sy0 = max(0, -y)
    sx1 = min(sw, dw - x)
    sy1 = min(sh, dh - y)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    if sx0 == 0 and sy0 == 0 and sx1 == sw and sy1 == sh:
        dst.alpha_composite(src, (x, y))
    else:
        dst.alpha_composite(src.crop((sx0, sy0, sx1, sy1)), (max(0, x), max(0, y)))


def _draw_rich_text_mask_only(
    canvas: Image.Image,
    x: float,
    y: float,
    text: str,
    font: Any,
    mask_rgba: tuple[int, int, int, int],
    extra_pad: int = 0,
    emoji_px: Optional[int] = None,
) -> None:
    """Draw plain text runs in solid mask_rgba (for soft shadow/glow halo without tinting emojis)."""
    s = str(text or "")
    if not s:
        return
    draw = ImageDraw.Draw(canvas)
    px = _infer_font_px(font, emoji_px)
    em_px = max(8, int(round(emoji_px if emoji_px is not None else px * 0.98)))
    top_off, _ = _line_vertical_metrics(draw, font, px)
    cur_x = float(x)
    text_draw_y = float(y) - top_off
    for chunk, is_em in split_text_emoji_runs(s):
        if is_em:
            em_adv = _measure_emoji_advance(draw, chunk, em_px)
            if em_adv > 0:
                cur_x += em_adv
                continue
        kwargs: dict[str, Any] = {"font": font, "fill": mask_rgba}
        if extra_pad > 0:
            kwargs["stroke_width"] = extra_pad
            kwargs["stroke_fill"] = mask_rgba
        draw.text((cur_x, text_draw_y), chunk, **kwargs)
        try:
            bb = draw.textbbox((0, 0), chunk, font=font)
            cur_x += max(0, int(round(bb[2] - min(0, bb[0]))))
        except Exception:
            cur_x += len(chunk) * max(1, px // 2)


# ---------------------------------------------------------------------------
# Caption Cue Building & Active Lookup
# ---------------------------------------------------------------------------

def _word_field(w: Any, key: str, default: Any = None) -> Any:
    if isinstance(w, dict):
        return w.get(key, default)
    return getattr(w, key, default)


def _normalize_word_dict(w: Any) -> dict[str, Any]:
    if isinstance(w, dict):
        return dict(w)
    return {
        "id": int(getattr(w, "id", 0)),
        "text": str(getattr(w, "text", "")),
        "start": float(getattr(w, "start", 0.0)),
        "end": float(getattr(w, "end", 0.0)),
    }


def build_caption_cues(
    words: list[Any],
    mode: str = "phrases",
    max_words: int = 5,
) -> list[dict[str, Any]]:
    """Group retimed kept words into caption cues.

    - mode="one_word": 1 word per cue.
    - mode="phrases": up to max_words words per cue, breaking on gap > 0.75s or .?!.
    """
    if not words:
        return []

    eff_mode = str(mode or "phrases").strip().lower()
    if eff_mode not in VALID_CAPTION_MODES:
        eff_mode = "phrases"

    norm_words = [_normalize_word_dict(w) for w in words]

    if eff_mode == "one_word":
        return [
            {
                "start": float(w["start"]),
                "end": float(w["end"]),
                "words": [w],
            }
            for w in norm_words
        ]

    limit = max(1, min(20, int(max_words or 5)))
    cues: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []
    for w in norm_words:
        if cur:
            gap = float(w["start"]) - float(cur[-1]["end"])
            prev_txt = str(cur[-1].get("text", "")).strip().rstrip('"\')]}')
            end_punct = prev_txt.endswith((".", "?", "!"))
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


def find_active_caption_cue(
    cues: list[dict[str, Any]],
    t_edited: float,
) -> tuple[Optional[int], Optional[int], float]:
    """Return (cue_idx, active_word_idx, word_progress_0_to_1) at t_edited."""
    t = float(t_edited)
    for ci, cue in enumerate(cues):
        if float(cue["start"]) - 0.04 <= t <= float(cue["end"]) + 0.14:
            words = cue["words"]
            if not words:
                return (None, None, 0.0)
            active_wi = len(words) - 1
            for wi, w in enumerate(words):
                if t <= float(w["end"]) + 0.03:
                    active_wi = wi
                    break
            w_start = float(words[active_wi]["start"])
            progress = _clamp((t - w_start) / 0.18, 0.0, 1.0)
            return (ci, active_wi, progress)
        if float(cue["start"]) > t + 0.2:
            break
    return (None, None, 0.0)


# ---------------------------------------------------------------------------
# Caption Overlay Rendering
# ---------------------------------------------------------------------------

def _cfg_get(cb_cfg: Any, key: str, default: Any) -> Any:
    if isinstance(cb_cfg, dict):
        val = cb_cfg.get(key, default)
    else:
        val = getattr(cb_cfg, key, default)
    return default if val is None else val


def _apply_motion_params(motion: str, progress: float, res_scale: float) -> tuple[float, float, float, float]:
    """Return (scale, alpha_mult, dy_px, blur_radius_px) for motion & word_progress [0, 1]."""
    m = str(motion or "none").strip().lower()
    p = _clamp(progress, 0.0, 1.0)
    if m == "none" or p >= 0.999:
        return (1.0, 1.0, 0.0, 0.0)

    e = 1.0 - (1.0 - p) ** 3
    if m == "fade":
        return (1.0, 0.15 + 0.85 * e, 0.0, 0.0)
    if m == "slide_up":
        return (1.0, 0.25 + 0.75 * e, (1.0 - e) * 26.0 * res_scale, 0.0)
    if m == "pop":
        if p < 0.62:
            u = p / 0.62
            ue = 1.0 - (1.0 - u) ** 2
            scale = 0.78 + 0.34 * ue
        else:
            u = (p - 0.62) / 0.38
            scale = 1.12 - 0.12 * u
        return (scale, 0.40 + 0.60 * min(1.0, p / 0.35), 0.0, 0.0)
    if m == "zoom_in":
        return (0.70 + 0.30 * e, 0.30 + 0.70 * e, 0.0, 0.0)
    if m == "blur_rise":
        return (1.0, 0.30 + 0.70 * e, (1.0 - e) * 22.0 * res_scale, (1.0 - e) * 8.0 * res_scale)
    if m == "blur_grow":
        return (0.82 + 0.18 * e, 0.35 + 0.65 * e, 0.0, (1.0 - e) * 10.0 * res_scale)
    return (1.0, 1.0, 0.0, 0.0)


def _scale_rgba_alpha(img: Image.Image, alpha_mult: float) -> Image.Image:
    mult = _clamp(alpha_mult, 0.0, 1.0)
    if mult >= 0.999:
        return img
    r, g, b, a = img.split()
    a = a.point(lambda p: int(round(p * mult)))
    return Image.merge("RGBA", (r, g, b, a))


def render_caption_overlay(
    cue: dict[str, Any],
    active_word_idx: int,
    word_progress: float,
    cb_cfg: Any,
    out_w: int,
    out_h: int,
) -> tuple[Image.Image, int, int]:
    """Render a styled kinetic caption cue overlay and return (rgba_image, cx, cy)."""
    w_out = max(16, int(out_w))
    h_out = max(16, int(out_h))
    res_scale = h_out / 720.0

    font_family = str(_cfg_get(cb_cfg, "font_family", "impact") or "impact").strip().lower()
    raw_font_size = float(_cfg_get(cb_cfg, "font_size", 48) or 48)
    font_size = max(12, int(round(raw_font_size * res_scale)))
    uppercase = bool(_cfg_get(cb_cfg, "uppercase", False))
    text_rgb = _parse_hex_rgb(str(_cfg_get(cb_cfg, "color", "#FFFFFF")), (255, 255, 255))
    highlight_mode = str(_cfg_get(cb_cfg, "highlight_mode", "colour") or "colour").strip().lower()
    if highlight_mode not in VALID_CAPTION_HIGHLIGHT_MODES:
        highlight_mode = "colour"
    active_rgb = _parse_hex_rgb(str(_cfg_get(cb_cfg, "active_color", "#22C55E")), (34, 197, 94))
    active_bg_rgb = _parse_hex_rgb(str(_cfg_get(cb_cfg, "active_bg_color", "#7C3AED")), (124, 58, 237))
    motion = str(_cfg_get(cb_cfg, "motion", "pop") or "pop").strip().lower()
    if motion not in VALID_CAPTION_MOTIONS:
        motion = "pop"
    x_pos = _clamp(float(_cfg_get(cb_cfg, "x_pos", 0.50)), 0.05, 0.95)
    y_pos = _clamp(float(_cfg_get(cb_cfg, "y_pos", 0.80)), 0.05, 0.98)

    outline_w = max(0, int(round(float(_cfg_get(cb_cfg, "outline_width", 0.0)) * res_scale)))
    outline_rgb = _parse_hex_rgb(str(_cfg_get(cb_cfg, "outline_color", "#000000")), (0, 0, 0))
    glow_strength = max(0.0, float(_cfg_get(cb_cfg, "glow_strength", 0.0)))
    glow_rgb = _parse_hex_rgb(str(_cfg_get(cb_cfg, "glow_color", "#38BDF8")), (56, 189, 248))
    shadow_strength = max(0.0, float(_cfg_get(cb_cfg, "shadow_strength", 0.0)))

    bg_enabled = bool(_cfg_get(cb_cfg, "bg_enabled", False))
    bg_rgb = _parse_hex_rgb(str(_cfg_get(cb_cfg, "bg_color", "#111118")), (17, 17, 24))
    bg_opacity = _clamp(float(_cfg_get(cb_cfg, "bg_opacity", 0.72)), 0.0, 1.0)
    bg_style = str(_cfg_get(cb_cfg, "bg_style", "pill") or "pill").strip().lower()
    if bg_style not in VALID_CAPTION_BG_STYLES:
        bg_style = "pill"

    line_spacing = _clamp(float(_cfg_get(cb_cfg, "line_spacing", 1.22)), 0.8, 2.2)
    opacity = _clamp(float(_cfg_get(cb_cfg, "opacity", 1.0)), 0.0, 1.0)
    rotation = _clamp(float(_cfg_get(cb_cfg, "rotation", 0.0)), -45.0, 45.0)

    font = load_caption_font(font_family, font_size, bold=True)
    em_px = max(10, int(round(font_size * 0.96)))

    words = cue.get("words") or []
    tokens = [
        (str(w.get("text", "")).strip().upper() if uppercase else str(w.get("text", "")).strip())
        for w in words
    ]
    if not tokens:
        return (Image.new("RGBA", (2, 2), (0, 0, 0, 0)), int(round(x_pos * w_out)), int(round(y_pos * h_out)))

    probe = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(probe)
    space_w = max(6, int(round(pdraw.textbbox((0, 0), " ", font=font)[2] * 1.1)))
    if highlight_mode == "pill":
        pill_pad_x = max(6, int(round(font_size * 0.22)))
        pill_pad_y = max(3, int(round(font_size * 0.10)))
    else:
        pill_pad_x = 0
        pill_pad_y = 0

    tok_sizes = [measure_rich_text(pdraw, tok or " ", font, emoji_px=em_px) for tok in tokens]
    token_widths = [sz[0] for sz in tok_sizes]
    _, base_line_h = _line_vertical_metrics(pdraw, font, font_size)
    max_tok_h = max((sz[1] for sz in tok_sizes), default=base_line_h)
    line_h = max(base_line_h, max_tok_h)
    line_step = max(line_h + 2, int(round(line_h * line_spacing)))

    max_line_w = max(80, int(w_out * 0.88))
    lines: list[list[int]] = []
    cur_line: list[int] = []
    cur_w = 0
    for idx, tw in enumerate(token_widths):
        extra_pill = (pill_pad_x * 2) if (highlight_mode == "pill") else 0
        eff_tw = tw + extra_pill
        add_w = eff_tw if not cur_line else (space_w + eff_tw)
        if cur_line and cur_w + add_w > max_line_w:
            lines.append(cur_line)
            cur_line = [idx]
            cur_w = eff_tw
        else:
            cur_line.append(idx)
            cur_w += add_w
    if cur_line:
        lines.append(cur_line)

    def _tok_slot_w(idx: int) -> int:
        return token_widths[idx] + (pill_pad_x * 2 if highlight_mode == "pill" and idx == active_word_idx else 0)

    line_widths = [
        sum(_tok_slot_w(i) for i in ln) + space_w * max(0, len(ln) - 1)
        for ln in lines
    ]
    block_w = max(line_widths) if line_widths else font_size
    block_h = line_h + max(0, len(lines) - 1) * line_step

    pad_x = max(14, int(round(font_size * 0.48)))
    pad_y = max(8, int(round(font_size * 0.26)))
    slant_skew = int(round((block_h + pad_y * 2) * 0.20)) if (bg_enabled and bg_style == "slant") else 0

    glow_radius = glow_strength * res_scale * 0.55 if glow_strength > 0.05 else 0.0
    shadow_blur = shadow_strength * res_scale * 0.48 if shadow_strength > 0.05 else 0.0
    shadow_off_x = int(round(shadow_strength * res_scale * 0.35)) if shadow_strength > 0.05 else 0
    shadow_off_y = int(round(shadow_strength * res_scale * 0.48)) if shadow_strength > 0.05 else 0

    m_scale, m_alpha, m_dy, m_blur = _apply_motion_params(motion, word_progress, res_scale)

    effect_pad = int(
        math.ceil(
            max(
                outline_w + 4,
                glow_radius * 2.4 + outline_w + 4,
                shadow_blur * 2.2 + max(abs(shadow_off_x), abs(shadow_off_y)) + 4,
                m_blur * 2.4 + 4,
                pill_pad_y + 4,
            )
        )
    )

    is_ribbon = bg_enabled and bg_opacity > 0.01 and bg_style == "ribbon"
    if is_ribbon:
        canvas_w = w_out
        box_h = block_h + pad_y * 2
        canvas_h = max(24, box_h + effect_pad * 2)
        cx_out = w_out // 2
        text_center_x = int(round(_clamp(x_pos, 0.08, 0.92) * w_out))
    else:
        box_w = min(w_out - 8 + effect_pad * 2, block_w + pad_x * 2 + slant_skew * 2)
        box_h = block_h + pad_y * 2
        canvas_w = max(24, box_w + effect_pad * 2)
        canvas_h = max(24, box_h + effect_pad * 2)
        cx_out = int(round(x_pos * w_out))
        text_center_x = canvas_w // 2

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    box_top = effect_pad
    box_bottom = canvas_h - effect_pad - 1

    # 1) Background shape
    if bg_enabled and bg_opacity > 0.01:
        bg_rgba = (*bg_rgb, int(round(bg_opacity * 255)))
        if bg_style == "ribbon":
            draw.rectangle([0, box_top, canvas_w - 1, box_bottom], fill=bg_rgba)
        elif bg_style == "stripe":
            left_b = effect_pad
            right_b = canvas_w - effect_pad - 1
            draw.rectangle([left_b, box_top, right_b, box_bottom], fill=bg_rgba)
        elif bg_style == "slant":
            left_b = effect_pad
            right_b = canvas_w - effect_pad - 1
            pts = [
                (left_b + slant_skew, box_top),
                (right_b, box_top),
                (right_b - slant_skew, box_bottom),
                (left_b, box_bottom),
            ]
            draw.polygon(pts, fill=bg_rgba)
        else:  # pill
            left_b = effect_pad
            right_b = canvas_w - effect_pad - 1
            radius = min(max(4, int(round(14 * res_scale))), max(4, (box_bottom - box_top) // 2))
            draw.rounded_rectangle([left_b, box_top, right_b, box_bottom], radius=radius, fill=bg_rgba)

    # Compute token layout positions once
    layout_tokens: list[tuple[int, int, int, int, int]] = []  # (idx, tx, ty, tw, th)
    y_cur = box_top + pad_y
    for ln, lw in zip(lines, line_widths):
        x_cur = text_center_x - lw // 2
        if is_ribbon:
            min_x = pad_x
            max_x = max(min_x, canvas_w - pad_x - lw)
            x_cur = max(min_x, min(max_x, x_cur))
        for idx in ln:
            tw, th = tok_sizes[idx]
            slot_w = _tok_slot_w(idx)
            is_active = idx == active_word_idx
            tx = x_cur + (pill_pad_x if (highlight_mode == "pill" and is_active) else 0)
            layout_tokens.append((idx, tx, y_cur, tw, th))
            x_cur += slot_w + space_w
        y_cur += line_step

    # 2) Active-word highlight pill behind text
    if highlight_mode == "pill":
        pill_r = max(4, int(round(10 * res_scale)))
        for idx, tx, ty, tw, _ in layout_tokens:
            if idx == active_word_idx:
                draw.rounded_rectangle(
                    [tx - pill_pad_x, ty - pill_pad_y, tx + tw + pill_pad_x, ty + line_h + pill_pad_y],
                    radius=pill_r,
                    fill=(*active_bg_rgb, 255),
                )

    # 3) Glow halo (behind outline/fill)
    if glow_radius > 0.25:
        glow_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        glow_pad = max(1, int(round(outline_w * 0.75)))
        for idx, tx, ty, _, _ in layout_tokens:
            g_rgb = active_rgb if (highlight_mode == "colour" and idx == active_word_idx) else glow_rgb
            _draw_rich_text_mask_only(
                glow_layer, tx, ty, tokens[idx], font, (*g_rgb, 255), extra_pad=glow_pad, emoji_px=em_px
            )
        glow_blur = glow_layer.filter(ImageFilter.GaussianBlur(radius=glow_radius))
        # Double-boost glow opacity for crisp neon pop without obscuring glyphs.
        canvas = Image.alpha_composite(canvas, glow_blur)
        canvas = Image.alpha_composite(canvas, glow_blur)

    # 4) Drop shadow (behind outline/fill)
    if shadow_strength > 0.05:
        shadow_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        shadow_alpha = int(round(_clamp(0.55 + shadow_strength * 0.02, 0.35, 0.88) * 255))
        for idx, tx, ty, _, _ in layout_tokens:
            _draw_rich_text_mask_only(
                shadow_layer,
                tx + shadow_off_x,
                ty + shadow_off_y,
                tokens[idx],
                font,
                (0, 0, 0, shadow_alpha),
                extra_pad=max(0, outline_w),
                emoji_px=em_px,
            )
        if shadow_blur > 0.2:
            shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
        canvas = Image.alpha_composite(canvas, shadow_layer)

    # 5) Main text fill + outline + full-colour emoji
    for idx, tx, ty, _, _ in layout_tokens:
        is_active = idx == active_word_idx
        if highlight_mode in ("colour", "pill") and is_active:
            rgb = active_rgb
        else:
            rgb = text_rgb
        draw_rich_text(
            canvas,
            tx,
            ty,
            tokens[idx],
            font,
            (*rgb, 255),
            stroke_width=outline_w,
            stroke_fill=(*outline_rgb, 255) if outline_w > 0 else None,
            emoji_px=em_px,
        )

    # 6) Motion blur
    if m_blur > 0.25:
        canvas = canvas.filter(ImageFilter.GaussianBlur(radius=m_blur))

    # 7) Motion scale (skip stretching full-width ribbon horizontally beyond frame)
    if abs(m_scale - 1.0) > 0.005 and not is_ribbon:
        nw = max(2, int(round(canvas.width * m_scale)))
        nh = max(2, int(round(canvas.height * m_scale)))
        canvas = canvas.resize((nw, nh), Image.Resampling.LANCZOS)

    # 8) Rotation
    if abs(rotation) > 0.05:
        canvas = canvas.rotate(-rotation, resample=Image.Resampling.BICUBIC, expand=True)

    # 9) Opacity
    final_opacity = _clamp(opacity * m_alpha, 0.0, 1.0)
    if final_opacity < 0.999:
        canvas = _scale_rgba_alpha(canvas, final_opacity)

    cy_out = int(round(y_pos * h_out + m_dy))
    return (canvas, cx_out, cy_out)
