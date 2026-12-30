/* CutKing — Premiere-Style Sound Mastering Engine (Web Audio Chain + Interactive EQ Modal) */
(function () {
  "use strict";

  function dbToLinear(db) {
    const val = Number(db);
    if (!Number.isFinite(val)) return 1.0;
    return Math.pow(10, val / 20);
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function defaultConfig() {
    return {
      enabled: false,
      preset: "normal",
      low_shelf_enabled: false,
      low_shelf_freq: 30,
      low_shelf_gain_db: 0,
      low_shelf_q: 0.7,
      peaking_enabled: false,
      peaking_freq: 1844,
      peaking_gain_db: 0,
      peaking_q: 0.3,
      high_shelf_enabled: false,
      high_shelf_freq: 12000,
      high_shelf_gain_db: 0,
      high_shelf_q: 0.7,
      reverb_pct: 0,
      exciter_mode: "retro",
      exciter_pct: 0,
      widener_pct: 0,
      maximizer_pct: 0,
      output_gain_db: 0
    };
  }

  // Matches cutking/mastering.py presets (synced dynamically when /api/mastering/presets responds)
  const FALLBACK_PRESETS = [
    {
      id: "normal",
      name: "Normal (Flat / Bypass)",
      description: "Original unprocessed sound with no EQ or effects.",
      config: defaultConfig()
    },
    {
      id: "make_room_for_vocals",
      name: "Make Room For Vocals",
      description: "Gently dips the vocal midrange around 1844 Hz and widens the stereo field so speech cuts cleanly through background music.",
      config: {
        enabled: true,
        preset: "make_room_for_vocals",
        low_shelf_enabled: false,
        low_shelf_freq: 30,
        low_shelf_gain_db: 0,
        low_shelf_q: 12,
        peaking_enabled: true,
        peaking_freq: 1844,
        peaking_gain_db: -6,
        peaking_q: 0.3,
        high_shelf_enabled: false,
        high_shelf_freq: 12000,
        high_shelf_gain_db: 0,
        high_shelf_q: 12,
        reverb_pct: 0,
        exciter_mode: "retro",
        exciter_pct: 20,
        widener_pct: 100,
        maximizer_pct: 20,
        output_gain_db: 0
      }
    },
    {
      id: "bright_hype",
      name: "Bright Hype",
      description: "Crisp high-end sparkle and energetic presence with tight low-mid cleanup.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "bright_hype",
        peaking_enabled: true,
        peaking_freq: 361.5,
        peaking_gain_db: -2.8,
        peaking_q: 0.5,
        high_shelf_enabled: true,
        high_shelf_freq: 2722,
        high_shelf_gain_db: 1.9,
        high_shelf_q: 1.2,
        reverb_pct: 10,
        exciter_mode: "retro",
        exciter_pct: 80,
        widener_pct: 0,
        maximizer_pct: 20
      }
    },
    {
      id: "subtle_clarity",
      name: "Subtle Clarity",
      description: "Polite air and definition without overpowering dialogue.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "subtle_clarity",
        peaking_enabled: true,
        peaking_freq: 3000,
        peaking_gain_db: 2.0,
        peaking_q: 0.8,
        high_shelf_enabled: true,
        high_shelf_freq: 10000,
        high_shelf_gain_db: 1.5,
        high_shelf_q: 0.7,
        exciter_mode: "tape",
        exciter_pct: 15,
        widener_pct: 15,
        maximizer_pct: 15
      }
    },
    {
      id: "warm_concert_hall",
      name: "Warm Concert Hall",
      description: "Rounded bass warmth, silky highs, and spacious hall ambience.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "warm_concert_hall",
        low_shelf_enabled: true,
        low_shelf_freq: 110,
        low_shelf_gain_db: 2.5,
        low_shelf_q: 0.7,
        high_shelf_enabled: true,
        high_shelf_freq: 7500,
        high_shelf_gain_db: -1.5,
        high_shelf_q: 0.7,
        reverb_pct: 42,
        exciter_mode: "tube",
        exciter_pct: 25,
        widener_pct: 45,
        maximizer_pct: 10
      }
    },
    {
      id: "mid_enhancer",
      name: "Mid Enhancer",
      description: "Brings voices and lead instruments gently forward in the mix.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "mid_enhancer",
        peaking_enabled: true,
        peaking_freq: 1400,
        peaking_gain_db: 3.5,
        peaking_q: 0.7,
        exciter_mode: "tube",
        exciter_pct: 20,
        maximizer_pct: 15
      }
    },
    {
      id: "club_master",
      name: "Club Master",
      description: "Punchy low end, scooped mud, wide stereo energy, and firm loudness.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "club_master",
        low_shelf_enabled: true,
        low_shelf_freq: 85,
        low_shelf_gain_db: 4.0,
        low_shelf_q: 0.8,
        peaking_enabled: true,
        peaking_freq: 450,
        peaking_gain_db: -2.0,
        peaking_q: 0.9,
        high_shelf_enabled: true,
        high_shelf_freq: 9000,
        high_shelf_gain_db: 2.5,
        high_shelf_q: 0.7,
        exciter_mode: "retro",
        exciter_pct: 35,
        widener_pct: 35,
        maximizer_pct: 55
      }
    },
    {
      id: "dream_sequence",
      name: "Dream Sequence",
      description: "Distant, soft, atmospheric sound ideal for flashbacks and moody beds.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "dream_sequence",
        low_shelf_enabled: true,
        low_shelf_freq: 180,
        low_shelf_gain_db: -4.0,
        low_shelf_q: 0.7,
        high_shelf_enabled: true,
        high_shelf_freq: 5500,
        high_shelf_gain_db: -3.5,
        high_shelf_q: 0.7,
        reverb_pct: 65,
        widener_pct: 75
      }
    },
    {
      id: "drum_spreader",
      name: "Drum Spreader",
      description: "Extra punch, crisp attack, and wide stereo separation for rhythmic beds.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "drum_spreader",
        low_shelf_enabled: true,
        low_shelf_freq: 95,
        low_shelf_gain_db: 2.0,
        low_shelf_q: 0.8,
        high_shelf_enabled: true,
        high_shelf_freq: 8500,
        high_shelf_gain_db: 2.5,
        high_shelf_q: 0.7,
        exciter_mode: "retro",
        exciter_pct: 30,
        widener_pct: 85,
        maximizer_pct: 30
      }
    },
    {
      id: "reducer",
      name: "Reducer",
      description: "Tucks busy background music softly underneath spoken commentary.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "reducer",
        low_shelf_enabled: true,
        low_shelf_freq: 120,
        low_shelf_gain_db: -4.5,
        low_shelf_q: 0.7,
        peaking_enabled: true,
        peaking_freq: 1800,
        peaking_gain_db: -4.0,
        peaking_q: 0.5,
        high_shelf_enabled: true,
        high_shelf_freq: 8000,
        high_shelf_gain_db: -3.0,
        high_shelf_q: 0.7,
        output_gain_db: -6.0
      }
    },
    {
      id: "stereo_to_mono",
      name: "Stereo to Mono",
      description: "Centers stereo channels cleanly to mono.",
      config: {
        ...defaultConfig(),
        enabled: true,
        preset: "stereo_to_mono",
        widener_pct: -100
      }
    }
  ];

  let presetsCache = FALLBACK_PRESETS.slice();

  function normalizeConfig(cfg) {
    return Object.assign(defaultConfig(), cfg || {});
  }

  function getPresets() {
    return presetsCache;
  }

  function getPresetById(id) {
    const key = String(id || "normal").toLowerCase();
    return presetsCache.find(p => p.id === key) || presetsCache[0];
  }

  async function loadPresetsFromApi() {
    try {
      const resp = await fetch("/api/mastering/presets");
      if (!resp.ok) return presetsCache;
      const data = await resp.json();
      if (Array.isArray(data.presets) && data.presets.length) {
        presetsCache = data.presets;
      }
    } catch (_) {}
    return presetsCache;
  }

  function isMasteringActive(cfg) {
    return Boolean(cfg && cfg.enabled);
  }

  function getMasteringLabel(cfg) {
    if (!cfg || !cfg.enabled) return "Off";
    const p = presetsCache.find(x => x.id === String(cfg.preset || "").toLowerCase());
    return p ? p.name : "Custom";
  }

  // ---------------- Web Audio Live Mastering Chain ----------------
  class MasteringAudioChain {
    constructor(audioCtx) {
      this.ctx = audioCtx;
      this.input = audioCtx.createGain();

      this.lowShelf = audioCtx.createBiquadFilter();
      this.lowShelf.type = "lowshelf";

      this.peaking = audioCtx.createBiquadFilter();
      this.peaking.type = "peaking";

      this.highShelf = audioCtx.createBiquadFilter();
      this.highShelf.type = "highshelf";

      this.exciter = audioCtx.createBiquadFilter();
      this.exciter.type = "highshelf";

      // Mid/Side Stereo Widener matrix
      this.splitter = audioCtx.createChannelSplitter(2);
      this.merger = audioCtx.createChannelMerger(2);
      this.lToM = audioCtx.createGain();
      this.rToM = audioCtx.createGain();
      this.lToS = audioCtx.createGain();
      this.rToS = audioCtx.createGain();
      this.midSum = audioCtx.createGain();
      this.sideSum = audioCtx.createGain();
      this.sideScale = audioCtx.createGain();
      this.sideNeg = audioCtx.createGain();
      this.midScale = audioCtx.createGain();
      this.lOut = audioCtx.createGain();
      this.rOut = audioCtx.createGain();
      this.lToM.gain.value = 0.5;
      this.rToM.gain.value = 0.5;
      this.lToS.gain.value = 0.5;
      this.rToS.gain.value = -0.5;
      this.sideNeg.gain.value = -1.0;
      this.midScale.gain.value = 1.0;
      this.sideScale.gain.value = 1.0;

      // Compressor / Loudness Maximizer
      this.comp = audioCtx.createDynamicsCompressor();
      this.comp.attack.value = 0.005;
      this.comp.release.value = 0.06;
      this.compMakeup = audioCtx.createGain();

      // Subtle Reverb parallel send
      this.reverbDelay1 = audioCtx.createDelay(0.25);
      this.reverbDelay2 = audioCtx.createDelay(0.25);
      this.reverbDelay1.delayTime.value = 0.042;
      this.reverbDelay2.delayTime.value = 0.088;
      this.reverbWet = audioCtx.createGain();
      this.reverbDry = audioCtx.createGain();
      this.reverbWet.gain.value = 0.0;
      this.reverbDry.gain.value = 1.0;

      this.outputGain = audioCtx.createGain();
      this.layerGain = audioCtx.createGain();
      this.output = audioCtx.createGain();

      // Wire EQ -> Exciter -> Mid/Side Widener
      this.input.connect(this.lowShelf);
      this.lowShelf.connect(this.peaking);
      this.peaking.connect(this.highShelf);
      this.highShelf.connect(this.exciter);
      this.exciter.connect(this.splitter);

      this.splitter.connect(this.lToM, 0);
      this.splitter.connect(this.rToM, 1);
      this.lToM.connect(this.midSum);
      this.rToM.connect(this.midSum);
      this.midSum.connect(this.midScale);

      this.splitter.connect(this.lToS, 0);
      this.splitter.connect(this.rToS, 1);
      this.lToS.connect(this.sideSum);
      this.rToS.connect(this.sideSum);
      this.sideSum.connect(this.sideScale);
      this.sideScale.connect(this.sideNeg);

      this.midScale.connect(this.lOut);
      this.sideScale.connect(this.lOut);
      this.midScale.connect(this.rOut);
      this.sideNeg.connect(this.rOut);
      this.lOut.connect(this.merger, 0, 0);
      this.rOut.connect(this.merger, 0, 1);

      // Widener -> Maximizer -> Reverb dry/wet -> Output Gain -> Layer Gain -> Output
      this.merger.connect(this.comp);
      this.comp.connect(this.compMakeup);

      this.compMakeup.connect(this.reverbDry);
      this.reverbDry.connect(this.outputGain);

      this.compMakeup.connect(this.reverbDelay1);
      this.compMakeup.connect(this.reverbDelay2);
      this.reverbDelay1.connect(this.reverbWet);
      this.reverbDelay2.connect(this.reverbWet);
      this.reverbWet.connect(this.outputGain);

      this.outputGain.connect(this.layerGain);
      this.layerGain.connect(this.output);
    }

    connect(dest) {
      this.output.connect(dest);
    }

    applyConfig(cfg, gainMult, muted) {
      const now = this.ctx.currentTime;
      const c = normalizeConfig(cfg);
      const on = Boolean(c.enabled);

      // Low Shelf
      this.lowShelf.frequency.setTargetAtTime(clamp(Number(c.low_shelf_freq) || 30, 20, 500), now, 0.015);
      this.lowShelf.Q.setTargetAtTime(clamp(Number(c.low_shelf_q) || 0.7, 0.2, 12), now, 0.015);
      this.lowShelf.gain.setTargetAtTime(on && c.low_shelf_enabled ? clamp(Number(c.low_shelf_gain_db) || 0, -24, 24) : 0, now, 0.015);

      // Peaking
      this.peaking.frequency.setTargetAtTime(clamp(Number(c.peaking_freq) || 1844, 40, 16000), now, 0.015);
      this.peaking.Q.setTargetAtTime(clamp(Number(c.peaking_q) || 0.3, 0.2, 12), now, 0.015);
      this.peaking.gain.setTargetAtTime(on && c.peaking_enabled ? clamp(Number(c.peaking_gain_db) || 0, -24, 24) : 0, now, 0.015);

      // High Shelf
      this.highShelf.frequency.setTargetAtTime(clamp(Number(c.high_shelf_freq) || 12000, 1500, 20000), now, 0.015);
      this.highShelf.Q.setTargetAtTime(clamp(Number(c.high_shelf_q) || 0.7, 0.2, 12), now, 0.015);
      this.highShelf.gain.setTargetAtTime(on && c.high_shelf_enabled ? clamp(Number(c.high_shelf_gain_db) || 0, -24, 24) : 0, now, 0.015);

      // Exciter (mode-tuned gentle harmonic sheen preview)
      const exFrac = on ? clamp((Number(c.exciter_pct) || 0) / 100, 0, 1) : 0;
      const exFreq = c.exciter_mode === "tube" ? 4200 : (c.exciter_mode === "tape" ? 5800 : 7200);
      this.exciter.frequency.setTargetAtTime(exFreq, now, 0.02);
      this.exciter.gain.setTargetAtTime(exFrac * 3.8, now, 0.02);

      // Widener (-100 mono .. 0 normal .. +100 wide)
      const wPct = on ? clamp(Number(c.widener_pct) || 0, -100, 100) : 0;
      const sScale = wPct <= -95 ? 0.0 : Math.max(0.0, 1.0 + (wPct / 100) * 0.65);
      this.sideScale.gain.setTargetAtTime(sScale, now, 0.02);

      // Loudness Maximizer
      const maxFrac = on ? clamp((Number(c.maximizer_pct) || 0) / 100, 0, 1) : 0;
      this.comp.threshold.setTargetAtTime(maxFrac > 0.005 ? (-3 - maxFrac * 15) : 0, now, 0.02);
      this.comp.ratio.setTargetAtTime(maxFrac > 0.005 ? (1.5 + maxFrac * 4.5) : 1.0, now, 0.02);
      this.compMakeup.gain.setTargetAtTime(maxFrac > 0.005 ? dbToLinear(maxFrac * 6.0) : 1.0, now, 0.02);

      // Reverb
      const revFrac = on ? clamp((Number(c.reverb_pct) || 0) / 100, 0, 1) : 0;
      this.reverbWet.gain.setTargetAtTime(revFrac * 0.36, now, 0.02);

      // Output Gain
      const outDb = on ? clamp(Number(c.output_gain_db) || 0, -30, 15) : 0;
      this.outputGain.gain.setTargetAtTime(dbToLinear(outDb), now, 0.015);

      // Layer Gain + Mute
      const targetMult = muted ? 0.0 : clamp(Number.isFinite(gainMult) ? gainMult : 1.0, 0.0, 8.0);
      this.layerGain.gain.setTargetAtTime(targetMult, now, 0.01);
    }
  }

  // ---------------- Exact Biquad Frequency-Response Math (for EQ Curve Canvas) ----------------
  function biquadMagDb(type, freqHz, f0, gainDb, q, fs) {
    if (!Number.isFinite(gainDb) || Math.abs(gainDb) < 0.02) return 0;
    const w0 = (2 * Math.PI * clamp(f0, 20, fs * 0.48)) / fs;
    const cosw0 = Math.cos(w0);
    const sinw0 = Math.sin(w0);
    const A = Math.pow(10, gainDb / 40);
    const safeQ = Math.max(0.2, Math.min(12, q || 0.7));
    const alpha = sinw0 / (2 * safeQ);
    let b0 = 1, b1 = 0, b2 = 0, a0 = 1, a1 = 0, a2 = 0;

    if (type === "peaking") {
      b0 = 1 + alpha * A;
      b1 = -2 * cosw0;
      b2 = 1 - alpha * A;
      a0 = 1 + alpha / A;
      a1 = -2 * cosw0;
      a2 = 1 - alpha / A;
    } else if (type === "lowshelf") {
      const sq = 2 * Math.sqrt(A) * (sinw0 / (2 * Math.max(0.3, Math.min(2.0, safeQ))));
      b0 = A * ((A + 1) - (A - 1) * cosw0 + sq);
      b1 = 2 * A * ((A - 1) - (A + 1) * cosw0);
      b2 = A * ((A + 1) - (A - 1) * cosw0 - sq);
      a0 = (A + 1) + (A - 1) * cosw0 + sq;
      a1 = -2 * ((A - 1) + (A + 1) * cosw0);
      a2 = (A + 1) + (A - 1) * cosw0 - sq;
    } else if (type === "highshelf") {
      const sq = 2 * Math.sqrt(A) * (sinw0 / (2 * Math.max(0.3, Math.min(2.0, safeQ))));
      b0 = A * ((A + 1) + (A - 1) * cosw0 + sq);
      b1 = -2 * A * ((A - 1) + (A + 1) * cosw0);
      b2 = A * ((A + 1) + (A - 1) * cosw0 - sq);
      a0 = (A + 1) - (A - 1) * cosw0 + sq;
      a1 = 2 * ((A - 1) - (A + 1) * cosw0);
      a2 = (A + 1) - (A - 1) * cosw0 - sq;
    }

    const w = (2 * Math.PI * freqHz) / fs;
    const cw = Math.cos(w), sw = Math.sin(w);
    const c2w = Math.cos(2 * w), s2w = Math.sin(2 * w);
    const numRe = (b0 / a0) + (b1 / a0) * cw + (b2 / a0) * c2w;
    const numIm = -(b1 / a0) * sw - (b2 / a0) * s2w;
    const denRe = 1 + (a1 / a0) * cw + (a2 / a0) * c2w;
    const denIm = -(a1 / a0) * sw - (a2 / a0) * s2w;
    const numMag2 = numRe * numRe + numIm * numIm;
    const denMag2 = Math.max(1e-12, denRe * denRe + denIm * denIm);
    return 10 * Math.log10(Math.max(1e-12, numMag2 / denMag2));
  }

  // ---------------- Interactive Mastering Modal Controller ----------------
  class MasteringModal {
    constructor(options) {
      this.opts = options || {};
      this.onLiveChange = this.opts.onLiveChange || function () {};
      this.onSave = this.opts.onSave || function () {};
      this.onCancel = this.opts.onCancel || function () {};

      this.backdrop = document.getElementById("mastering-modal-backdrop");
      this.canvas = document.getElementById("mst-eq-canvas");
      this.ctx = this.canvas ? this.canvas.getContext("2d") : null;

      this.layerId = null;
      this.layerLabel = "";
      this.origConfig = defaultConfig();
      this.draft = defaultConfig();
      this.dragBand = null;
      this._bound = false;

      if (this.backdrop) {
        this._bindEvents();
      }
    }

    _el(id) {
      return document.getElementById(id);
    }

    _freqToX(freq, padL, plotW) {
      const f = clamp(freq, 20, 20000);
      return padL + (Math.log10(f / 20) / Math.log10(20000 / 20)) * plotW;
    }

    _xToFreq(x, padL, plotW) {
      const frac = clamp((x - padL) / Math.max(1, plotW), 0, 1);
      return 20 * Math.pow(20000 / 20, frac);
    }

    _dbToY(db, padT, plotH) {
      const d = clamp(db, -30, 15);
      return padT + ((15 - d) / 45) * plotH;
    }

    _yToDb(y, padT, plotH) {
      const frac = clamp((y - padT) / Math.max(1, plotH), 0, 1);
      return 15 - frac * 45;
    }

    _populatePresets() {
      const sel = this._el("mst-preset");
      if (!sel) return;
      sel.innerHTML = "";
      for (const p of presetsCache) {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.name;
        sel.appendChild(opt);
      }
      const customOpt = document.createElement("option");
      customOpt.value = "custom";
      customOpt.textContent = "Custom";
      sel.appendChild(customOpt);
    }

    open(layerId, layerLabel, config) {
      if (!this.backdrop) return;
      this.layerId = layerId;
      this.layerLabel = layerLabel || layerId;
      this.origConfig = normalizeConfig(config);
      this.draft = normalizeConfig(config);
      this._populatePresets();
      const titleEl = this._el("mst-modal-title");
      if (titleEl) titleEl.textContent = "Audio Mastering — " + this.layerLabel;
      this.backdrop.hidden = false;
      this._syncControlsFromDraft();
      this.renderCurve();
    }

    close() {
      if (this.backdrop) this.backdrop.hidden = true;
      this.dragBand = null;
    }

    _notifyLive() {
      this.onLiveChange(this.layerId, normalizeConfig(this.draft));
      this.renderCurve();
    }

    _markCustomIfEdited() {
      this.draft.preset = "custom";
      const sel = this._el("mst-preset");
      if (sel) sel.value = "custom";
      const desc = this._el("mst-preset-desc");
      if (desc) desc.textContent = "Custom EQ and mastering settings.";
    }

    _syncControlsFromDraft() {
      const d = this.draft;
      const pwr = this._el("mst-power-btn");
      if (pwr) {
        pwr.classList.toggle("active", Boolean(d.enabled));
        pwr.setAttribute("aria-pressed", d.enabled ? "true" : "false");
        pwr.title = d.enabled ? "Mastering ON (click to bypass)" : "Mastering bypassed (click to enable)";
      }
      const pwrLbl = this._el("mst-power-label");
      if (pwrLbl) pwrLbl.textContent = d.enabled ? "ON" : "Bypass";

      const sel = this._el("mst-preset");
      if (sel) {
        const has = Array.from(sel.options).some(o => o.value === d.preset);
        sel.value = has ? d.preset : "custom";
      }
      const presetObj = presetsCache.find(p => p.id === d.preset);
      const desc = this._el("mst-preset-desc");
      if (desc) {
        desc.textContent = presetObj
          ? presetObj.description
          : "Custom EQ and mastering settings.";
      }

      const setBand = (pfx, en, freq, gain, q) => {
        const ce = this._el("mst-" + pfx + "-en");
        const cf = this._el("mst-" + pfx + "-freq");
        const cg = this._el("mst-" + pfx + "-gain");
        const cq = this._el("mst-" + pfx + "-q");
        if (ce) ce.checked = Boolean(en);
        if (cf) cf.value = String(Math.round(freq * 10) / 10);
        if (cg) cg.value = String(Math.round(gain * 10) / 10);
        if (cq) cq.value = String(Math.round(q * 100) / 100);
      };
      setBand("ls", d.low_shelf_enabled, d.low_shelf_freq, d.low_shelf_gain_db, d.low_shelf_q);
      setBand("pk", d.peaking_enabled, d.peaking_freq, d.peaking_gain_db, d.peaking_q);
      setBand("hs", d.high_shelf_enabled, d.high_shelf_freq, d.high_shelf_gain_db, d.high_shelf_q);

      const setSlider = (id, valId, val, unit) => {
        const sl = this._el(id);
        const vl = this._el(valId);
        if (sl) sl.value = String(val);
        if (vl) vl.textContent = (unit === "dB" ? (Math.round(val * 10) / 10) : Math.round(val)) + " " + unit;
      };
      setSlider("mst-reverb", "mst-reverb-val", d.reverb_pct, "%");
      setSlider("mst-exciter", "mst-exciter-val", d.exciter_pct, "%");
      setSlider("mst-widener", "mst-widener-val", d.widener_pct, "%");
      setSlider("mst-maximizer", "mst-maximizer-val", d.maximizer_pct, "%");
      setSlider("mst-out-gain", "mst-out-gain-val", d.output_gain_db, "dB");

      document.querySelectorAll('input[name="mst-exciter-mode"]').forEach(r => {
        r.checked = r.value === (d.exciter_mode || "retro");
      });
    }

    _bindEvents() {
      if (this._bound) return;
      this._bound = true;

      const cancel = () => {
        this.onCancel(this.layerId, normalizeConfig(this.origConfig));
        this.close();
      };
      this._el("btn-mst-close").addEventListener("click", cancel);
      this._el("btn-mst-cancel").addEventListener("click", cancel);
      this.backdrop.addEventListener("click", evt => {
        if (evt.target === this.backdrop) cancel();
      });

      this._el("btn-mst-ok").addEventListener("click", () => {
        const finalCfg = normalizeConfig(this.draft);
        const lid = this.layerId;
        this.close();
        this.onSave(lid, finalCfg);
      });

      this._el("btn-mst-reset").addEventListener("click", () => {
        this.draft = defaultConfig();
        this._syncControlsFromDraft();
        this._notifyLive();
      });

      this._el("mst-power-btn").addEventListener("click", () => {
        this.draft.enabled = !this.draft.enabled;
        this._syncControlsFromDraft();
        this._notifyLive();
      });

      this._el("mst-preset").addEventListener("change", evt => {
        const id = evt.target.value;
        if (id === "custom") return;
        const p = getPresetById(id);
        this.draft = normalizeConfig(p.config);
        this._syncControlsFromDraft();
        this._notifyLive();
      });

      const wireBand = (pfx, enKey, fKey, gKey, qKey, fMin, fMax) => {
        this._el("mst-" + pfx + "-en").addEventListener("change", evt => {
          this.draft[enKey] = evt.target.checked;
          if (evt.target.checked) this.draft.enabled = true;
          this._markCustomIfEdited();
          this._syncControlsFromDraft();
          this._notifyLive();
        });
        this._el("mst-" + pfx + "-freq").addEventListener("input", evt => {
          this.draft[fKey] = clamp(Number(evt.target.value) || fMin, fMin, fMax);
          this.draft[enKey] = true;
          this.draft.enabled = true;
          this._markCustomIfEdited();
          this._notifyLive();
        });
        this._el("mst-" + pfx + "-gain").addEventListener("input", evt => {
          this.draft[gKey] = clamp(Number(evt.target.value) || 0, -24, 24);
          this.draft[enKey] = true;
          this.draft.enabled = true;
          this._markCustomIfEdited();
          this._notifyLive();
        });
        this._el("mst-" + pfx + "-q").addEventListener("input", evt => {
          this.draft[qKey] = clamp(Number(evt.target.value) || 0.7, 0.2, 12);
          this._markCustomIfEdited();
          this._notifyLive();
        });
      };
      wireBand("ls", "low_shelf_enabled", "low_shelf_freq", "low_shelf_gain_db", "low_shelf_q", 20, 500);
      wireBand("pk", "peaking_enabled", "peaking_freq", "peaking_gain_db", "peaking_q", 40, 16000);
      wireBand("hs", "high_shelf_enabled", "high_shelf_freq", "high_shelf_gain_db", "high_shelf_q", 1500, 20000);

      const wireSlider = (id, valId, key, unit) => {
        this._el(id).addEventListener("input", evt => {
          const v = Number(evt.target.value) || 0;
          this.draft[key] = v;
          if (Math.abs(v) > 0.01) this.draft.enabled = true;
          const vl = this._el(valId);
          if (vl) vl.textContent = (unit === "dB" ? (Math.round(v * 10) / 10) : Math.round(v)) + " " + unit;
          this._markCustomIfEdited();
          this._syncPowerOnly();
          this._notifyLive();
        });
      };
      wireSlider("mst-reverb", "mst-reverb-val", "reverb_pct", "%");
      wireSlider("mst-exciter", "mst-exciter-val", "exciter_pct", "%");
      wireSlider("mst-widener", "mst-widener-val", "widener_pct", "%");
      wireSlider("mst-maximizer", "mst-maximizer-val", "maximizer_pct", "%");
      wireSlider("mst-out-gain", "mst-out-gain-val", "output_gain_db", "dB");

      document.querySelectorAll('input[name="mst-exciter-mode"]').forEach(r => {
        r.addEventListener("change", () => {
          if (r.checked) {
            this.draft.exciter_mode = r.value;
            this.draft.enabled = true;
            this._markCustomIfEdited();
            this._syncPowerOnly();
            this._notifyLive();
          }
        });
      });

      // Interactive EQ Curve node dragging
      if (this.canvas) {
        const hitTest = (x, y, padL, padT, plotW, plotH) => {
          const nodes = [];
          if (this.draft.low_shelf_enabled) nodes.push({ band: "ls", f: this.draft.low_shelf_freq, g: this.draft.low_shelf_gain_db });
          if (this.draft.peaking_enabled) nodes.push({ band: "pk", f: this.draft.peaking_freq, g: this.draft.peaking_gain_db });
          if (this.draft.high_shelf_enabled) nodes.push({ band: "hs", f: this.draft.high_shelf_freq, g: this.draft.high_shelf_gain_db });
          let best = null, bestDist = 14;
          for (const n of nodes) {
            const nx = this._freqToX(n.f, padL, plotW);
            const ny = this._dbToY(n.g, padT, plotH);
            const dist = Math.hypot(x - nx, y - ny);
            if (dist < bestDist) {
              bestDist = dist;
              best = n.band;
            }
          }
          return best;
        };

        const getXY = evt => {
          const rect = this.canvas.getBoundingClientRect();
          return { x: evt.clientX - rect.left, y: evt.clientY - rect.top, w: rect.width, h: rect.height };
        };

        this.canvas.addEventListener("pointerdown", evt => {
          if (evt.button !== 0) return;
          const { x, y, w, h } = getXY(evt);
          const padL = 28, padR = 34, padT = 18, padB = 22;
          const hit = hitTest(x, y, padL, padT, w - padL - padR, h - padT - padB);
          if (hit) {
            this.dragBand = hit;
            this.canvas.setPointerCapture(evt.pointerId);
          }
        });

        this.canvas.addEventListener("pointermove", evt => {
          const { x, y, w, h } = getXY(evt);
          const padL = 28, padR = 34, padT = 18, padB = 22;
          const plotW = w - padL - padR, plotH = h - padT - padB;
          if (!this.dragBand) {
            const hit = hitTest(x, y, padL, padT, plotW, plotH);
            this.canvas.style.cursor = hit ? "grab" : "default";
            return;
          }
          const freq = this._xToFreq(x, padL, plotW);
          const db = clamp(Math.round(this._yToDb(y, padT, plotH) * 2) / 2, -24, 24);
          this.draft.enabled = true;
          if (this.dragBand === "ls") {
            this.draft.low_shelf_freq = clamp(Math.round(freq), 20, 500);
            this.draft.low_shelf_gain_db = db;
          } else if (this.dragBand === "pk") {
            this.draft.peaking_freq = clamp(Math.round(freq), 40, 16000);
            this.draft.peaking_gain_db = db;
          } else if (this.dragBand === "hs") {
            this.draft.high_shelf_freq = clamp(Math.round(freq), 1500, 20000);
            this.draft.high_shelf_gain_db = db;
          }
          this._markCustomIfEdited();
          this._syncControlsFromDraft();
          this._notifyLive();
        });

        const stop = evt => {
          if (!this.dragBand) return;
          this.dragBand = null;
          try { this.canvas.releasePointerCapture(evt.pointerId); } catch (_) {}
        };
        this.canvas.addEventListener("pointerup", stop);
        this.canvas.addEventListener("pointercancel", stop);
      }
    }

    _syncPowerOnly() {
      const pwr = this._el("mst-power-btn");
      if (pwr) {
        pwr.classList.toggle("active", Boolean(this.draft.enabled));
        pwr.setAttribute("aria-pressed", this.draft.enabled ? "true" : "false");
      }
      const pwrLbl = this._el("mst-power-label");
      if (pwrLbl) pwrLbl.textContent = this.draft.enabled ? "ON" : "Bypass";
    }

    renderCurve() {
      if (!this.canvas || !this.ctx) return;
      const rect = this.canvas.getBoundingClientRect();
      const w = Math.max(260, Math.floor(rect.width || 420));
      const h = Math.max(180, Math.floor(rect.height || 230));
      const dpr = Math.max(1, window.devicePixelRatio || 1);
      if (this.canvas.width !== Math.floor(w * dpr) || this.canvas.height !== Math.floor(h * dpr)) {
        this.canvas.width = Math.floor(w * dpr);
        this.canvas.height = Math.floor(h * dpr);
      }
      const ctx = this.ctx;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const padL = 28, padR = 34, padT = 18, padB = 22;
      const plotW = w - padL - padR;
      const plotH = h - padT - padB;

      // Dark studio graph background matching Premiere Pro Mastering display
      ctx.fillStyle = "#121216";
      ctx.fillRect(0, 0, w, h);

      ctx.strokeStyle = "rgba(255,255,255,0.08)";
      ctx.lineWidth = 1;

      const freqs = [30, 50, 100, 200, 400, 1000, 2000, 4000, 10000, 20000];
      const freqLabels = ["30", "50", "100", "200", "400", "1k", "2k", "4k", "10k", "20k"];
      ctx.font = '10px ui-monospace, "Cascadia Code", monospace';
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      for (let i = 0; i < freqs.length; i++) {
        const x = Math.round(this._freqToX(freqs[i], padL, plotW)) + 0.5;
        ctx.beginPath();
        ctx.moveTo(x, padT);
        ctx.lineTo(x, padT + plotH);
        ctx.stroke();
        ctx.fillStyle = "#9A9AA6";
        ctx.fillText(freqLabels[i], x, padT + plotH + 5);
      }

      const dbs = [15, 10, 5, 0, -5, -10, -15, -20, -25, -30];
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      for (const d of dbs) {
        const y = Math.round(this._dbToY(d, padT, plotH)) + 0.5;
        ctx.strokeStyle = d === 0 ? "rgba(255,255,255,0.22)" : "rgba(255,255,255,0.08)";
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(padL + plotW, y);
        ctx.stroke();
        ctx.fillStyle = d === 0 ? "#EAEAF0" : "#9A9AA6";
        ctx.fillText((d > 0 ? "+" : "") + d, padL + plotW + 4, y);
      }

      // Compute combined EQ frequency response
      const d = this.draft;
      const fs = 48000;
      ctx.save();
      ctx.beginPath();
      ctx.rect(padL, padT, plotW, plotH);
      ctx.clip();

      ctx.beginPath();
      const steps = Math.max(120, Math.floor(plotW));
      for (let i = 0; i <= steps; i++) {
        const x = padL + (i / steps) * plotW;
        const f = this._xToFreq(x, padL, plotW);
        let mag = 0;
        if (d.enabled) {
          if (d.low_shelf_enabled) mag += biquadMagDb("lowshelf", f, d.low_shelf_freq, d.low_shelf_gain_db, d.low_shelf_q, fs);
          if (d.peaking_enabled) mag += biquadMagDb("peaking", f, d.peaking_freq, d.peaking_gain_db, d.peaking_q, fs);
          if (d.high_shelf_enabled) mag += biquadMagDb("highshelf", f, d.high_shelf_freq, d.high_shelf_gain_db, d.high_shelf_q, fs);
        }
        const y = this._dbToY(mag, padT, plotH);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = d.enabled ? "#EF4444" : "#6B7280";
      ctx.lineWidth = 2.2;
      ctx.stroke();

      // Subtle fill under/over 0 dB line
      const y0 = this._dbToY(0, padT, plotH);
      ctx.lineTo(padL + plotW, y0);
      ctx.lineTo(padL, y0);
      ctx.closePath();
      ctx.fillStyle = d.enabled ? "rgba(239,68,68,0.12)" : "rgba(107,114,128,0.08)";
      ctx.fill();

      // Draggable handles for enabled bands
      const drawHandle = (enabled, f, g, color) => {
        if (!enabled) return;
        const hx = this._freqToX(f, padL, plotW);
        const hy = this._dbToY(g, padT, plotH);
        ctx.fillStyle = d.enabled ? "#FFFFFF" : "#9CA3AF";
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.8;
        ctx.fillRect(hx - 4.5, hy - 4.5, 9, 9);
        ctx.strokeRect(hx - 4.5, hy - 4.5, 9, 9);
      };
      drawHandle(d.low_shelf_enabled, d.low_shelf_freq, d.low_shelf_gain_db, "#38BDF8");
      drawHandle(d.peaking_enabled, d.peaking_freq, d.peaking_gain_db, "#EF4444");
      drawHandle(d.high_shelf_enabled, d.high_shelf_freq, d.high_shelf_gain_db, "#A78BFA");
      ctx.restore();

      // Crisp border labels
      ctx.fillStyle = "#9A9AA6";
      ctx.font = '10px ui-sans-serif, system-ui, sans-serif';
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillText("dB", padL + plotW + 4, 2);
      ctx.fillText("Hz", 8, padT + plotH + 5);
    }
  }

  window.CutKingMastering = {
    defaultConfig,
    normalizeConfig,
    getPresets,
    getPresetById,
    loadPresetsFromApi,
    isMasteringActive,
    getMasteringLabel,
    MasteringAudioChain,
    MasteringModal
  };
})();
