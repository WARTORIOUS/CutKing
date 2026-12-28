/* CutKing v2.5 — Live Cut-Skipping Video Player with Web Audio Fades & Audio Gain Preview */
(function () {
  "use strict";

  function dbToLinear(db) {
    const val = Number(db);
    if (!Number.isFinite(val)) return 1.0;
    return Math.pow(10, val / 20);
  }

  class CutKingPlayer {
    constructor(videoEl, options) {
      this.video = videoEl;
      this.opts = options || {};
      this.onTimeUpdate = this.opts.onTimeUpdate || function () {};
      this.onPlayState = this.opts.onPlayState || function () {};
      this.onDuration = this.opts.onDuration || function () {};
      this.onAudioMode = this.opts.onAudioMode || function () {};

      this.projectId = null;
      this.activeCuts = []; // merged [{start, end}]
      this.activeBeeps = []; // merged [{start, end}]
      this.fadeMs = 20;
      this.beepFreqHz = 1000;
      this.beepVolumeDb = -6.0;
      this.beepAttackMs = 5.0;
      this.beepReleaseMs = 15.0;
      this.rafId = null;
      this.lastReportedTime = -1;
      this.lastJumpAt = 0;

      // Audio Gain live preview settings
      this.audioNormMode = "off";
      this.audioNormTargetDb = 0.0;
      this.mediaPeakDb = null;
      this.previewGainMultiplier = 1.0;

      // Optional temporary range playback end (e.g. waveform Play Range)
      this.rangeStopAt = null;

      // Web Audio fade + gain + censor beep graph
      this.audioCtx = null;
      this.sourceNode = null;
      this.gainNode = null;
      this.beepOsc = null;
      this.beepGain = null;
      this.audioGraphReady = false;
      this.audioGraphFailed = false;
      this.lastAppliedGain = 1.0;
      this.lastAppliedBeepGain = 0.0;

      this._bindEvents();
    }

    _bindEvents() {
      const v = this.video;
      v.addEventListener("loadedmetadata", () => {
        if (Number.isFinite(v.duration)) {
          this.onDuration(v.duration);
        }
        this.onTimeUpdate(v.currentTime || 0, true);
      });
      v.addEventListener("play", () => {
        this._ensureAudioGraph();
        this._resumeAudioContext();
        this._startLoop();
        this.onPlayState(true);
      });
      v.addEventListener("pause", () => {
        this._stopLoop();
        this.rangeStopAt = null;
        this._setGainImmediate(this.previewGainMultiplier);
        this._setBeepGainImmediate(0.0);
        this.onPlayState(false);
        this.onTimeUpdate(v.currentTime || 0, false);
      });
      v.addEventListener("ended", () => {
        this._stopLoop();
        this.rangeStopAt = null;
        this._setGainImmediate(this.previewGainMultiplier);
        this._setBeepGainImmediate(0.0);
        this.onPlayState(false);
        this.onTimeUpdate(v.currentTime || 0, false);
      });
      v.addEventListener("seeked", () => {
        this.onTimeUpdate(v.currentTime || 0, true);
      });
      v.addEventListener("timeupdate", () => {
        if (v.paused) {
          this.onTimeUpdate(v.currentTime || 0, false);
        }
      });
    }

    _recomputePreviewGain() {
      const mode = this.audioNormMode || "off";
      const targetDb = Number.isFinite(Number(this.audioNormTargetDb)) ? Number(this.audioNormTargetDb) : 0.0;
      const peakDb = Number.isFinite(Number(this.mediaPeakDb)) ? Number(this.mediaPeakDb) : null;
      let mult = 1.0;
      if (mode === "adjust_gain") {
        mult = dbToLinear(Math.max(-24, Math.min(24, targetDb)));
      } else if ((mode === "normalize_max" || mode === "normalize_peaks") && peakDb !== null) {
        const gainDb = Math.max(-24, Math.min(24, targetDb - peakDb));
        mult = dbToLinear(gainDb);
      } else if (mode === "loudnorm" && peakDb !== null) {
        const gainDb = Math.max(-18, Math.min(18, -1.0 - peakDb));
        mult = dbToLinear(gainDb);
      }
      // Cap Web Audio live boost at 8x to avoid blowing speakers
      this.previewGainMultiplier = Math.max(0.0, Math.min(8.0, mult));
      if (this.video.paused) {
        this._setGainImmediate(this.previewGainMultiplier);
      }
    }

    setAudioGain(mode, targetDb, peakDb) {
      this.audioNormMode = mode || "off";
      this.audioNormTargetDb = Number.isFinite(Number(targetDb)) ? Number(targetDb) : 0.0;
      if (peakDb !== undefined) {
        this.mediaPeakDb = Number.isFinite(Number(peakDb)) ? Number(peakDb) : null;
      }
      this._recomputePreviewGain();
    }

    _ensureAudioGraph() {
      if (this.audioGraphReady || this.audioGraphFailed) return;
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) {
        this.audioGraphFailed = true;
        this.onAudioMode("native");
        return;
      }
      try {
        const ctx = new AudioCtx();
        const src = ctx.createMediaElementSource(this.video);
        const gain = ctx.createGain();
        gain.gain.setValueAtTime(this.previewGainMultiplier, ctx.currentTime);
        src.connect(gain);
        gain.connect(ctx.destination);

        // Continuous sine oscillator for click-free live censor beep preview (1 kHz TV standard)
        const osc = ctx.createOscillator();
        osc.type = "sine";
        osc.frequency.setValueAtTime(this.beepFreqHz || 1000, ctx.currentTime);
        const bGain = ctx.createGain();
        bGain.gain.setValueAtTime(0.0, ctx.currentTime);
        osc.connect(bGain);
        bGain.connect(ctx.destination);
        osc.start();

        this.audioCtx = ctx;
        this.sourceNode = src;
        this.gainNode = gain;
        this.beepOsc = osc;
        this.beepGain = bGain;
        this.audioGraphReady = true;
        this.onAudioMode("webaudio");
      } catch (_) {
        this.audioGraphFailed = true;
        this.onAudioMode("native");
      }
    }

    _resumeAudioContext() {
      if (!this.audioCtx) return;
      if (this.audioCtx.state === "suspended") {
        this.audioCtx.resume().catch(() => {});
      }
    }

    _setGainImmediate(target) {
      const clamped = Math.max(0.0, Math.min(8.0, target));
      if (!this.audioGraphReady || !this.gainNode || !this.audioCtx) return;
      if (Math.abs(this.lastAppliedGain - clamped) < 0.004) return;
      try {
        const now = this.audioCtx.currentTime;
        this.gainNode.gain.cancelScheduledValues(now);
        this.gainNode.gain.setTargetAtTime(clamped, now, 0.004);
        this.lastAppliedGain = clamped;
      } catch (_) {}
    }

    _setBeepGainImmediate(target) {
      const clamped = Math.max(0.0, Math.min(1.0, target));
      if (!this.audioGraphReady || !this.beepGain || !this.audioCtx) return;
      if (Math.abs(this.lastAppliedBeepGain - clamped) < 0.003) return;
      try {
        const now = this.audioCtx.currentTime;
        this.beepGain.gain.cancelScheduledValues(now);
        this.beepGain.gain.setTargetAtTime(clamped, now, 0.003);
        this.lastAppliedBeepGain = clamped;
      } catch (_) {}
    }

    _computeBeepAmp() {
      const peakDb = Number.isFinite(Number(this.mediaPeakDb)) ? Number(this.mediaPeakDb) : -6.0;
      const effPeakDb = (this.audioNormMode === "normalize_peaks" || this.audioNormMode === "normalize_max")
        ? Math.min(0.0, Number(this.audioNormTargetDb || 0.0))
        : (this.audioNormMode === "adjust_gain" ? Math.min(0.0, peakDb + Number(this.audioNormTargetDb || 0.0)) : peakDb);
      const beepDb = Math.max(-24.0, Math.min(-3.0, effPeakDb + Number(this.beepVolumeDb || -6.0)));
      return dbToLinear(beepDb);
    }

    _findBeepAt(t) {
      for (let i = 0; i < this.activeBeeps.length; i++) {
        const b = this.activeBeeps[i];
        if (t >= b.start && t <= b.end) return b;
      }
      return null;
    }

    _computeBeepEnvelope(t, b) {
      const dur = Math.max(0.001, b.end - b.start);
      const att = Math.min(Math.max(0.001, this.beepAttackMs / 1000), dur * 0.5);
      const rel = Math.min(Math.max(0.001, this.beepReleaseMs / 1000), dur * 0.5);
      let env = 1.0;
      const dtIn = t - b.start;
      const dtOut = b.end - t;
      if (dtIn < att) {
        env = Math.min(env, 0.5 * (1.0 - Math.cos(Math.PI * Math.max(0, dtIn / att))));
      }
      if (dtOut < rel) {
        env = Math.min(env, 0.5 * (1.0 - Math.cos(Math.PI * Math.max(0, dtOut / rel))));
      }
      return env;
    }

    _computeFadeGain(t) {
      const fadeSec = Math.max(0, Number(this.fadeMs) || 0) / 1000;
      if (fadeSec <= 0.002 || !this.activeCuts.length) return 1.0;

      let minGain = 1.0;
      for (let i = 0; i < this.activeCuts.length; i++) {
        const cut = this.activeCuts[i];
        const distToStart = cut.start - t;
        if (distToStart >= 0 && distToStart < fadeSec && cut.start > 0.01) {
          const g = distToStart / fadeSec;
          if (g < minGain) minGain = g;
        }
        const distFromEnd = t - cut.end;
        if (distFromEnd >= 0 && distFromEnd < fadeSec) {
          const g = distFromEnd / fadeSec;
          if (g < minGain) minGain = g;
        }
      }
      return Math.sin(Math.max(0, Math.min(1, minGain)) * (Math.PI / 2));
    }

    load(projectId) {
      if (this.projectId === projectId && this.video.getAttribute("src")) return;
      this.projectId = projectId;
      this._stopLoop();
      this.rangeStopAt = null;
      this.video.pause();
      if (!projectId) {
        this.video.removeAttribute("src");
        this.video.load();
        return;
      }
      this.video.src = "/api/media/" + encodeURIComponent(projectId);
      this.video.load();
    }

    setActiveCuts(intervals) {
      this.activeCuts = (intervals || [])
        .map(pair => Array.isArray(pair) ? { start: Number(pair[0]), end: Number(pair[1]) } : { start: Number(pair.start), end: Number(pair.end) })
        .filter(c => Number.isFinite(c.start) && Number.isFinite(c.end) && c.end > c.start)
        .sort((a, b) => a.start - b.start);
    }

    setActiveBeeps(intervals) {
      this.activeBeeps = (intervals || [])
        .map(pair => Array.isArray(pair) ? { start: Number(pair[0]), end: Number(pair[1]) } : { start: Number(pair.start), end: Number(pair.end) })
        .filter(b => Number.isFinite(b.start) && Number.isFinite(b.end) && b.end > b.start)
        .sort((a, b) => a.start - b.start);
    }

    setBeepConfig(cfg) {
      const c = cfg || {};
      if (Number.isFinite(Number(c.freqHz))) {
        this.beepFreqHz = Math.max(300, Math.min(3000, Number(c.freqHz)));
        if (this.audioGraphReady && this.beepOsc && this.audioCtx) {
          try {
            this.beepOsc.frequency.setTargetAtTime(this.beepFreqHz, this.audioCtx.currentTime, 0.01);
          } catch (_) {}
        }
      }
      if (Number.isFinite(Number(c.volumeDb))) {
        this.beepVolumeDb = Math.max(-24, Math.min(0, Number(c.volumeDb)));
      }
      if (Number.isFinite(Number(c.attackMs))) {
        this.beepAttackMs = Math.max(1, Math.min(50, Number(c.attackMs)));
      }
      if (Number.isFinite(Number(c.releaseMs))) {
        this.beepReleaseMs = Math.max(1, Math.min(60, Number(c.releaseMs)));
      }
    }

    setFadeMs(ms) {
      this.fadeMs = Math.max(0, Math.min(150, Number(ms) || 0));
    }

    getCurrentTime() {
      return Number.isFinite(this.video.currentTime) ? this.video.currentTime : 0;
    }

    getDuration() {
      return Number.isFinite(this.video.duration) ? this.video.duration : 0;
    }

    isPaused() {
      return this.video.paused;
    }

    seek(timeSec, opts) {
      const options = opts || {};
      const dur = this.getDuration();
      let target = Math.max(0, Number(timeSec) || 0);
      if (dur > 0) target = Math.min(dur, target);
      this.rangeStopAt = Number.isFinite(options.stopAt) ? options.stopAt : null;
      if (Number.isFinite(target)) {
        try {
          this.video.currentTime = target;
        } catch (_) {}
      }
      if (options.play && this.video.paused) {
        this.play({ skipCutCheck: Boolean(options.skipCutCheck) });
      }
      this.onTimeUpdate(target, true);
    }

    async play(opts) {
      if (!this.video.getAttribute("src")) return;
      const options = opts || {};
      this._ensureAudioGraph();
      this._resumeAudioContext();
      if (!options.skipCutCheck) {
        const now = this.getCurrentTime();
        const inside = this._findCutAt(now);
        if (inside) {
          const dur = this.getDuration();
          const jumpTo = inside.end + 0.005;
          if (dur > 0 && jumpTo >= dur - 0.02) {
            this.video.currentTime = 0;
          } else {
            this.video.currentTime = jumpTo;
          }
        }
      }
      try {
        await this.video.play();
      } catch (_) {}
    }

    pause() {
      this.video.pause();
    }

    toggle() {
      if (this.video.paused) {
        this.play();
      } else {
        this.pause();
      }
    }

    _findCutAt(t) {
      for (let i = 0; i < this.activeCuts.length; i++) {
        const c = this.activeCuts[i];
        if (t >= c.start - 0.008 && t < c.end - 0.008) {
          return c;
        }
      }
      return null;
    }

    _startLoop() {
      if (this.rafId !== null) return;
      const tick = () => {
        if (this.video.paused || this.video.ended) {
          this.rafId = null;
          return;
        }
        const t = this.video.currentTime || 0;
        if (this.rangeStopAt !== null && t >= this.rangeStopAt) {
          this.rangeStopAt = null;
          this.video.pause();
          this.rafId = null;
          return;
        }
        const cut = this._findCutAt(t);
        const nowMs = performance.now();

        if (cut && this.rangeStopAt === null && nowMs - this.lastJumpAt > 60) {
          this.lastJumpAt = nowMs;
          const dur = this.getDuration();
          const target = cut.end + 0.005;
          if (this.fadeMs > 2) {
            this._setGainImmediate(0.0);
          }
          this._setBeepGainImmediate(0.0);
          if (dur > 0 && target >= dur - 0.02) {
            this.video.pause();
            this.video.currentTime = dur;
            this._setGainImmediate(this.previewGainMultiplier);
            this.rafId = null;
            return;
          }
          this.video.currentTime = target;
          this.onTimeUpdate(target, false);
        } else {
          const activeBeep = this._findBeepAt(t);
          if (activeBeep) {
            this._setGainImmediate(0.0);
            const env = this._computeBeepEnvelope(t, activeBeep);
            this._setBeepGainImmediate(this._computeBeepAmp() * env);
          } else {
            this._setBeepGainImmediate(0.0);
            const fadeGain = this.rangeStopAt !== null ? 1.0 : this._computeFadeGain(t);
            this._setGainImmediate(fadeGain * this.previewGainMultiplier);
          }
          if (Math.abs(t - this.lastReportedTime) > 0.02) {
            this.lastReportedTime = t;
            this.onTimeUpdate(t, false);
          }
        }
        this.rafId = requestAnimationFrame(tick);
      };
      this.rafId = requestAnimationFrame(tick);
    }

    _stopLoop() {
      if (this.rafId !== null) {
        cancelAnimationFrame(this.rafId);
        this.rafId = null;
      }
    }

    destroy() {
      this._stopLoop();
      if (this.audioCtx) {
        this.audioCtx.close().catch(() => {});
      }
    }
  }

  window.CutKingPlayer = CutKingPlayer;
})();
