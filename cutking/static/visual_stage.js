/* CutKing v3.0 — WYSIWYG Visual Stage Compositor & Interactive Motion Canvas */
(function () {
  "use strict";

  const TRANSITION_CATALOG = [
    { id: "none", label: "None", icon: "—" },
    { id: "fade", label: "Fade", icon: "◐" },
    { id: "dip_black", label: "Dip Black", icon: "■" },
    { id: "dip_white", label: "Dip White", icon: "□" },
    { id: "slide_left", label: "Slide Left", icon: "←" },
    { id: "slide_right", label: "Slide Right", icon: "→" },
    { id: "slide_up", label: "Slide Up", icon: "↑" },
    { id: "slide_down", label: "Slide Down", icon: "↓" },
    { id: "zoom_in", label: "Zoom In", icon: "⊕" },
    { id: "zoom_out", label: "Zoom Out", icon: "⊖" },
    { id: "spin_in", label: "Spin In", icon: "↻" },
    { id: "wipe_left", label: "Wipe Left", icon: "◧" },
    { id: "wipe_right", label: "Wipe Right", icon: "◨" },
    { id: "blur_dissolve", label: "Blur Dissolve", icon: "◌" }
  ];

  const TRANSITION_MAP = Object.create(null);
  for (let i = 0; i < TRANSITION_CATALOG.length; i += 1) {
    TRANSITION_MAP[TRANSITION_CATALOG[i].id] = TRANSITION_CATALOG[i];
  }

  const MOTION_PRESETS = [
    { id: "none", label: "None", desc: "Static position and scale" },
    { id: "ken_burns_in", label: "Ken Burns In", desc: "Slow cinematic zoom in" },
    { id: "ken_burns_pan", label: "Ken Burns Pan", desc: "Subtle drift across frame" },
    { id: "bounce_in", label: "Bounce In", desc: "Playful spring pop entrance" },
    { id: "gentle_float", label: "Gentle Float", desc: "Soft organic hover sway" },
    { id: "pulse", label: "Pulse", desc: "Subtle rhythmic breathing scale" }
  ];

  const EASINGS = ["linear", "ease_in", "ease_out", "ease_in_out", "bounce"];

  const EASING_LABELS = {
    linear: "Linear",
    ease_in: "Ease In",
    ease_out: "Ease Out",
    ease_in_out: "Ease In-Out",
    bounce: "Bounce"
  };

  const EMOJI_FONT_FALLBACK = '"Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji"';

  const CAPTION_FONTS = {
    system: {
      label: "System Sans",
      css: '"Segoe UI", system-ui, -apple-system, Roboto, "Helvetica Neue", Arial, sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    impact: {
      label: "Impact",
      css: 'Impact, "Arial Black", "Segoe UI Black", sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    arial_black: {
      label: "Arial Black",
      css: '"Arial Black", "Segoe UI Black", Impact, sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    segoe_black: {
      label: "Segoe UI Black",
      css: '"Segoe UI Black", "Arial Black", "Segoe UI", sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    bahnschrift: {
      label: "Bahnschrift",
      css: 'Bahnschrift, "DIN Alternate", "Segoe UI", system-ui, sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    trebuchet: {
      label: "Trebuchet MS",
      css: '"Trebuchet MS", "Segoe UI", system-ui, sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    georgia: {
      label: "Georgia",
      css: 'Georgia, "Times New Roman", serif, ' + EMOJI_FONT_FALLBACK
    },
    comic: {
      label: "Comic Sans",
      css: '"Comic Sans MS", "Chalkboard SE", cursive, sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    consolas: {
      label: "Consolas Mono",
      css: 'Consolas, "Cascadia Mono", ui-monospace, "Courier New", monospace, ' + EMOJI_FONT_FALLBACK
    },
    ink_free: {
      label: "Ink Free",
      css: '"Ink Free", "Bradley Hand", "Segoe Print", cursive, sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    script: {
      label: "Script",
      css: '"Segoe Script", "Brush Script MT", "Apple Chancery", cursive, sans-serif, ' + EMOJI_FONT_FALLBACK
    },
    arial: {
      label: "Arial",
      css: 'Arial, "Helvetica Neue", Helvetica, sans-serif, ' + EMOJI_FONT_FALLBACK
    }
  };

  function getCaptionFontStack(fontFamily) {
    const key = String(fontFamily || "system").trim().toLowerCase();
    const entry = CAPTION_FONTS[key];
    return entry ? entry.css : CAPTION_FONTS.system.css;
  }

  // Exact normalized 1080x1920 safe zone geometry mirroring cutking/captions.py
  const SAFE_ZONE_PROFILES = {
    all_posts: {
      id: "all_posts",
      label: "All 3 (Posts)",
      left: 40 / 1080,
      right: 920 / 1080,
      top: 252 / 1920,
      bottom: 1470 / 1920,
      stepY: null,
      rightUpper: 920 / 1080,
      rightLower: 920 / 1080,
      polygon: [
        [40 / 1080, 252 / 1920],
        [920 / 1080, 252 / 1920],
        [920 / 1080, 1470 / 1920],
        [40 / 1080, 1470 / 1920]
      ]
    },
    all_strict: {
      id: "all_strict",
      label: "All 3 (Ad-Safe)",
      left: 120 / 1080,
      right: 780 / 1080,
      top: 288 / 1920,
      bottom: 1248 / 1920,
      stepY: null,
      rightUpper: 780 / 1080,
      rightLower: 780 / 1080,
      polygon: [
        [120 / 1080, 288 / 1920],
        [780 / 1080, 288 / 1920],
        [780 / 1080, 1248 / 1920],
        [120 / 1080, 1248 / 1920]
      ]
    },
    tiktok: {
      id: "tiktok",
      label: "TikTok",
      left: 120 / 1080,
      right: 1 - 300 / 1080,
      top: 240 / 1920,
      bottom: 1 - 660 / 1920,
      stepY: 840 / 1920,
      rightUpper: 1 - 120 / 1080,
      rightLower: 1 - 300 / 1080,
      polygon: [
        [120 / 1080, 240 / 1920],
        [1 - 120 / 1080, 240 / 1920],
        [1 - 120 / 1080, 840 / 1920],
        [1 - 300 / 1080, 840 / 1920],
        [1 - 300 / 1080, 1 - 660 / 1920],
        [120 / 1080, 1 - 660 / 1920]
      ]
    },
    reels: {
      id: "reels",
      label: "Reels",
      left: 65 / 1080,
      right: 1 - 65 / 1080,
      top: 269 / 1920,
      bottom: 1 - 672 / 1920,
      stepY: null,
      rightUpper: 1 - 65 / 1080,
      rightLower: 1 - 65 / 1080,
      polygon: [
        [65 / 1080, 269 / 1920],
        [1 - 65 / 1080, 269 / 1920],
        [1 - 65 / 1080, 1 - 672 / 1920],
        [65 / 1080, 1 - 672 / 1920]
      ]
    },
    shorts: {
      id: "shorts",
      label: "YT Shorts",
      left: 48 / 1080,
      right: 1 - 192 / 1080,
      top: 288 / 1920,
      bottom: 1 - 672 / 1920,
      stepY: null,
      rightUpper: 1 - 192 / 1080,
      rightLower: 1 - 192 / 1080,
      polygon: [
        [48 / 1080, 288 / 1920],
        [1 - 192 / 1080, 288 / 1920],
        [1 - 192 / 1080, 1 - 672 / 1920],
        [48 / 1080, 1 - 672 / 1920]
      ]
    },
    landscape_16_9: {
      id: "landscape_16_9",
      label: "16:9 Wide",
      left: 0.05,
      right: 0.95,
      top: 0.05,
      bottom: 0.88,
      stepY: null,
      rightUpper: 0.95,
      rightLower: 0.95,
      polygon: [
        [0.05, 0.05],
        [0.95, 0.05],
        [0.95, 0.88],
        [0.05, 0.88]
      ]
    },
    square_1_1: {
      id: "square_1_1",
      label: "1:1 Square",
      left: 0.06,
      right: 0.94,
      top: 0.06,
      bottom: 0.86,
      stepY: null,
      rightUpper: 0.94,
      rightLower: 0.94,
      polygon: [
        [0.06, 0.06],
        [0.94, 0.06],
        [0.94, 0.86],
        [0.06, 0.86]
      ]
    }
  };

  function resolveSafeZone(profile, width, height) {
    const req = String(profile || "auto").trim().toLowerCase();
    if (req === "off") {
      return {
        active: false,
        profileId: "off",
        requestedProfile: "off",
        profileLabel: "Off",
        left: 0,
        right: 1,
        top: 0,
        bottom: 1,
        stepY: null,
        rightUpper: 1,
        rightLower: 1,
        polygon: [],
        rect: { left: 0, top: 0, right: 1, bottom: 1, x: 0, y: 0, w: 1, h: 1 }
      };
    }
    const w = Math.max(1, Number(width) || 1280);
    const h = Math.max(1, Number(height) || 720);
    let resolvedId = req;
    if (req === "auto" || !SAFE_ZONE_PROFILES[req]) {
      if (h > w) {
        resolvedId = "all_posts";
      } else if (w > h) {
        resolvedId = "landscape_16_9";
      } else {
        resolvedId = "square_1_1";
      }
    }
    const def = SAFE_ZONE_PROFILES[resolvedId];
    return {
      active: true,
      profileId: def.id,
      requestedProfile: req,
      profileLabel: def.label,
      left: def.left,
      right: def.right,
      top: def.top,
      bottom: def.bottom,
      stepY: def.stepY,
      rightUpper: def.rightUpper,
      rightLower: def.rightLower,
      polygon: def.polygon.map((pt) => [pt[0], pt[1]]),
      rect: {
        left: def.left,
        top: def.top,
        right: def.right,
        bottom: def.bottom,
        x: def.left,
        y: def.top,
        w: def.right - def.left,
        h: def.bottom - def.top,
        stepY: def.stepY,
        rightUpper: def.rightUpper,
        rightLower: def.rightLower
      }
    };
  }

  function _isEmojiBaseCodePoint(cp) {
    return (
      (cp >= 0x1f300 && cp <= 0x1faff) ||
      (cp >= 0x2600 && cp <= 0x27bf) ||
      (cp >= 0x2300 && cp <= 0x23ff) ||
      cp === 0x2b50 ||
      cp === 0x2b55 ||
      cp === 0x203c ||
      cp === 0x2049 ||
      cp === 0x2122 ||
      cp === 0x2139 ||
      (cp >= 0x1f1e6 && cp <= 0x1f1ff)
    );
  }

  function splitTextEmojiRuns(text) {
    const src = String(text || "");
    if (!src) return [];
    const cps = Array.from(src);
    const runs = [];
    let buf = "";
    let bufIsEmoji = null;

    const flush = () => {
      if (buf) {
        runs.push([buf, Boolean(bufIsEmoji)]);
        buf = "";
      }
    };

    let i = 0;
    while (i < cps.length) {
      const ch = cps[i];
      const cp = ch.codePointAt(0);
      let cluster = ch;
      let isEmoji = false;

      // Keycap sequence: [0-9#*] + optional FE0F + 20E3
      if (
        (ch >= "0" && ch <= "9") ||
        ch === "#" ||
        ch === "*"
      ) {
        if (i + 1 < cps.length && cps[i + 1].codePointAt(0) === 0x20e3) {
          cluster += cps[i + 1];
          i += 2;
          isEmoji = true;
        } else if (
          i + 2 < cps.length &&
          cps[i + 1].codePointAt(0) === 0xfe0f &&
          cps[i + 2].codePointAt(0) === 0x20e3
        ) {
          cluster += cps[i + 1] + cps[i + 2];
          i += 3;
          isEmoji = true;
        } else {
          i += 1;
        }
      } else if (cp >= 0x1f1e6 && cp <= 0x1f1ff) {
        // Regional indicator flag pair
        if (
          i + 1 < cps.length &&
          cps[i + 1].codePointAt(0) >= 0x1f1e6 &&
          cps[i + 1].codePointAt(0) <= 0x1f1ff
        ) {
          cluster += cps[i + 1];
          i += 2;
        } else {
          i += 1;
        }
        isEmoji = true;
      } else if (_isEmojiBaseCodePoint(cp)) {
        isEmoji = true;
        i += 1;
        while (i < cps.length) {
          const ncp = cps[i].codePointAt(0);
          if (ncp === 0xfe0f || (ncp >= 0x1f3fb && ncp <= 0x1f3ff)) {
            cluster += cps[i];
            i += 1;
          } else if (ncp === 0x200d && i + 1 < cps.length) {
            cluster += cps[i] + cps[i + 1];
            i += 2;
          } else {
            break;
          }
        }
      } else {
        i += 1;
      }

      if (bufIsEmoji === null) {
        bufIsEmoji = isEmoji;
        buf = cluster;
      } else if (bufIsEmoji === isEmoji) {
        buf += cluster;
      } else {
        flush();
        bufIsEmoji = isEmoji;
        buf = cluster;
      }
    }
    flush();
    return runs;
  }

  function buildCaptionCues(words, mode, maxWords) {
    if (!Array.isArray(words) || words.length === 0) return [];
    const normMode = String(mode || "phrases").trim().toLowerCase() === "one_word" ? "one_word" : "phrases";
    const capMax = normMode === "one_word" ? 1 : Math.max(1, Math.min(14, Math.round(Number(maxWords) || 5)));

    const cues = [];
    let cur = [];
    for (let i = 0; i < words.length; i += 1) {
      const w = words[i];
      if (!w) continue;
      const wStart = Number(w.start !== undefined ? w.start : w.edited_start || 0);
      const wEnd = Number(w.end !== undefined ? w.end : w.edited_end || wStart + 0.2);
      const normW = {
        id: w.id !== undefined ? w.id : i,
        text: String(w.text || "").trim(),
        start: wStart,
        end: wEnd
      };
      if (normMode === "one_word") {
        cues.push({ start: normW.start, end: normW.end, words: [normW] });
        continue;
      }
      if (cur.length > 0) {
        const prev = cur[cur.length - 1];
        const gap = normW.start - prev.end;
        const endPunct = /[.?!]$/.test(prev.text) && cur.length >= 2;
        if (cur.length >= capMax || gap > 0.75 || endPunct) {
          cues.push({ start: cur[0].start, end: prev.end, words: cur });
          cur = [];
        }
      }
      cur.push(normW);
    }
    if (cur.length > 0) {
      cues.push({ start: cur[0].start, end: cur[cur.length - 1].end, words: cur });
    }
    return cues;
  }

  function findActiveCaptionCue(cues, tEdited) {
    if (!Array.isArray(cues) || cues.length === 0) return null;
    const t = Number(tEdited) || 0;
    for (let ci = 0; ci < cues.length; ci += 1) {
      const cue = cues[ci];
      if (t >= cue.start - 0.04 && t <= cue.end + 0.14) {
        const words = cue.words;
        if (!Array.isArray(words) || words.length === 0) return null;
        let activeWordIdx = words.length - 1;
        for (let wi = 0; wi < words.length; wi += 1) {
          if (t <= words[wi].end + 0.03) {
            activeWordIdx = wi;
            break;
          }
        }
        const aw = words[activeWordIdx];
        const wordProgress = clamp((t - aw.start) / 0.18, 0, 1);
        return {
          cueIndex: ci,
          cue: cue,
          words: words,
          activeWordIdx: activeWordIdx,
          wordProgress: wordProgress
        };
      }
      if (cue.start > t + 0.2) break;
    }
    return null;
  }

  function clamp(v, lo, hi) {
    const n = Number(v);
    if (!Number.isFinite(n)) return lo;
    return Math.max(lo, Math.min(hi, n));
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function round4(v) {
    return Math.round(Number(v || 0) * 10000) / 10000;
  }

  function round3(v) {
    return Math.round(Number(v || 0) * 1000) / 1000;
  }

  function round1(v) {
    return Math.round(Number(v || 0) * 10) / 10;
  }

  function numOr(v, fallback) {
    if (v === undefined || v === null || v === "") return fallback;
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  }

  function hexToRgba(hex, alpha) {
    const raw = String(hex || "#000000").trim();
    const a = clamp(alpha, 0, 1);
    if (raw.startsWith("rgb")) {
      const m = raw.match(/[\d.]+/g);
      if (m && m.length >= 3) {
        return "rgba(" + m[0] + "," + m[1] + "," + m[2] + "," + a + ")";
      }
      return raw;
    }
    const clean = raw.replace("#", "");
    if (clean.length === 3) {
      const r = parseInt(clean[0] + clean[0], 16);
      const g = parseInt(clean[1] + clean[1], 16);
      const b = parseInt(clean[2] + clean[2], 16);
      return "rgba(" + r + "," + g + "," + b + "," + a + ")";
    }
    if (clean.length >= 6) {
      const r = parseInt(clean.slice(0, 2), 16);
      const g = parseInt(clean.slice(2, 4), 16);
      const b = parseInt(clean.slice(4, 6), 16);
      return "rgba(" + r + "," + g + "," + b + "," + a + ")";
    }
    return "rgba(17,17,24," + a + ")";
  }

  function applyEasing(u, easing) {
    const t = clamp(u, 0, 1);
    const mode = String(easing || "linear").trim().toLowerCase();
    if (mode === "ease_in") {
      return t * t * t;
    }
    if (mode === "ease_out") {
      const inv = 1 - t;
      return 1 - inv * inv * inv;
    }
    if (mode === "ease_in_out") {
      return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    }
    if (mode === "bounce") {
      const n1 = 7.5625;
      const d1 = 2.75;
      if (t < 1 / d1) {
        return n1 * t * t;
      }
      if (t < 2 / d1) {
        const k = t - 1.5 / d1;
        return n1 * k * k + 0.75;
      }
      if (t < 2.5 / d1) {
        const k = t - 2.25 / d1;
        return n1 * k * k + 0.9375;
      }
      const k = t - 2.625 / d1;
      return n1 * k * k + 0.984375;
    }
    return t;
  }

  function evaluateKeyframes(keyframes, tOffset, defaults) {
    const base = {
      x: numOr(defaults && defaults.x, 0.5),
      y: numOr(defaults && defaults.y, 0.5),
      scale: numOr(defaults && defaults.scale, 1.0),
      rotation: numOr(defaults && defaults.rotation, 0.0),
      opacity: numOr(defaults && defaults.opacity, 1.0)
    };
    if (!Array.isArray(keyframes) || keyframes.length === 0) {
      return base;
    }
    const sorted = keyframes.slice().sort((a, b) => {
      return (Number(a && a.time_offset_sec) || 0) - (Number(b && b.time_offset_sec) || 0);
    });
    const t = Number(tOffset) || 0;
    const first = sorted[0];
    if (sorted.length === 1 || t <= (Number(first.time_offset_sec) || 0)) {
      return {
        x: numOr(first.x, base.x),
        y: numOr(first.y, base.y),
        scale: numOr(first.scale, base.scale),
        rotation: numOr(first.rotation, base.rotation),
        opacity: numOr(first.opacity, base.opacity)
      };
    }
    const last = sorted[sorted.length - 1];
    if (t >= (Number(last.time_offset_sec) || 0)) {
      return {
        x: numOr(last.x, base.x),
        y: numOr(last.y, base.y),
        scale: numOr(last.scale, base.scale),
        rotation: numOr(last.rotation, base.rotation),
        opacity: numOr(last.opacity, base.opacity)
      };
    }
    for (let i = 0; i < sorted.length - 1; i += 1) {
      const a = sorted[i];
      const b = sorted[i + 1];
      const ta = Number(a.time_offset_sec) || 0;
      const tb = Number(b.time_offset_sec) || 0;
      if (t >= ta && t <= tb) {
        const span = tb - ta;
        const u = span > 1e-9 ? (t - ta) / span : 1;
        const e = applyEasing(u, a.easing || "ease_in_out");
        return {
          x: lerp(numOr(a.x, base.x), numOr(b.x, base.x), e),
          y: lerp(numOr(a.y, base.y), numOr(b.y, base.y), e),
          scale: lerp(numOr(a.scale, base.scale), numOr(b.scale, base.scale), e),
          rotation: lerp(numOr(a.rotation, base.rotation), numOr(b.rotation, base.rotation), e),
          opacity: lerp(numOr(a.opacity, base.opacity), numOr(b.opacity, base.opacity), e)
        };
      }
    }
    return base;
  }

  function normalizeEasing(easing, fallback) {
    const mode = String(easing || fallback || "ease_in_out").trim().toLowerCase();
    return EASINGS.indexOf(mode) !== -1 ? mode : "ease_in_out";
  }

  function upsertKeyframeAtOffset(keyframes, offsetSec, patch, defaults) {
    const list = Array.isArray(keyframes)
      ? keyframes
          .filter((kf) => kf && typeof kf === "object")
          .map((kf) => ({
            time_offset_sec: round4(Math.max(0, numOr(kf.time_offset_sec, 0))),
            x: round4(clamp(numOr(kf.x, 0.5), -0.5, 1.5)),
            y: round4(clamp(numOr(kf.y, 0.5), -0.5, 1.5)),
            scale: round4(clamp(numOr(kf.scale, 1.0), 0.05, 5.0)),
            rotation: round3(clamp(numOr(kf.rotation, 0.0), -360, 360)),
            opacity: round4(clamp(numOr(kf.opacity, 1.0), 0.0, 1.0)),
            easing: normalizeEasing(kf.easing, "ease_in_out")
          }))
      : [];

    const t = round4(Math.max(0, numOr(offsetSec, 0)));
    const p = patch && typeof patch === "object" ? patch : {};
    const evalBase = evaluateKeyframes(list, t, defaults || {});

    // Match closest existing keyframe within 0.05s tolerance
    let matchIdx = -1;
    let bestDist = Infinity;
    for (let i = 0; i < list.length; i += 1) {
      const dist = Math.abs(list[i].time_offset_sec - t);
      if (dist <= 0.05 && dist < bestDist) {
        bestDist = dist;
        matchIdx = i;
      }
    }

    if (matchIdx >= 0) {
      const existing = list[matchIdx];
      list[matchIdx] = {
        time_offset_sec: existing.time_offset_sec,
        x: round4(clamp(p.x !== undefined && p.x !== null ? Number(p.x) : existing.x, -0.5, 1.5)),
        y: round4(clamp(p.y !== undefined && p.y !== null ? Number(p.y) : existing.y, -0.5, 1.5)),
        scale: round4(clamp(p.scale !== undefined && p.scale !== null ? Number(p.scale) : existing.scale, 0.05, 5.0)),
        rotation: round3(clamp(p.rotation !== undefined && p.rotation !== null ? Number(p.rotation) : existing.rotation, -360, 360)),
        opacity: round4(clamp(p.opacity !== undefined && p.opacity !== null ? Number(p.opacity) : existing.opacity, 0.0, 1.0)),
        easing: p.easing !== undefined && p.easing !== null ? normalizeEasing(p.easing, existing.easing) : existing.easing
      };
    } else {
      list.push({
        time_offset_sec: t,
        x: round4(clamp(p.x !== undefined && p.x !== null ? Number(p.x) : evalBase.x, -0.5, 1.5)),
        y: round4(clamp(p.y !== undefined && p.y !== null ? Number(p.y) : evalBase.y, -0.5, 1.5)),
        scale: round4(clamp(p.scale !== undefined && p.scale !== null ? Number(p.scale) : evalBase.scale, 0.05, 5.0)),
        rotation: round3(clamp(p.rotation !== undefined && p.rotation !== null ? Number(p.rotation) : evalBase.rotation, -360, 360)),
        opacity: round4(clamp(p.opacity !== undefined && p.opacity !== null ? Number(p.opacity) : evalBase.opacity, 0.0, 1.0)),
        easing: p.easing !== undefined && p.easing !== null ? normalizeEasing(p.easing, "ease_in_out") : "ease_in_out"
      });
    }

    list.sort((a, b) => a.time_offset_sec - b.time_offset_sec);
    return list;
  }

  function evaluateMainTransform(transformOrProject, editedT) {
    const tr =
      transformOrProject && transformOrProject.main_video_transform
        ? transformOrProject.main_video_transform
        : transformOrProject || {};
    const defaults = {
      x: numOr(tr.x, 0.5),
      y: numOr(tr.y, 0.5),
      scale: numOr(tr.scale, 1.0),
      rotation: numOr(tr.rotation, 0.0),
      opacity: numOr(tr.opacity, 1.0)
    };
    const vals =
      Array.isArray(tr.keyframes) && tr.keyframes.length > 0
        ? evaluateKeyframes(tr.keyframes, Math.max(0, Number(editedT) || 0), defaults)
        : defaults;
    return {
      x: vals.x,
      y: vals.y,
      scale: clamp(vals.scale, 0.05, 5.0),
      rotation: vals.rotation,
      opacity: clamp(vals.opacity, 0, 1),
      flip_h: Boolean(tr.flip_h),
      flip_v: Boolean(tr.flip_v),
      brightness: clamp(numOr(tr.brightness, 1.0), 0.2, 2.0),
      contrast: clamp(numOr(tr.contrast, 1.0), 0.2, 2.0),
      saturation: clamp(numOr(tr.saturation, 1.0), 0.0, 2.5)
    };
  }

  function evaluateClipState(clip, editedT) {
    if (!clip) return null;
    const start = Number(clip.start_sec) || 0;
    const dur = Math.max(0.05, Number(clip.duration_sec) || 0);
    const t = Number(editedT) || 0;
    if (t < start - 1e-6 || t > start + dur + 1e-6) {
      return null;
    }
    const localT = clamp(t - start, 0, dur);
    const normT = dur > 1e-6 ? localT / dur : 0;

    const base = {
      x: clip.x !== undefined ? Number(clip.x) : 0.5,
      y: clip.y !== undefined ? Number(clip.y) : 0.5,
      scale: clip.scale !== undefined ? Number(clip.scale) : 0.45,
      rotation: clip.rotation !== undefined ? Number(clip.rotation) : 0.0,
      opacity: clip.opacity !== undefined ? Number(clip.opacity) : 1.0
    };
    const vals =
      Array.isArray(clip.keyframes) && clip.keyframes.length > 0
        ? evaluateKeyframes(clip.keyframes, localT, base)
        : base;

    let x = vals.x;
    let y = vals.y;
    let scale = Math.max(0.02, vals.scale);
    let rotation = vals.rotation;
    let opacity = clamp(vals.opacity, 0, 1);

    // Motion preset modulation (exact match to visual_exporter.py)
    const motion = String(clip.motion_preset || "none").trim().toLowerCase();
    if (motion === "ken_burns_in") {
      scale *= 1.0 + 0.18 * normT;
    } else if (motion === "ken_burns_pan") {
      scale *= 1.12;
      x += (normT - 0.5) * 0.08;
    } else if (motion === "bounce_in") {
      const bDur = Math.min(0.65, Math.max(0.05, dur));
      if (localT < bDur) {
        const p = applyEasing(localT / bDur, "bounce");
        scale *= 0.25 + 0.75 * p;
        opacity *= Math.min(1.0, localT / Math.min(0.18, bDur));
      }
    } else if (motion === "gentle_float") {
      y += Math.sin((localT * 2.0 * Math.PI) / 3.0) * 0.018;
    } else if (motion === "pulse") {
      scale *= 1.0 + 0.06 * Math.sin((localT * 2.0 * Math.PI) / 1.4);
    }

    // wipe_*_frac: 0.0 = fully visible, 1.0 = fully wiped out (matches visual_exporter.py)
    let wipeInFrac = 0.0;
    let wipeOutFrac = 0.0;
    let wipeInDir = "left";
    let wipeOutDir = "left";
    let dipBlackAlpha = 0.0;
    let dipWhiteAlpha = 0.0;
    let blurPx = 0.0;

    // Transition IN
    const inId = String(clip.transition_in || "none").trim().toLowerCase();
    const inDur = Math.min(Math.max(0.0, numOr(clip.transition_in_sec, 0.5)), dur / 2.0);
    if (inId !== "none" && inDur > 1e-6 && localT < inDur) {
      const u = clamp(localT / inDur, 0, 1);
      const e = applyEasing(u, "ease_out");
      const rem = 1.0 - e;
      if (inId === "fade") {
        opacity *= e;
      } else if (inId === "dip_black") {
        dipBlackAlpha = Math.max(dipBlackAlpha, rem * 0.92);
        opacity *= Math.min(1.0, u * 1.4);
      } else if (inId === "dip_white") {
        dipWhiteAlpha = Math.max(dipWhiteAlpha, rem * 0.92);
        opacity *= Math.min(1.0, u * 1.4);
      } else if (inId === "slide_left") {
        x += rem * 0.85;
        opacity *= Math.min(1.0, 0.25 + 0.75 * e);
      } else if (inId === "slide_right") {
        x -= rem * 0.85;
        opacity *= Math.min(1.0, 0.25 + 0.75 * e);
      } else if (inId === "slide_up") {
        y += rem * 0.85;
        opacity *= Math.min(1.0, 0.25 + 0.75 * e);
      } else if (inId === "slide_down") {
        y -= rem * 0.85;
        opacity *= Math.min(1.0, 0.25 + 0.75 * e);
      } else if (inId === "zoom_in") {
        scale *= 0.25 + 0.75 * e;
        opacity *= e;
      } else if (inId === "zoom_out") {
        scale *= 1.85 - 0.85 * e;
        opacity *= e;
      } else if (inId === "spin_in") {
        rotation += -180.0 * rem;
        scale *= 0.35 + 0.65 * e;
        opacity *= e;
      } else if (inId === "wipe_left") {
        wipeInFrac = rem;
        wipeInDir = "left";
      } else if (inId === "wipe_right") {
        wipeInFrac = rem;
        wipeInDir = "right";
      } else if (inId === "blur_dissolve") {
        blurPx = Math.max(blurPx, rem * 18.0);
        opacity *= e;
      }
    }

    // Transition OUT
    const outId = String(clip.transition_out || "none").trim().toLowerCase();
    const outDur = Math.min(Math.max(0.0, numOr(clip.transition_out_sec, 0.5)), dur / 2.0);
    if (outId !== "none" && outDur > 1e-6 && localT > dur - outDur) {
      const u = clamp((dur - localT) / outDur, 0, 1);
      const e = applyEasing(u, "ease_out");
      const rem = 1.0 - e;
      if (outId === "fade") {
        opacity *= e;
      } else if (outId === "dip_black") {
        dipBlackAlpha = Math.max(dipBlackAlpha, rem * 0.92);
        opacity *= Math.min(1.0, u * 1.4);
      } else if (outId === "dip_white") {
        dipWhiteAlpha = Math.max(dipWhiteAlpha, rem * 0.92);
        opacity *= Math.min(1.0, u * 1.4);
      } else if (outId === "slide_left") {
        x -= rem * 0.85;
        opacity *= Math.min(1.0, 0.25 + 0.75 * e);
      } else if (outId === "slide_right") {
        x += rem * 0.85;
        opacity *= Math.min(1.0, 0.25 + 0.75 * e);
      } else if (outId === "slide_up") {
        y -= rem * 0.85;
        opacity *= Math.min(1.0, 0.25 + 0.75 * e);
      } else if (outId === "slide_down") {
        y += rem * 0.85;
        opacity *= Math.min(1.0, 0.25 + 0.75 * e);
      } else if (outId === "zoom_in") {
        scale *= 1.85 - 0.85 * e;
        opacity *= e;
      } else if (outId === "zoom_out") {
        scale *= 0.25 + 0.75 * e;
        opacity *= e;
      } else if (outId === "spin_in") {
        rotation += 180.0 * rem;
        scale *= 0.35 + 0.65 * e;
        opacity *= e;
      } else if (outId === "wipe_left") {
        wipeOutFrac = rem;
        wipeOutDir = "left";
      } else if (outId === "wipe_right") {
        wipeOutFrac = rem;
        wipeOutDir = "right";
      } else if (outId === "blur_dissolve") {
        blurPx = Math.max(blurPx, rem * 18.0);
        opacity *= e;
      }
    }

    return {
      x: x,
      y: y,
      scale: clamp(scale, 0.01, 10.0),
      rotation: rotation,
      opacity: clamp(opacity, 0, 1),
      flip_h: Boolean(clip.flip_h),
      flip_v: Boolean(clip.flip_v),
      wipe_in_frac: clamp(wipeInFrac, 0, 1),
      wipe_out_frac: clamp(wipeOutFrac, 0, 1),
      wipe_in_dir: wipeInDir,
      wipe_out_dir: wipeOutDir,
      dip_black_alpha: clamp(dipBlackAlpha, 0, 1),
      dip_white_alpha: clamp(dipWhiteAlpha, 0, 1),
      blur_px: Math.max(0, blurPx),
      local_t: localT,
      dur: dur
    };
  }

  function targetsEqual(a, b) {
    if (!a && !b) return true;
    if (!a || !b) return false;
    if (a.type !== b.type) return false;
    if (a.type === "main" || a.type === "caption") return true;
    return a.layerId === b.layerId && a.clipId === b.clipId;
  }

  function drawRoundedRectPath(ctx, x, y, w, h, r) {
    const rad = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.lineTo(x + w - rad, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
    ctx.lineTo(x + w, y + h - rad);
    ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
    ctx.lineTo(x + rad, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
    ctx.lineTo(x, y + rad);
    ctx.quadraticCurveTo(x, y, x + rad, y);
    ctx.closePath();
  }

  function computeFitRect(srcW, srcH, dstW, dstH, fitMode) {
    const sw = Math.max(1, srcW);
    const sh = Math.max(1, srcH);
    const dw = Math.max(1, dstW);
    const dh = Math.max(1, dstH);
    const mode = String(fitMode || "fit").toLowerCase();
    if (mode === "stretch") {
      return { w: dw, h: dh };
    }
    const sx = dw / sw;
    const sy = dh / sh;
    if (mode === "fill") {
      const k = Math.max(sx, sy);
      return { w: sw * k, h: sh * k };
    }
    // "fit" or foreground of "blur_fill"
    const k = Math.min(sx, sy);
    return { w: sw * k, h: sh * k };
  }

  class VisualStageCompositor {
    constructor(canvas, videoEl, options) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.video = videoEl;
      this.opts = options || {};

      this.onSelect = typeof this.opts.onSelect === "function" ? this.opts.onSelect : function () {};
      this.onTransformLive =
        typeof this.opts.onTransformLive === "function" ? this.opts.onTransformLive : function () {};
      this.onTransformCommit =
        typeof this.opts.onTransformCommit === "function" ? this.opts.onTransformCommit : function () {};
      this.onSafeZoneStatus =
        typeof this.opts.onSafeZoneStatus === "function" ? this.opts.onSafeZoneStatus : null;
      this.onCaptionCommit =
        typeof this.opts.onCaptionCommit === "function" ? this.opts.onCaptionCommit : null;
      this.getStickerUrl =
        typeof this.opts.getStickerUrl === "function"
          ? this.opts.getStickerUrl
          : function (name) {
              return "/api/stickers/file/" + encodeURIComponent(String(name || ""));
            };
      this.getAssetUrl =
        typeof this.opts.getAssetUrl === "function" ? this.opts.getAssetUrl : null;

      this.project = null;
      this.retimedWords = [];
      this.editedTime = 0;
      this.selected = null;

      this.logicalW = 1280;
      this.logicalH = 720;
      this.displayW = 640;
      this.displayH = 360;
      this.dpr = 1;

      this.hitBoxes = []; // [{target, cx, cy, w, h, rotation, locked, baseScale, kind}]
      this.snapGuides = { x: false, y: false };
      this.dragState = null;
      this.hoverCursor = "default";
      this.showSafeZones = false;
      this.lastCaptionBox = null;
      this.lastSafeZone = null;
      this._lastSafeZoneStatusKey = "";

      this.imageCache = new Map(); // url -> {img, ready, failed}
      this.videoPool = new Map(); // clipId -> {video, url, ready, lastSeek}
      this.textCache = new Map(); // key -> {canvas, w, h}
      this.dipScratch = document.createElement("canvas");
      this.dipScratchCtx = this.dipScratch.getContext("2d");

      this._destroyed = false;
      this._rafId = null;
      this._pendingRender = false;
      this._pendingLivePatch = null;
      this._liveRafId = null;

      this._onPointerDown = this._handlePointerDown.bind(this);
      this._onPointerMove = this._handlePointerMove.bind(this);
      this._onPointerUp = this._handlePointerUp.bind(this);
      this._onWindowResize = () => this.render();

      this.canvas.style.touchAction = "none";
      this.canvas.addEventListener("pointerdown", this._onPointerDown);
      this.canvas.addEventListener("pointermove", this._onPointerMove);
      this.canvas.addEventListener("pointerup", this._onPointerUp);
      this.canvas.addEventListener("pointercancel", this._onPointerUp);
      window.addEventListener("resize", this._onWindowResize);

      if (typeof ResizeObserver === "function" && this.canvas.parentElement) {
        this._resizeObs = new ResizeObserver(() => this._scheduleRender());
        this._resizeObs.observe(this.canvas.parentElement);
      } else {
        this._resizeObs = null;
      }

      this.render();
    }

    setProject(project, retimedWords) {
      this.project = project || null;
      if (Array.isArray(retimedWords)) {
        this.retimedWords = retimedWords;
      } else if (this.project && Array.isArray(this.project.words)) {
        this.retimedWords = this.project.words.filter((w) => !w.cut);
      } else {
        this.retimedWords = [];
      }
      this._pruneVideoPool();
      this._scheduleRender();
    }

    setEditedTime(t) {
      const next = Math.max(0, Number(t) || 0);
      this.editedTime = next;
      this._scheduleRender();
    }

    setSelected(target) {
      this.selected = target || null;
      this._scheduleRender();
    }

    setShowSafeZones(flag) {
      const next = Boolean(flag);
      if (this.showSafeZones !== next) {
        this.showSafeZones = next;
        this.render();
      }
    }

    getActiveCaptionCue() {
      const burn = this.project && this.project.caption_burn;
      if (!burn || !burn.enabled) return null;
      const words = this.retimedWords;
      if (!Array.isArray(words) || words.length === 0) return null;
      const cues = buildCaptionCues(words, burn.mode, burn.max_words_per_cue);
      const active = findActiveCaptionCue(cues, this.editedTime);
      if (!active) return null;
      return {
        cueIndex: active.cueIndex,
        words: active.words.map((w) => ({
          id: w.id,
          text: w.text,
          start: w.start,
          end: w.end
        })),
        activeWordIdx: active.activeWordIdx
      };
    }

    computeCaptionFitPatch() {
      const burn = (this.project && this.project.caption_burn) || {};
      const outW = Math.max(1, this.logicalW);
      const outH = Math.max(1, this.logicalH);
      const sz = resolveSafeZone(burn.safe_zone_profile, outW, outH);
      if (!sz || !sz.active) return null;

      const curX = clamp(numOr(burn.x_pos, 0.5), 0.04, 0.96);
      const curY = clamp(numOr(burn.y_pos, 0.8), 0.04, 0.96);
      const curFontSize = Math.max(16, Math.round(numOr(burn.font_size, 48)));

      let boxW = 0.5;
      let boxH = 0.1;
      let centerX = curX;
      let centerY = curY;
      if (this.lastCaptionBox) {
        boxW = Math.max(0.02, this.lastCaptionBox.wNorm);
        boxH = Math.max(0.02, this.lastCaptionBox.hNorm);
        centerX = this.lastCaptionBox.cxNorm;
        centerY = this.lastCaptionBox.cyNorm;
      }

      const margin = 0.004;
      const safeTop = sz.top + margin;
      const safeBottom = sz.bottom - margin;
      const safeLeft = sz.left + margin;

      const patch = {};
      const calcNy = (h) => {
        const minY = safeTop + h / 2;
        const maxY = safeBottom - h / 2;
        if (minY > maxY) return (safeTop + safeBottom) / 2;
        return clamp(centerY, minY, maxY);
      };

      let ny = calcNy(boxH);
      const getEffRight = (yCenter, h) => {
        if (sz.stepY !== null && yCenter + h / 2 > sz.stepY) {
          return sz.rightLower - margin;
        }
        return sz.rightUpper - margin;
      };

      let effRight = getEffRight(ny, boxH);
      let availW = Math.max(0.1, effRight - safeLeft);
      let effBoxW = boxW;
      let effBoxH = boxH;

      if (boxW > availW) {
        const ratio = clamp((availW * 0.92) / boxW, 0.25, 1.0);
        const nextFontSize = Math.max(16, Math.floor(curFontSize * ratio));
        const appliedRatio = curFontSize > 0 ? nextFontSize / curFontSize : ratio;
        if (nextFontSize < curFontSize) {
          patch.font_size = nextFontSize;
        }
        effBoxW = Math.min(availW * 0.94, boxW * appliedRatio);
        effBoxH = boxH * appliedRatio;
        ny = calcNy(effBoxH);
        effRight = getEffRight(ny, effBoxH);
        availW = Math.max(0.1, effRight - safeLeft);
      }

      const minX = safeLeft + effBoxW / 2;
      const maxX = effRight - effBoxW / 2;
      const nx = (boxW > availW || minX > maxX) ? (safeLeft + effRight) / 2 : clamp(centerX, minX, maxX);

      patch.x_pos = round4(clamp(nx, 0.04, 0.96));
      patch.y_pos = round4(clamp(ny, 0.04, 0.96));
      return patch;
    }

    _emitSafeZoneStatus(status) {
      if (!this.onSafeZoneStatus) return;
      const cb = status.captionBox;
      const sr = status.safeRect;
      const key = JSON.stringify([
        Boolean(status.active),
        Boolean(status.safe),
        status.profileId || "",
        status.message || "",
        cb ? [round3(cb.left), round3(cb.top), round3(cb.right), round3(cb.bottom)] : null,
        sr ? [round3(sr.left), round3(sr.top), round3(sr.right), round3(sr.bottom)] : null
      ]);
      if (key === this._lastSafeZoneStatusKey) return;
      this._lastSafeZoneStatusKey = key;
      this.onSafeZoneStatus(status);
    }

    _evaluateCaptionSafeZone(boxNorm, sz) {
      if (!sz || !sz.active) {
        return {
          active: false,
          safe: true,
          profileId: sz ? sz.profileId : "off",
          profileLabel: sz ? sz.profileLabel : "Off",
          message: "",
          captionBox: boxNorm || null,
          safeRect: sz ? sz.rect : null
        };
      }
      if (!boxNorm) {
        return {
          active: true,
          safe: true,
          profileId: sz.profileId,
          profileLabel: sz.profileLabel,
          message: "",
          captionBox: null,
          safeRect: sz.rect
        };
      }
      const eps = 0.002;
      const issues = [];
      if (boxNorm.top < sz.top - eps) issues.push("top");
      if (boxNorm.bottom > sz.bottom + eps) issues.push("bottom");
      if (boxNorm.left < sz.left - eps) issues.push("left");
      if (sz.stepY !== null && boxNorm.bottom > sz.stepY) {
        if (boxNorm.right > sz.rightLower + eps) issues.push("right button column");
      } else if (boxNorm.right > sz.rightUpper + eps) {
        issues.push("right");
      }
      const safe = issues.length === 0;
      const message = safe
        ? ""
        : "Caption enters " + issues.join(" & ") + " margin (" + sz.profileLabel + ")";
      return {
        active: true,
        safe: safe,
        profileId: sz.profileId,
        profileLabel: sz.profileLabel,
        message: message,
        captionBox: boxNorm,
        safeRect: sz.rect
      };
    }

    getCanvasSize() {
      return {
        width: this.logicalW,
        height: this.logicalH,
        displayWidth: this.displayW,
        displayHeight: this.displayH
      };
    }

    _resolveSequenceSize() {
      const seq = (this.project && this.project.sequence) || {};
      const media = (this.project && this.project.media) || {};
      let w = Number(seq.width) || 0;
      let h = Number(seq.height) || 0;
      if (w <= 0) {
        w = Number(this.video && this.video.videoWidth) || Number(media.width) || 1280;
      }
      if (h <= 0) {
        h = Number(this.video && this.video.videoHeight) || Number(media.height) || 720;
      }
      w = Math.max(160, w - (w % 2));
      h = Math.max(120, h - (h % 2));
      return { w: w, h: h };
    }

    _syncCanvasDimensions() {
      const seqSize = this._resolveSequenceSize();
      this.logicalW = seqSize.w;
      this.logicalH = seqSize.h;

      const parent = this.canvas.parentElement;
      const parentRect = parent ? parent.getBoundingClientRect() : null;
      const maxW = parentRect && parentRect.width > 20 ? parentRect.width : 640;
      const maxH = parentRect && parentRect.height > 20 ? parentRect.height : 360;

      const aspect = this.logicalW / this.logicalH;
      let dispW = maxW;
      let dispH = dispW / aspect;
      if (dispH > maxH) {
        dispH = maxH;
        dispW = dispH * aspect;
      }
      dispW = Math.max(120, Math.round(dispW));
      dispH = Math.max(80, Math.round(dispH));

      const dpr = clamp(window.devicePixelRatio || 1, 1, 2);
      const pxW = Math.max(2, Math.round(dispW * dpr));
      const pxH = Math.max(2, Math.round(dispH * dpr));

      this.displayW = dispW;
      this.displayH = dispH;
      this.dpr = dpr;

      if (this.canvas.width !== pxW || this.canvas.height !== pxH) {
        this.canvas.width = pxW;
        this.canvas.height = pxH;
      }
      const cssW = dispW + "px";
      const cssH = dispH + "px";
      if (this.canvas.style.width !== cssW) {
        this.canvas.style.width = cssW;
      }
      if (this.canvas.style.height !== cssH) {
        this.canvas.style.height = cssH;
      }
    }

    _scheduleRender() {
      if (this._destroyed || this._pendingRender) return;
      this._pendingRender = true;
      this._rafId = window.requestAnimationFrame(() => {
        this._pendingRender = false;
        this._rafId = null;
        if (!this._destroyed) {
          this.render();
        }
      });
    }

    _resolveClipMediaUrl(clip) {
      if (!clip) return "";
      if (clip.media_url) return String(clip.media_url);
      if (clip.kind === "sticker" && clip.sticker_name) {
        return this.getStickerUrl(clip.sticker_name);
      }
      if (this.getAssetUrl) {
        const custom = this.getAssetUrl(clip);
        if (custom) return String(custom);
      }
      if (clip.asset_id) {
        return "/api/media-library/" + encodeURIComponent(String(clip.asset_id)) + "/media";
      }
      if (clip.sticker_name) {
        return this.getStickerUrl(clip.sticker_name);
      }
      return "";
    }

    _resolveClipFallbackUrl(clip) {
      if (!clip) return "";
      if (clip.asset_id && this.project && this.project.project_id) {
        return (
          "/api/projects/" +
          encodeURIComponent(String(this.project.project_id)) +
          "/media-library/" +
          encodeURIComponent(String(clip.asset_id)) +
          "/media"
        );
      }
      if (clip.kind === "image" && clip.sticker_name) {
        return this.getStickerUrl(clip.sticker_name);
      }
      return "";
    }

    _getImageEntry(clip) {
      const url = this._resolveClipMediaUrl(clip);
      if (!url) return null;
      let entry = this.imageCache.get(url);
      if (entry) return entry;

      const img = new Image();
      img.crossOrigin = "anonymous";
      entry = { img: img, ready: false, failed: false, triedFallback: false, url: url };
      this.imageCache.set(url, entry);

      img.onload = () => {
        entry.ready = true;
        entry.failed = false;
        this._scheduleRender();
      };
      img.onerror = () => {
        if (!entry.triedFallback) {
          const fb = this._resolveClipFallbackUrl(clip);
          if (fb && fb !== url) {
            entry.triedFallback = true;
            img.src = fb;
            return;
          }
        }
        entry.failed = true;
        this._scheduleRender();
      };
      img.src = url;
      return entry;
    }

    _getVideoEntry(clip, localT) {
      const url = this._resolveClipMediaUrl(clip);
      if (!url) return null;
      let entry = this.videoPool.get(clip.id);
      if (!entry || entry.url !== url) {
        if (entry && entry.video) {
          try {
            entry.video.pause();
            entry.video.removeAttribute("src");
            entry.video.load();
          } catch (_e) {}
        }
        const v = document.createElement("video");
        v.muted = true;
        v.playsInline = true;
        v.preload = "auto";
        v.crossOrigin = "anonymous";
        v.src = url;
        entry = { video: v, url: url, ready: false, lastSeek: -1, triedFallback: false };
        v.addEventListener("loadeddata", () => {
          entry.ready = true;
          this._scheduleRender();
        });
        v.addEventListener("seeked", () => {
          this._scheduleRender();
        });
        v.addEventListener("error", () => {
          if (!entry.triedFallback) {
            const fb = this._resolveClipFallbackUrl(clip);
            if (fb && fb !== url) {
              entry.triedFallback = true;
              v.src = fb;
            }
          }
        });
        this.videoPool.set(clip.id, entry);
      }

      const v = entry.video;
      const trimIn = Math.max(0, Number(clip.trim_in_sec) || 0);
      let targetT = Math.max(0, localT + trimIn);
      const trimOut = Number(clip.trim_out_sec) || 0;
      const srcDur = Number(clip.source_duration_sec) || 0;
      if (trimOut > trimIn + 0.02) {
        targetT = Math.min(targetT, trimOut);
      } else if (srcDur > 0.05) {
        targetT = Math.min(targetT, Math.max(0, srcDur - 0.02));
      } else if (Number.isFinite(v.duration) && v.duration > 0.05) {
        targetT = Math.min(targetT, Math.max(0, v.duration - 0.02));
      }

      if (entry.ready && Math.abs((v.currentTime || 0) - targetT) > 0.08) {
        try {
          v.currentTime = targetT;
          entry.lastSeek = targetT;
        } catch (_e) {}
      }
      return entry;
    }

    _pruneVideoPool() {
      const alive = new Set();
      const layers = (this.project && this.project.visual_layers) || [];
      for (let i = 0; i < layers.length; i += 1) {
        const clips = (layers[i] && layers[i].clips) || [];
        for (let j = 0; j < clips.length; j += 1) {
          if (clips[j] && clips[j].kind === "video") {
            alive.add(clips[j].id);
          }
        }
      }
      this.videoPool.forEach((entry, id) => {
        if (!alive.has(id)) {
          try {
            entry.video.pause();
            entry.video.removeAttribute("src");
            entry.video.load();
          } catch (_e) {}
          this.videoPool.delete(id);
        }
      });
    }

    _getTextCanvas(clip) {
      const text = String(clip.text_content || clip.name || "Text");
      const st = Object.assign(
        {
          font_size: 48,
          color: "#FFFFFF",
          bg_color: "#111118",
          bg_opacity: 0.72,
          bold: true,
          align: "center",
          border_radius: 14
        },
        clip.text_style || {}
      );
      const scaleFactor = this.logicalH / 720;
      const fontPx = Math.max(12, Math.round((Number(st.font_size) || 48) * scaleFactor));
      const padX = Math.max(12, Math.round(fontPx * 0.52));
      const padY = Math.max(8, Math.round(fontPx * 0.30));
      const lineGap = Math.max(4, Math.round(fontPx * 0.22));
      const radius = Math.max(0, Math.round((Number(st.border_radius) || 0) * scaleFactor));
      const maxTextW = Math.max(80, Math.floor(this.logicalW * 0.86));
      const key = JSON.stringify([text, fontPx, maxTextW, st.color, st.bg_color, st.bg_opacity, st.bold, st.align, radius]);

      const cached = this.textCache.get(key);
      if (cached) return cached;

      if (this.textCache.size > 60) {
        const firstKey = this.textCache.keys().next().value;
        this.textCache.delete(firstKey);
      }

      const c = document.createElement("canvas");
      const ctx = c.getContext("2d");
      const weight = st.bold ? "700" : "400";
      const fontSpec = weight + " " + fontPx + 'px "Segoe UI", system-ui, -apple-system, Roboto, sans-serif, ' + EMOJI_FONT_FALLBACK;
      ctx.font = fontSpec;
      const rawParas = text.split(/\r?\n/);
      const lines = [];
      for (let pi = 0; pi < rawParas.length; pi += 1) {
        const words = rawParas[pi].split(/\s+/).filter(Boolean);
        if (words.length === 0) {
          lines.push("");
          continue;
        }
        let cur = words[0];
        for (let wi = 1; wi < words.length; wi += 1) {
          const test = cur + " " + words[wi];
          if (ctx.measureText(test).width <= maxTextW) {
            cur = test;
          } else {
            lines.push(cur);
            cur = words[wi];
          }
        }
        lines.push(cur);
      }
      if (lines.length === 0) lines.push("");
      const lineH = fontPx + lineGap;
      let maxW = 40;
      for (let i = 0; i < lines.length; i += 1) {
        const m = ctx.measureText(lines[i] || " ");
        if (m.width > maxW) maxW = m.width;
      }
      const w = Math.max(24, Math.ceil(maxW + padX * 2));
      const h = Math.max(20, Math.ceil(lines.length * fontPx + Math.max(0, lines.length - 1) * lineGap + padY * 2));
      c.width = w;
      c.height = h;

      const bgOp = clamp(st.bg_opacity !== undefined ? Number(st.bg_opacity) : 0.72, 0, 1);
      if (bgOp > 0.01) {
        drawRoundedRectPath(ctx, 0, 0, w, h, radius);
        ctx.fillStyle = hexToRgba(st.bg_color || "#111118", bgOp);
        ctx.fill();
      }

      ctx.font = fontSpec;
      ctx.fillStyle = String(st.color || "#FFFFFF");
      ctx.textBaseline = "middle";
      const align = st.align === "left" || st.align === "right" ? st.align : "center";
      ctx.textAlign = align;
      const tx = align === "left" ? padX : align === "right" ? w - padX : w / 2;
      for (let i = 0; i < lines.length; i += 1) {
        const ty = padY + i * lineH + fontPx / 2;
        ctx.fillText(lines[i], tx, ty);
      }

      const result = { canvas: c, w: w, h: h };
      this.textCache.set(key, result);
      return result;
    }

    _drawWithDip(ctx, source, drawX, drawY, drawW, drawH, dipBlackAlpha, dipWhiteAlpha) {
      const hasDip = dipBlackAlpha > 0.005 || dipWhiteAlpha > 0.005;
      if (!hasDip) {
        ctx.drawImage(source, drawX, drawY, drawW, drawH);
        return;
      }
      const sw = Math.max(2, Math.min(2048, Math.round(drawW)));
      const sh = Math.max(2, Math.min(2048, Math.round(drawH)));
      if (this.dipScratch.width !== sw || this.dipScratch.height !== sh) {
        this.dipScratch.width = sw;
        this.dipScratch.height = sh;
      }
      const sctx = this.dipScratchCtx;
      sctx.save();
      sctx.setTransform(1, 0, 0, 1, 0, 0);
      sctx.clearRect(0, 0, sw, sh);
      sctx.globalCompositeOperation = "source-over";
      sctx.drawImage(source, 0, 0, sw, sh);
      sctx.globalCompositeOperation = "source-atop";
      if (dipBlackAlpha > 0.005) {
        sctx.fillStyle = "rgba(0,0,0," + clamp(dipBlackAlpha, 0, 1) + ")";
        sctx.fillRect(0, 0, sw, sh);
      }
      if (dipWhiteAlpha > 0.005) {
        sctx.fillStyle = "rgba(255,255,255," + clamp(dipWhiteAlpha, 0, 1) + ")";
        sctx.fillRect(0, 0, sw, sh);
      }
      sctx.restore();
      ctx.drawImage(this.dipScratch, drawX, drawY, drawW, drawH);
    }

    _drawPlaceholder(ctx, w, h, label, color) {
      ctx.save();
      drawRoundedRectPath(ctx, -w / 2, -h / 2, w, h, Math.min(14, h * 0.1));
      ctx.fillStyle = "rgba(20, 20, 30, 0.72)";
      ctx.fill();
      ctx.strokeStyle = color || "#7C3AED";
      ctx.lineWidth = Math.max(2, this.logicalH / 320);
      ctx.setLineDash([8, 6]);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#E5E7EB";
      ctx.font = "600 " + Math.max(14, Math.round(this.logicalH / 36)) + 'px "Segoe UI", sans-serif';
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(label || "Loading…", 0, 0, Math.max(40, w - 16));
      ctx.restore();
    }

    _drawRichTextRun(ctx, text, x, y, drawStroke, strokeStyle, lineWidth, fillStyle) {
      const runs = splitTextEmojiRuns(text);
      let cursorX = x;
      for (let ri = 0; ri < runs.length; ri += 1) {
        const seg = runs[ri][0];
        const isEmoji = runs[ri][1];
        const segW = ctx.measureText(seg).width;
        if (drawStroke && !isEmoji) {
          ctx.strokeStyle = strokeStyle;
          ctx.lineWidth = lineWidth;
          ctx.lineJoin = "round";
          ctx.miterLimit = 2;
          ctx.strokeText(seg, cursorX, y);
        } else if (!drawStroke) {
          if (isEmoji) {
            ctx.save();
            ctx.shadowBlur = 0;
            ctx.shadowColor = "transparent";
            ctx.shadowOffsetX = 0;
            ctx.shadowOffsetY = 0;
            ctx.fillStyle = fillStyle;
            ctx.fillText(seg, cursorX, y);
            ctx.restore();
          } else {
            ctx.fillStyle = fillStyle;
            ctx.fillText(seg, cursorX, y);
          }
        }
        cursorX += segW;
      }
    }

    _computeCaptionMotion(motion, progress, fontPx, scaleFactor) {
      const m = String(motion || "none").trim().toLowerCase();
      const p = clamp(progress, 0, 1);
      const eOut = applyEasing(p, "ease_out");
      if (m === "fade") {
        return { alpha: lerp(0.2, 1.0, eOut), dy: 0, scale: 1.0, blur: 0 };
      }
      if (m === "slide_up") {
        return {
          alpha: lerp(0.25, 1.0, eOut),
          dy: (1 - eOut) * 0.45 * fontPx,
          scale: 1.0,
          blur: 0
        };
      }
      if (m === "pop") {
        const sc = p < 0.55 ? lerp(0.78, 1.16, p / 0.55) : lerp(1.16, 1.0, (p - 0.55) / 0.45);
        return { alpha: 1.0, dy: 0, scale: sc, blur: 0 };
      }
      if (m === "zoom_in") {
        return {
          alpha: lerp(0.3, 1.0, eOut),
          dy: 0,
          scale: lerp(0.65, 1.0, eOut),
          blur: 0
        };
      }
      if (m === "blur_rise") {
        return {
          alpha: lerp(0.25, 1.0, eOut),
          dy: (1 - eOut) * 0.35 * fontPx,
          scale: 1.0,
          blur: (1 - eOut) * 6.0 * scaleFactor
        };
      }
      if (m === "blur_grow") {
        return {
          alpha: lerp(0.25, 1.0, eOut),
          dy: 0,
          scale: lerp(0.78, 1.0, eOut),
          blur: (1 - eOut) * 7.0 * scaleFactor
        };
      }
      return { alpha: 1.0, dy: 0, scale: 1.0, blur: 0 };
    }

    _renderCaptions(ctx, outW, outH) {
      const burn = this.project && this.project.caption_burn;
      const sz = resolveSafeZone(burn && burn.safe_zone_profile, outW, outH);
      this.lastSafeZone = sz;

      if (!burn || !burn.enabled) {
        this.lastCaptionBox = null;
        this._emitSafeZoneStatus({
          active: false,
          safe: true,
          profileId: sz.profileId,
          profileLabel: sz.profileLabel,
          message: "",
          captionBox: null,
          safeRect: sz.rect
        });
        return;
      }

      const words = this.retimedWords;
      if (!Array.isArray(words) || words.length === 0) {
        this.lastCaptionBox = null;
        this._emitSafeZoneStatus(this._evaluateCaptionSafeZone(null, sz));
        return;
      }

      const mode = String(burn.mode || "phrases").trim().toLowerCase() === "one_word" ? "one_word" : "phrases";
      const cues = buildCaptionCues(words, mode, burn.max_words_per_cue);
      const active = findActiveCaptionCue(cues, this.editedTime);
      if (!active || !active.words || active.words.length === 0) {
        this.lastCaptionBox = null;
        this._emitSafeZoneStatus(this._evaluateCaptionSafeZone(null, sz));
        return;
      }

      const activeCue = active.words;
      const activeWordIdx = active.activeWordIdx;
      const wordProgress = active.wordProgress;

      const scaleFactor = outH / 720;
      const fontPx = Math.max(14, Math.round((Number(burn.font_size) || 48) * scaleFactor));
      const lineSpacing = clamp(numOr(burn.line_spacing, 1.22), 0.9, 2.0);
      const lineStep = fontPx * lineSpacing;
      const lineGap = Math.max(0, lineStep - fontPx);
      const uppercase = Boolean(burn.uppercase);
      const fontStack = getCaptionFontStack(burn.font_family);
      const textColor = String(burn.color || "#FFFFFF");
      const rawHighlight = String(burn.highlight_mode || "colour").trim().toLowerCase();
      const highlightMode = rawHighlight === "color" ? "colour" : rawHighlight === "pill" || rawHighlight === "none" ? rawHighlight : "colour";
      const activeColor = String(burn.active_color || "#22C55E");
      const activeBgColor = String(burn.active_bg_color || "#7C3AED");
      const outlineWidth = Math.max(0, numOr(burn.outline_width, 0));
      const outlineColor = String(burn.outline_color || "#000000");
      const glowStrength = Math.max(0, numOr(burn.glow_strength, 0));
      const glowColor = String(burn.glow_color || "#38BDF8");
      const shadowStrength = Math.max(0, numOr(burn.shadow_strength, 0));
      const legacyBgEnabled = burn.bg_enabled === undefined ? numOr(burn.bg_opacity, 0) > 0.01 && !burn.preset : Boolean(burn.bg_enabled);
      const bgOpacity = clamp(numOr(burn.bg_opacity, 0.72), 0, 1);
      const bgEnabled = legacyBgEnabled && bgOpacity > 0.01;
      const bgColor = String(burn.bg_color || "#111118");
      const rawBgStyle = String(burn.bg_style || "pill").trim().toLowerCase();
      const bgStyle = rawBgStyle === "ribbon" || rawBgStyle === "slant" || rawBgStyle === "stripe" ? rawBgStyle : "pill";
      const opacity = clamp(numOr(burn.opacity, 1.0), 0.05, 1.0);
      const rotationDeg = clamp(numOr(burn.rotation, 0.0), -45, 45);
      const rotRad = (rotationDeg * Math.PI) / 180;
      const motion = String(burn.motion || "none").trim().toLowerCase();

      const xPos = clamp(numOr(burn.x_pos, 0.5), 0.04, 0.96);
      const yPos = clamp(numOr(burn.y_pos, 0.8), 0.04, 0.96);
      const cx = outW * xPos;
      const cy = outH * yPos;

      const displayTexts = activeCue.map((w) => {
        const raw = String(w.text || "");
        return uppercase ? raw.toUpperCase() : raw;
      });

      const padX = Math.max(12, Math.round(fontPx * 0.46));
      const padY = Math.max(7, Math.round(fontPx * 0.25));

      ctx.save();
      ctx.font = "700 " + fontPx + "px " + fontStack;
      ctx.textBaseline = "middle";
      ctx.textAlign = "left";

      const spaceW = Math.max(4, ctx.measureText(" ").width);
      const tokenWidths = displayTexts.map((txt) => ctx.measureText(txt || " ").width);
      const effSafeRight = sz.active
        ? (sz.stepY !== null && yPos >= sz.stepY - 0.05 ? sz.rightLower : sz.rightUpper)
        : 0.94;
      const safeSpanW = sz.active ? Math.min(0.88, Math.max(0.45, effSafeRight - sz.left - 0.02)) : 0.88;
      const maxLineW = Math.max(80, Math.floor(outW * safeSpanW));

      const lines = [];
      let curLine = [];
      let curW = 0;
      for (let i = 0; i < tokenWidths.length; i += 1) {
        const tw = tokenWidths[i];
        const addW = curLine.length === 0 ? tw : spaceW + tw;
        if (curLine.length > 0 && curW + addW > maxLineW) {
          lines.push(curLine);
          curLine = [i];
          curW = tw;
        } else {
          curLine.push(i);
          curW += addW;
        }
      }
      if (curLine.length > 0) lines.push(curLine);

      const lineWList = lines.map(
        (ln) => ln.reduce((acc, idx) => acc + tokenWidths[idx], 0) + spaceW * Math.max(0, ln.length - 1)
      );
      const maxW = lineWList.reduce((acc, v) => Math.max(acc, v), 0);
      const extraPad = Math.max(outlineWidth * scaleFactor, 0);
      const textBlockW = maxW + padX * 2 + extraPad * 2;
      const boxW = Math.min(outW * 0.96, textBlockW);
      const boxH = lines.length * fontPx + Math.max(0, lines.length - 1) * lineGap + padY * 2 + extraPad * 1.4;

      const animateWholeCue = mode === "one_word" || highlightMode === "none";
      const motionState = this._computeCaptionMotion(motion, wordProgress, fontPx, scaleFactor);

      ctx.translate(cx, cy);
      ctx.rotate(rotRad);
      ctx.globalAlpha = opacity * (animateWholeCue ? motionState.alpha : 1.0);

      if (animateWholeCue && motion !== "none") {
        ctx.translate(0, motionState.dy);
        ctx.scale(motionState.scale, motionState.scale);
        if (motionState.blur > 0.15 && "filter" in ctx) {
          ctx.filter = "blur(" + motionState.blur.toFixed(2) + "px)";
        }
      }

      // Draw caption background style
      if (bgEnabled) {
        const bgRgba = hexToRgba(bgColor, bgOpacity);
        ctx.save();
        if (bgStyle === "ribbon") {
          const ribW = Math.max(outW, boxW) * 1.45;
          ctx.fillStyle = bgRgba;
          ctx.fillRect(-ribW / 2, -boxH / 2, ribW, boxH);
        } else if (bgStyle === "slant") {
          const slW = boxW + padX * 0.7;
          const sk = Math.round(boxH * 0.22);
          ctx.beginPath();
          ctx.moveTo(-slW / 2 + sk, -boxH / 2);
          ctx.lineTo(slW / 2 + sk, -boxH / 2);
          ctx.lineTo(slW / 2 - sk, boxH / 2);
          ctx.lineTo(-slW / 2 - sk, boxH / 2);
          ctx.closePath();
          ctx.fillStyle = bgRgba;
          ctx.fill();
        } else if (bgStyle === "stripe") {
          ctx.fillStyle = bgRgba;
          ctx.fillRect(-boxW / 2, -boxH / 2, boxW, boxH);
        } else {
          // pill
          const pillRad = Math.min(Math.max(4, Math.round(14 * scaleFactor)), boxH / 2);
          drawRoundedRectPath(ctx, -boxW / 2, -boxH / 2, boxW, boxH, pillRad);
          ctx.fillStyle = bgRgba;
          ctx.fill();
        }
        ctx.restore();
      }

      // Render lines & words
      const strokePx = outlineWidth * scaleFactor * 2;
      let yCur = -boxH / 2 + padY + extraPad * 0.7 + fontPx / 2;
      for (let li = 0; li < lines.length; li += 1) {
        const ln = lines[li];
        const lw = lineWList[li];
        let cursorX = -lw / 2;
        for (let k = 0; k < ln.length; k += 1) {
          const idx = ln[k];
          const tw = tokenWidths[idx];
          const wordText = displayTexts[idx];
          const isActive = idx === activeWordIdx;
          const wordCenterX = cursorX + tw / 2;
          const wordFill = isActive && highlightMode === "colour" ? activeColor : isActive && highlightMode === "pill" ? activeColor : textColor;

          ctx.save();
          ctx.translate(wordCenterX, yCur);
          if (isActive && !animateWholeCue && motion !== "none") {
            ctx.translate(0, motionState.dy);
            ctx.scale(motionState.scale, motionState.scale);
            ctx.globalAlpha *= motionState.alpha;
            if (motionState.blur > 0.15 && "filter" in ctx) {
              ctx.filter = "blur(" + motionState.blur.toFixed(2) + "px)";
            }
          }

          // Active word pill background
          if (isActive && highlightMode === "pill") {
            const pPadX = Math.max(6, Math.round(fontPx * 0.22));
            const pPadY = Math.max(3, Math.round(fontPx * 0.12));
            const pW = tw + pPadX * 2;
            const pH = fontPx + pPadY * 2;
            const pRad = Math.min(Math.max(4, Math.round(fontPx * 0.22)), pH / 2);
            drawRoundedRectPath(ctx, -pW / 2, -pH / 2, pW, pH, pRad);
            ctx.fillStyle = activeBgColor;
            ctx.fill();
          }

          const drawX = -tw / 2;

          // Glow halo
          if (glowStrength > 0.05) {
            ctx.save();
            ctx.shadowColor = glowColor;
            ctx.shadowBlur = glowStrength * scaleFactor * 1.4;
            ctx.shadowOffsetX = 0;
            ctx.shadowOffsetY = 0;
            this._drawRichTextRun(ctx, wordText, drawX, 0, false, outlineColor, strokePx, wordFill);
            ctx.restore();
          }

          // Drop shadow + outline
          if (outlineWidth > 0.05) {
            ctx.save();
            if (shadowStrength > 0.05) {
              ctx.shadowColor = "rgba(0, 0, 0, 0.72)";
              ctx.shadowBlur = shadowStrength * scaleFactor * 1.1;
              ctx.shadowOffsetX = shadowStrength * scaleFactor * 0.28;
              ctx.shadowOffsetY = shadowStrength * scaleFactor * 0.36;
            }
            this._drawRichTextRun(ctx, wordText, drawX, 0, true, outlineColor, strokePx, wordFill);
            ctx.restore();
          } else if (shadowStrength > 0.05) {
            ctx.save();
            ctx.shadowColor = "rgba(0, 0, 0, 0.72)";
            ctx.shadowBlur = shadowStrength * scaleFactor * 1.1;
            ctx.shadowOffsetX = shadowStrength * scaleFactor * 0.28;
            ctx.shadowOffsetY = shadowStrength * scaleFactor * 0.36;
            this._drawRichTextRun(ctx, wordText, drawX, 0, false, outlineColor, strokePx, wordFill);
            ctx.restore();
          }

          // Crisp foreground text + full-colour emojis
          this._drawRichTextRun(ctx, wordText, drawX, 0, false, outlineColor, strokePx, wordFill);
          ctx.restore();

          cursorX += tw + spaceW;
        }
        yCur += lineStep;
      }
      ctx.restore();

      // Compute rotated bounding box for hit-testing & safe zone evaluation
      const hw = boxW / 2;
      const hh = boxH / 2;
      const rCos = Math.abs(Math.cos(rotRad));
      const rSin = Math.abs(Math.sin(rotRad));
      const aabbHW = hw * rCos + hh * rSin;
      const aabbHH = hw * rSin + hh * rCos;
      const boxNorm = {
        left: (cx - aabbHW) / outW,
        right: (cx + aabbHW) / outW,
        top: (cy - aabbHH) / outH,
        bottom: (cy + aabbHH) / outH,
        cxNorm: cx / outW,
        cyNorm: cy / outH,
        wNorm: (aabbHW * 2) / outW,
        hNorm: (aabbHH * 2) / outH
      };
      this.lastCaptionBox = boxNorm;
      this._emitSafeZoneStatus(this._evaluateCaptionSafeZone(boxNorm, sz));

      // Push draggable caption hitBox (top-most body; clip handles still take priority!)
      this.hitBoxes.push({
        target: { type: "caption" },
        cx: cx,
        cy: cy,
        w: boxW,
        h: boxH,
        rotation: rotationDeg,
        locked: false,
        currentX: xPos,
        currentY: yPos,
        currentRotation: rotationDeg,
        currentScale: 1.0,
        currentOpacity: opacity,
        hasKeyframes: false,
        offsetSec: 0,
        baseDefaults: { x: xPos, y: yPos, scale: 1.0, rotation: rotationDeg, opacity: opacity },
        kind: "caption"
      });
    }

    _renderMotionPath(ctx, target, scaleX, scaleY) {
      const obj = this._getTargetObject(target, false);
      if (!obj || !Array.isArray(obj.keyframes) || obj.keyframes.length < 2) return;

      const sorted = obj.keyframes.slice().sort((a, b) => {
        return (Number(a && a.time_offset_sec) || 0) - (Number(b && b.time_offset_sec) || 0);
      });
      const curOffset =
        target.type === "main"
          ? Math.max(0, Number(this.editedTime) || 0)
          : clamp(
              (Number(this.editedTime) || 0) - (Number(obj.start_sec) || 0),
              0,
              Math.max(0.05, Number(obj.duration_sec) || 0.05)
            );

      const pts = sorted.map((kf) => ({
        x: numOr(kf.x, 0.5) * this.logicalW * scaleX,
        y: numOr(kf.y, 0.5) * this.logicalH * scaleY,
        t: numOr(kf.time_offset_sec, 0)
      }));

      ctx.save();
      // Subtle contrast shadow path
      ctx.beginPath();
      ctx.moveTo(pts[0].x, pts[0].y);
      for (let i = 1; i < pts.length; i += 1) {
        ctx.lineTo(pts[i].x, pts[i].y);
      }
      ctx.setLineDash([6, 5]);
      ctx.strokeStyle = "rgba(0, 0, 0, 0.45)";
      ctx.lineWidth = 3;
      ctx.stroke();

      // Violet dashed tween path
      ctx.strokeStyle = "rgba(167, 139, 250, 0.88)";
      ctx.lineWidth = 1.6;
      ctx.stroke();
      ctx.setLineDash([]);

      // Tiny diamond nodes at each keyframe (x, y)
      for (let i = 0; i < pts.length; i += 1) {
        const pt = pts[i];
        const isCurrent = Math.abs(pt.t - curOffset) <= 0.05;
        const r = isCurrent ? 5.5 : 4.2;
        ctx.save();
        ctx.translate(pt.x, pt.y);
        ctx.rotate(Math.PI / 4);
        ctx.fillStyle = isCurrent ? "#FACC15" : "#FFFFFF";
        ctx.strokeStyle = isCurrent ? "#111118" : "#7C3AED";
        ctx.lineWidth = 1.8;
        ctx.fillRect(-r, -r, r * 2, r * 2);
        ctx.strokeRect(-r, -r, r * 2, r * 2);
        ctx.restore();
      }
      ctx.restore();
    }

    _renderSafeZoneOverlay(ctx) {
      if (!this.showSafeZones) return;
      const sz = this.lastSafeZone || resolveSafeZone(this.project && this.project.caption_burn && this.project.caption_burn.safe_zone_profile, this.logicalW, this.logicalH);
      if (!sz || !sz.active || !Array.isArray(sz.polygon) || sz.polygon.length < 3) return;

      const W = this.displayW;
      const H = this.displayH;
      const pts = sz.polygon.map((p) => ({ x: p[0] * W, y: p[1] * H }));

      ctx.save();
      // Subtle translucent red tint outside the safe polygon using even-odd fill rule
      ctx.beginPath();
      ctx.rect(0, 0, W, H);
      ctx.moveTo(pts[0].x, pts[0].y);
      for (let i = 1; i < pts.length; i += 1) {
        ctx.lineTo(pts[i].x, pts[i].y);
      }
      ctx.closePath();
      ctx.fillStyle = "rgba(239, 68, 68, 0.14)";
      ctx.fill("evenodd");

      // Crisp dashed amber border around exact safe zone polygon
      ctx.beginPath();
      ctx.moveTo(pts[0].x, pts[0].y);
      for (let i = 1; i < pts.length; i += 1) {
        ctx.lineTo(pts[i].x, pts[i].y);
      }
      ctx.closePath();
      ctx.strokeStyle = "#F59E0B";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([6, 4]);
      ctx.stroke();
      ctx.setLineDash([]);

      // Top-left label pill inside safe box
      const label = "Safe area · " + sz.profileLabel;
      ctx.font = '600 10.5px "Segoe UI", system-ui, sans-serif';
      const lw = ctx.measureText(label).width;
      const lx = clamp(pts[0].x + 6, 4, Math.max(4, W - lw - 16));
      const ly = clamp(pts[0].y + 6, 4, Math.max(4, H - 22));
      drawRoundedRectPath(ctx, lx, ly, lw + 10, 17, 4);
      ctx.fillStyle = "rgba(17, 17, 24, 0.78)";
      ctx.fill();
      ctx.fillStyle = "#FBBF24";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(label, lx + 5, ly + 8.5);

      // Subtle helper label in bottom danger margin if tall enough and clear of caption text
      const botY = sz.bottom * H;
      const botMargin = H - botY;
      if (botMargin >= 22) {
        const labelYNorm = (botY + botMargin / 2) / Math.max(1, H);
        const cb = this.lastCaptionBox;
        const overlapsCap =
          cb &&
          cb.bottom >= labelYNorm - 0.045 &&
          cb.top <= labelYNorm + 0.045 &&
          cb.right >= 0.30 &&
          cb.left <= 0.70;
        if (!overlapsCap) {
          const marginLabel = sz.profileId === "landscape_16_9" ? "Player controls" : "Platform UI";
          ctx.font = '600 10px "Segoe UI", system-ui, sans-serif';
          ctx.fillStyle = "rgba(254, 202, 202, 0.85)";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(marginLabel, W / 2, botY + botMargin / 2);
        }
      }
      ctx.restore();
    }

    _renderSelectionOverlay(ctx, scaleX, scaleY) {
      // Preview-only Safe Zone overlay (never exported)
      this._renderSafeZoneOverlay(ctx);

      // Snap guide lines (logical coordinates mapped to display pixels)
      if (this.snapGuides.x || this.snapGuides.y) {
        ctx.save();
        ctx.strokeStyle = "rgba(236, 72, 153, 0.92)";
        ctx.lineWidth = 1.5;
        ctx.setLineDash([5, 4]);
        if (this.snapGuides.x) {
          const gx = (this.logicalW * 0.5) * scaleX;
          ctx.beginPath();
          ctx.moveTo(gx, 0);
          ctx.lineTo(gx, this.displayH);
          ctx.stroke();
        }
        if (this.snapGuides.y) {
          const gy = (this.logicalH * 0.5) * scaleY;
          ctx.beginPath();
          ctx.moveTo(0, gy);
          ctx.lineTo(this.displayW, gy);
          ctx.stroke();
        }
        ctx.restore();
      }

      // Highlight caption outline & readout while actively dragging caption
      if (this.dragState && this.dragState.target && this.dragState.target.type === "caption") {
        const capBox = this._findHitBoxForTarget({ type: "caption" });
        if (capBox) {
          const ccx = capBox.cx * scaleX;
          const ccy = capBox.cy * scaleY;
          const chw = (capBox.w * scaleX) / 2;
          const chh = (capBox.h * scaleY) / 2;
          const crad = (capBox.rotation * Math.PI) / 180;
          ctx.save();
          ctx.translate(ccx, ccy);
          ctx.rotate(crad);
          ctx.strokeStyle = "rgba(0, 0, 0, 0.55)";
          ctx.lineWidth = 3;
          ctx.strokeRect(-chw, -chh, chw * 2, chh * 2);
          ctx.strokeStyle = "#F59E0B";
          ctx.lineWidth = 1.6;
          ctx.setLineDash([5, 3]);
          ctx.strokeRect(-chw, -chh, chw * 2, chh * 2);
          ctx.setLineDash([]);
          ctx.restore();

          if (this.dragState.badge) {
            ctx.save();
            ctx.font = '600 11px ui-monospace, "Cascadia Code", Consolas, monospace';
            const txt = this.dragState.badge;
            const tw = ctx.measureText(txt).width;
            const bw = tw + 14;
            const bh = 22;
            const bx = clamp(ccx - bw / 2, 6, this.displayW - bw - 6);
            const by = clamp(ccy - chh - 30, 6, this.displayH - bh - 6);
            drawRoundedRectPath(ctx, bx, by, bw, bh, 6);
            ctx.fillStyle = "rgba(17, 17, 24, 0.88)";
            ctx.fill();
            ctx.strokeStyle = "rgba(245, 158, 11, 0.85)";
            ctx.lineWidth = 1;
            ctx.stroke();
            ctx.fillStyle = "#FFFFFF";
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillText(txt, bx + bw / 2, by + bh / 2);
            ctx.restore();
          }
        }
      }

      if (!this.selected) return;
      const box = this._findHitBoxForTarget(this.selected);
      if (!box) return;

      // Dashed motion path connecting keyframe (x, y) positions with diamond nodes
      this._renderMotionPath(ctx, this.selected, scaleX, scaleY);

      const cx = box.cx * scaleX;
      const cy = box.cy * scaleY;
      const hw = (box.w * scaleX) / 2;
      const hh = (box.h * scaleY) / 2;
      const rad = (box.rotation * Math.PI) / 180;
      const handleSize = 9;
      const rotOffset = 26;

      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(rad);

      // Outer contrast stroke + crisp selection border
      ctx.strokeStyle = "rgba(0, 0, 0, 0.55)";
      ctx.lineWidth = 3.2;
      ctx.strokeRect(-hw, -hh, hw * 2, hh * 2);

      ctx.strokeStyle = box.locked ? "#F59E0B" : "#A78BFA";
      ctx.lineWidth = 1.6;
      if (box.locked) {
        ctx.setLineDash([6, 4]);
      }
      ctx.strokeRect(-hw, -hh, hw * 2, hh * 2);
      ctx.setLineDash([]);

      if (!box.locked) {
        // Stem to rotation handle
        ctx.beginPath();
        ctx.moveTo(0, -hh);
        ctx.lineTo(0, -hh - rotOffset);
        ctx.strokeStyle = "#A78BFA";
        ctx.lineWidth = 1.6;
        ctx.stroke();

        // Top rotation knob
        ctx.beginPath();
        ctx.arc(0, -hh - rotOffset, 6.2, 0, Math.PI * 2);
        ctx.fillStyle = "#FFFFFF";
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = "#7C3AED";
        ctx.stroke();

        // 4 corner resize handles
        const corners = [
          [-hw, -hh],
          [hw, -hh],
          [hw, hh],
          [-hw, hh]
        ];
        for (let i = 0; i < corners.length; i += 1) {
          const px = corners[i][0];
          const py = corners[i][1];
          ctx.fillStyle = "#FFFFFF";
          ctx.strokeStyle = "#7C3AED";
          ctx.lineWidth = 2;
          ctx.fillRect(px - handleSize / 2, py - handleSize / 2, handleSize, handleSize);
          ctx.strokeRect(px - handleSize / 2, py - handleSize / 2, handleSize, handleSize);
        }
      }

      // Subtle center crosshair
      ctx.strokeStyle = "rgba(167, 139, 250, 0.72)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(-5, 0);
      ctx.lineTo(5, 0);
      ctx.moveTo(0, -5);
      ctx.lineTo(0, 5);
      ctx.stroke();

      ctx.restore();

      // Live readout badge while dragging
      if (this.dragState && this.dragState.badge) {
        ctx.save();
        ctx.font = '600 11px ui-monospace, "Cascadia Code", Consolas, monospace';
        const txt = this.dragState.badge;
        const tw = ctx.measureText(txt).width;
        const bw = tw + 14;
        const bh = 22;
        const bx = clamp(cx - bw / 2, 6, this.displayW - bw - 6);
        const by = clamp(cy - hh - rotOffset - 32, 6, this.displayH - bh - 6);
        drawRoundedRectPath(ctx, bx, by, bw, bh, 6);
        ctx.fillStyle = "rgba(17, 17, 24, 0.88)";
        ctx.fill();
        ctx.strokeStyle = "rgba(167, 139, 250, 0.75)";
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.fillStyle = "#FFFFFF";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(txt, bx + bw / 2, by + bh / 2);
        ctx.restore();
      }
    }

    render() {
      if (this._destroyed) return;
      this._syncCanvasDimensions();
      const ctx = this.ctx;
      const outW = this.logicalW;
      const outH = this.logicalH;
      const scaleX = this.displayW / outW;
      const scaleY = this.displayH / outH;

      this.hitBoxes = [];

      // Clear & draw in logical sequence coordinate space
      ctx.save();
      ctx.setTransform(this.dpr * scaleX, 0, 0, this.dpr * scaleY, 0, 0);

      const seq = (this.project && this.project.sequence) || {};
      const bgColor = String(seq.bg_color || "#000000");
      ctx.fillStyle = bgColor;
      ctx.fillRect(0, 0, outW, outH);

      // 1. V1 Main Movie
      const videoReady = this.video && this.video.readyState >= 2 && this.video.videoWidth > 0;
      const mainState = evaluateMainTransform(this.project, this.editedTime);
      const fitMode = String(seq.fit_mode || "fit").toLowerCase();

      if (videoReady) {
        const vw = this.video.videoWidth;
        const vh = this.video.videoHeight;

        if (fitMode === "blur_fill") {
          const cover = computeFitRect(vw, vh, outW, outH, "fill");
          ctx.save();
          if ("filter" in ctx) {
            ctx.filter = "blur(24px) saturate(1.15)";
          }
          const bleed = 1.08;
          ctx.drawImage(
            this.video,
            (outW - cover.w * bleed) / 2,
            (outH - cover.h * bleed) / 2,
            cover.w * bleed,
            cover.h * bleed
          );
          if ("filter" in ctx) {
            ctx.filter = "none";
          }
          ctx.fillStyle = "rgba(0, 0, 0, 0.12)";
          ctx.fillRect(0, 0, outW, outH);
          ctx.restore();
        }

        const baseRect = computeFitRect(vw, vh, outW, outH, fitMode === "blur_fill" ? "fit" : fitMode);
        const drawW = baseRect.w * mainState.scale;
        const drawH = baseRect.h * mainState.scale;
        const cx = outW * mainState.x;
        const cy = outH * mainState.y;

        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate((mainState.rotation * Math.PI) / 180);
        ctx.scale(mainState.flip_h ? -1 : 1, mainState.flip_v ? -1 : 1);
        ctx.globalAlpha = clamp(mainState.opacity, 0, 1);

        const filterParts = [];
        if (Math.abs(mainState.brightness - 1) > 0.01) {
          filterParts.push("brightness(" + mainState.brightness.toFixed(3) + ")");
        }
        if (Math.abs(mainState.contrast - 1) > 0.01) {
          filterParts.push("contrast(" + mainState.contrast.toFixed(3) + ")");
        }
        if (Math.abs(mainState.saturation - 1) > 0.01) {
          filterParts.push("saturate(" + mainState.saturation.toFixed(3) + ")");
        }
        if (filterParts.length > 0 && "filter" in ctx) {
          ctx.filter = filterParts.join(" ");
        }

        ctx.drawImage(this.video, -drawW / 2, -drawH / 2, drawW, drawH);
        ctx.restore();

        const mainTr = (this.project && this.project.main_video_transform) || {};
        this.hitBoxes.push({
          target: { type: "main" },
          cx: cx,
          cy: cy,
          w: drawW,
          h: drawH,
          rotation: mainState.rotation,
          locked: false,
          currentScale: mainState.scale,
          currentX: mainState.x,
          currentY: mainState.y,
          currentRotation: mainState.rotation,
          currentOpacity: mainState.opacity,
          hasKeyframes: Array.isArray(mainTr.keyframes) && mainTr.keyframes.length > 0,
          offsetSec: Math.max(0, Number(this.editedTime) || 0),
          baseDefaults: {
            x: mainState.x,
            y: mainState.y,
            scale: mainState.scale,
            rotation: mainState.rotation,
            opacity: mainState.opacity
          },
          kind: "main"
        });
      } else {
        // Subtle empty/loading frame guide
        ctx.save();
        ctx.strokeStyle = "rgba(255,255,255,0.08)";
        ctx.lineWidth = 2;
        ctx.strokeRect(2, 2, outW - 4, outH - 4);
        ctx.fillStyle = "rgba(255,255,255,0.42)";
        ctx.font = "500 " + Math.round(outH / 28) + 'px "Segoe UI", sans-serif';
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(this.project ? "Video preview ready" : "Open a video to preview", outW / 2, outH / 2);
        ctx.restore();
      }

      // 2. V2+ Visual Layers (bottom-to-top: index 0 = V2, index 1 = V3, ...)
      const layers = (this.project && this.project.visual_layers) || [];
      for (let li = 0; li < layers.length; li += 1) {
        const layer = layers[li];
        if (!layer || layer.visible === false) continue;
        const layerOpacity = clamp(layer.opacity !== undefined ? Number(layer.opacity) : 1.0, 0, 1);
        if (layerOpacity <= 0.001) continue;

        const clips = Array.isArray(layer.clips) ? layer.clips : [];
        for (let ci = 0; ci < clips.length; ci += 1) {
          const clip = clips[ci];
          const st = evaluateClipState(clip, this.editedTime);
          if (!st) continue;

          const effOpacity = clamp(st.opacity * layerOpacity, 0, 1);
          if (effOpacity <= 0.002) continue;

          let drawSource = null;
          let natW = 320;
          let natH = 180;
          let ready = false;

          if (clip.kind === "text") {
            const tc = this._getTextCanvas(clip);
            drawSource = tc.canvas;
            natW = tc.w;
            natH = tc.h;
            ready = true;
          } else if (clip.kind === "video") {
            const ve = this._getVideoEntry(clip, st.local_t);
            if (ve && ve.ready && ve.video.videoWidth > 0) {
              drawSource = ve.video;
              natW = ve.video.videoWidth;
              natH = ve.video.videoHeight;
              ready = true;
            }
          } else {
            // image or sticker
            const ie = this._getImageEntry(clip);
            if (ie && ie.ready && ie.img.naturalWidth > 0) {
              drawSource = ie.img;
              natW = ie.img.naturalWidth;
              natH = ie.img.naturalHeight;
              ready = true;
            }
          }

          let drawW;
          let drawH;
          if (clip.kind === "text") {
            drawW = natW * st.scale;
            drawH = natH * st.scale;
          } else {
            const clipFit = String(clip.fit_mode || "fit").toLowerCase();
            if (clipFit === "stretch" || clipFit === "fill") {
              const fitted = computeFitRect(natW, natH, outW, outH, clipFit);
              drawW = fitted.w * st.scale;
              drawH = fitted.h * st.scale;
            } else {
              // "fit" scales relative to sequence height/width keeping native aspect
              const fitted = computeFitRect(natW, natH, outW, outH, "fit");
              drawW = fitted.w * st.scale;
              drawH = fitted.h * st.scale;
            }
          }

          const cx = outW * st.x;
          const cy = outH * st.y;

          ctx.save();
          ctx.translate(cx, cy);
          ctx.rotate((st.rotation * Math.PI) / 180);

          // Apply wipe clip path if active (0.0 = fully visible, 1.0 = wiped out)
          const hasWipeIn = st.wipe_in_frac > 0.001;
          const hasWipeOut = st.wipe_out_frac > 0.001;
          if (hasWipeIn || hasWipeOut) {
            let left = -drawW / 2;
            let right = drawW / 2;
            if (hasWipeIn) {
              const vis = 1.0 - st.wipe_in_frac;
              if (st.wipe_in_dir === "right") {
                left = right - drawW * vis;
              } else {
                right = left + drawW * vis;
              }
            }
            if (hasWipeOut) {
              const vis = 1.0 - st.wipe_out_frac;
              if (st.wipe_out_dir === "left") {
                right = Math.min(right, -drawW / 2 + drawW * vis);
              } else {
                left = Math.max(left, drawW / 2 - drawW * vis);
              }
            }
            const clipW = Math.max(0, right - left);
            ctx.beginPath();
            ctx.rect(left, -drawH / 2, clipW, drawH);
            ctx.clip();
          }

          ctx.scale(st.flip_h ? -1 : 1, st.flip_v ? -1 : 1);
          ctx.globalAlpha = effOpacity;

          if (st.blur_px > 0.15 && "filter" in ctx) {
            ctx.filter = "blur(" + (st.blur_px * (outH / 720)).toFixed(2) + "px)";
          }

          if (ready && drawSource) {
            this._drawWithDip(
              ctx,
              drawSource,
              -drawW / 2,
              -drawH / 2,
              drawW,
              drawH,
              st.dip_black_alpha,
              st.dip_white_alpha
            );
          } else {
            this._drawPlaceholder(ctx, drawW, drawH, clip.name || clip.kind, layer.color);
          }
          ctx.restore();

          const clipBase = {
            x: numOr(clip.x, 0.5),
            y: numOr(clip.y, 0.5),
            scale: numOr(clip.scale, 0.45),
            rotation: numOr(clip.rotation, 0.0),
            opacity: numOr(clip.opacity, 1.0)
          };
          const clipHasKfs = Array.isArray(clip.keyframes) && clip.keyframes.length > 0;
          const rawVals = clipHasKfs ? evaluateKeyframes(clip.keyframes, st.local_t, clipBase) : clipBase;

          this.hitBoxes.push({
            target: { type: "clip", layerId: layer.id, clipId: clip.id },
            cx: cx,
            cy: cy,
            w: drawW,
            h: drawH,
            rotation: st.rotation,
            locked: Boolean(layer.locked),
            currentScale: clamp(rawVals.scale, 0.05, 5.0),
            currentX: rawVals.x,
            currentY: rawVals.y,
            currentRotation: rawVals.rotation,
            currentOpacity: clamp(rawVals.opacity, 0, 1),
            hasKeyframes: clipHasKfs,
            offsetSec: st.local_t,
            baseDefaults: {
              x: rawVals.x,
              y: rawVals.y,
              scale: clamp(rawVals.scale, 0.05, 5.0),
              rotation: rawVals.rotation,
              opacity: clamp(rawVals.opacity, 0, 1)
            },
            kind: clip.kind
          });
        }
      }

      // 3. Burned-in Kinetic Captions
      this._renderCaptions(ctx, outW, outH);
      ctx.restore();

      // 4. Interactive Selection Bounding Box & Snap Guides (in crisp CSS pixel space)
      ctx.save();
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      this._renderSelectionOverlay(ctx, scaleX, scaleY);
      ctx.restore();
    }

    _findHitBoxForTarget(target) {
      if (!target) return null;
      for (let i = this.hitBoxes.length - 1; i >= 0; i -= 1) {
        if (targetsEqual(this.hitBoxes[i].target, target)) {
          return this.hitBoxes[i];
        }
      }
      return null;
    }

    _toDisplayPoint(ev) {
      const rect = this.canvas.getBoundingClientRect();
      return {
        x: ev.clientX - rect.left,
        y: ev.clientY - rect.top
      };
    }

    _toLocalBoxPoint(dispPt, box, scaleX, scaleY) {
      const cx = box.cx * scaleX;
      const cy = box.cy * scaleY;
      const dx = dispPt.x - cx;
      const dy = dispPt.y - cy;
      const rad = -(box.rotation * Math.PI) / 180;
      const cos = Math.cos(rad);
      const sin = Math.sin(rad);
      return {
        lx: dx * cos - dy * sin,
        ly: dx * sin + dy * cos,
        hw: (box.w * scaleX) / 2,
        hh: (box.h * scaleY) / 2
      };
    }

    _hitTestHandle(dispPt, box, scaleX, scaleY) {
      if (!box || box.locked) return null;
      const local = this._toLocalBoxPoint(dispPt, box, scaleX, scaleY);
      const rotY = -local.hh - 26;
      if (Math.hypot(local.lx, local.ly - rotY) <= 11) {
        return "rotate";
      }
      const corners = [
        { id: "nw", x: -local.hw, y: -local.hh },
        { id: "ne", x: local.hw, y: -local.hh },
        { id: "se", x: local.hw, y: local.hh },
        { id: "sw", x: -local.hw, y: local.hh }
      ];
      for (let i = 0; i < corners.length; i += 1) {
        if (Math.abs(local.lx - corners[i].x) <= 9 && Math.abs(local.ly - corners[i].y) <= 9) {
          return corners[i].id;
        }
      }
      return null;
    }

    _hitTestBody(dispPt, scaleX, scaleY) {
      for (let i = this.hitBoxes.length - 1; i >= 0; i -= 1) {
        const box = this.hitBoxes[i];
        const local = this._toLocalBoxPoint(dispPt, box, scaleX, scaleY);
        if (Math.abs(local.lx) <= local.hw + 4 && Math.abs(local.ly) <= local.hh + 4) {
          return box;
        }
      }
      return null;
    }

    _updateCursor(dispPt) {
      if (this.dragState) {
        this.canvas.style.cursor = this.dragState.mode === "rotate" ? "grabbing" : "move";
        return;
      }
      const scaleX = this.displayW / this.logicalW;
      const scaleY = this.displayH / this.logicalH;
      const selBox = this._findHitBoxForTarget(this.selected);
      if (selBox && !selBox.locked) {
        const h = this._hitTestHandle(dispPt, selBox, scaleX, scaleY);
        if (h === "rotate") {
          this.canvas.style.cursor = "grab";
          return;
        }
        if (h === "nw" || h === "se") {
          this.canvas.style.cursor = "nwse-resize";
          return;
        }
        if (h === "ne" || h === "sw") {
          this.canvas.style.cursor = "nesw-resize";
          return;
        }
      }
      const hit = this._hitTestBody(dispPt, scaleX, scaleY);
      this.canvas.style.cursor = hit ? (hit.locked ? "not-allowed" : "move") : "default";
    }

    _getTargetObject(target, createMain) {
      if (!this.project || !target) return null;
      if (target.type === "main") {
        if (!this.project.main_video_transform && createMain) {
          this.project.main_video_transform = {};
        }
        return this.project.main_video_transform || null;
      }
      const layers = this.project.visual_layers || [];
      for (let i = 0; i < layers.length; i += 1) {
        if (layers[i].id === target.layerId) {
          const clips = layers[i].clips || [];
          for (let j = 0; j < clips.length; j += 1) {
            if (clips[j].id === target.clipId) {
              return clips[j];
            }
          }
        }
      }
      return null;
    }

    _applyLocalPatch(target, patch) {
      const obj = this._getTargetObject(target, true);
      if (!obj || !patch) return;
      Object.assign(obj, patch);
    }

    _buildPatchAndEval(target, rawPatch, offsetSec, baseDefaults, forceKeyframe) {
      const obj = this._getTargetObject(target, false);
      const base = baseDefaults || {
        x: obj ? numOr(obj.x, 0.5) : 0.5,
        y: obj ? numOr(obj.y, 0.5) : 0.5,
        scale: obj ? numOr(obj.scale, target.type === "main" ? 1.0 : 0.45) : 1.0,
        rotation: obj ? numOr(obj.rotation, 0.0) : 0.0,
        opacity: obj ? numOr(obj.opacity, 1.0) : 1.0
      };
      const liveEval = {
        x: rawPatch.x !== undefined ? rawPatch.x : base.x,
        y: rawPatch.y !== undefined ? rawPatch.y : base.y,
        scale: rawPatch.scale !== undefined ? rawPatch.scale : base.scale,
        rotation: rawPatch.rotation !== undefined ? rawPatch.rotation : base.rotation,
        opacity: rawPatch.opacity !== undefined ? rawPatch.opacity : base.opacity
      };
      const hasKfs = Boolean(
        forceKeyframe || (obj && Array.isArray(obj.keyframes) && obj.keyframes.length > 0)
      );
      if (!hasKfs) {
        return { patch: rawPatch, liveEval: liveEval };
      }
      const effOffset =
        offsetSec !== undefined
          ? offsetSec
          : target.type === "main"
            ? Math.max(0, Number(this.editedTime) || 0)
            : clamp(
                (Number(this.editedTime) || 0) - (obj ? numOr(obj.start_sec, 0) : 0),
                0,
                Math.max(0.05, obj ? numOr(obj.duration_sec, 0.05) : 0.05)
              );
      const updatedKfs = upsertKeyframeAtOffset(obj ? obj.keyframes : [], effOffset, rawPatch, base);
      return { patch: { keyframes: updatedKfs }, liveEval: liveEval };
    }

    _queueLiveEmit(target, patch, liveEval) {
      this._pendingLivePatch = { target: target, patch: patch, liveEval: liveEval };
      if (this._liveRafId !== null) return;
      this._liveRafId = window.requestAnimationFrame(() => {
        this._liveRafId = null;
        if (this._pendingLivePatch) {
          const item = this._pendingLivePatch;
          this._pendingLivePatch = null;
          this.onTransformLive(item.target, item.patch, item.liveEval);
        }
      });
    }

    _handlePointerDown(ev) {
      if (ev.button !== 0) return;
      const pt = this._toDisplayPoint(ev);
      const scaleX = this.displayW / this.logicalW;
      const scaleY = this.displayH / this.logicalH;

      // 1. Check handles on currently selected box first
      const selBox = this._findHitBoxForTarget(this.selected);
      if (selBox && !selBox.locked) {
        const handle = this._hitTestHandle(pt, selBox, scaleX, scaleY);
        if (handle) {
          ev.preventDefault();
          try {
            this.canvas.setPointerCapture(ev.pointerId);
          } catch (_e) {}
          const cx = selBox.cx * scaleX;
          const cy = selBox.cy * scaleY;
          this.dragState = {
            pointerId: ev.pointerId,
            mode: handle === "rotate" ? "rotate" : "resize",
            handle: handle,
            target: selBox.target,
            startPt: pt,
            startCenterDisp: { x: cx, y: cy },
            startDist: Math.max(12, Math.hypot(pt.x - cx, pt.y - cy)),
            startAngle: Math.atan2(pt.y - cy, pt.x - cx),
            startScale: selBox.currentScale || 1.0,
            startRotation: selBox.currentRotation !== undefined ? selBox.currentRotation : selBox.rotation || 0,
            hasKeyframes: Boolean(selBox.hasKeyframes),
            offsetSec: selBox.offsetSec,
            baseDefaults: Object.assign({}, selBox.baseDefaults),
            lastPatch: null,
            badge: ""
          };
          return;
        }
      }

      // 2. Hit test body (top-most layer wins)
      const hit = this._hitTestBody(pt, scaleX, scaleY);
      if (!hit) {
        this.selected = null;
        this.onSelect(null);
        this.render();
        return;
      }

      if (hit.target.type === "caption") {
        ev.preventDefault();
        try {
          this.canvas.setPointerCapture(ev.pointerId);
        } catch (_e) {}
        const rect = this.canvas.getBoundingClientRect();
        const canvasW = Math.max(1, rect.width || this.displayW);
        const canvasH = Math.max(1, rect.height || this.displayH);
        this.dragState = {
          pointerId: ev.pointerId,
          mode: "caption_move",
          target: hit.target,
          startPt: pt,
          startCanvasW: canvasW,
          startCanvasH: canvasH,
          startX: hit.currentX !== undefined ? hit.currentX : hit.cx / this.logicalW,
          startY: hit.currentY !== undefined ? hit.currentY : hit.cy / this.logicalH,
          lastPatch: null,
          badge: ""
        };
        this.render();
        return;
      }

      this.selected = hit.target;
      this.onSelect(hit.target);

      if (hit.locked) {
        this.render();
        return;
      }

      ev.preventDefault();
      try {
        this.canvas.setPointerCapture(ev.pointerId);
      } catch (_e) {}

      const rect = this.canvas.getBoundingClientRect();
      const canvasW = Math.max(1, rect.width || this.displayW);
      const canvasH = Math.max(1, rect.height || this.displayH);
      this.dragState = {
        pointerId: ev.pointerId,
        mode: "move",
        target: hit.target,
        startPt: pt,
        startCanvasW: canvasW,
        startCanvasH: canvasH,
        startX: hit.currentX !== undefined ? hit.currentX : hit.cx / this.logicalW,
        startY: hit.currentY !== undefined ? hit.currentY : hit.cy / this.logicalH,
        hasKeyframes: Boolean(hit.hasKeyframes),
        offsetSec: hit.offsetSec,
        baseDefaults: Object.assign({}, hit.baseDefaults),
        lastPatch: null,
        badge: ""
      };
      this.render();
    }

    _handlePointerMove(ev) {
      const pt = this._toDisplayPoint(ev);
      if (!this.dragState) {
        this._updateCursor(pt);
        return;
      }
      if (ev.pointerId !== this.dragState.pointerId) return;
      ev.preventDefault();

      const d = this.dragState;
      const snapThreshold = 0.018;
      this.snapGuides.x = false;
      this.snapGuides.y = false;

      let patch = null;
      if (d.mode === "caption_move") {
        const rect = this.canvas.getBoundingClientRect();
        const cw = Math.max(1, rect.width || d.startCanvasW || this.displayW);
        const ch = Math.max(1, rect.height || d.startCanvasH || this.displayH);
        const dx = (pt.x - d.startPt.x) / cw;
        const dy = (pt.y - d.startPt.y) / ch;
        let nx = clamp(d.startX + dx, 0.04, 0.96);
        let ny = clamp(d.startY + dy, 0.04, 0.96);
        if (Math.abs(nx - 0.5) <= snapThreshold) {
          nx = 0.5;
          this.snapGuides.x = true;
        }
        if (Math.abs(ny - 0.5) <= snapThreshold) {
          ny = 0.5;
          this.snapGuides.y = true;
        }
        const cxPatch = { x_pos: round4(nx), y_pos: round4(ny) };
        d.lastPatch = cxPatch;
        d.badge = "Caption " + Math.round(nx * 100) + "%, " + Math.round(ny * 100) + "%";
        if (this.project && this.project.caption_burn) {
          this.project.caption_burn.x_pos = cxPatch.x_pos;
          this.project.caption_burn.y_pos = cxPatch.y_pos;
        }
        this.render();
        return;
      } else if (d.mode === "move") {
        const rect = this.canvas.getBoundingClientRect();
        const cw = Math.max(1, rect.width || d.startCanvasW || this.displayW);
        const ch = Math.max(1, rect.height || d.startCanvasH || this.displayH);
        const dx = (pt.x - d.startPt.x) / cw;
        const dy = (pt.y - d.startPt.y) / ch;
        let nx = clamp(d.startX + dx, -0.5, 1.5);
        let ny = clamp(d.startY + dy, -0.5, 1.5);
        if (Math.abs(nx - 0.5) <= snapThreshold) {
          nx = 0.5;
          this.snapGuides.x = true;
        }
        if (Math.abs(ny - 0.5) <= snapThreshold) {
          ny = 0.5;
          this.snapGuides.y = true;
        }
        patch = { x: round4(nx), y: round4(ny) };
        d.badge = Math.round(nx * 100) + "%, " + Math.round(ny * 100) + "%";
      } else if (d.mode === "resize") {
        const dist = Math.max(8, Math.hypot(pt.x - d.startCenterDisp.x, pt.y - d.startCenterDisp.y));
        const ratio = dist / d.startDist;
        const maxScale = d.target.type === "main" ? 4.0 : 5.0;
        const ns = clamp(d.startScale * ratio, 0.05, maxScale);
        patch = { scale: round4(ns) };
        d.badge = Math.round(ns * 100) + "%";
      } else if (d.mode === "rotate") {
        const ang = Math.atan2(pt.y - d.startCenterDisp.y, pt.x - d.startCenterDisp.x);
        const deltaDeg = ((ang - d.startAngle) * 180) / Math.PI;
        let nr = d.startRotation + deltaDeg;
        while (nr > 180) nr -= 360;
        while (nr < -180) nr += 360;
        const snapAngles = [0, 45, 90, 135, 180, -45, -90, -135, -180];
        for (let i = 0; i < snapAngles.length; i += 1) {
          if (Math.abs(nr - snapAngles[i]) <= 3.0) {
            nr = snapAngles[i] === -180 ? 180 : snapAngles[i];
            break;
          }
        }
        patch = { rotation: round1(nr) };
        d.badge = round1(nr) + "°";
      }

      if (patch) {
        const built = this._buildPatchAndEval(d.target, patch, d.offsetSec, d.baseDefaults, d.hasKeyframes);
        d.lastPatch = built.patch;
        this._applyLocalPatch(d.target, built.patch);
        this.render();
        this._queueLiveEmit(d.target, built.patch, built.liveEval);
      }
    }

    _handlePointerUp(ev) {
      if (!this.dragState || ev.pointerId !== this.dragState.pointerId) return;
      const d = this.dragState;
      this.dragState = null;
      this.snapGuides.x = false;
      this.snapGuides.y = false;
      try {
        this.canvas.releasePointerCapture(ev.pointerId);
      } catch (_e) {}
      if (this._liveRafId !== null) {
        window.cancelAnimationFrame(this._liveRafId);
        this._liveRafId = null;
        this._pendingLivePatch = null;
      }
      if (d.lastPatch) {
        if (d.mode === "caption_move") {
          if (this.onCaptionCommit) {
            this.onCaptionCommit({ x_pos: d.lastPatch.x_pos, y_pos: d.lastPatch.y_pos });
          }
        } else {
          this.onTransformCommit(d.target, d.lastPatch);
        }
      }
      this.render();
    }

    destroy() {
      this._destroyed = true;
      if (this._rafId !== null) {
        window.cancelAnimationFrame(this._rafId);
        this._rafId = null;
      }
      if (this._liveRafId !== null) {
        window.cancelAnimationFrame(this._liveRafId);
        this._liveRafId = null;
      }
      if (this._resizeObs) {
        this._resizeObs.disconnect();
        this._resizeObs = null;
      }
      this.canvas.removeEventListener("pointerdown", this._onPointerDown);
      this.canvas.removeEventListener("pointermove", this._onPointerMove);
      this.canvas.removeEventListener("pointerup", this._onPointerUp);
      this.canvas.removeEventListener("pointercancel", this._onPointerUp);
      window.removeEventListener("resize", this._onWindowResize);

      this.videoPool.forEach((entry) => {
        try {
          entry.video.pause();
          entry.video.removeAttribute("src");
          entry.video.load();
        } catch (_e) {}
      });
      this.videoPool.clear();
      this.imageCache.clear();
      this.textCache.clear();
    }
  }

  window.CutKingVisualStage = {
    TRANSITION_CATALOG: TRANSITION_CATALOG,
    TRANSITION_MAP: TRANSITION_MAP,
    MOTION_PRESETS: MOTION_PRESETS,
    EASINGS: EASINGS,
    EASING_LABELS: EASING_LABELS,
    CAPTION_FONTS: CAPTION_FONTS,
    SAFE_ZONE_PROFILES: SAFE_ZONE_PROFILES,
    resolveSafeZone: resolveSafeZone,
    buildCaptionCues: buildCaptionCues,
    findActiveCaptionCue: findActiveCaptionCue,
    splitTextEmojiRuns: splitTextEmojiRuns,
    applyEasing: applyEasing,
    evaluateKeyframes: evaluateKeyframes,
    upsertKeyframeAtOffset: upsertKeyframeAtOffset,
    evaluateMainTransform: evaluateMainTransform,
    evaluateClipState: evaluateClipState,
    VisualStageCompositor: VisualStageCompositor
  };
})();
