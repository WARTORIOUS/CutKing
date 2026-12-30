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

      // Multi-track independent audio layers (played continuously on EDITED timeline!)
      this.mainMuted = false;
      this.mainSolo = false;
      this.mainMastering = null;
      this.audioLayers = []; // array of AudioLayer dicts
      this.clipBuffers = new Map(); // clipId -> AudioBuffer
      this.clipLoading = new Set(); // clipId currently fetching/decoding
      this.layerChains = new Map(); // layerId -> MasteringAudioChain
      this.activeSources = new Map(); // clipId -> { source, layerId, startCtxTime, startOffsetSec, expectedEditedAtStart }

      // Optional temporary range playback end (e.g. waveform Play Range)
      this.rangeStopAt = null;

      // Web Audio fade + gain + mastering + censor beep graph
      this.audioCtx = null;
      this.sourceNode = null;
      this.mainChain = null;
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
        this._syncMainChain();
        this._syncAllLayerChains();
        this._syncLayerSources(true);
        this._startLoop();
        this.onPlayState(true);
      });
      v.addEventListener("pause", () => {
        this._stopLoop();
        this._stopAllLayerSources();
        this.rangeStopAt = null;
        this._setGainImmediate(this._effectiveMainGain());
        this._setBeepGainImmediate(0.0);
        this.onPlayState(false);
        this.onTimeUpdate(v.currentTime || 0, false);
      });
      v.addEventListener("ended", () => {
        this._stopLoop();
        this._stopAllLayerSources();
        this.rangeStopAt = null;
        this._setGainImmediate(this._effectiveMainGain());
        this._setBeepGainImmediate(0.0);
        this.onPlayState(false);
        this.onTimeUpdate(v.currentTime || 0, false);
      });
      v.addEventListener("seeked", () => {
        if (!v.paused) {
          this._syncLayerSources(true);
        }
        this.onTimeUpdate(v.currentTime || 0, true);
      });
      v.addEventListener("timeupdate", () => {
        if (v.paused) {
          this.onTimeUpdate(v.currentTime || 0, false);
        }
      });
    }

    _computeGainMultiplier(mode, targetDb, peakDb) {
      const m = mode || "off";
      const tDb = Number.isFinite(Number(targetDb)) ? Number(targetDb) : 0.0;
      const pDb = Number.isFinite(Number(peakDb)) ? Number(peakDb) : null;
      let mult = 1.0;
      if (m === "adjust_gain") {
        mult = dbToLinear(Math.max(-24, Math.min(24, tDb)));
      } else if ((m === "normalize_max" || m === "normalize_peaks") && pDb !== null) {
        const gainDb = Math.max(-24, Math.min(24, tDb - pDb));
        mult = dbToLinear(gainDb);
      } else if (m === "loudnorm" && pDb !== null) {
        const gainDb = Math.max(-18, Math.min(18, -1.0 - pDb));
        mult = dbToLinear(gainDb);
      }
      return Math.max(0.0, Math.min(8.0, mult));
    }

    _anySoloActive() {
      if (this.mainSolo) return true;
      return this.audioLayers.some(l => Boolean(l && l.solo));
    }

    _isMainAudible() {
      if (this.mainMuted) return false;
      if (this._anySoloActive() && !this.mainSolo) return false;
      return true;
    }

    _effectiveMainGain() {
      return this._isMainAudible() ? this.previewGainMultiplier : 0.0;
    }

    _recomputePreviewGain() {
      this.previewGainMultiplier = this._computeGainMultiplier(
        this.audioNormMode,
        this.audioNormTargetDb,
        this.mediaPeakDb
      );
      this._syncMainChain();
      if (this.video.paused) {
        this._setGainImmediate(this._effectiveMainGain());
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

    setMainAudioState(opts) {
      const o = opts || {};
      if (o.muted !== undefined) this.mainMuted = Boolean(o.muted);
      if (o.solo !== undefined) this.mainSolo = Boolean(o.solo);
      if (o.mastering !== undefined) this.mainMastering = o.mastering;
      this._syncMainChain();
      this._syncAllLayerChains();
      this._setGainImmediate(this._effectiveMainGain());
    }

    setAudioLayers(layers, mainState) {
      this.audioLayers = Array.isArray(layers) ? layers : [];
      if (mainState) {
        if (mainState.muted !== undefined) this.mainMuted = Boolean(mainState.muted);
        if (mainState.solo !== undefined) this.mainSolo = Boolean(mainState.solo);
        if (mainState.mastering !== undefined) this.mainMastering = mainState.mastering;
      }
      const liveLayerIds = new Set(this.audioLayers.map(l => l.id));
      for (const [lid, chain] of this.layerChains.entries()) {
        if (!liveLayerIds.has(lid)) {
          try { chain.output.disconnect(); } catch (_) {}
          this.layerChains.delete(lid);
        }
      }
      const liveClipIds = new Set();
      for (const layer of this.audioLayers) {
        for (const clip of (layer.clips || [])) {
          liveClipIds.add(clip.id);
          if (!this.clipBuffers.has(clip.id) && this.audioCtx) {
            this._preloadClipBuffer(clip.id);
          }
        }
      }
      for (const [cid, entry] of this.activeSources.entries()) {
        if (!liveClipIds.has(cid)) {
          try { entry.source.stop(); } catch (_) {}
          this.activeSources.delete(cid);
        }
      }
      this._syncMainChain();
      this._syncAllLayerChains();
      if (!this.video.paused) {
        this._syncLayerSources(false);
      }
    }

    setLiveMastering(layerId, cfg) {
      if (layerId === "main") {
        this.mainMastering = cfg;
        this._syncMainChain();
        return;
      }
      const layer = this.audioLayers.find(l => l.id === layerId);
      if (layer) {
        layer.mastering = cfg;
        this._syncLayerChain(layer);
      }
    }

    setLiveLayerGain(layerId, mode, targetDb) {
      if (layerId === "main") {
        this.setAudioGain(mode, targetDb);
        return;
      }
      const layer = this.audioLayers.find(l => l.id === layerId);
      if (layer) {
        layer.audio_norm_mode = mode;
        layer.audio_norm_target_db = targetDb;
        this._syncLayerChain(layer);
      }
    }

    sourceToEditedTime(srcT) {
      const t = Math.max(0, Number(srcT) || 0);
      let cutBefore = 0;
      for (let i = 0; i < this.activeCuts.length; i++) {
        const c = this.activeCuts[i];
        if (c.end <= t) {
          cutBefore += (c.end - c.start);
        } else if (c.start < t) {
          cutBefore += (t - c.start);
          break;
        } else {
          break;
        }
      }
      return Math.max(0, t - cutBefore);
    }

    _syncMainChain() {
      if (!this.audioGraphReady || !this.mainChain) return;
      this.mainChain.applyConfig(this.mainMastering, 1.0, false);
    }

    _ensureLayerChain(layerId) {
      if (!this.audioGraphReady || !this.audioCtx || !window.CutKingMastering) return null;
      if (this.layerChains.has(layerId)) return this.layerChains.get(layerId);
      const chain = new window.CutKingMastering.MasteringAudioChain(this.audioCtx);
      chain.connect(this.audioCtx.destination);
      this.layerChains.set(layerId, chain);
      return chain;
    }

    _syncLayerChain(layer) {
      if (!this.audioGraphReady || !layer) return;
      const chain = this._ensureLayerChain(layer.id);
      if (!chain) return;
      const anySolo = this._anySoloActive();
      const muted = Boolean(layer.muted) || (anySolo && !layer.solo);
      const gainMult = this._computeGainMultiplier(
        layer.audio_norm_mode,
        layer.audio_norm_target_db,
        layer.peak_db
      );
      chain.applyConfig(layer.mastering, gainMult, muted);
    }

    _syncAllLayerChains() {
      for (const layer of this.audioLayers) {
        this._syncLayerChain(layer);
      }
    }

    async _preloadClipBuffer(clipId) {
      if (!this.audioCtx || this.clipBuffers.has(clipId) || this.clipLoading.has(clipId)) return;
      this.clipLoading.add(clipId);
      try {
        const resp = await fetch("/api/audio-clips/" + encodeURIComponent(clipId) + "/media");
        if (!resp.ok) return;
        const buf = await resp.arrayBuffer();
        const decoded = await this.audioCtx.decodeAudioData(buf);
        this.clipBuffers.set(clipId, decoded);
        if (!this.video.paused) {
          this._syncLayerSources(false);
        }
      } catch (_) {
      } finally {
        this.clipLoading.delete(clipId);
      }
    }

    _stopAllLayerSources() {
      for (const [, entry] of this.activeSources.entries()) {
        try { entry.source.stop(); } catch (_) {}
      }
      this.activeSources.clear();
    }

    _syncLayerSources(forceRestart) {
      if (!this.audioGraphReady || !this.audioCtx || this.video.paused || this.video.ended) {
        return;
      }
      if (forceRestart) {
        this._stopAllLayerSources();
      }
      const editedT = this.sourceToEditedTime(this.video.currentTime || 0);
      const nowCtx = this.audioCtx.currentTime;
      const shouldPlayClips = new Set();

      for (const layer of this.audioLayers) {
        const chain = this._ensureLayerChain(layer.id);
        if (!chain) continue;
        this._syncLayerChain(layer);
        for (const clip of (layer.clips || [])) {
          if (!this.clipBuffers.has(clip.id)) {
            this._preloadClipBuffer(clip.id);
            continue;
          }
          const start = Number(clip.start_sec) || 0;
          const trimIn = Math.max(0, Number(clip.trim_in_sec) || 0);
          const trimOut = Number(clip.trim_out_sec) > trimIn ? Number(clip.trim_out_sec) : (Number(clip.duration_sec) || 0);
          const effDur = Math.max(0, trimOut - trimIn);
          if (effDur <= 0.02) continue;
          const end = start + effDur;
          if (editedT < start - 0.01 || editedT >= end - 0.01) continue;

          shouldPlayClips.add(clip.id);
          const existing = this.activeSources.get(clip.id);
          if (existing) {
            const expectedEdited = existing.expectedEditedAtStart + (nowCtx - existing.startCtxTime);
            if (Math.abs(expectedEdited - editedT) <= 0.16 && existing.layerId === layer.id) {
              continue;
            }
            try { existing.source.stop(); } catch (_) {}
            this.activeSources.delete(clip.id);
          }

          const buffer = this.clipBuffers.get(clip.id);
          const offsetInClip = Math.max(0, editedT - start);
          const bufferOffset = Math.min(buffer.duration - 0.01, trimIn + offsetInClip);
          const remaining = Math.min(buffer.duration - bufferOffset, end - editedT);
          if (remaining <= 0.02) continue;

          const src = this.audioCtx.createBufferSource();
          src.buffer = buffer;
          src.connect(chain.input);
          try {
            src.start(nowCtx, Math.max(0, bufferOffset), remaining);
            this.activeSources.set(clip.id, {
              source: src,
              layerId: layer.id,
              startCtxTime: nowCtx,
              expectedEditedAtStart: editedT
            });
            src.onended = () => {
              const cur = this.activeSources.get(clip.id);
              if (cur && cur.source === src) {
                this.activeSources.delete(clip.id);
              }
            };
          } catch (_) {}
        }
      }

      for (const [cid, entry] of this.activeSources.entries()) {
        if (!shouldPlayClips.has(cid)) {
          try { entry.source.stop(); } catch (_) {}
          this.activeSources.delete(cid);
        }
      }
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
        gain.gain.setValueAtTime(this._effectiveMainGain(), ctx.currentTime);
        if (window.CutKingMastering) {
          this.mainChain = new window.CutKingMastering.MasteringAudioChain(ctx);
          src.connect(this.mainChain.input);
          this.mainChain.connect(gain);
        } else {
          src.connect(gain);
        }
        gain.connect(ctx.destination);

        // Continuous sine oscillator for click-free live censor beep preview (1 kHz TV standard)
        const osc = ctx.createOscillator();
        osc.type = "sine";
        osc.frequency.setValueAtTime(this.beepFreqHz > 0 ? this.beepFreqHz : 1000, ctx.currentTime);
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
        this._syncMainChain();
        this._syncAllLayerChains();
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
      if (c.freqHz !== undefined && c.freqHz !== null && Number.isFinite(Number(c.freqHz))) {
        const rawHz = Number(c.freqHz);
        this.beepFreqHz = rawHz <= 0 ? 0 : Math.max(300, Math.min(3000, rawHz));
        if (this.beepFreqHz > 0 && this.audioGraphReady && this.beepOsc && this.audioCtx) {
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
            this._setGainImmediate(this._effectiveMainGain());
            this._stopAllLayerSources();
            this.rafId = null;
            return;
          }
          this.video.currentTime = target;
          this.onTimeUpdate(target, false);
        } else {
          const activeBeep = this._findBeepAt(t);
          if (activeBeep && this._isMainAudible()) {
            this._setGainImmediate(0.0);
            if (this.beepFreqHz <= 0) {
              this._setBeepGainImmediate(0.0);
            } else {
              const env = this._computeBeepEnvelope(t, activeBeep);
              this._setBeepGainImmediate(this._computeBeepAmp() * env);
            }
          } else {
            this._setBeepGainImmediate(0.0);
            const fadeGain = this.rangeStopAt !== null ? 1.0 : this._computeFadeGain(t);
            this._setGainImmediate(fadeGain * this._effectiveMainGain());
          }
          this._syncLayerSources(false);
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
      this._stopAllLayerSources();
      if (this.audioCtx) {
        this.audioCtx.close().catch(() => {});
      }
    }
  }

  window.CutKingPlayer = CutKingPlayer;
})();
