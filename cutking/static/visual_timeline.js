/* CutKing v3.0 — Multi-Track Visual Timeline Controller & Transition Popover */
(function () {
  "use strict";

  const FALLBACK_TRANSITIONS = [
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

  function getTransitions() {
    if (
      window.CutKingVisualStage &&
      Array.isArray(window.CutKingVisualStage.TRANSITION_CATALOG) &&
      window.CutKingVisualStage.TRANSITION_CATALOG.length > 0
    ) {
      return window.CutKingVisualStage.TRANSITION_CATALOG;
    }
    return FALLBACK_TRANSITIONS;
  }

  function findTransitionMeta(id) {
    const target = String(id || "none").toLowerCase();
    const list = getTransitions();
    for (let i = 0; i < list.length; i += 1) {
      if (list[i].id === target) return list[i];
    }
    return list[0];
  }

  function clamp(v, lo, hi) {
    const n = Number(v);
    if (!Number.isFinite(n)) return lo;
    return Math.max(lo, Math.min(hi, n));
  }

  function round3(v) {
    return Math.round(Number(v || 0) * 1000) / 1000;
  }

  function formatDur(sec) {
    const s = Math.max(0, Number(sec) || 0);
    if (s >= 60) {
      const m = Math.floor(s / 60);
      const r = s - m * 60;
      return m + ":" + String(Math.floor(r)).padStart(2, "0");
    }
    return s.toFixed(1) + "s";
  }

  function formatEasingLabel(easing) {
    const e = String(easing || "ease_in_out").trim().toLowerCase();
    if (e === "ease_in_out") return "ease in/out";
    if (e === "ease_in") return "ease in";
    if (e === "ease_out") return "ease out";
    if (e === "bounce") return "bounce";
    return "linear";
  }

  function isInternalAssetDrag(ev) {
    const dt = ev && ev.dataTransfer;
    if (!dt) return false;
    const types = Array.prototype.slice.call(dt.types || []);
    if (types.indexOf("application/x-cutking-asset") !== -1) return true;
    if (types.indexOf("Files") !== -1) return false;
    return true;
  }

  function kfLeftCss(kfOffset, dur) {
    const safeDur = Math.max(0.05, Number(dur) || 0.05);
    const pct = clamp((Number(kfOffset) || 0) / safeDur * 100, 0, 100);
    return "max(5px, min(calc(100% - 5px), " + pct + "%))";
  }

  function kindIcon(kind) {
    const k = String(kind || "image").toLowerCase();
    if (k === "video") return "🎬";
    if (k === "sticker") return "⭐";
    if (k === "text") return "T";
    return "🖼";
  }

  function hexToRgba(hex, alpha) {
    const raw = String(hex || "#7C3AED").trim().replace("#", "");
    if (raw.length === 3) {
      const r = parseInt(raw[0] + raw[0], 16);
      const g = parseInt(raw[1] + raw[1], 16);
      const b = parseInt(raw[2] + raw[2], 16);
      return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
    }
    if (raw.length >= 6) {
      const r = parseInt(raw.slice(0, 2), 16);
      const g = parseInt(raw.slice(2, 4), 16);
      const b = parseInt(raw.slice(4, 6), 16);
      return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
    }
    return "rgba(124,58,237," + alpha + ")";
  }

  function ensureStylesInjected() {
    if (document.getElementById("ck-visual-timeline-styles")) return;
    const style = document.createElement("style");
    style.id = "ck-visual-timeline-styles";
    style.textContent = [
      ".vt-header-row, .vt-lane-row { height: 40px; min-height: 40px; flex-shrink: 0; box-sizing: border-box; border-bottom: 1px solid var(--border, #ddd); position: relative; }",
      ".vt-header-row { display: flex; align-items: center; justify-content: space-between; gap: 3px; padding: 0 5px; background: var(--surface, #fcfbf6); font-size: 11px; color: var(--text, #23211e); border-left: 3px solid transparent; transition: background-color 100ms ease, border-color 100ms ease; cursor: pointer; }",
      ".vt-header-row.is-selected { background: var(--accent-soft, #ece5f6); border-left-color: var(--accent, #5e3a99); }",
      ".vt-header-row.is-hidden-layer { opacity: 0.55; }",
      ".vt-header-row.is-main { background: var(--surface-2, #f1ede3); }",
      ".vt-header-left { display: flex; align-items: center; gap: 4px; min-width: 0; flex: 1 1 auto; }",
      ".vt-badge { flex: 0 0 auto; font-size: 9.5px; font-weight: 800; color: #fff; padding: 2px 5px; border-radius: 4px; letter-spacing: 0.02em; line-height: 1.2; }",
      ".vt-badge-main { background: var(--accent, #5e3a99); }",
      ".vt-name { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; cursor: pointer; }",
      ".vt-name-input { flex: 1 1 auto; min-width: 0; width: 100%; font-size: 11px; font-weight: 600; padding: 1px 4px; border: 1px solid var(--accent, #5e3a99); border-radius: 4px; background: var(--surface, #fff); color: var(--text, #222); outline: none; }",
      ".vt-header-actions { display: flex; align-items: center; gap: 1px; flex: 0 0 auto; }",
      ".vt-btn { border: 1px solid transparent; background: transparent; color: var(--text-muted, #555); border-radius: 4px; min-width: 18px; height: 19px; padding: 0 2px; font-size: 10px; line-height: 1; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; }",
      ".vt-btn:hover { background: var(--surface-3, #e5e0d4); color: var(--text, #111); border-color: var(--border, #ccc); }",
      ".vt-btn.is-active { color: var(--accent, #5e3a99); background: var(--accent-soft, #ece5f6); border-color: var(--accent, #5e3a99); }",
      ".vt-btn.is-danger:hover { color: #b91c1c; background: rgba(220,38,38,0.12); border-color: rgba(220,38,38,0.3); }",
      ".vt-btn-wide { padding: 0 5px; font-weight: 600; font-size: 10px; }",
      ".vt-btn-rename { opacity: 0.42; font-size: 10px; min-width: 16px; height: 18px; padding: 0 2px; flex: 0 0 auto; transition: opacity 100ms ease; }",
      ".vt-header-row:hover .vt-btn-rename, .vt-header-row.is-selected .vt-btn-rename, .vt-btn-rename:hover { opacity: 1; }",
      ".vt-lane-row { background: var(--wave-bg, #f3efe5); overflow: hidden; user-select: none; }",
      ".vt-lane-row.is-hidden-layer { opacity: 0.42; }",
      ".vt-lane-row.is-selected { background: color-mix(in srgb, var(--accent-soft, #ece5f6) 35%, var(--wave-bg, #f3efe5)); }",
      ".vt-lane-row.is-locked-layer { background-image: repeating-linear-gradient(-45deg, transparent 0 8px, rgba(0,0,0,0.035) 8px 16px); }",
      ".vt-lane-row.is-drop-target { outline: 2px dashed var(--accent, #5e3a99); outline-offset: -2px; background: var(--accent-soft, rgba(94,58,153,0.12)); }",
      ".vt-lane-row.is-main { background: var(--surface-2, #ede8dc); }",
      ".vt-main-bar { position: absolute; top: 5px; bottom: 5px; border-radius: 6px; border: 1.5px solid var(--accent, #5e3a99); background: linear-gradient(90deg, rgba(94,58,153,0.22), rgba(94,58,153,0.14)); display: flex; align-items: center; padding: 0 8px; gap: 6px; font-size: 11px; font-weight: 600; color: var(--text, #222); cursor: pointer; overflow: hidden; white-space: nowrap; }",
      ".vt-main-bar.is-selected { box-shadow: 0 0 0 2px var(--accent, #5e3a99); background: linear-gradient(90deg, rgba(94,58,153,0.34), rgba(94,58,153,0.20)); }",
      ".vt-drop-line { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--accent, #5e3a99); transform: translateX(-50%); box-shadow: 0 0 6px var(--accent, #5e3a99); pointer-events: none; z-index: 16; }",
      ".vt-drop-line::before, .vt-drop-line::after { content: ''; position: absolute; left: 50%; width: 7px; height: 7px; background: var(--accent, #5e3a99); border: 1px solid #fff; border-radius: 50%; transform: translateX(-50%); box-sizing: border-box; }",
      ".vt-drop-line::before { top: 0; }",
      ".vt-drop-line::after { bottom: 0; }",
      ".vt-playhead { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--wave-playhead, #5e3a99); pointer-events: none; z-index: 15; transform: translateX(-1px); }",
      ".vt-clip { position: absolute; top: 4px; bottom: 4px; min-width: 24px; border-radius: 6px; border: 1.5px solid #7C3AED; background: rgba(124,58,237,0.22); color: var(--text, #1f1b24); display: flex; align-items: center; padding: 0 9px; gap: 5px; cursor: grab; overflow: hidden; box-sizing: border-box; z-index: 4; transition: box-shadow 80ms ease; user-select: none; touch-action: none; }",
      ".vt-clip:hover { z-index: 6; }",
      ".vt-clip:active { cursor: grabbing; }",
      ".vt-clip.is-dragging { opacity: 0.92; z-index: 14; cursor: grabbing; box-shadow: 0 4px 14px rgba(0,0,0,0.32); }",
      ".vt-clip.is-selected { box-shadow: 0 0 0 2px #fff, 0 0 0 3.5px var(--accent, #5e3a99); z-index: 8; }",
      ".vt-clip.is-locked { cursor: not-allowed; opacity: 0.8; }",
      ".vt-clip-inner { display: flex; align-items: center; gap: 5px; width: 100%; min-width: 0; overflow: hidden; pointer-events: none; }",
      ".vt-clip-thumb { width: 20px; height: 20px; border-radius: 4px; object-fit: cover; flex: 0 0 auto; background: rgba(0,0,0,0.18); }",
      ".vt-clip-icon { font-size: 12px; flex: 0 0 auto; line-height: 1; }",
      ".vt-clip-title { font-size: 11px; font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1 1 auto; min-width: 0; }",
      ".vt-clip-dur { font-size: 9.5px; font-family: var(--mono-font, monospace); opacity: 0.8; flex: 0 0 auto; }",
      ".vt-clip-link { pointer-events: auto; border: none; background: rgba(0,0,0,0.16); color: inherit; border-radius: 3px; font-size: 10px; padding: 1px 3px; cursor: pointer; flex: 0 0 auto; line-height: 1.1; }",
      ".vt-clip-link:hover { background: rgba(0,0,0,0.32); }",
      ".vt-trim-handle { position: absolute; top: 0; bottom: 0; width: 8px; cursor: ew-resize; z-index: 10; border-radius: 4px; touch-action: none; }",
      ".vt-clip.is-compact .vt-trim-handle { width: 6px; }",
      ".vt-trim-left { left: 0; }",
      ".vt-trim-right { right: 0; }",
      ".vt-trim-handle::after { content: ''; position: absolute; top: 7px; bottom: 7px; width: 2.5px; border-radius: 2px; background: rgba(255,255,255,0.82); left: 50%; transform: translateX(-50%); opacity: 0; transition: opacity 100ms ease; box-shadow: 0 0 2px rgba(0,0,0,0.55); }",
      ".vt-clip:hover .vt-trim-handle::after, .vt-clip.is-selected .vt-trim-handle::after { opacity: 1; }",
      ".vt-tr-dot { position: absolute; top: 3px; width: 5px; height: 5px; border-radius: 50%; background: var(--accent, #a78bfa); border: 1px solid #fff; pointer-events: none; z-index: 7; opacity: 0.92; }",
      ".vt-tr-dot-in { left: 3px; }",
      ".vt-tr-dot-out { right: 3px; }",
      ".vt-kf-diamond { position: absolute; bottom: 2px; width: 9px; height: 9px; background: #facc15; border: 1.5px solid #1e1b24; transform: translateX(-50%) rotate(45deg); z-index: 12; pointer-events: auto; cursor: pointer; box-shadow: 0 1px 3px rgba(0,0,0,0.4); box-sizing: border-box; transition: transform 90ms ease, background-color 90ms ease, box-shadow 90ms ease; }",
      ".vt-kf-diamond:hover { transform: translateX(-50%) rotate(45deg) scale(1.38); background: #fde047; border-color: #111; box-shadow: 0 0 0 2px rgba(250,204,21,0.45), 0 2px 6px rgba(0,0,0,0.45); z-index: 14; }",
      ".vt-kf-diamond:focus-visible { outline: 2px solid #fff; outline-offset: 1px; }",
      ".vt-empty-hint { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 10.5px; color: var(--text-soft, #777); pointer-events: none; opacity: 0.72; }",
      ".vt-ctx-menu { position: fixed; z-index: 420; min-width: 168px; background: var(--surface, #fcfbf6); border: 1px solid var(--border-strong, #c8bfa9); border-radius: 8px; box-shadow: var(--shadow, 0 8px 28px rgba(0,0,0,0.22)); padding: 4px; display: flex; flex-direction: column; gap: 1px; }",
      ".vt-ctx-item { border: none; background: transparent; color: var(--text, #222); font-size: 12px; font-weight: 500; text-align: left; padding: 6px 10px; border-radius: 5px; cursor: pointer; display: flex; align-items: center; gap: 7px; }",
      ".vt-ctx-item:hover { background: var(--accent-soft, #ece5f6); color: var(--accent, #5e3a99); }",
      ".vt-ctx-item.is-danger:hover { background: rgba(220,38,38,0.12); color: #b91c1c; }",
      ".vt-tr-popover { position: fixed; z-index: 450; width: 296px; max-width: calc(100vw - 16px); background: var(--surface, #fcfbf6); border: 1px solid var(--border-strong, #c8bfa9); border-radius: 10px; box-shadow: var(--shadow, 0 12px 32px rgba(0,0,0,0.25)); padding: 10px; color: var(--text, #222); font-family: var(--ui-font, 'Segoe UI', sans-serif); }",
      ".vt-tr-pop-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }",
      ".vt-tr-pop-title { font-size: 12.5px; font-weight: 700; }",
      ".vt-tr-pop-close { border: none; background: transparent; color: var(--text-muted, #666); font-size: 16px; line-height: 1; cursor: pointer; padding: 2px 6px; border-radius: 5px; }",
      ".vt-tr-pop-close:hover { background: var(--surface-2, #eee); color: var(--text, #111); }",
      ".vt-tr-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 4px; max-height: 320px; overflow-y: auto; margin-bottom: 9px; }",
      ".vt-tr-opt { display: flex; align-items: center; gap: 6px; padding: 5px 7px; border-radius: 6px; border: 1px solid var(--border, #ddd); background: var(--surface-2, #f1ede3); color: var(--text, #222); font-size: 11px; font-weight: 600; cursor: pointer; text-align: left; }",
      ".vt-tr-opt:hover { border-color: var(--accent, #5e3a99); background: var(--accent-soft, #ece5f6); }",
      ".vt-tr-opt.is-selected { border-color: var(--accent, #5e3a99); background: var(--accent, #5e3a99); color: var(--accent-text, #fff); }",
      ".vt-tr-opt-icon { font-size: 12px; width: 15px; text-align: center; flex: 0 0 auto; }",
      ".vt-tr-dur-row { display: flex; align-items: center; gap: 8px; margin-bottom: 9px; font-size: 11px; font-weight: 600; }",
      ".vt-tr-dur-row input[type='range'] { flex: 1 1 auto; accent-color: var(--accent, #5e3a99); }",
      ".vt-tr-dur-val { font-family: var(--mono-font, monospace); min-width: 38px; text-align: right; color: var(--accent, #5e3a99); }",
      ".vt-tr-pop-foot { display: flex; align-items: center; justify-content: flex-end; gap: 6px; }"
    ].join("\n");
    document.head.appendChild(style);
  }

  class TransitionPopover {
    constructor(options) {
      ensureStylesInjected();
      this.opts = options || {};
      this.el = null;
      this.selectedId = "none";
      this.durationSec = 0.5;
      this.context = null;

      this._onDocClick = (ev) => {
        if (!this.el) return;
        if (this.el.contains(ev.target)) return;
        if (this.context && this.context.anchorEl && this.context.anchorEl.contains(ev.target)) return;
        this.close();
      };
      this._onKeyDown = (ev) => {
        if (ev.key === "Escape" && this.el) {
          this.close();
        }
      };
    }

    open(anchorOrConfig, maybeOpts) {
      this.close();
      const cfg =
        anchorOrConfig && anchorOrConfig.nodeType === 1
          ? Object.assign({ anchorEl: anchorOrConfig }, maybeOpts || {})
          : Object.assign({}, anchorOrConfig || {});
      this.context = cfg;
      this.selectedId = String(cfg.currentId || cfg.transitionId || "none").toLowerCase();
      this.durationSec = clamp(cfg.currentDuration !== undefined ? cfg.currentDuration : 0.5, 0.1, 2.5);

      const edgeLabel = cfg.edge === "out" ? "Transition Out" : "Transition In";
      const pop = document.createElement("div");
      pop.className = "vt-tr-popover";
      pop.setAttribute("role", "dialog");
      pop.setAttribute("aria-label", edgeLabel);

      const head = document.createElement("div");
      head.className = "vt-tr-pop-head";
      const title = document.createElement("span");
      title.className = "vt-tr-pop-title";
      title.textContent = edgeLabel;
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "vt-tr-pop-close";
      closeBtn.textContent = "×";
      closeBtn.title = "Close";
      closeBtn.addEventListener("click", () => this.close());
      head.appendChild(title);
      head.appendChild(closeBtn);
      pop.appendChild(head);

      const grid = document.createElement("div");
      grid.className = "vt-tr-grid";
      const transitions = getTransitions();
      const buttons = [];
      for (let i = 0; i < transitions.length; i += 1) {
        const tr = transitions[i];
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "vt-tr-opt" + (tr.id === this.selectedId ? " is-selected" : "");
        btn.dataset.transitionId = tr.id;
        const iconSpan = document.createElement("span");
        iconSpan.className = "vt-tr-opt-icon";
        iconSpan.textContent = tr.icon || "•";
        const lblSpan = document.createElement("span");
        lblSpan.textContent = tr.label || tr.id;
        btn.appendChild(iconSpan);
        btn.appendChild(lblSpan);
        btn.addEventListener("click", () => {
          this.selectedId = tr.id;
          for (let j = 0; j < buttons.length; j += 1) {
            buttons[j].classList.toggle("is-selected", buttons[j].dataset.transitionId === tr.id);
          }
        });
        buttons.push(btn);
        grid.appendChild(btn);
      }
      pop.appendChild(grid);

      const durRow = document.createElement("div");
      durRow.className = "vt-tr-dur-row";
      const durLabel = document.createElement("span");
      durLabel.textContent = "Duration";
      const slider = document.createElement("input");
      slider.type = "range";
      slider.min = "0.1";
      slider.max = "2.5";
      slider.step = "0.05";
      slider.value = String(this.durationSec);
      const durVal = document.createElement("span");
      durVal.className = "vt-tr-dur-val";
      durVal.textContent = this.durationSec.toFixed(2) + "s";
      slider.addEventListener("input", () => {
        this.durationSec = clamp(parseFloat(slider.value), 0.1, 2.5);
        durVal.textContent = this.durationSec.toFixed(2) + "s";
      });
      durRow.appendChild(durLabel);
      durRow.appendChild(slider);
      durRow.appendChild(durVal);
      pop.appendChild(durRow);

      const foot = document.createElement("div");
      foot.className = "vt-tr-pop-foot";
      const clearBtn = document.createElement("button");
      clearBtn.type = "button";
      clearBtn.className = "btn btn-sm btn-ghost";
      clearBtn.textContent = "Clear";
      clearBtn.addEventListener("click", () => {
        const cb = cfg.onClear || this.opts.onClear;
        const applyCb = cfg.onApply || this.opts.onApply;
        if (typeof cb === "function") {
          cb(cfg);
        } else if (typeof applyCb === "function") {
          applyCb("none", this.durationSec, cfg);
        }
        this.close();
      });

      const applyBtn = document.createElement("button");
      applyBtn.type = "button";
      applyBtn.className = "btn btn-sm btn-primary";
      applyBtn.textContent = "Apply";
      applyBtn.addEventListener("click", () => {
        const applyCb = cfg.onApply || this.opts.onApply;
        if (typeof applyCb === "function") {
          applyCb(this.selectedId, this.durationSec, cfg);
        }
        this.close();
      });

      foot.appendChild(clearBtn);
      foot.appendChild(applyBtn);
      pop.appendChild(foot);

      document.body.appendChild(pop);
      this.el = pop;
      this._position(cfg.anchorEl);

      window.setTimeout(() => {
        document.addEventListener("mousedown", this._onDocClick);
        document.addEventListener("keydown", this._onKeyDown);
      }, 0);
    }

    _position(anchorEl) {
      if (!this.el) return;
      const popRect = this.el.getBoundingClientRect();
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      let left = Math.max(8, (vw - popRect.width) / 2);
      let top = Math.max(8, (vh - popRect.height) / 2);

      if (anchorEl && typeof anchorEl.getBoundingClientRect === "function") {
        const ar = anchorEl.getBoundingClientRect();
        left = ar.left + ar.width / 2 - popRect.width / 2;
        top = ar.top - popRect.height - 8;
        if (top < 8) {
          top = ar.bottom + 8;
        }
      }

      left = clamp(left, 8, Math.max(8, vw - popRect.width - 8));
      top = clamp(top, 8, Math.max(8, vh - popRect.height - 8));
      this.el.style.left = Math.round(left) + "px";
      this.el.style.top = Math.round(top) + "px";
    }

    close() {
      if (this.el && this.el.parentNode) {
        this.el.parentNode.removeChild(this.el);
      }
      this.el = null;
      this.context = null;
      document.removeEventListener("mousedown", this._onDocClick);
      document.removeEventListener("keydown", this._onKeyDown);
    }

    destroy() {
      this.close();
    }
  }

  class VisualTimelineController {
    constructor(headersEl, lanesEl, options) {
      ensureStylesInjected();
      this.headersEl = headersEl;
      this.lanesEl = lanesEl;
      this.opts = options || {};

      this.project = null;
      this.viewStart = 0;
      this.viewEnd = 10;
      this.selected = null; // {type: "main"} | {type: "clip", layerId, clipId} | {type: "layer", layerId}
      this.editedTime = 0;

      this._playheadEls = [];
      this._laneEls = new Map(); // layerId -> laneEl
      this._dropClearFns = [];
      this._drag = null;
      this._pendingRender = null;
      this._ctxMenuEl = null;

      this._onDocClickCtx = (ev) => {
        if (this._ctxMenuEl && !this._ctxMenuEl.contains(ev.target)) {
          this._closeContextMenu();
        }
      };
      this._onClearAllDrops = () => {
        this._clearAllDropVisuals();
      };
      this._onKeyDownDrag = (ev) => {
        if (ev.key === "Escape" && this._drag) {
          this._cancelDrag();
        }
      };
      this._onWindowBlur = () => {
        if (this._drag) {
          this._finishDrag(this._drag.pointerId);
        }
        this._clearAllDropVisuals();
      };
      this._onPointerMove = this._handleDragMove.bind(this);
      this._onPointerUp = this._handleDragEnd.bind(this);
      document.addEventListener("pointermove", this._onPointerMove);
      document.addEventListener("pointerup", this._onPointerUp);
      document.addEventListener("pointercancel", this._onPointerUp);
      document.addEventListener("mousedown", this._onDocClickCtx);
      document.addEventListener("dragend", this._onClearAllDrops);
      document.addEventListener("drop", this._onClearAllDrops);
      document.addEventListener("keydown", this._onKeyDownDrag);
      window.addEventListener("blur", this._onWindowBlur);
    }

    _call(name) {
      const fn = this.opts[name];
      if (typeof fn === "function") {
        const args = Array.prototype.slice.call(arguments, 1);
        return fn.apply(this.opts, args);
      }
      return undefined;
    }

    _maybeSnap(t) {
      const val = Math.max(0, Number(t) || 0);
      if (this._call("isSnapEnabled")) {
        const snapped = this._call("snapTime", val);
        if (Number.isFinite(Number(snapped))) {
          return Math.max(0, Number(snapped));
        }
      }
      return val;
    }

    _getSpan() {
      const span = this.viewEnd - this.viewStart;
      return span > 0.05 ? span : 1;
    }

    _timeToPct(t) {
      return ((Number(t) - this.viewStart) / this._getSpan()) * 100;
    }

    _pxToTime(laneEl, clientX) {
      const rect = laneEl.getBoundingClientRect();
      const frac = clamp((clientX - rect.left) / Math.max(1, rect.width), 0, 1);
      return this.viewStart + frac * this._getSpan();
    }

    _getEditedDuration() {
      if (!this.project) return 0;
      if (Number.isFinite(Number(this.project.edited_duration)) && Number(this.project.edited_duration) > 0) {
        return Number(this.project.edited_duration);
      }
      const media = this.project.media || {};
      return Math.max(0, Number(media.duration) || 0);
    }

    _resolveClipThumbUrl(clip) {
      if (!clip) return "";
      if (clip.kind === "sticker" && clip.sticker_name) {
        return "/api/stickers/file/" + encodeURIComponent(String(clip.sticker_name));
      }
      if (clip.kind === "image" && clip.asset_id) {
        return "/api/media-library/" + encodeURIComponent(String(clip.asset_id)) + "/media";
      }
      return "";
    }

    _closeContextMenu() {
      if (this._ctxMenuEl && this._ctxMenuEl.parentNode) {
        this._ctxMenuEl.parentNode.removeChild(this._ctxMenuEl);
      }
      this._ctxMenuEl = null;
    }

    _openContextMenu(clientX, clientY, layer, clip) {
      this._closeContextMenu();
      const menu = document.createElement("div");
      menu.className = "vt-ctx-menu";

      const addItem = (label, danger, onClick) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "vt-ctx-item" + (danger ? " is-danger" : "");
        btn.textContent = label;
        btn.addEventListener("click", () => {
          this._closeContextMenu();
          onClick();
        });
        menu.appendChild(btn);
      };

      addItem("🎛 Edit in Visual Inspector", false, () => {
        this._call("onOpenClipInVisual", layer.id, clip.id);
      });
      const splitT = this.editedTime;
      const inBounds = splitT > clip.start_sec + 0.08 && splitT < clip.start_sec + clip.duration_sec - 0.08;
      addItem(inBounds ? "✂ Split at Playhead" : "✂ Split at Midpoint", false, () => {
        const t = inBounds ? splitT : clip.start_sec + clip.duration_sec / 2;
        this._call("onSplitClip", layer.id, clip.id, round3(t));
      });
      addItem("⧉ Duplicate", false, () => {
        this._call("onDuplicateClip", layer.id, clip.id);
      });
      if (clip.linked_audio_clip_id) {
        addItem("⛓ Unlink Audio", false, () => {
          this._call("onUnlinkClip", layer.id, clip.id);
        });
      }
      addItem("✕ Delete Clip", true, () => {
        this._call("onDeleteClip", layer.id, clip.id);
      });

      document.body.appendChild(menu);
      const mr = menu.getBoundingClientRect();
      const left = clamp(clientX, 8, Math.max(8, window.innerWidth - mr.width - 8));
      const top = clamp(clientY, 8, Math.max(8, window.innerHeight - mr.height - 8));
      menu.style.left = Math.round(left) + "px";
      menu.style.top = Math.round(top) + "px";
      this._ctxMenuEl = menu;
    }

    isDragging() {
      return Boolean(this._drag);
    }

    setSelected(selected) {
      this.selected = selected || null;
      if (this.headersEl) {
        const hdrs = this.headersEl.querySelectorAll(".vt-header-row");
        for (let i = 0; i < hdrs.length; i += 1) {
          const h = hdrs[i];
          const lid = h.dataset.layerId;
          const isMain = lid === "main";
          const isSel = Boolean(
            this.selected &&
              ((isMain && this.selected.type === "main") ||
                (!isMain &&
                  ((this.selected.type === "layer" && this.selected.layerId === lid) ||
                    (this.selected.type === "clip" && this.selected.layerId === lid))))
          );
          h.classList.toggle("is-selected", isSel);
        }
      }
      if (this.lanesEl) {
        const lanes = this.lanesEl.querySelectorAll(".vt-lane-row");
        for (let i = 0; i < lanes.length; i += 1) {
          const ln = lanes[i];
          const lid = ln.dataset.layerId;
          const isSel = Boolean(
            this.selected &&
              ((this.selected.type === "layer" && this.selected.layerId === lid) ||
                (this.selected.type === "clip" && this.selected.layerId === lid))
          );
          ln.classList.toggle("is-selected", isSel);
        }
        const clips = this.lanesEl.querySelectorAll(".vt-clip");
        for (let i = 0; i < clips.length; i += 1) {
          const c = clips[i];
          const isSel = Boolean(
            this.selected &&
              this.selected.type === "clip" &&
              this.selected.layerId === c.dataset.layerId &&
              this.selected.clipId === c.dataset.clipId
          );
          c.classList.toggle("is-selected", isSel);
        }
      }
    }

    render(project, viewStart, viewEnd, selected, options) {
      const opts = options || {};
      if (this._drag) {
        this._pendingRender = { project, viewStart, viewEnd, selected, options: opts };
        return;
      }
      this._pendingRender = null;
      this._closeContextMenu();
      this.project = project || null;
      if (Number.isFinite(Number(viewStart))) {
        this.viewStart = Math.max(0, Number(viewStart));
      }
      if (Number.isFinite(Number(viewEnd)) && Number(viewEnd) > this.viewStart + 0.05) {
        this.viewEnd = Number(viewEnd);
      } else {
        this.viewEnd = Math.max(this.viewStart + 1, this._getEditedDuration() || 10);
      }
      if (selected !== undefined) {
        this.selected = selected;
      }

      if (!this.headersEl || !this.lanesEl) return;
      if (!opts.append) {
        this.headersEl.innerHTML = "";
        this.lanesEl.innerHTML = "";
      }
      this._playheadEls = [];
      this._laneEls.clear();

      const layers = (this.project && Array.isArray(this.project.visual_layers)
        ? this.project.visual_layers
        : []);

      // Render TOP-DOWN: highest overlay layer (V4, V3, V2) at top
      for (let idx = layers.length - 1; idx >= 0; idx -= 1) {
        const layer = layers[idx];
        if (!layer) continue;
        const badgeText = "V" + (idx + 2);
        this._renderLayerRow(layer, badgeText, idx, layers.length);
      }

      if (opts.includeMainRow === true) {
        this._renderMainRow();
      }

      // Position playheads cleanly without flicker
      this.updatePlayhead(this.editedTime, this.viewStart, this.viewEnd);
    }

    _renderLayerRow(layer, badgeText, layerIndex, totalLayers) {
      const isLayerSelected =
        this.selected &&
        ((this.selected.type === "layer" && this.selected.layerId === layer.id) ||
          (this.selected.type === "clip" && this.selected.layerId === layer.id));

      // Header rail cell
      const hdr = document.createElement("div");
      hdr.className =
        "vt-header-row" +
        (isLayerSelected ? " is-selected" : "") +
        (layer.visible === false ? " is-hidden-layer" : "");
      hdr.dataset.layerId = layer.id;
      hdr.addEventListener("click", (ev) => {
        if (ev.target.closest("button") || ev.target.tagName === "INPUT") return;
        this._call("onSelectLayer", layer.id);
      });

      const left = document.createElement("div");
      left.className = "vt-header-left";

      const badge = document.createElement("span");
      badge.className = "vt-badge";
      badge.style.background = layer.color || "#7C3AED";
      badge.textContent = badgeText;

      const nameEl = document.createElement("span");
      nameEl.className = "vt-name";
      nameEl.textContent = layer.name || "Overlay";
      nameEl.title = (layer.name || "Overlay") + " (double-click or click ✎ to rename)";

      const beginRename = (ev) => {
        if (ev) ev.stopPropagation();
        if (!nameEl.parentNode) return;
        const input = document.createElement("input");
        input.type = "text";
        input.className = "vt-name-input";
        input.value = layer.name || "";
        input.maxLength = 48;
        let finished = false;
        const finish = (commit) => {
          if (finished) return;
          finished = true;
          const nextName = input.value.trim();
          if (commit && nextName && nextName !== layer.name) {
            this._call("onToggleLayer", layer.id, { name: nextName });
          } else {
            if (input.parentNode) {
              input.parentNode.replaceChild(nameEl, input);
            }
          }
        };
        input.addEventListener("keydown", (kev) => {
          if (kev.key === "Enter") {
            kev.preventDefault();
            finish(true);
          } else if (kev.key === "Escape") {
            kev.preventDefault();
            finish(false);
          }
        });
        input.addEventListener("blur", () => finish(true));
        nameEl.parentNode.replaceChild(input, nameEl);
        input.focus();
        input.select();
      };
      nameEl.addEventListener("dblclick", beginRename);

      const renameBtn = document.createElement("button");
      renameBtn.type = "button";
      renameBtn.className = "vt-btn vt-btn-rename";
      renameBtn.textContent = "✎";
      renameBtn.title = "Rename " + badgeText + " layer";
      renameBtn.addEventListener("click", beginRename);

      left.appendChild(badge);
      left.appendChild(nameEl);
      left.appendChild(renameBtn);

      const actions = document.createElement("div");
      actions.className = "vt-header-actions";

      const addBtn = document.createElement("button");
      addBtn.type = "button";
      addBtn.className = "vt-btn";
      addBtn.textContent = "+";
      addBtn.title = "Add image, video, sticker or text to " + badgeText;
      addBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._call("onAddMediaPrompt", layer.id);
      });

      const visBtn = document.createElement("button");
      visBtn.type = "button";
      visBtn.className = "vt-btn" + (layer.visible === false ? " is-active" : "");
      visBtn.textContent = "👁";
      visBtn.title = layer.visible === false ? "Show layer" : "Hide layer";
      visBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._call("onToggleLayer", layer.id, { visible: layer.visible === false });
      });

      const lockBtn = document.createElement("button");
      lockBtn.type = "button";
      lockBtn.className = "vt-btn" + (layer.locked ? " is-active" : "");
      lockBtn.textContent = "🔒";
      lockBtn.title = layer.locked ? "Unlock layer" : "Lock layer";
      lockBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._call("onToggleLayer", layer.id, { locked: !layer.locked });
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "vt-btn is-danger";
      delBtn.textContent = "✕";
      delBtn.title = "Delete layer";
      delBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._call("onDeleteLayer", layer.id);
      });

      actions.appendChild(addBtn);
      actions.appendChild(visBtn);
      actions.appendChild(lockBtn);
      actions.appendChild(delBtn);

      hdr.appendChild(left);
      hdr.appendChild(actions);
      this.headersEl.appendChild(hdr);

      // Lane row
      const lane = document.createElement("div");
      lane.className =
        "vt-lane-row" +
        (isLayerSelected ? " is-selected" : "") +
        (layer.visible === false ? " is-hidden-layer" : "") +
        (layer.locked ? " is-locked-layer" : "");
      lane.dataset.layerId = layer.id;
      this._laneEls.set(layer.id, lane);

      const clips = Array.isArray(layer.clips) ? layer.clips : [];
      if (clips.length === 0) {
        const hint = document.createElement("div");
        hint.className = "vt-empty-hint";
        hint.textContent = "Drop sticker, image, video or click +";
        lane.appendChild(hint);
      }

      // Asset drag & drop handlers (internal assets: stickers, images, videos, titles)
      let dropLine = null;
      let dragDepth = 0;
      const clearDropVisual = () => {
        dragDepth = 0;
        lane.classList.remove("is-drop-target");
        if (dropLine && dropLine.parentNode) {
          dropLine.parentNode.removeChild(dropLine);
        }
        dropLine = null;
      };
      this._dropClearFns.push(clearDropVisual);

      const showDropVisual = (clientX) => {
        for (let f = 0; f < this._dropClearFns.length; f += 1) {
          if (this._dropClearFns[f] !== clearDropVisual) {
            this._dropClearFns[f]();
          }
        }
        lane.classList.add("is-drop-target");
        const rawT = this._pxToTime(lane, clientX);
        const snapT = this._maybeSnap(rawT);
        if (!dropLine) {
          dropLine = document.createElement("div");
          dropLine.className = "vt-drop-line";
          lane.appendChild(dropLine);
        }
        dropLine.style.left = clamp(this._timeToPct(snapT), 0, 100) + "%";
      };

      lane.addEventListener("dragenter", (ev) => {
        if (!isInternalAssetDrag(ev)) return;
        if (layer.locked) return;
        ev.preventDefault();
        ev.stopPropagation();
        dragDepth += 1;
        showDropVisual(ev.clientX);
      });
      lane.addEventListener("dragover", (ev) => {
        if (!isInternalAssetDrag(ev)) return;
        if (layer.locked) return;
        ev.preventDefault();
        ev.stopPropagation();
        if (ev.dataTransfer) {
          ev.dataTransfer.dropEffect = "copy";
        }
        showDropVisual(ev.clientX);
      });
      lane.addEventListener("dragleave", (ev) => {
        if (!isInternalAssetDrag(ev)) return;
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0 || (ev.relatedTarget && !lane.contains(ev.relatedTarget))) {
          clearDropVisual();
        }
      });
      lane.addEventListener("drop", (ev) => {
        if (!isInternalAssetDrag(ev)) return;
        if (layer.locked) {
          clearDropVisual();
          return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        const startSec = round3(this._maybeSnap(this._pxToTime(lane, ev.clientX)));
        clearDropVisual();
        this._call("onDropAsset", layer.id, ev.dataTransfer, startSec);
      });

      lane.addEventListener("mousedown", (ev) => {
        if (ev.target === lane) {
          this._call("onSelectLayer", layer.id);
        }
      });

      // Render clips in this layer
      for (let i = 0; i < clips.length; i += 1) {
        const clipEl = this._buildClipElement(layer, clips[i], lane);
        if (clipEl) lane.appendChild(clipEl);
      }

      // Playhead overlay line
      const ph = document.createElement("div");
      ph.className = "vt-playhead";
      lane.appendChild(ph);
      this._playheadEls.push(ph);

      this.lanesEl.appendChild(lane);
    }

    _buildClipElement(layer, clip, lane) {
      const start = Number(clip.start_sec) || 0;
      const dur = Math.max(0.1, Number(clip.duration_sec) || 4.0);
      const end = start + dur;
      if (end < this.viewStart - 0.1 || start > this.viewEnd + 0.1) {
        return null;
      }

      const leftPct = this._timeToPct(start);
      const rightPct = this._timeToPct(end);
      const widthPct = Math.max(0.4, rightPct - leftPct);

      const isSelected =
        this.selected &&
        this.selected.type === "clip" &&
        this.selected.layerId === layer.id &&
        this.selected.clipId === clip.id;

      const estLaneW = (lane && lane.clientWidth) || (this.lanesEl && this.lanesEl.clientWidth) || 0;
      const estClipPx = estLaneW > 0 ? ((rightPct - leftPct) / 100) * estLaneW : 999;

      const el = document.createElement("div");
      el.className =
        "vt-clip" +
        (isSelected ? " is-selected" : "") +
        (layer.locked ? " is-locked" : "") +
        (estClipPx < 44 ? " is-compact" : "");
      el.dataset.clipId = clip.id;
      el.dataset.layerId = layer.id;
      el.style.left = leftPct + "%";
      el.style.width = widthPct + "%";

      const baseColor = layer.color || "#7C3AED";
      el.style.borderColor = baseColor;
      el.style.background = hexToRgba(baseColor, isSelected ? 0.34 : 0.22);

      // Inner content
      const inner = document.createElement("div");
      inner.className = "vt-clip-inner";

      const thumbUrl = this._resolveClipThumbUrl(clip);
      if (thumbUrl) {
        const img = document.createElement("img");
        img.className = "vt-clip-thumb";
        img.src = thumbUrl;
        img.alt = "";
        img.loading = "lazy";
        img.onerror = () => {
          const ico = document.createElement("span");
          ico.className = "vt-clip-icon";
          ico.textContent = kindIcon(clip.kind);
          if (img.parentNode) img.parentNode.replaceChild(ico, img);
        };
        inner.appendChild(img);
      } else {
        const ico = document.createElement("span");
        ico.className = "vt-clip-icon";
        ico.textContent = kindIcon(clip.kind);
        inner.appendChild(ico);
      }

      const titleEl = document.createElement("span");
      titleEl.className = "vt-clip-title";
      titleEl.textContent = clip.name || clip.text_content || clip.kind || "Clip";
      inner.appendChild(titleEl);

      const durEl = document.createElement("span");
      durEl.className = "vt-clip-dur";
      durEl.textContent = formatDur(dur);
      inner.appendChild(durEl);

      if (clip.linked_audio_clip_id) {
        const linkBtn = document.createElement("button");
        linkBtn.type = "button";
        linkBtn.className = "vt-clip-link";
        linkBtn.textContent = "🔗";
        linkBtn.title = "Linked to audio clip (click to unlink)";
        linkBtn.addEventListener("pointerdown", (ev) => ev.stopPropagation());
        linkBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          this._call("onUnlinkClip", layer.id, clip.id);
        });
        inner.appendChild(linkBtn);
      }

      el.appendChild(inner);

      // Subtle non-interactive corner dots when In/Out transitions are set in the Inspector
      const inMeta = findTransitionMeta(clip.transition_in);
      if (inMeta && inMeta.id !== "none") {
        const inDot = document.createElement("span");
        inDot.className = "vt-tr-dot vt-tr-dot-in";
        inDot.title = "Transition In: " + inMeta.label;
        el.appendChild(inDot);
      }
      const outMeta = findTransitionMeta(clip.transition_out);
      if (outMeta && outMeta.id !== "none") {
        const outDot = document.createElement("span");
        outDot.className = "vt-tr-dot vt-tr-dot-out";
        outDot.title = "Transition Out: " + outMeta.label;
        el.appendChild(outDot);
      }

      // Keyframe diamonds (◆) — clickable to jump playhead to exact keyframe
      const kfs = Array.isArray(clip.keyframes) ? clip.keyframes : [];
      for (let k = 0; k < kfs.length; k += 1) {
        const kfOffset = round3(clamp(Number(kfs[k].time_offset_sec) || 0, 0, dur));
        const easingLabel = formatEasingLabel(kfs[k].easing);
        const diamond = document.createElement("span");
        diamond.className = "vt-kf-diamond";
        diamond.style.left = kfLeftCss(kfOffset, dur);
        diamond.dataset.kfOffset = String(kfOffset);
        diamond.setAttribute("role", "button");
        diamond.title = "Jump to keyframe @ " + kfOffset.toFixed(2) + "s (" + easingLabel + ")";
        diamond.setAttribute("aria-label", diamond.title);
        diamond.addEventListener("pointerdown", (ev) => {
          ev.stopPropagation();
          ev.preventDefault();
        });
        diamond.addEventListener("click", (ev) => {
          ev.stopPropagation();
          ev.preventDefault();
          this._call("onJumpToKeyframe", layer.id, clip.id, kfOffset);
        });
        diamond.addEventListener("dblclick", (ev) => {
          ev.stopPropagation();
        });
        el.appendChild(diamond);
      }

      // Trim/Extend edge handles
      if (!layer.locked) {
        const leftHandle = document.createElement("div");
        leftHandle.className = "vt-trim-handle vt-trim-left";
        leftHandle.title = "Drag to trim/extend start";
        leftHandle.addEventListener("pointerdown", (ev) => {
          if (ev.button !== 0) return;
          const started = this._startDrag(ev, "trim-left", layer, clip, el, lane);
          this.setSelected({ type: "clip", layerId: layer.id, clipId: clip.id });
          this._call("onSelectClip", layer.id, clip.id, { skipTimelineRender: started });
        });
        el.appendChild(leftHandle);

        const rightHandle = document.createElement("div");
        rightHandle.className = "vt-trim-handle vt-trim-right";
        rightHandle.title = "Drag to trim/extend end";
        rightHandle.addEventListener("pointerdown", (ev) => {
          if (ev.button !== 0) return;
          const started = this._startDrag(ev, "trim-right", layer, clip, el, lane);
          this.setSelected({ type: "clip", layerId: layer.id, clipId: clip.id });
          this._call("onSelectClip", layer.id, clip.id, { skipTimelineRender: started });
        });
        el.appendChild(rightHandle);
      }

      // Select & Move (ALWAYS start drag BEFORE notifying selection so DOM never detaches!)
      el.addEventListener("pointerdown", (ev) => {
        if (ev.button !== 0) return;
        const started = !layer.locked ? this._startDrag(ev, "move", layer, clip, el, lane) : false;
        this.setSelected({ type: "clip", layerId: layer.id, clipId: clip.id });
        this._call("onSelectClip", layer.id, clip.id, { skipTimelineRender: started });
      });

      // Double-click opens clip directly in Visual Inspector
      el.addEventListener("dblclick", (ev) => {
        ev.stopPropagation();
        this._call("onOpenClipInVisual", layer.id, clip.id);
      });

      // Right-click menu
      el.addEventListener("contextmenu", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        this._call("onSelectClip", layer.id, clip.id);
        this._openContextMenu(ev.clientX, ev.clientY, layer, clip);
      });

      return el;
    }

    _renderMainRow() {
      const isMainSelected = this.selected && this.selected.type === "main";
      const mainLinked = this.project ? this.project.main_video_linked !== false : true;

      const hdr = document.createElement("div");
      hdr.className = "vt-header-row is-main" + (isMainSelected ? " is-selected" : "");
      hdr.dataset.layerId = "main";

      const left = document.createElement("div");
      left.className = "vt-header-left";
      left.addEventListener("click", () => this._call("onSelectClip", "main", "main"));

      const badge = document.createElement("span");
      badge.className = "vt-badge vt-badge-main";
      badge.textContent = "V1";

      const nameEl = document.createElement("span");
      nameEl.className = "vt-name";
      nameEl.textContent = "Main Movie";
      nameEl.title = "Main source video track (V1)";

      left.appendChild(badge);
      left.appendChild(nameEl);

      const actions = document.createElement("div");
      actions.className = "vt-header-actions";

      const linkBtn = document.createElement("button");
      linkBtn.type = "button";
      linkBtn.className = "vt-btn" + (mainLinked ? " is-active" : "");
      linkBtn.textContent = "🔗";
      linkBtn.title = mainLinked ? "Main video linked to dialogue audio" : "Main video unlinked from audio";
      linkBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._call("onToggleMainLink");
      });

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "vt-btn vt-btn-wide" + (isMainSelected ? " is-active" : "");
      editBtn.textContent = "Edit";
      editBtn.title = "Open V1 Main Movie transform & color controls";
      editBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._call("onSelectClip", "main", "main");
      });

      actions.appendChild(linkBtn);
      actions.appendChild(editBtn);

      hdr.appendChild(left);
      hdr.appendChild(actions);
      this.headersEl.appendChild(hdr);

      // Lane row
      const lane = document.createElement("div");
      lane.className = "vt-lane-row is-main";
      lane.dataset.layerId = "main";

      const dur = this._getEditedDuration();
      if (dur > 0.05) {
        const leftPct = this._timeToPct(0);
        const rightPct = this._timeToPct(dur);
        const bar = document.createElement("div");
        bar.className = "vt-main-bar" + (isMainSelected ? " is-selected" : "");
        bar.style.left = leftPct + "%";
        bar.style.width = Math.max(0.5, rightPct - leftPct) + "%";
        bar.textContent =
          (this.project && this.project.name ? this.project.name : "Main Movie") +
          " (" +
          formatDur(dur) +
          ")";
        bar.title = "Click to edit V1 position, scale, rotation, color & fit mode";
        bar.addEventListener("click", () => this._call("onSelectClip", "main", "main"));
        const mainKfs =
          this.project &&
          this.project.main_video_transform &&
          Array.isArray(this.project.main_video_transform.keyframes)
            ? this.project.main_video_transform.keyframes
            : [];
        for (let k = 0; k < mainKfs.length; k += 1) {
          const kfOffset = round3(clamp(Number(mainKfs[k].time_offset_sec) || 0, 0, dur));
          const easingLabel = formatEasingLabel(mainKfs[k].easing);
          const diamond = document.createElement("span");
          diamond.className = "vt-kf-diamond";
          diamond.style.left = kfLeftCss(kfOffset, dur);
          diamond.dataset.kfOffset = String(kfOffset);
          diamond.setAttribute("role", "button");
          diamond.title = "Jump to keyframe @ " + kfOffset.toFixed(2) + "s (" + easingLabel + ")";
          diamond.setAttribute("aria-label", diamond.title);
          diamond.addEventListener("pointerdown", (ev) => {
            ev.stopPropagation();
            ev.preventDefault();
          });
          diamond.addEventListener("click", (ev) => {
            ev.stopPropagation();
            ev.preventDefault();
            this._call("onJumpToKeyframe", "main", "main", kfOffset);
          });
          diamond.addEventListener("dblclick", (ev) => {
            ev.stopPropagation();
          });
          bar.appendChild(diamond);
        }
        lane.appendChild(bar);
      }

      const ph = document.createElement("div");
      ph.className = "vt-playhead";
      lane.appendChild(ph);
      this._playheadEls.push(ph);

      this.lanesEl.appendChild(lane);
    }

    _clearAllDropVisuals() {
      for (let i = 0; i < this._dropClearFns.length; i += 1) {
        this._dropClearFns[i]();
      }
      this._laneEls.forEach((lEl) => lEl.classList.remove("is-drop-target"));
    }

    _startDrag(ev, mode, layer, clip, clipEl, laneEl) {
      ev.stopPropagation();
      ev.preventDefault();
      this._closeContextMenu();
      let laneRect = laneEl && laneEl.isConnected ? laneEl.getBoundingClientRect() : null;
      if ((!laneRect || laneRect.width < 20) && this.lanesEl) {
        laneRect = this.lanesEl.getBoundingClientRect();
      }
      if (!laneRect || laneRect.width < 20) {
        return false;
      }
      const laneRects = new Map();
      this._laneEls.forEach((lEl, lid) => {
        if (lEl && lEl.isConnected) {
          laneRects.set(lid, lEl.getBoundingClientRect());
        }
      });
      const kfDiamonds = [];
      const diamondNodes = clipEl.querySelectorAll(".vt-kf-diamond");
      for (let i = 0; i < diamondNodes.length; i += 1) {
        kfDiamonds.push({
          el: diamondNodes[i],
          offset: Number(diamondNodes[i].dataset.kfOffset) || 0
        });
      }
      clipEl.classList.add("is-dragging");
      try {
        clipEl.setPointerCapture(ev.pointerId);
      } catch (_e) {}
      this._drag = {
        pointerId: ev.pointerId,
        mode: mode,
        layer: layer,
        clip: clip,
        clipEl: clipEl,
        laneEl: laneEl,
        laneRect: laneRect,
        laneRects: laneRects,
        durBadge: clipEl.querySelector(".vt-clip-dur"),
        kfDiamonds: kfDiamonds,
        startClientX: ev.clientX,
        startClientY: ev.clientY,
        origStart: Number(clip.start_sec) || 0,
        origDur: Math.max(0.1, Number(clip.duration_sec) || 4.0),
        origTrimIn: Math.max(0, Number(clip.trim_in_sec) || 0),
        origTrimOut: Number(clip.trim_out_sec) || 0,
        origLeftCss: clipEl.style.left,
        origWidthCss: clipEl.style.width,
        targetLayerId: layer.id,
        nextPatch: null,
        moved: false,
        hasChange: false
      };
      return true;
    }

    _handleDragMove(ev) {
      const d = this._drag;
      if (!d || ev.pointerId !== d.pointerId) return;
      ev.preventDefault();

      const dxPx = ev.clientX - d.startClientX;
      if (Math.abs(dxPx) > 2 || Math.abs(ev.clientY - d.startClientY) > 2) {
        d.moved = true;
      }
      let liveLaneRect = d.laneEl && d.laneEl.isConnected ? d.laneEl.getBoundingClientRect() : null;
      if (!liveLaneRect || liveLaneRect.width < 20) {
        liveLaneRect = d.laneRect;
      }
      const laneW = Math.max(20, liveLaneRect && liveLaneRect.width ? liveLaneRect.width : 0);
      const secPerPx = this._getSpan() / laneW;
      const dt = dxPx * secPerPx;
      if (!Number.isFinite(dt)) return;
      const maxSafeTime = Math.max(
        this.viewEnd,
        this._getEditedDuration() + 120,
        d.origStart + d.origDur + 120
      );

      let newStart = d.origStart;
      let newDur = d.origDur;
      let newTrimIn = d.origTrimIn;
      let newTrimOut = d.origTrimOut;
      const isVideo = d.clip.kind === "video";
      const srcDur = Number(d.clip.source_duration_sec) || 0;

      if (d.mode === "move") {
        newStart = clamp(this._maybeSnap(Math.max(0, d.origStart + dt)), 0, maxSafeTime);
        // Detect vertical drag onto another unlocked visual layer
        let hoveredLayerId = d.layer.id;
        this._laneEls.forEach((lEl, lid) => {
          lEl.classList.remove("is-drop-target");
          const r = (d.laneRects && d.laneRects.get(lid)) || lEl.getBoundingClientRect();
          if (ev.clientY >= r.top && ev.clientY <= r.bottom) {
            const targetLayerObj = ((this.project && this.project.visual_layers) || []).find((x) => x.id === lid);
            if (targetLayerObj && !targetLayerObj.locked) {
              hoveredLayerId = lid;
              if (lid !== d.layer.id) {
                lEl.classList.add("is-drop-target");
              }
            }
          }
        });
        d.targetLayerId = hoveredLayerId;
        d.nextPatch = { start_sec: round3(newStart) };
        d.hasChange =
          Math.abs(newStart - d.origStart) > 0.0005 || hoveredLayerId !== d.layer.id;
        if (hoveredLayerId !== d.layer.id) {
          d.nextPatch.target_layer_id = hoveredLayerId;
        }
      } else if (d.mode === "trim-left") {
        const origEnd = d.origStart + d.origDur;
        let candidateStart = clamp(this._maybeSnap(Math.max(0, d.origStart + dt)), 0, maxSafeTime);
        candidateStart = Math.min(candidateStart, origEnd - 0.1);
        if (isVideo) {
          const deltaIn = candidateStart - d.origStart;
          const clampedTrimIn = Math.max(0, d.origTrimIn + deltaIn);
          candidateStart = d.origStart + (clampedTrimIn - d.origTrimIn);
          newTrimIn = clampedTrimIn;
        }
        newStart = candidateStart;
        newDur = Math.max(0.1, origEnd - newStart);
        d.nextPatch = {
          start_sec: round3(newStart),
          duration_sec: round3(newDur)
        };
        if (isVideo) {
          d.nextPatch.trim_in_sec = round3(newTrimIn);
        }
        d.hasChange =
          Math.abs(newStart - d.origStart) > 0.0005 ||
          Math.abs(newDur - d.origDur) > 0.0005;
      } else if (d.mode === "trim-right") {
        let candidateEnd = clamp(
          this._maybeSnap(Math.max(d.origStart + 0.1, d.origStart + d.origDur + dt)),
          d.origStart + 0.1,
          maxSafeTime + d.origDur
        );
        if (isVideo && srcDur > 0.1) {
          const maxEnd = d.origStart + Math.max(0.1, srcDur - d.origTrimIn);
          candidateEnd = Math.min(candidateEnd, maxEnd);
          newTrimOut = d.origTrimIn + (candidateEnd - d.origStart);
        }
        newDur = Math.max(0.1, candidateEnd - d.origStart);
        d.nextPatch = { duration_sec: round3(newDur) };
        if (isVideo) {
          d.nextPatch.trim_out_sec = round3(newTrimOut);
        }
        d.hasChange = Math.abs(newDur - d.origDur) > 0.0005;
      }

      // Live DOM preview (zero flicker!)
      d.clipEl.style.left = this._timeToPct(newStart) + "%";
      d.clipEl.style.width = Math.max(0.4, this._timeToPct(newStart + newDur) - this._timeToPct(newStart)) + "%";
      if (d.durBadge) {
        d.durBadge.textContent = formatDur(newDur);
      }
      if ((d.mode === "trim-left" || d.mode === "trim-right") && d.kfDiamonds.length > 0) {
        for (let i = 0; i < d.kfDiamonds.length; i += 1) {
          d.kfDiamonds[i].el.style.left = kfLeftCss(d.kfDiamonds[i].offset, newDur);
        }
      }
    }

    _cancelDrag() {
      const d = this._drag;
      if (!d) return;
      this._drag = null;
      if (d.clipEl) {
        d.clipEl.classList.remove("is-dragging");
        d.clipEl.style.left = d.origLeftCss;
        d.clipEl.style.width = d.origWidthCss;
        try {
          d.clipEl.releasePointerCapture(d.pointerId);
        } catch (_e) {}
      }
      if (d.durBadge) {
        d.durBadge.textContent = formatDur(d.origDur);
      }
      for (let i = 0; i < d.kfDiamonds.length; i += 1) {
        d.kfDiamonds[i].el.style.left = kfLeftCss(d.kfDiamonds[i].offset, d.origDur);
      }
      this._clearAllDropVisuals();
      const pending = this._pendingRender;
      this._pendingRender = null;
      if (pending) {
        this.render(pending.project, pending.viewStart, pending.viewEnd, pending.selected, pending.options);
      }
    }

    _finishDrag(pointerId) {
      const d = this._drag;
      if (!d || (pointerId !== undefined && pointerId !== d.pointerId)) return;
      this._drag = null;
      if (d.clipEl) {
        d.clipEl.classList.remove("is-dragging");
        try {
          d.clipEl.releasePointerCapture(d.pointerId);
        } catch (_e) {}
      }
      this._clearAllDropVisuals();
      const pending = this._pendingRender;
      this._pendingRender = null;
      if (d.moved && d.hasChange && d.nextPatch) {
        this._call("onMoveClip", d.layer.id, d.clip.id, d.nextPatch);
      } else if (pending) {
        this.render(pending.project, pending.viewStart, pending.viewEnd, pending.selected, pending.options);
      }
    }

    _handleDragEnd(ev) {
      this._finishDrag(ev.pointerId);
    }

    updatePlayhead(editedT, viewStart, viewEnd) {
      this.editedTime = Math.max(0, Number(editedT) || 0);
      if (Number.isFinite(Number(viewStart))) {
        this.viewStart = Math.max(0, Number(viewStart));
      }
      if (Number.isFinite(Number(viewEnd)) && Number(viewEnd) > this.viewStart + 0.05) {
        this.viewEnd = Number(viewEnd);
      }
      const pct = this._timeToPct(this.editedTime);
      const visible = pct >= -0.2 && pct <= 100.2;
      for (let i = 0; i < this._playheadEls.length; i += 1) {
        const ph = this._playheadEls[i];
        ph.style.left = pct + "%";
        ph.style.visibility = visible ? "visible" : "hidden";
      }
    }

    destroy() {
      this._closeContextMenu();
      document.removeEventListener("pointermove", this._onPointerMove);
      document.removeEventListener("pointerup", this._onPointerUp);
      document.removeEventListener("pointercancel", this._onPointerUp);
      document.removeEventListener("mousedown", this._onDocClickCtx);
      document.removeEventListener("dragend", this._onClearAllDrops);
      document.removeEventListener("drop", this._onClearAllDrops);
      document.removeEventListener("keydown", this._onKeyDownDrag);
      window.removeEventListener("blur", this._onWindowBlur);
      this._playheadEls = [];
      this._laneEls.clear();
      this._dropClearFns = [];
    }
  }

  window.CutKingVisualTimeline = {
    VisualTimelineController: VisualTimelineController,
    TransitionPopover: TransitionPopover
  };
})();
