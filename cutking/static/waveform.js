/* CutKing v2.5 — Premiere Pro–Style Bottom-Up Filled Waveform Timeline
   (Deep-Zoom Slice Fetching, HH:MM:SS:FF Timecode Ruler, Volume Rainbow, Mark In/Out & Frame Snap) */
(function () {
  "use strict";

  function formatTimeShort(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const mins = Math.floor(s / 60);
    const rem = s - mins * 60;
    if (mins >= 60) {
      const hrs = Math.floor(mins / 60);
      const m = mins % 60;
      return hrs + ":" + String(m).padStart(2, "0") + ":" + String(Math.floor(rem)).padStart(2, "0");
    }
    return mins + ":" + String(Math.floor(rem)).padStart(2, "0");
  }

  function formatTimePrecise(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const mins = Math.floor(s / 60);
    const rem = s - mins * 60;
    const whole = Math.floor(rem);
    const tenths = Math.floor((rem - whole) * 10);
    return mins + ":" + String(whole).padStart(2, "0") + "." + tenths;
  }

  function formatTimecode(sec, fps) {
    const safeFps = Math.max(1, Math.round(Number(fps) || 30));
    const totalFrames = Math.max(0, Math.round((Number(sec) || 0) * safeFps));
    const ff = totalFrames % safeFps;
    const totalSec = Math.floor(totalFrames / safeFps);
    const ss = totalSec % 60;
    const totalMin = Math.floor(totalSec / 60);
    const mm = totalMin % 60;
    const hh = Math.floor(totalMin / 60);
    return (
      String(hh).padStart(2, "0") + ":" +
      String(mm).padStart(2, "0") + ":" +
      String(ss).padStart(2, "0") + ":" +
      String(ff).padStart(2, "0")
    );
  }

  function dbToAmp(db) {
    return Math.pow(10, db / 20);
  }

  // Mild perceptual curve so quiet speech & -36/-18/-6 dB reference lines are cleanly legible
  function ampToNormY(amp) {
    const a = Math.max(0, Math.min(1, Number(amp) || 0));
    return Math.pow(a, 0.6);
  }

  function hexToRgba(hex, alpha) {
    const raw = String(hex || "").trim();
    if (raw.startsWith("rgb")) {
      const m = raw.match(/[\d.]+/g);
      if (m && m.length >= 3) {
        return "rgba(" + m[0] + "," + m[1] + "," + m[2] + "," + alpha + ")";
      }
      return raw;
    }
    const clean = raw.replace("#", "");
    if (clean.length === 3) {
      const r = parseInt(clean[0] + clean[0], 16);
      const g = parseInt(clean[1] + clean[1], 16);
      const b = parseInt(clean[2] + clean[2], 16);
      return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
    }
    if (clean.length >= 6) {
      const r = parseInt(clean.slice(0, 2), 16);
      const g = parseInt(clean.slice(2, 4), 16);
      const b = parseInt(clean.slice(4, 6), 16);
      return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
    }
    return "rgba(94, 58, 153, " + alpha + ")";
  }

  function kindColors(kind) {
    const css = window.CutKingThemes ? window.CutKingThemes.getCssVar : () => "";
    const k = String(kind || "manual").toLowerCase();
    if (k === "silence") {
      return {
        line: css("--cat-silence") || "#C83E3E",
        bg: css("--cat-silence-bg") || "rgba(200, 62, 62, 0.16)",
        stripe: "rgba(200, 62, 62, 0.24)",
        name: "Silence"
      };
    }
    if (k === "filler") {
      return {
        line: css("--cat-filler") || "#C98A08",
        bg: css("--cat-filler-bg") || "rgba(201, 138, 8, 0.19)",
        stripe: "rgba(201, 138, 8, 0.28)",
        name: "Filler"
      };
    }
    if (k === "unnecessary") {
      return {
        line: css("--cat-unnecessary") || "#2563EB",
        bg: css("--cat-unnecessary-bg") || "rgba(37, 99, 235, 0.16)",
        stripe: "rgba(37, 99, 235, 0.24)",
        name: "Unnecessary"
      };
    }
    if (k === "profanity") {
      return {
        line: css("--cat-profanity") || "#DB2777",
        bg: css("--cat-profanity-bg") || "rgba(219, 39, 119, 0.16)",
        stripe: "rgba(219, 39, 119, 0.22)",
        name: "Profanity"
      };
    }
    return {
      line: css("--cat-manual") || "#8B3FA0",
      bg: css("--cat-manual-bg") || "rgba(139, 63, 160, 0.16)",
      stripe: "rgba(139, 63, 160, 0.24)",
      name: "Manual"
    };
  }

  // Silence/quiet = Red -> Orange -> Yellow -> Green -> Cyan -> Blue -> Violet (loudest)
  const VOLUME_RAINBOW_STOPS = [
    [0.00, "#EF4444"],
    [0.18, "#F97316"],
    [0.36, "#EAB308"],
    [0.54, "#22C55E"],
    [0.72, "#06B6D4"],
    [0.86, "#3B82F6"],
    [1.00, "#8B5CF6"]
  ];

  class CutKingWaveform {
    constructor(canvas, tooltipEl, options) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.tooltip = tooltipEl;
      this.opts = options || {};
      this.onSeek = this.opts.onSeek || function () {};
      this.onRangeSelect = this.opts.onRangeSelect || function () {};
      this.onMarksChange = this.opts.onMarksChange || function () {};
      this.onUpdateCut = this.opts.onUpdateCut || function () {};
      this.onViewChange = this.opts.onViewChange || function () {};
      this.onStopPlayback = this.opts.onStopPlayback || function () {};
      this.onJumpToWord = this.opts.onJumpToWord || function () {};
      this.scrollTrack = this.opts.scrollTrack || null;
      this.scrollThumb = this.opts.scrollThumb || null;

      this.projectId = null;
      this.peaks = [];
      this.duration = 0;
      this.peakDb = 0.0;
      this.fps = 30;
      this.currentTime = 0;
      this.proposedCuts = [];
      this.appliedCuts = []; // editable cut objects: { id, start, end, kind, label, status }
      this.mergedCuts = [];  // merged intervals for dimming waveform area
      this.advisorySpans = []; // non-destructive Whisper word spans extending beyond a resized cut
      this.fadeMs = 20;

      // v2.5 visual & snapping modes
      this.rainbow = false;
      this.snapToFrames = true;

      // High-detail zoomed slice cache
      this.slicePeaks = null;
      this.sliceStart = 0;
      this.sliceEnd = 0;
      this._sliceTimer = null;
      this._sliceAbort = null;
      this._lastSliceKey = "";

      // View window in seconds
      this.viewStart = 0;
      this.viewEnd = 10;
      this.zoomFactor = 1;

      // Premiere-style interaction state
      this.mode = null; // null | "scrub" | "pan" | "resize" | "select" | "drag-mark"
      this.dragStartX = 0;
      this.dragStartView = 0;
      this.dragHasMoved = false;
      this.resizeTarget = null;
      this.dragMarkTarget = null; // "in" | "out"
      this.hoverHandle = null;
      this.hoverMark = null; // "in" | "out"
      this.selection = null; // { start, end }
      this.markInTime = null;
      this.markOutTime = null;
      this.selectAnchorTime = 0;
      this.hoverTime = null;
      this._lastPointerX = 0;
      this._edgeScrollRaf = null;
      this._edgeScrollLastTs = 0;

      // Scrollbar drag state
      this._thumbDragging = false;
      this._thumbStartX = 0;
      this._thumbStartView = 0;

      this.width = 0;
      this.height = 0;
      this.rulerHeight = 22;
      this._hatchCache = new Map();
      this._lastThemeId = null;

      this._bindEvents();
      this._bindScrollbar();
      this._observeResize();
      this.render();
    }

    _observeResize() {
      if (window.ResizeObserver) {
        this.resizeObserver = new ResizeObserver(() => this.resize());
        this.resizeObserver.observe(this.canvas.parentElement || this.canvas);
      }
      window.addEventListener("resize", () => this.resize());
      requestAnimationFrame(() => this.resize());
    }

    resize() {
      const parent = this.canvas.parentElement;
      if (!parent) return;
      const rect = parent.getBoundingClientRect();
      const dpr = Math.max(1, window.devicePixelRatio || 1);
      this.width = Math.max(100, Math.floor(rect.width));
      this.height = Math.max(96, Math.floor(rect.height));
      this.canvas.width = Math.floor(this.width * dpr);
      this.canvas.height = Math.floor(this.height * dpr);
      this.canvas.style.width = this.width + "px";
      this.canvas.style.height = this.height + "px";
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.render();
      this._syncScrollbar();
    }

    _snapTime(t) {
      const clamped = Math.max(0, this.duration > 0 ? Math.min(this.duration, t) : t);
      if (!this.snapToFrames || this.fps <= 0) return clamped;
      return Math.max(0, this.duration > 0 ? Math.min(this.duration, Math.round(clamped * this.fps) / this.fps) : Math.round(clamped * this.fps) / this.fps);
    }

    _minCutSec() {
      const safeFps = Math.max(1, Number(this.fps) || 30);
      return Math.max(0.015, 1.0 / safeFps);
    }

    _getHatch(kind, color) {
      const themeId = window.CutKingThemes ? window.CutKingThemes.getTheme().id : "default";
      if (themeId !== this._lastThemeId) {
        this._lastThemeId = themeId;
        this._hatchCache.clear();
      }
      const key = kind + ":" + color;
      if (this._hatchCache.has(key)) return this._hatchCache.get(key);
      const patCanvas = document.createElement("canvas");
      patCanvas.width = 10;
      patCanvas.height = 10;
      const pctx = patCanvas.getContext("2d");
      pctx.strokeStyle = color;
      pctx.lineWidth = 2;
      pctx.beginPath();
      pctx.moveTo(-2, 10);
      pctx.lineTo(10, -2);
      pctx.moveTo(0, 12);
      pctx.lineTo(12, 0);
      pctx.stroke();
      const pat = this.ctx.createPattern(patCanvas, "repeat");
      this._hatchCache.set(key, pat);
      return pat;
    }

    setProjectId(projectId) {
      if (this.projectId !== projectId) {
        this.projectId = projectId || null;
        this._clearSliceCache();
      }
    }

    setFps(fps) {
      const val = Number(fps);
      if (Number.isFinite(val) && val >= 1 && val <= 240) {
        this.fps = val;
        this.render();
      }
    }

    setRainbow(flag) {
      const next = Boolean(flag);
      if (this.rainbow !== next) {
        this.rainbow = next;
        this.render();
      }
    }

    setSnapToFrames(flag) {
      this.snapToFrames = Boolean(flag);
    }

    setData(peaks, duration, options) {
      const opts = options || {};
      if (opts.projectId !== undefined) this.projectId = opts.projectId || null;
      if (opts.fps !== undefined && Number.isFinite(Number(opts.fps)) && Number(opts.fps) >= 1) {
        this.fps = Number(opts.fps);
      }
      if (opts.peakDb !== undefined && opts.peakDb !== null && Number.isFinite(Number(opts.peakDb))) {
        this.peakDb = Number(opts.peakDb);
      } else {
        this.peakDb = 0.0;
      }
      this.peaks = Array.isArray(peaks) ? peaks : [];
      this.duration = Math.max(0, Number(duration) || 0);
      this._clearSliceCache();
      this.selection = null;
      this.markInTime = null;
      this.markOutTime = null;
      this.onMarksChange({ inTime: null, outTime: null });
      this.onRangeSelect(null);
      this.fit();
    }

    setDurationOnly(duration) {
      const dur = Math.max(0, Number(duration) || 0);
      if (dur <= 0) return;
      this.duration = dur;
      if (this.viewEnd <= 0 || this.zoomFactor <= 1.01) {
        this.viewEnd = dur;
      } else {
        this.viewEnd = Math.min(dur, this.viewEnd);
        this.viewStart = Math.max(0, Math.min(this.viewStart, this.viewEnd - 0.1));
      }
      this._syncScrollbar();
      this.onViewChange(this.getViewState());
      this.render();
    }

    setCuts(proposedCuts, appliedCuts, mergedIntervals, fadeMs, advisorySpans) {
      this.proposedCuts = Array.isArray(proposedCuts) ? proposedCuts : [];
      this.appliedCuts = Array.isArray(appliedCuts) ? appliedCuts : [];
      this.mergedCuts = Array.isArray(mergedIntervals) ? mergedIntervals : this.appliedCuts;
      if (Array.isArray(advisorySpans)) this.advisorySpans = advisorySpans;
      if (typeof fadeMs === "number") this.fadeMs = fadeMs;
      this.render();
    }

    setCurrentTime(t) {
      this.currentTime = Math.max(0, Number(t) || 0);
      if (this.duration > 0 && this.zoomFactor > 1.01 && !this.mode) {
        const span = this.viewEnd - this.viewStart;
        if (this.currentTime > this.viewEnd - span * 0.05) {
          this.viewStart = Math.min(Math.max(0, this.duration - span), this.currentTime - span * 0.15);
          this.viewEnd = this.viewStart + span;
          this._syncScrollbar();
          this._scheduleSliceFetch();
        } else if (this.currentTime < this.viewStart) {
          this.viewStart = Math.max(0, this.currentTime - span * 0.1);
          this.viewEnd = Math.min(this.duration, this.viewStart + span);
          this._syncScrollbar();
          this._scheduleSliceFetch();
        }
      }
      this.render();
    }

    // ---- Mark In / Out & Selection ----
    setMarks(inSec, outSec) {
      const hasIn = inSec !== null && inSec !== undefined && Number.isFinite(Number(inSec));
      const hasOut = outSec !== null && outSec !== undefined && Number.isFinite(Number(outSec));
      this.markInTime = hasIn ? this._snapTime(Number(inSec)) : null;
      this.markOutTime = hasOut ? this._snapTime(Number(outSec)) : null;
      if (this.markInTime !== null && this.markOutTime !== null && this.markOutTime > this.markInTime) {
        this.selection = { start: this.markInTime, end: this.markOutTime };
        this.onMarksChange({ inTime: this.markInTime, outTime: this.markOutTime });
        this.onRangeSelect({ start: this.selection.start, end: this.selection.end });
      } else {
        this.selection = null;
        this.onMarksChange({ inTime: this.markInTime, outTime: this.markOutTime });
        this.onRangeSelect(null);
      }
      this.render();
    }

    getMarks() {
      return { inTime: this.markInTime, outTime: this.markOutTime };
    }

    getSelection() {
      return this.selection ? { start: this.selection.start, end: this.selection.end } : null;
    }

    clearSelection() {
      const hadAnything = Boolean(this.selection || this.markInTime !== null || this.markOutTime !== null);
      this.selection = null;
      this.markInTime = null;
      this.markOutTime = null;
      this.onMarksChange({ inTime: null, outTime: null });
      if (hadAnything) this.onRangeSelect(null);
      this.render();
    }

    getViewState() {
      return {
        viewStart: this.viewStart,
        viewEnd: this.viewEnd,
        duration: this.duration,
        zoomFactor: this.zoomFactor,
        sliceActive: Boolean(this.slicePeaks && this.slicePeaks.length && (this.viewEnd - this.viewStart) < this.duration * 0.98),
        rainbow: this.rainbow
      };
    }

    setViewStart(startSec) {
      if (this.duration <= 0) return;
      const minSpan = Math.max(0.4, Math.min(this.duration, 0.5));
      const span = Math.max(minSpan, this.viewEnd - this.viewStart);
      const clamped = Math.max(0, Math.min(Math.max(0, this.duration - span), Number(startSec) || 0));
      this.viewStart = clamped;
      this.viewEnd = Math.min(this.duration, clamped + span);
      this._syncScrollbar();
      this._scheduleSliceFetch();
      this.onViewChange(this.getViewState());
      this.render();
    }

    fit() {
      this.zoomFactor = 1;
      this.viewStart = 0;
      this.viewEnd = this.duration > 0 ? this.duration : 10;
      this._cancelSliceFetch();
      this._syncScrollbar();
      this.onViewChange(this.getViewState());
      this.render();
    }

    zoomBy(multiplier, anchorTime) {
      if (this.duration <= 0) return;
      const minSpan = Math.max(0.4, Math.min(this.duration, 0.5));
      const oldSpan = Math.max(0.05, this.viewEnd - this.viewStart);
      const newSpan = Math.max(minSpan, Math.min(this.duration, oldSpan * multiplier));
      const anchor = Number.isFinite(anchorTime) ? anchorTime : this.currentTime;
      const ratio = (anchor - this.viewStart) / oldSpan;
      let start = anchor - ratio * newSpan;
      start = Math.max(0, Math.min(this.duration - newSpan, start));
      this.viewStart = start;
      this.viewEnd = start + newSpan;
      this.zoomFactor = this.duration / newSpan;
      this._syncScrollbar();
      this._scheduleSliceFetch();
      this.onViewChange(this.getViewState());
      this.render();
    }

    // ---- High-Detail Zoom Slice Fetching ----
    _cancelSliceFetch() {
      if (this._sliceTimer) {
        clearTimeout(this._sliceTimer);
        this._sliceTimer = null;
      }
      if (this._sliceAbort) {
        try { this._sliceAbort.abort(); } catch (_) {}
        this._sliceAbort = null;
      }
    }

    _clearSliceCache() {
      this._cancelSliceFetch();
      this.slicePeaks = null;
      this.sliceStart = 0;
      this.sliceEnd = 0;
      this._lastSliceKey = "";
    }

    _scheduleSliceFetch() {
      if (!this.projectId || this.duration <= 0) return;
      const span = this.viewEnd - this.viewStart;
      if (span >= this.duration * 0.98) {
        this._cancelSliceFetch();
        return;
      }

      const fetchStart = Math.max(0, this.viewStart);
      const fetchEnd = Math.min(this.duration, this.viewEnd);
      const key = this.projectId + ":" + fetchStart.toFixed(3) + ":" + fetchEnd.toFixed(3);
      if (key === this._lastSliceKey) return;

      // Keep if existing slice already covers current view at similar zoom
      if (
        this.slicePeaks &&
        this.sliceStart <= fetchStart + 0.001 &&
        this.sliceEnd >= fetchEnd - 0.001 &&
        (this.sliceEnd - this.sliceStart) <= span * 1.15
      ) {
        return;
      }

      if (this._sliceTimer) clearTimeout(this._sliceTimer);
      this._sliceTimer = setTimeout(() => {
        this._sliceTimer = null;
        this._fetchSlice(fetchStart, fetchEnd, key);
      }, 65);
    }

    async _fetchSlice(startSec, endSec, key) {
      if (!this.projectId || endSec <= startSec) return;
      if (this._sliceAbort) {
        try { this._sliceAbort.abort(); } catch (_) {}
      }
      const ctrl = new AbortController();
      this._sliceAbort = ctrl;
      this._lastSliceKey = key;
      const projectId = this.projectId;

      try {
        const url =
          "/api/waveform/" +
          encodeURIComponent(projectId) +
          "?bins=1600&start=" +
          encodeURIComponent(startSec.toFixed(4)) +
          "&end=" +
          encodeURIComponent(endSec.toFixed(4));
        const resp = await fetch(url, { signal: ctrl.signal });
        if (!resp.ok) return;
        const data = await resp.json();
        if (this.projectId !== projectId || ctrl.signal.aborted) return;
        if (Array.isArray(data.peaks) && data.peaks.length) {
          this.slicePeaks = data.peaks;
          this.sliceStart = Number.isFinite(Number(data.start)) ? Number(data.start) : startSec;
          this.sliceEnd = Number.isFinite(Number(data.end)) ? Number(data.end) : endSec;
          this.render();
        }
      } catch (err) {
        if (err && err.name === "AbortError") return;
      } finally {
        if (this._sliceAbort === ctrl) {
          this._sliceAbort = null;
        }
      }
    }

    _syncScrollbar() {
      if (!this.scrollTrack || !this.scrollThumb) return;
      if (this.duration <= 0) {
        this.scrollThumb.style.left = "0%";
        this.scrollThumb.style.width = "100%";
        this.scrollThumb.classList.add("is-fit");
        return;
      }
      const span = Math.max(0.01, this.viewEnd - this.viewStart);
      const widthFrac = Math.max(0.06, Math.min(1, span / this.duration));
      const maxStart = Math.max(0, this.duration - span);
      const startFrac = maxStart > 0.001 ? Math.max(0, Math.min(1 - widthFrac, (this.viewStart / maxStart) * (1 - widthFrac))) : 0;
      this.scrollThumb.style.left = (startFrac * 100).toFixed(3) + "%";
      this.scrollThumb.style.width = (widthFrac * 100).toFixed(3) + "%";
      this.scrollThumb.classList.toggle("is-fit", widthFrac >= 0.995);
    }

    _bindScrollbar() {
      if (!this.scrollTrack || !this.scrollThumb) return;

      this.scrollThumb.addEventListener("pointerdown", evt => {
        if (evt.button !== 0 || this.duration <= 0) return;
        evt.stopPropagation();
        this._thumbDragging = true;
        this._thumbStartX = evt.clientX;
        this._thumbStartView = this.viewStart;
        this.scrollThumb.setPointerCapture(evt.pointerId);
      });

      this.scrollThumb.addEventListener("pointermove", evt => {
        if (!this._thumbDragging || this.duration <= 0) return;
        const trackRect = this.scrollTrack.getBoundingClientRect();
        const dx = evt.clientX - this._thumbStartX;
        const span = Math.max(0.1, this.viewEnd - this.viewStart);
        const maxStart = Math.max(0, this.duration - span);
        const availPx = Math.max(1, trackRect.width - this.scrollThumb.getBoundingClientRect().width);
        const deltaSec = (dx / availPx) * maxStart;
        this.setViewStart(this._thumbStartView + deltaSec);
      });

      const stopThumb = evt => {
        if (!this._thumbDragging) return;
        this._thumbDragging = false;
        try { this.scrollThumb.releasePointerCapture(evt.pointerId); } catch (_) {}
      };
      this.scrollThumb.addEventListener("pointerup", stopThumb);
      this.scrollThumb.addEventListener("pointercancel", stopThumb);

      this.scrollTrack.addEventListener("pointerdown", evt => {
        if (evt.target === this.scrollThumb || this.duration <= 0) return;
        const rect = this.scrollTrack.getBoundingClientRect();
        const frac = Math.max(0, Math.min(1, (evt.clientX - rect.left) / Math.max(1, rect.width)));
        const span = Math.max(0.1, this.viewEnd - this.viewStart);
        this.setViewStart(frac * this.duration - span / 2);
      });
    }

    _xToTime(x) {
      const span = Math.max(0.01, this.viewEnd - this.viewStart);
      const ratio = Math.max(0, Math.min(1, x / Math.max(1, this.width)));
      return this.viewStart + ratio * span;
    }

    _timeToX(t) {
      const span = Math.max(0.01, this.viewEnd - this.viewStart);
      return ((t - this.viewStart) / span) * this.width;
    }

    _findMarkHandleAt(x, y) {
      if (this.duration <= 0) return null;
      const tol = y <= this.rulerHeight ? 12 : 7;
      let best = null;
      let bestDist = tol + 0.1;
      if (this.markInTime !== null && this.markInTime >= this.viewStart && this.markInTime <= this.viewEnd) {
        const ix = this._timeToX(this.markInTime);
        const dIn = Math.abs(x - ix);
        const badgeHit = y <= 14 && x >= ix - 2 && x <= ix + 13;
        if ((badgeHit || dIn <= tol) && dIn < bestDist) {
          bestDist = dIn;
          best = "in";
        }
      }
      if (this.markOutTime !== null && this.markOutTime >= this.viewStart && this.markOutTime <= this.viewEnd) {
        const ox = this._timeToX(this.markOutTime);
        const dOut = Math.abs(x - ox);
        const badgeHit = y <= 14 && x >= ox - 13 && x <= ox + 2;
        if ((badgeHit || dOut <= tol) && dOut < bestDist) {
          bestDist = dOut;
          best = "out";
        }
      }
      return best;
    }

    _findEditableHandleAt(x, y) {
      if (y < this.rulerHeight || this.duration <= 0) return null;
      const hitTol = 6;
      const candidates = [];
      for (const c of this.appliedCuts) {
        if (c && c.id && c.status !== "dismissed") {
          candidates.push({ cut: c, isProposed: false });
        }
      }
      for (const p of this.proposedCuts) {
        if (p && p.id && p.status === "proposed") {
          candidates.push({ cut: p, isProposed: true });
        }
      }
      let best = null;
      let bestDist = hitTol + 0.1;
      for (const item of candidates) {
        const c = item.cut;
        if (c.end < this.viewStart || c.start > this.viewEnd) continue;
        const x0 = this._timeToX(c.start);
        const x1 = this._timeToX(c.end);
        const dStart = Math.abs(x - x0);
        const dEnd = Math.abs(x - x1);
        if (dStart <= hitTol && dStart < bestDist) {
          bestDist = dStart;
          best = { cut: c, edge: "start", isProposed: item.isProposed };
        }
        if (dEnd <= hitTol && dEnd < bestDist) {
          bestDist = dEnd;
          best = { cut: c, edge: "end", isProposed: item.isProposed };
        }
      }
      return best;
    }

    _findOverlayAt(t) {
      for (const c of this.appliedCuts) {
        if (c.status !== "dismissed" && t >= c.start && t <= c.end) {
          const suffix = c.action === "beep" ? " (Beep)" : " Cut";
          return { type: kindColors(c.kind).name + suffix, label: c.label || "" };
        }
      }
      for (const p of this.proposedCuts) {
        if (p.status === "proposed" && t >= p.start && t <= p.end) {
          const suffix = p.action === "beep" ? " (Beep)" : "";
          return { type: "Proposed " + kindColors(p.kind).name + suffix, label: p.label || "" };
        }
      }
      for (const a of this.advisorySpans) {
        if (t >= a.start && t <= a.end) {
          return { type: "Whisper span (advisory, not cut)", label: a.label || "" };
        }
      }
      return null;
    }

    _formatTipTime(t) {
      const span = this.viewEnd - this.viewStart;
      return span <= 15 ? formatTimecode(t, this.fps) : formatTimePrecise(t);
    }

    _dbAtTime(t) {
      const span = Math.max(0.01, this.viewEnd - this.viewStart);
      const halfWin = Math.max(0.004, (2 / Math.max(100, this.width)) * span);
      const peak = this._samplePeakWindow(Math.max(0, t - halfWin), Math.min(this.duration || t + halfWin, t + halfWin));
      if (!Number.isFinite(peak) || peak <= 1e-5) return -96.0;
      const basePeak = Number.isFinite(this.peakDb) ? this.peakDb : 0.0;
      return Math.max(-96.0, Math.min(0.0, basePeak + 20 * Math.log10(peak)));
    }

    _formatDb(db) {
      if (!Number.isFinite(db) || db <= -60.0) return "-∞ dB (silence)";
      return db.toFixed(1) + " dB";
    }

    _updateTooltip(localX, overrideText) {
      if (!this.tooltip || this.duration <= 0) return;
      const t = this._xToTime(localX);
      this.hoverTime = t;
      let line1 = overrideText;
      if (!line1) {
        const hit = this._findOverlayAt(t);
        const tLabel = this._formatTipTime(t);
        line1 = hit
          ? tLabel + " · " + hit.type + (hit.label ? " (" + hit.label + ")" : "")
          : tLabel;
      }
      const dbText = this._formatDb(this._dbAtTime(t));
      let tEl = this.tooltip.querySelector(".wt-time");
      let dEl = this.tooltip.querySelector(".wt-db");
      if (!tEl || !dEl) {
        this.tooltip.textContent = "";
        tEl = document.createElement("div");
        tEl.className = "wt-time";
        dEl = document.createElement("div");
        dEl.className = "wt-db";
        this.tooltip.appendChild(tEl);
        this.tooltip.appendChild(dEl);
      }
      tEl.textContent = line1;
      dEl.textContent = dbText;
      this.tooltip.hidden = false;
      const parentRect = this.canvas.parentElement.getBoundingClientRect();
      const tipW = Math.min(280, this.tooltip.offsetWidth || 140);
      const left = Math.max(8, Math.min(parentRect.width - tipW - 8, localX + 10));
      this.tooltip.style.left = left + "px";
    }

    _stopEdgeScroll() {
      if (this._edgeScrollRaf !== null) {
        cancelAnimationFrame(this._edgeScrollRaf);
        this._edgeScrollRaf = null;
      }
    }

    _applyDragAtPointerX(x) {
      if (this.mode === "drag-mark" && this.dragMarkTarget) {
        const t = this._snapTime(Math.max(0, Math.min(this.duration, this._xToTime(x))));
        const minDur = this._minCutSec();
        if (this.dragMarkTarget === "in") {
          if (this.markOutTime !== null && t > this.markOutTime - minDur) {
            this.markInTime = Math.max(0, this.markOutTime - minDur);
          } else {
            this.markInTime = t;
          }
        } else {
          if (this.markInTime !== null && t < this.markInTime + minDur) {
            this.markOutTime = Math.min(this.duration, this.markInTime + minDur);
          } else {
            this.markOutTime = t;
          }
        }
        if (this.markInTime !== null && this.markOutTime !== null && this.markOutTime > this.markInTime) {
          this.selection = { start: this.markInTime, end: this.markOutTime };
          this._updateTooltip(
            x,
            "In→Out: " + this._formatTipTime(this.markInTime) + " – " + this._formatTipTime(this.markOutTime) + " (" + (this.markOutTime - this.markInTime).toFixed(2) + "s)"
          );
        } else {
          this.selection = null;
          this._updateTooltip(
            x,
            (this.dragMarkTarget === "in" ? "Mark In { " : "Mark Out } ") + this._formatTipTime(this.dragMarkTarget === "in" ? this.markInTime : this.markOutTime)
          );
        }
        this.onMarksChange({ inTime: this.markInTime, outTime: this.markOutTime });
        this.render();
      } else if (this.mode === "resize" && this.resizeTarget) {
        const rt = this.resizeTarget;
        const minDur = this._minCutSec();
        const t = this._snapTime(Math.max(0, Math.min(this.duration, this._xToTime(x))));
        if (rt.edge === "start") {
          rt.curStart = Math.max(0, Math.min(rt.curEnd - minDur, t));
        } else {
          rt.curEnd = Math.min(this.duration, Math.max(rt.curStart + minDur, t));
        }
        const dur = (rt.curEnd - rt.curStart).toFixed(2);
        this._updateTooltip(x, (rt.edge === "start" ? "Start " : "End ") + this._formatTipTime(t) + " · " + dur + "s");
        this.render();
      } else if (this.mode === "scrub") {
        const t = this._snapTime(this._xToTime(x));
        this.currentTime = t;
        this._updateTooltip(x);
        this.onSeek(t, { dragging: true });
        this.render();
      } else if (this.mode === "select") {
        const t = this._snapTime(this._xToTime(x));
        const s = Math.min(this.selectAnchorTime, t);
        const e = Math.max(this.selectAnchorTime, t);
        this.markInTime = s;
        this.markOutTime = e;
        this.selection = { start: s, end: e };
        this._updateTooltip(
          x,
          "In→Out: " + this._formatTipTime(s) + " – " + this._formatTipTime(e) + " (" + (e - s).toFixed(2) + "s)"
        );
        this.render();
      }
    }

    _updateEdgeScroll(localX) {
      this._lastPointerX = localX;
      const active = this.mode === "select" || this.mode === "resize" || this.mode === "scrub" || this.mode === "drag-mark";
      const margin = 36;
      const outLeft = localX < margin;
      const outRight = localX > this.width - margin;
      if (!active || this.zoomFactor <= 1.01 || (!outLeft && !outRight)) {
        this._stopEdgeScroll();
        return;
      }
      if (this._edgeScrollRaf !== null) return;
      this._edgeScrollLastTs = performance.now();
      const step = now => {
        if (!this.mode || this.zoomFactor <= 1.01) {
          this._edgeScrollRaf = null;
          return;
        }
        const x = this._lastPointerX;
        let dir = 0;
        let ratio = 0;
        if (x < margin) {
          dir = -1;
          ratio = Math.min(2.0, (margin - x) / margin);
        } else if (x > this.width - margin) {
          dir = 1;
          ratio = Math.min(2.0, (x - (this.width - margin)) / margin);
        } else {
          this._edgeScrollRaf = null;
          return;
        }
        const dt = Math.min(0.05, Math.max(0.004, (now - this._edgeScrollLastTs) / 1000));
        this._edgeScrollLastTs = now;
        const span = Math.max(0.1, this.viewEnd - this.viewStart);
        const oldStart = this.viewStart;
        this.setViewStart(this.viewStart + dir * ratio * span * 1.15 * dt);
        if (Math.abs(this.viewStart - oldStart) > 1e-6) {
          const clampedX = Math.max(0, Math.min(this.width, x));
          if (this.mode === "select") this.dragHasMoved = true;
          this._applyDragAtPointerX(clampedX);
        }
        this._edgeScrollRaf = requestAnimationFrame(step);
      };
      this._edgeScrollRaf = requestAnimationFrame(step);
    }

    _hideTooltip() {
      if (this.tooltip) this.tooltip.hidden = true;
      this.hoverTime = null;
      this.render();
    }

    _bindEvents() {
      const c = this.canvas;
      const localXY = evt => {
        const rect = c.getBoundingClientRect();
        return { x: evt.clientX - rect.left, y: evt.clientY - rect.top };
      };

      c.addEventListener("mousedown", evt => {
        if (evt.button === 1) evt.preventDefault();
      });
      c.addEventListener("auxclick", evt => {
        if (evt.button === 1) evt.preventDefault();
      });

      c.addEventListener("contextmenu", evt => {
        if (this.duration <= 0) return;
        evt.preventDefault();
        const { x } = localXY(evt);
        const t = this._snapTime(this._xToTime(x));
        this.onStopPlayback();
        this.currentTime = t;
        this.onJumpToWord(t);
        this.render();
      });

      c.addEventListener("pointerdown", evt => {
        if (this.duration <= 0) return;
        const { x, y } = localXY(evt);

        // Middle-mouse panning
        if (evt.button === 1) {
          evt.preventDefault();
          this.mode = "pan";
          this.dragStartX = evt.clientX;
          this.dragStartView = this.viewStart;
          c.style.cursor = "grabbing";
          c.setPointerCapture(evt.pointerId);
          return;
        }

        if (evt.button !== 0) return;

        // Stop playback immediately when clicking anywhere on the bottom timeline
        this.onStopPlayback();

        // Mark In/Out draggable marker handle takes priority (ruler badge or vertical line)
        if (!evt.shiftKey) {
          const markHit = this._findMarkHandleAt(x, y);
          if (markHit) {
            this.mode = "drag-mark";
            this.dragMarkTarget = markHit;
            c.style.cursor = "ew-resize";
            try { c.setPointerCapture(evt.pointerId); } catch (_) {}
            return;
          }
        }

        // Shift+Click / Shift+Drag -> extend existing selection (takes priority over resize handles)
        if (evt.shiftKey && y > this.rulerHeight) {
          const t = this._snapTime(this._xToTime(x));
          let anchor = this._snapTime(this.currentTime);
          if (this.selection && this.selection.end > this.selection.start) {
            const mid = 0.5 * (this.selection.start + this.selection.end);
            anchor = t >= mid ? this.selection.start : this.selection.end;
          } else if (this.markInTime !== null && this.markOutTime !== null) {
            const mid = 0.5 * (this.markInTime + this.markOutTime);
            anchor = t >= mid ? this.markInTime : this.markOutTime;
          } else if (this.markInTime !== null) {
            anchor = this.markInTime;
          }
          const s = Math.min(anchor, t);
          const e = Math.max(anchor, t);
          this.mode = "select";
          this.dragStartX = x;
          this.dragHasMoved = true;
          this.selectAnchorTime = anchor;
          this.markInTime = s;
          this.markOutTime = e;
          this.selection = { start: s, end: e };
          this._updateTooltip(
            x,
            "In→Out: " + this._formatTipTime(s) + " – " + this._formatTipTime(e) + " (" + (e - s).toFixed(2) + "s)"
          );
          try { c.setPointerCapture(evt.pointerId); } catch (_) {}
          this.render();
          return;
        }

        // Cut edge handle drag
        const handle = this._findEditableHandleAt(x, y);
        if (handle) {
          this.mode = "resize";
          this.resizeTarget = {
            cut: handle.cut,
            cutId: handle.cut.id,
            edge: handle.edge,
            origStart: Number(handle.cut.start),
            origEnd: Number(handle.cut.end),
            curStart: Number(handle.cut.start),
            curEnd: Number(handle.cut.end),
            isProposed: handle.isProposed
          };
          c.style.cursor = "ew-resize";
          c.setPointerCapture(evt.pointerId);
          return;
        }

        // Ruler drag -> scrub playhead
        if (y <= this.rulerHeight) {
          this.mode = "scrub";
          const t = this._snapTime(this._xToTime(x));
          this.currentTime = t;
          this.onSeek(t, { dragging: true });
          c.setPointerCapture(evt.pointerId);
          this.render();
          return;
        }

        // Body drag -> range selection (sets In/Out!) or click-to-seek
        this.mode = "select";
        this.dragStartX = x;
        this.dragHasMoved = false;
        this.selectAnchorTime = this._snapTime(this._xToTime(x));
        c.setPointerCapture(evt.pointerId);
      });

      c.addEventListener("pointermove", evt => {
        const { x, y } = localXY(evt);

        if (this.mode === "pan") {
          const span = Math.max(0.01, this.viewEnd - this.viewStart);
          const dx = evt.clientX - this.dragStartX;
          const deltaSec = -(dx / Math.max(1, this.width)) * span;
          this.setViewStart(this.dragStartView + deltaSec);
          return;
        }

        if (this.mode === "drag-mark" && this.dragMarkTarget) {
          this._applyDragAtPointerX(x);
          this._updateEdgeScroll(x);
          return;
        }

        if (this.mode === "resize" && this.resizeTarget) {
          this._applyDragAtPointerX(x);
          this._updateEdgeScroll(x);
          return;
        }

        if (this.mode === "scrub") {
          this._applyDragAtPointerX(x);
          this._updateEdgeScroll(x);
          return;
        }

        if (this.mode === "select") {
          if (Math.abs(x - this.dragStartX) > 4) {
            this.dragHasMoved = true;
          }
          if (this.dragHasMoved) {
            this._applyDragAtPointerX(x);
            this._updateEdgeScroll(x);
          } else {
            this._updateTooltip(x);
          }
          return;
        }

        // Hover state
        const mHit = this._findMarkHandleAt(x, y);
        const h = mHit ? null : this._findEditableHandleAt(x, y);
        const prevKey = (this.hoverMark || "") + "|" + (this.hoverHandle ? (this.hoverHandle.cutId + ":" + this.hoverHandle.edge) : "");
        const nextKey = (mHit || "") + "|" + (h ? (h.cut.id + ":" + h.edge) : "");
        this.hoverMark = mHit;
        this.hoverHandle = h ? { cutId: h.cut.id, edge: h.edge } : null;
        if (mHit) {
          c.style.cursor = "ew-resize";
          this._updateTooltip(x, mHit === "in" ? "Drag to move Mark In {" : "Drag to move Mark Out }");
        } else if (h) {
          c.style.cursor = "ew-resize";
          this._updateTooltip(x, "Drag to resize " + kindColors(h.cut.kind).name.toLowerCase() + " cut");
        } else {
          c.style.cursor = y <= this.rulerHeight ? "col-resize" : "crosshair";
          this._updateTooltip(x);
        }
        if (prevKey !== nextKey || !this.mode) {
          this.render();
        }
      });

      const stopDrag = evt => {
        if (!this.mode) return;
        this._stopEdgeScroll();
        const prevMode = this.mode;
        this.mode = null;
        if (evt && evt.pointerId !== undefined) {
          try { c.releasePointerCapture(evt.pointerId); } catch (_) {}
        }
        const { x } = localXY(evt);
        c.style.cursor = "crosshair";

        if (prevMode === "drag-mark") {
          this.dragMarkTarget = null;
          if (this.markInTime !== null && this.markOutTime !== null && this.markOutTime > this.markInTime) {
            this.selection = { start: this.markInTime, end: this.markOutTime };
            this.onMarksChange({ inTime: this.markInTime, outTime: this.markOutTime });
            this.onRangeSelect({ start: this.selection.start, end: this.selection.end });
          } else {
            this.selection = null;
            this.onMarksChange({ inTime: this.markInTime, outTime: this.markOutTime });
            this.onRangeSelect(null);
          }
          this.render();
          return;
        }

        if (prevMode === "resize" && this.resizeTarget) {
          const rt = this.resizeTarget;
          this.resizeTarget = null;
          if (Math.abs(rt.curStart - rt.origStart) > 0.002 || Math.abs(rt.curEnd - rt.origEnd) > 0.002) {
            this.onUpdateCut(rt.cutId, Number(rt.curStart.toFixed(4)), Number(rt.curEnd.toFixed(4)));
          }
          this.render();
          return;
        }

        if (prevMode === "scrub") {
          const t = this._snapTime(this._xToTime(x));
          this.onSeek(t, { dragging: false });
          return;
        }

        if (prevMode === "select") {
          const minDur = this._minCutSec();
          if (this.dragHasMoved && this.selection && (this.selection.end - this.selection.start) >= minDur * 0.9) {
            this.onMarksChange({ inTime: this.markInTime, outTime: this.markOutTime });
            this.onRangeSelect({ start: this.selection.start, end: this.selection.end });
          } else {
            // Plain click seeks playhead WITHOUT wiping existing Mark In / Mark Out!
            const t = this._snapTime(this._xToTime(x));
            this.currentTime = t;
            this.onSeek(t, { dragging: false });
          }
          this.render();
        }
      };
      c.addEventListener("pointerup", stopDrag);
      c.addEventListener("pointercancel", stopDrag);
      c.addEventListener("pointerleave", () => {
        if (!this.mode) {
          this.hoverHandle = null;
          this._hideTooltip();
        }
      });

      c.addEventListener("wheel", evt => {
        if (this.duration <= 0) return;
        evt.preventDefault();
        const { x } = localXY(evt);
        const anchor = this._xToTime(x);
        if ((evt.shiftKey || Math.abs(evt.deltaX) > Math.abs(evt.deltaY)) && this.zoomFactor > 1.01) {
          const span = this.viewEnd - this.viewStart;
          const rawDelta = Math.abs(evt.deltaX) > Math.abs(evt.deltaY) ? evt.deltaX : evt.deltaY;
          const shift = (rawDelta / Math.max(1, this.width)) * span;
          this.setViewStart(this.viewStart + shift);
        } else {
          const factor = evt.deltaY > 0 ? 1.24 : 0.80;
          this.zoomBy(factor, anchor);
        }
      }, { passive: false });
    }

    _pickTickStep(span) {
      const steps = [0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
      const minSpacing = span <= 15 ? 116 : 96;
      const targetTicks = Math.max(4, Math.floor(this.width / minSpacing));
      for (const s of steps) {
        if (span / s <= targetTicks) return s;
      }
      return 600;
    }

    _samplePeakWindow(t0, t1) {
      // Use high-detail zoom slice whenever it covers [t0, t1]
      if (
        this.slicePeaks &&
        this.slicePeaks.length > 0 &&
        this.sliceEnd > this.sliceStart &&
        t0 >= this.sliceStart - 0.0005 &&
        t1 <= this.sliceEnd + 0.0005
      ) {
        const sSpan = this.sliceEnd - this.sliceStart;
        const len = this.slicePeaks.length;
        const i0 = Math.max(0, Math.min(len - 1, Math.floor(((t0 - this.sliceStart) / sSpan) * len)));
        const i1 = Math.max(i0 + 1, Math.min(len, Math.ceil(((t1 - this.sliceStart) / sSpan) * len)));
        let peak = 0;
        for (let i = i0; i < i1; i++) {
          const v = Math.abs(this.slicePeaks[i]);
          if (v > peak) peak = v;
        }
        return peak;
      }

      const peaks = this.peaks;
      if (!peaks || !peaks.length || this.duration <= 0) return 0;
      const i0 = Math.max(0, Math.min(peaks.length - 1, Math.floor((t0 / this.duration) * peaks.length)));
      const i1 = Math.max(i0 + 1, Math.min(peaks.length, Math.ceil((t1 / this.duration) * peaks.length)));
      let peak = 0;
      for (let i = i0; i < i1; i++) {
        const v = Math.abs(peaks[i]);
        if (v > peak) peak = v;
      }
      return peak;
    }

    _buildRainbowGradient(ctx, waveBottom, waveTop, alpha) {
      const grad = ctx.createLinearGradient(0, waveBottom, 0, waveTop);
      for (const [stop, color] of VOLUME_RAINBOW_STOPS) {
        grad.addColorStop(stop, alpha < 1 ? hexToRgba(color, alpha) : color);
      }
      return grad;
    }

    _drawCutRegion(ctx, cut, waveTop, waveH, isProposed) {
      let s = Number(cut.start);
      let e = Number(cut.end);
      if (this.resizeTarget && this.resizeTarget.cutId === cut.id) {
        s = this.resizeTarget.curStart;
        e = this.resizeTarget.curEnd;
      }
      if (e < this.viewStart || s > this.viewEnd) return;
      const x0 = Math.max(0, this._timeToX(s));
      const x1 = Math.min(this.width, this._timeToX(e));
      const rw = Math.max(2, x1 - x0);
      const col = kindColors(cut.kind);
      const isBeep = cut.action === "beep";

      ctx.save();
      ctx.globalAlpha = isProposed ? 0.65 : 0.92;
      ctx.fillStyle = col.bg;
      ctx.fillRect(x0, waveTop, rw, waveH);
      if (!isBeep) {
        ctx.fillStyle = this._getHatch(cut.kind || "manual", col.stripe);
        ctx.fillRect(x0, waveTop, rw, waveH);
      }

      ctx.strokeStyle = col.line;
      ctx.lineWidth = isProposed ? 1 : 1.5;
      if (isProposed || isBeep) ctx.setLineDash([4, 3]);
      ctx.strokeRect(x0 + 0.5, waveTop + 0.5, Math.max(1, rw - 1), waveH - 1);
      ctx.setLineDash([]);

      // Small crisp BEEP badge at top of beep regions when wide enough
      if (isBeep && rw >= 30) {
        ctx.font = 'bold 9px ui-sans-serif, system-ui, sans-serif';
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        const bw = Math.min(rw - 4, 32);
        const bx = x0 + rw / 2 - bw / 2;
        ctx.fillStyle = col.line;
        ctx.fillRect(bx, waveTop + 2, bw, 12);
        ctx.fillStyle = "#FFFFFF";
        ctx.fillText("BEEP", x0 + rw / 2, waveTop + 8.5);
      }

      // Premiere-style draggable edge grab bars
      if (cut.id && rw >= 6) {
        const hoverLeft = (this.hoverHandle && this.hoverHandle.cutId === cut.id && this.hoverHandle.edge === "start")
          || (this.resizeTarget && this.resizeTarget.cutId === cut.id && this.resizeTarget.edge === "start");
        const hoverRight = (this.hoverHandle && this.hoverHandle.cutId === cut.id && this.hoverHandle.edge === "end")
          || (this.resizeTarget && this.resizeTarget.cutId === cut.id && this.resizeTarget.edge === "end");

        ctx.fillStyle = col.line;
        const barW = hoverLeft ? 4 : 2;
        ctx.fillRect(x0, waveTop, barW, waveH);
        const barWR = hoverRight ? 4 : 2;
        ctx.fillRect(x1 - barWR, waveTop, barWR, waveH);

        const gripY = waveTop + waveH / 2 - 8;
        if (hoverLeft) {
          ctx.fillStyle = "#FFFFFF";
          ctx.fillRect(x0 + 1, gripY, 2, 16);
        }
        if (hoverRight) {
          ctx.fillStyle = "#FFFFFF";
          ctx.fillRect(x1 - 3, gripY, 2, 16);
        }
      }
      ctx.restore();
    }

    _drawInOutBrackets(ctx, w, rulerH, waveTop, waveH, selBg, selRing) {
      const hasIn = this.markInTime !== null;
      const hasOut = this.markOutTime !== null;
      if (!hasIn && !hasOut) return;

      // Full shaded bracket when both In and Out are set
      if (hasIn && hasOut && this.markOutTime > this.markInTime) {
        const sx0 = Math.max(0, this._timeToX(this.markInTime));
        const sx1 = Math.min(w, this._timeToX(this.markOutTime));
        const srw = Math.max(2, sx1 - sx0);
        ctx.save();
        ctx.fillStyle = selBg;
        ctx.fillRect(sx0, waveTop, srw, waveH);
        ctx.fillStyle = hexToRgba(selRing, 0.22);
        ctx.fillRect(sx0, 0, srw, rulerH);
        ctx.strokeStyle = selRing;
        ctx.lineWidth = 2;
        ctx.strokeRect(sx0 + 1, waveTop + 1, Math.max(1, srw - 2), waveH - 2);
        ctx.restore();
      }

      // Draw crisp Premiere-style { In marker
      if (hasIn && this.markInTime >= this.viewStart && this.markInTime <= this.viewEnd) {
        const ix = Math.round(this._timeToX(this.markInTime)) + 0.5;
        ctx.save();
        ctx.strokeStyle = selRing;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(ix, 0);
        ctx.lineTo(ix, waveTop + waveH);
        ctx.stroke();

        ctx.fillStyle = selRing;
        ctx.beginPath();
        ctx.moveTo(ix, 0);
        ctx.lineTo(ix + 10, 0);
        ctx.lineTo(ix + 10, 12);
        ctx.lineTo(ix, 12);
        ctx.closePath();
        ctx.fill();
        ctx.fillStyle = "#FFFFFF";
        ctx.font = 'bold 9.5px ui-monospace, "Cascadia Code", monospace';
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("{", ix + 5, 6);
        ctx.restore();
      }

      // Draw crisp Premiere-style } Out marker
      if (hasOut && this.markOutTime >= this.viewStart && this.markOutTime <= this.viewEnd) {
        const ox = Math.round(this._timeToX(this.markOutTime)) + 0.5;
        ctx.save();
        ctx.strokeStyle = selRing;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(ox, 0);
        ctx.lineTo(ox, waveTop + waveH);
        ctx.stroke();

        ctx.fillStyle = selRing;
        ctx.beginPath();
        ctx.moveTo(ox - 10, 0);
        ctx.lineTo(ox, 0);
        ctx.lineTo(ox, 12);
        ctx.lineTo(ox - 10, 12);
        ctx.closePath();
        ctx.fill();
        ctx.fillStyle = "#FFFFFF";
        ctx.font = 'bold 9.5px ui-monospace, "Cascadia Code", monospace';
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("}", ox - 5, 6);
        ctx.restore();
      }
    }

    render() {
      const ctx = this.ctx;
      const w = this.width;
      const h = this.height;
      if (!w || !h) return;

      const css = window.CutKingThemes ? window.CutKingThemes.getCssVar : () => "";
      const bg = css("--wave-bg") || "#F3EFE5";
      const surface2 = css("--surface-2") || "#F1EDE3";
      const border = css("--border") || "#DDD6C7";
      const rulerColor = css("--wave-ruler") || "#5E564B";
      const gridColor = css("--wave-grid") || "rgba(94,88,78,0.16)";
      const keptColor = css("--wave-kept") || "#5E3A99";
      const playheadColor = css("--wave-playhead") || "#5E3A99";
      const selBg = css("--sel-bg") || "rgba(94,58,153,0.18)";
      const selRing = css("--sel-ring") || "#5E3A99";
      const textSoft = css("--text-soft") || "#625B50";

      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);

      const rulerH = this.rulerHeight;
      const waveTop = rulerH + 4;
      const waveBottom = h - 4;
      const waveH = Math.max(40, waveBottom - waveTop);

      // Subtle ruler bar background
      ctx.fillStyle = surface2;
      ctx.fillRect(0, 0, w, rulerH);

      ctx.strokeStyle = border;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, rulerH + 0.5);
      ctx.lineTo(w, rulerH + 0.5);
      ctx.stroke();

      // Baseline anchored at the bottom (Premiere Pro–style bottom-up track)
      ctx.strokeStyle = border;
      ctx.beginPath();
      ctx.moveTo(0, waveBottom + 0.5);
      ctx.lineTo(w, waveBottom + 0.5);
      ctx.stroke();

      if (this.duration <= 0) {
        ctx.fillStyle = textSoft;
        ctx.font = '12px "Segoe UI", system-ui, sans-serif';
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("Open a video or audio file to inspect its bottom-up waveform timeline", w / 2, waveTop + waveH / 2);
        return;
      }

      const span = Math.max(0.01, this.viewEnd - this.viewStart);
      const showTimecode = span <= 15;

      // Subtle horizontal dB reference lines (-6 / -18 / -36 dB) with crisp pill backing
      const dbLines = [-6, -18, -36];
      const dbLabelCoords = [];
      ctx.save();
      for (const db of dbLines) {
        const yNorm = ampToNormY(dbToAmp(db));
        const y = Math.round(waveBottom - yNorm * waveH) + 0.5;
        ctx.strokeStyle = gridColor;
        ctx.setLineDash([3, 4]);
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
        ctx.stroke();
        ctx.setLineDash([]);
        dbLabelCoords.push({ text: db + " dB", y });
      }
      ctx.restore();

      // Subtle per-frame ticks along ruler when zoomed in (span <= 15s)
      if (showTimecode && this.fps > 0) {
        const pxPerFrame = this.width / (span * this.fps);
        if (pxPerFrame >= 5) {
          const firstFrame = Math.floor(this.viewStart * this.fps);
          const lastFrame = Math.ceil(this.viewEnd * this.fps);
          ctx.strokeStyle = hexToRgba(rulerColor, 0.35);
          ctx.lineWidth = 1;
          ctx.beginPath();
          for (let f = firstFrame; f <= lastFrame; f++) {
            const ft = f / this.fps;
            const fx = Math.round(this._timeToX(ft)) + 0.5;
            if (fx < 0 || fx > w) continue;
            ctx.moveTo(fx, rulerH - 3);
            ctx.lineTo(fx, rulerH);
          }
          ctx.stroke();
        }
      }

      // Major ruler ticks & labels
      const tickStep = this._pickTickStep(span);
      const firstTick = Math.ceil(this.viewStart / tickStep) * tickStep;
      ctx.font = showTimecode
        ? '10px ui-monospace, "Cascadia Code", monospace'
        : '10.5px "Segoe UI", system-ui, sans-serif';
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      for (let t = firstTick; t <= this.viewEnd + 0.0005; t += tickStep) {
        const x = Math.round(this._timeToX(t)) + 0.5;
        ctx.strokeStyle = gridColor;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x, rulerH);
        ctx.lineTo(x, waveBottom);
        ctx.stroke();

        ctx.strokeStyle = rulerColor;
        ctx.beginPath();
        ctx.moveTo(x, rulerH - 6);
        ctx.lineTo(x, rulerH);
        ctx.stroke();

        ctx.fillStyle = rulerColor;
        const label = showTimecode
          ? formatTimecode(t, this.fps)
          : (tickStep < 1 ? formatTimePrecise(t) : formatTimeShort(t));
        ctx.fillText(label, x + 4, 4);
      }

      // ---- Bottom-Up Filled Waveform + Glowing Top Contour Line ----
      const hasPeaks = (this.peaks && this.peaks.length > 0) || (this.slicePeaks && this.slicePeaks.length > 0);
      if (hasPeaks) {
        const stepPx = 1.5;
        const pts = [];
        for (let px = 0; px <= w; px += stepPx) {
          const t0 = this._xToTime(px);
          const t1 = this._xToTime(px + stepPx);
          const peak = this._samplePeakWindow(t0, t1);
          const yNorm = ampToNormY(peak);
          const y = waveBottom - Math.max(1.2, yNorm * (waveH - 2));
          pts.push({ x: px, y });
        }
        if (pts.length && pts[pts.length - 1].x < w) {
          const peak = this._samplePeakWindow(this._xToTime(w - stepPx), this.viewEnd);
          pts.push({ x: w, y: waveBottom - Math.max(1.2, ampToNormY(peak) * (waveH - 2)) });
        }

        const drawWavePass = (alphaScale) => {
          ctx.save();
          ctx.globalAlpha = alphaScale;

          // Filled bottom-up area
          ctx.beginPath();
          ctx.moveTo(0, waveBottom);
          for (let i = 0; i < pts.length; i++) {
            ctx.lineTo(pts[i].x, pts[i].y);
          }
          ctx.lineTo(w, waveBottom);
          ctx.closePath();

          if (this.rainbow) {
            ctx.fillStyle = this._buildRainbowGradient(ctx, waveBottom, waveTop, 0.72);
          } else {
            const fillGrad = ctx.createLinearGradient(0, waveTop, 0, waveBottom);
            fillGrad.addColorStop(0.00, hexToRgba(keptColor, 0.62));
            fillGrad.addColorStop(0.65, hexToRgba(keptColor, 0.30));
            fillGrad.addColorStop(1.00, hexToRgba(keptColor, 0.12));
            ctx.fillStyle = fillGrad;
          }
          ctx.fill();

          // Glowing top contour stroke
          ctx.beginPath();
          for (let i = 0; i < pts.length; i++) {
            if (i === 0) ctx.moveTo(pts[i].x, pts[i].y);
            else ctx.lineTo(pts[i].x, pts[i].y);
          }
          ctx.lineWidth = this.rainbow ? 2.0 : 1.75;
          ctx.lineJoin = "round";
          if (this.rainbow) {
            ctx.strokeStyle = this._buildRainbowGradient(ctx, waveBottom, waveTop, 1.0);
            ctx.shadowColor = "rgba(139, 92, 246, 0.32)";
            ctx.shadowBlur = 4;
          } else {
            ctx.strokeStyle = keptColor;
            ctx.shadowColor = hexToRgba(keptColor, 0.35);
            ctx.shadowBlur = 4;
          }
          ctx.stroke();
          ctx.restore();
        };

        // Main vivid pass
        drawWavePass(1.0);

        // Softly dim audio inside applied cut intervals so kept speech stands out clearly
        if (this.mergedCuts.length) {
          ctx.save();
          ctx.beginPath();
          for (const c of this.mergedCuts) {
            if (c.end < this.viewStart || c.start > this.viewEnd) continue;
            const cx0 = Math.max(0, this._timeToX(c.start));
            const cx1 = Math.min(w, this._timeToX(c.end));
            if (cx1 > cx0) ctx.rect(cx0, waveTop, cx1 - cx0, waveH);
          }
          ctx.clip();
          ctx.fillStyle = bg;
          ctx.fillRect(0, waveTop, w, waveH);
          drawWavePass(0.24);
          ctx.restore();
        }
      }

      // Advisory Whisper word spans beyond resized cuts (never dimmed, never cut)
      if (this.advisorySpans && this.advisorySpans.length) {
        ctx.save();
        ctx.setLineDash([4, 3]);
        ctx.lineWidth = 1.25;
        ctx.strokeStyle = hexToRgba(rulerColor, 0.55);
        for (const a of this.advisorySpans) {
          if (a.end < this.viewStart || a.start > this.viewEnd) continue;
          const ax0 = Math.max(0, this._timeToX(a.start));
          const ax1 = Math.min(w, this._timeToX(a.end));
          if (ax1 - ax0 < 2) continue;
          ctx.beginPath();
          ctx.moveTo(ax0, waveTop + 2);
          ctx.lineTo(ax1, waveTop + 2);
          ctx.moveTo(ax0, waveBottom - 2);
          ctx.lineTo(ax1, waveBottom - 2);
          ctx.stroke();
        }
        ctx.restore();
      }

      // Proposed cuts (color-coded by kind)
      for (const p of this.proposedCuts) {
        if (p.status !== "proposed") continue;
        this._drawCutRegion(ctx, p, waveTop, waveH, true);
      }

      // Applied & manual cuts (color-coded by kind with grab handles)
      for (const c of this.appliedCuts) {
        if (c.status === "dismissed") continue;
        this._drawCutRegion(ctx, c, waveTop, waveH, false);
      }

      // Premiere-style In/Out brackets & selection
      this._drawInOutBrackets(ctx, w, rulerH, waveTop, waveH, selBg, selRing);

      // Crisp translucent pill backing for -6 / -18 / -36 dB labels (legible on Theme & Volume Rainbow)
      if (dbLabelCoords && dbLabelCoords.length) {
        ctx.save();
        ctx.font = 'bold 9px ui-monospace, "Cascadia Code", monospace';
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        const pillBg = hexToRgba(bg, 0.84);
        const pillBorder = hexToRgba(border, 0.72);
        const pillText = hexToRgba(rulerColor, 0.90);
        for (const lbl of dbLabelCoords) {
          const tw = ctx.measureText(lbl.text).width;
          const px = 4;
          const ph = 12;
          const pw = Math.ceil(tw + 7);
          const py = Math.max(waveTop + 1, Math.min(waveBottom - ph - 1, lbl.y - ph / 2));
          ctx.fillStyle = pillBg;
          ctx.strokeStyle = pillBorder;
          ctx.lineWidth = 1;
          ctx.beginPath();
          if (ctx.roundRect) {
            ctx.roundRect(px, py, pw, ph, 3);
          } else {
            ctx.rect(px, py, pw, ph);
          }
          ctx.fill();
          ctx.stroke();
          ctx.fillStyle = pillText;
          ctx.fillText(lbl.text, px + 3.5, py + ph / 2 + 0.3);
        }
        ctx.restore();
      }

      // Hover hairline
      if (this.hoverTime !== null && this.hoverTime >= this.viewStart && this.hoverTime <= this.viewEnd && this.mode !== "resize") {
        const hx = Math.round(this._timeToX(this.hoverTime)) + 0.5;
        ctx.save();
        ctx.strokeStyle = rulerColor;
        ctx.globalAlpha = 0.4;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(hx, rulerH);
        ctx.lineTo(hx, waveBottom);
        ctx.stroke();
        ctx.restore();
      }

      // Playhead scrubber
      if (this.currentTime >= this.viewStart && this.currentTime <= this.viewEnd) {
        const px = Math.round(this._timeToX(this.currentTime)) + 0.5;
        ctx.strokeStyle = playheadColor;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(px, 0);
        ctx.lineTo(px, h);
        ctx.stroke();

        ctx.fillStyle = playheadColor;
        ctx.beginPath();
        ctx.moveTo(px - 6, 0);
        ctx.lineTo(px + 6, 0);
        ctx.lineTo(px, 9);
        ctx.closePath();
        ctx.fill();
      }
    }
  }

  window.CutKingWaveform = CutKingWaveform;
  window.CutKingWaveform.formatTimecode = formatTimecode;
})();
