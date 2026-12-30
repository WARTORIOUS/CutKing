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

  function round1(v) {
    return Math.round(Number(v || 0) * 10) / 10;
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
      x: defaults && Number.isFinite(Number(defaults.x)) ? Number(defaults.x) : 0.5,
      y: defaults && Number.isFinite(Number(defaults.y)) ? Number(defaults.y) : 0.5,
      scale: defaults && Number.isFinite(Number(defaults.scale)) ? Number(defaults.scale) : 1.0,
      rotation: defaults && Number.isFinite(Number(defaults.rotation)) ? Number(defaults.rotation) : 0.0,
      opacity: defaults && Number.isFinite(Number(defaults.opacity)) ? Number(defaults.opacity) : 1.0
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
        x: first.x !== undefined ? Number(first.x) : base.x,
        y: first.y !== undefined ? Number(first.y) : base.y,
        scale: first.scale !== undefined ? Number(first.scale) : base.scale,
        rotation: first.rotation !== undefined ? Number(first.rotation) : base.rotation,
        opacity: first.opacity !== undefined ? Number(first.opacity) : base.opacity
      };
    }
    const last = sorted[sorted.length - 1];
    if (t >= (Number(last.time_offset_sec) || 0)) {
      return {
        x: last.x !== undefined ? Number(last.x) : base.x,
        y: last.y !== undefined ? Number(last.y) : base.y,
        scale: last.scale !== undefined ? Number(last.scale) : base.scale,
        rotation: last.rotation !== undefined ? Number(last.rotation) : base.rotation,
        opacity: last.opacity !== undefined ? Number(last.opacity) : base.opacity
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
          x: lerp(a.x !== undefined ? Number(a.x) : base.x, b.x !== undefined ? Number(b.x) : base.x, e),
          y: lerp(a.y !== undefined ? Number(a.y) : base.y, b.y !== undefined ? Number(b.y) : base.y, e),
          scale: lerp(
            a.scale !== undefined ? Number(a.scale) : base.scale,
            b.scale !== undefined ? Number(b.scale) : base.scale,
            e
          ),
          rotation: lerp(
            a.rotation !== undefined ? Number(a.rotation) : base.rotation,
            b.rotation !== undefined ? Number(b.rotation) : base.rotation,
            e
          ),
          opacity: lerp(
            a.opacity !== undefined ? Number(a.opacity) : base.opacity,
            b.opacity !== undefined ? Number(b.opacity) : base.opacity,
            e
          )
        };
      }
    }
    return base;
  }

  function evaluateMainTransform(transformOrProject, editedT) {
    const tr =
      transformOrProject && transformOrProject.main_video_transform
        ? transformOrProject.main_video_transform
        : transformOrProject || {};
    const defaults = {
      x: tr.x !== undefined ? Number(tr.x) : 0.5,
      y: tr.y !== undefined ? Number(tr.y) : 0.5,
      scale: tr.scale !== undefined ? Number(tr.scale) : 1.0,
      rotation: tr.rotation !== undefined ? Number(tr.rotation) : 0.0,
      opacity: tr.opacity !== undefined ? Number(tr.opacity) : 1.0
    };
    const vals =
      Array.isArray(tr.keyframes) && tr.keyframes.length > 0
        ? evaluateKeyframes(tr.keyframes, Number(editedT) || 0, defaults)
        : defaults;
    return {
      x: vals.x,
      y: vals.y,
      scale: Math.max(0.05, vals.scale),
      rotation: vals.rotation,
      opacity: clamp(vals.opacity, 0, 1),
      flip_h: Boolean(tr.flip_h),
      flip_v: Boolean(tr.flip_v),
      brightness: clamp(tr.brightness !== undefined ? Number(tr.brightness) : 1.0, 0.2, 2.0),
      contrast: clamp(tr.contrast !== undefined ? Number(tr.contrast) : 1.0, 0.2, 2.0),
      saturation: clamp(tr.saturation !== undefined ? Number(tr.saturation) : 1.0, 0.0, 2.5)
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
    const inDur = Math.min(Math.max(0.0, Number(clip.transition_in_sec) || 0.5), dur / 2.0);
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
    const outDur = Math.min(Math.max(0.0, Number(clip.transition_out_sec) || 0.5), dur / 2.0);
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
    if (a.type === "main") return true;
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
      const padX = Math.round(fontPx * 0.55);
      const padY = Math.round(fontPx * 0.34);
      const radius = Math.max(0, Math.round((Number(st.border_radius) || 0) * scaleFactor));
      const key = JSON.stringify([text, fontPx, st.color, st.bg_color, st.bg_opacity, st.bold, st.align, radius]);

      const cached = this.textCache.get(key);
      if (cached) return cached;

      if (this.textCache.size > 60) {
        const firstKey = this.textCache.keys().next().value;
        this.textCache.delete(firstKey);
      }

      const c = document.createElement("canvas");
      const ctx = c.getContext("2d");
      const weight = st.bold ? "700" : "400";
      const fontSpec = weight + " " + fontPx + 'px "Segoe UI", system-ui, -apple-system, Roboto, sans-serif';
      ctx.font = fontSpec;
      const lines = text.split(/\r?\n/);
      const lineH = Math.round(fontPx * 1.24);
      let maxW = 40;
      for (let i = 0; i < lines.length; i += 1) {
        const m = ctx.measureText(lines[i] || " ");
        if (m.width > maxW) maxW = m.width;
      }
      const w = Math.max(40, Math.ceil(maxW + padX * 2));
      const h = Math.max(30, Math.ceil(lines.length * lineH + padY * 2));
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
        const ty = padY + i * lineH + lineH / 2;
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

    _renderCaptions(ctx, outW, outH) {
      const burn = this.project && this.project.caption_burn;
      if (!burn || !burn.enabled) return;
      const words = this.retimedWords;
      if (!Array.isArray(words) || words.length === 0) return;

      const maxWords = Math.max(1, Math.min(16, Math.round(Number(burn.max_words_per_cue) || 6)));
      const t = this.editedTime;

      // Group words into cues
      let activeCue = null;
      let activeWordIdx = -1;
      for (let i = 0; i < words.length; i += maxWords) {
        const chunk = words.slice(i, i + maxWords);
        const first = chunk[0];
        const last = chunk[chunk.length - 1];
        const nextWord = words[i + maxWords];
        const cueStart = Number(first.start || first.edited_start || 0);
        const rawEnd = Number(last.end || last.edited_end || cueStart + 0.4);
        const cueEnd = nextWord
          ? Math.min(rawEnd + 0.25, Number(nextWord.start || nextWord.edited_start || rawEnd))
          : rawEnd + 0.25;
        if (t >= cueStart - 0.05 && t <= cueEnd) {
          activeCue = chunk;
          for (let j = 0; j < chunk.length; j += 1) {
            const ws = Number(chunk[j].start || chunk[j].edited_start || 0);
            const we = Number(chunk[j].end || chunk[j].edited_end || ws);
            if (t >= ws - 0.02 && t <= we + 0.06) {
              activeWordIdx = j;
              break;
            }
          }
          if (activeWordIdx === -1) {
            for (let j = chunk.length - 1; j >= 0; j -= 1) {
              const ws = Number(chunk[j].start || chunk[j].edited_start || 0);
              if (t >= ws) {
                activeWordIdx = j;
                break;
              }
            }
          }
          break;
        }
      }
      if (!activeCue) return;

      const scaleFactor = outH / 720;
      const fontPx = Math.max(14, Math.round((Number(burn.font_size) || 42) * scaleFactor));
      const padX = Math.round(fontPx * 0.56);
      const padY = Math.round(fontPx * 0.30);
      const yCenter = outH * clamp(burn.y_pos !== undefined ? Number(burn.y_pos) : 0.86, 0.08, 0.96);

      ctx.save();
      ctx.font = "700 " + fontPx + 'px "Segoe UI", system-ui, -apple-system, Roboto, sans-serif';
      ctx.textBaseline = "middle";
      ctx.textAlign = "left";

      const spaceW = ctx.measureText(" ").width;
      const widths = activeCue.map((w) => ctx.measureText(String(w.text || "")).width);
      const totalW = widths.reduce((acc, v) => acc + v, 0) + spaceW * Math.max(0, activeCue.length - 1);
      const boxW = Math.min(outW * 0.92, totalW + padX * 2);
      const boxH = fontPx * 1.38 + padY;
      const boxX = (outW - boxW) / 2;
      const boxY = yCenter - boxH / 2;

      const bgOp = clamp(burn.bg_opacity !== undefined ? Number(burn.bg_opacity) : 0.72, 0, 1);
      if (bgOp > 0.01) {
        drawRoundedRectPath(ctx, boxX, boxY, boxW, boxH, Math.round(12 * scaleFactor));
        ctx.fillStyle = hexToRgba(burn.bg_color || "#111118", bgOp);
        ctx.fill();
      }

      const fitScale = totalW > boxW - padX * 2 ? (boxW - padX * 2) / totalW : 1;
      let cursorX = outW / 2 - (totalW * fitScale) / 2;
      for (let i = 0; i < activeCue.length; i += 1) {
        const isActive = i === activeWordIdx;
        ctx.fillStyle = isActive ? "#FACC15" : String(burn.color || "#FFFFFF");
        if (fitScale < 0.999) {
          ctx.save();
          ctx.translate(cursorX, yCenter);
          ctx.scale(fitScale, fitScale);
          ctx.fillText(String(activeCue[i].text || ""), 0, 0);
          ctx.restore();
        } else {
          ctx.fillText(String(activeCue[i].text || ""), cursorX, yCenter);
        }
        cursorX += (widths[i] + spaceW) * fitScale;
      }
      ctx.restore();
    }

    _renderSelectionOverlay(ctx, scaleX, scaleY) {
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

      if (!this.selected) return;
      const box = this._findHitBoxForTarget(this.selected);
      if (!box) return;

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

          this.hitBoxes.push({
            target: { type: "clip", layerId: layer.id, clipId: clip.id },
            cx: cx,
            cy: cy,
            w: drawW,
            h: drawH,
            rotation: st.rotation,
            locked: Boolean(layer.locked),
            currentScale: Number(clip.scale !== undefined ? clip.scale : 0.45),
            currentX: Number(clip.x !== undefined ? clip.x : 0.5),
            currentY: Number(clip.y !== undefined ? clip.y : 0.5),
            currentRotation: Number(clip.rotation !== undefined ? clip.rotation : 0.0),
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

    _applyLocalPatch(target, patch) {
      if (!this.project || !target || !patch) return;
      if (target.type === "main") {
        if (!this.project.main_video_transform) {
          this.project.main_video_transform = {};
        }
        Object.assign(this.project.main_video_transform, patch);
        return;
      }
      const layers = this.project.visual_layers || [];
      for (let i = 0; i < layers.length; i += 1) {
        if (layers[i].id === target.layerId) {
          const clips = layers[i].clips || [];
          for (let j = 0; j < clips.length; j += 1) {
            if (clips[j].id === target.clipId) {
              Object.assign(clips[j], patch);
              return;
            }
          }
        }
      }
    }

    _queueLiveEmit(target, patch) {
      this._pendingLivePatch = { target: target, patch: patch };
      if (this._liveRafId !== null) return;
      this._liveRafId = window.requestAnimationFrame(() => {
        this._liveRafId = null;
        if (this._pendingLivePatch) {
          const item = this._pendingLivePatch;
          this._pendingLivePatch = null;
          this.onTransformLive(item.target, item.patch);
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
      if (d.mode === "move") {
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
        d.lastPatch = patch;
        this._applyLocalPatch(d.target, patch);
        this.render();
        this._queueLiveEmit(d.target, patch);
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
        this.onTransformCommit(d.target, d.lastPatch);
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
    applyEasing: applyEasing,
    evaluateKeyframes: evaluateKeyframes,
    evaluateMainTransform: evaluateMainTransform,
    evaluateClipState: evaluateClipState,
    VisualStageCompositor: VisualStageCompositor
  };
})();
