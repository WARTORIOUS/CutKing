/* CutKing v2.5 — Main Application Controller
   (Zero-Jump Transcript + Guided Onboarding + Centered Loader + Premiere Bottom-Up Waveform + Mark In/Out + Frame Snap + Honey Bees) */
(function () {
  "use strict";

  const $ = id => document.getElementById(id);

  const GUIDED_FIND_STORAGE_KEY = "cutking_guided_find_done_v25";

  function loadGuidedFindDone() {
    try {
      const raw = localStorage.getItem(GUIDED_FIND_STORAGE_KEY);
      if (!raw) return new Set();
      const arr = JSON.parse(raw);
      return Array.isArray(arr) ? new Set(arr.map(String)) : new Set();
    } catch (_) {
      return new Set();
    }
  }

  function saveGuidedFindDone(set) {
    try {
      localStorage.setItem(GUIDED_FIND_STORAGE_KEY, JSON.stringify(Array.from(set)));
    } catch (_) {}
  }

  // ---------------- State ----------------
  const state = {
    project: null,
    models: [],
    defaultModel: "base.en",
    modelPickedForProjectId: null,
    profiles: [],
    gpuStatus: { cuda_available: false, cuda_devices: 0, cuda_dlls_ready: false },
    hasNvenc: false,
    useGpuLocal: true,

    guidedFindDoneIds: loadGuidedFindDone(),
    guidedFindPending: false,
    preferTimecodeClock: false,

    selectedWordIds: new Set(),
    lastClickedWordId: null,
    selectedSilence: null, // { start, end, cutId, status, kind, label }
    lastSelectionSource: null, // "word" | "silence" | "timeline"
    playheadWordId: null,
    playheadTime: 0,
    isPlaying: false,
    markIn: null,
    markOut: null,

    // Zero-jump click-and-drag word selection
    dragSel: null, // { active, moved, anchorIdx, curIdx, startX, startY, anchorEl }
    suppressNextWordClick: false,
    suppressDocClickUntil: 0,

    // Transcript incremental render tracking
    structureKey: "",
    wordSpanMap: new Map(), // id -> span element
    wordIndexById: new Map(), // id -> index in project.words
    silenceSpans: [], // [{ el, start, end }]

    // Waveform range selection
    waveRange: null, // { start, end }

    // Multi-track independent audio layers
    selectedLayerId: null, // id of selected extra audio layer for Up/Down reorder
    clipPeaksCache: new Map(), // clipId -> float[]
    clipPeaksLoading: new Set(),
    gainTargetLayerId: "main", // "main" | layer.id
    userTimelineHeight: null,

    // Search
    searchQuery: "",
    searchMatches: [], // [wordId]
    searchIndex: -1,

    // Jobs
    activeTranscribeJob: null,
    activeDownloadJob: null,
    downloadingModelName: null,
    activeExportJob: null,
    lastExportOutputPath: null,
    lastTranscriptResult: null,
    exportTab: "video",

    // UI toggles
    drawerOpen: false,
    settingsTimer: null,
    popoverAnchorEl: null,
    popoverTarget: null,
    toastTimer: null,
    lineColorTimer: null
  };

  let player = null;
  let waveform = null;
  let bees = null;
  let masteringModal = null;

  // ---------------- Helpers ----------------
  function fmtTime(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const mins = Math.floor(s / 60);
    const rem = s - mins * 60;
    const whole = Math.floor(rem);
    const tenths = Math.floor((rem - whole) * 10);
    if (mins >= 60) {
      const hrs = Math.floor(mins / 60);
      const m = mins % 60;
      return hrs + ":" + String(m).padStart(2, "0") + ":" + String(whole).padStart(2, "0");
    }
    return mins + ":" + String(whole).padStart(2, "0") + "." + tenths;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg, isError) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.toggle("error", Boolean(isError));
    el.hidden = false;
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => {
      el.hidden = true;
    }, isError ? 4200 : 2500);
  }

  function getProjectFps() {
    const fps = state.project && state.project.media && Number(state.project.media.fps);
    return Number.isFinite(fps) && fps >= 1 ? fps : 30;
  }

  function isSnapEnabled() {
    return window.CutKingThemes ? window.CutKingThemes.getPrefs().snap_to_frames !== false : true;
  }

  function snapTimeIfEnabled(t) {
    const fps = getProjectFps();
    const dur = (state.project && state.project.media && Number(state.project.media.duration)) || (player ? player.getDuration() : 0) || 0;
    let val = Math.max(0, Number(t) || 0);
    if (dur > 0) val = Math.min(dur, val);
    if (isSnapEnabled()) {
      val = Math.round(val * fps) / fps;
      if (dur > 0) val = Math.min(dur, val);
    }
    return Number(val.toFixed(4));
  }

  function formatClockDisplay(t) {
    const span = waveform ? (waveform.viewEnd - waveform.viewStart) : 999;
    if ((span <= 15 || state.preferTimecodeClock) && window.CutKingWaveform && window.CutKingWaveform.formatTimecode) {
      return window.CutKingWaveform.formatTimecode(t, getProjectFps());
    }
    return fmtTime(t);
  }

  function getActiveModelName() {
    const sel = $("whisper-model");
    if (sel && sel.value) return sel.value;
    if (state.project && state.project.model_name) return state.project.model_name;
    return state.defaultModel || "base.en";
  }

  function syncWhisperModelLabels(explicitModel) {
    const modelName = explicitModel || getActiveModelName();
    const btnLabel = $("whisper-btn-label");
    if (btnLabel) btnLabel.textContent = modelName;
    const runBtn = $("btn-run-transcribe");
    if (runBtn) runBtn.textContent = "Transcribe Video (" + modelName + ")";
    const calloutBtn = $("callout-transcribe");
    if (calloutBtn) calloutBtn.textContent = "Transcribe Video (" + modelName + ")";
    const calloutDesc = $("callout-transcribe-desc");
    if (calloutDesc) {
      calloutDesc.textContent =
        "Generate word-accurate timestamps using faster-whisper (" + modelName + ") directly on your computer.";
    }
  }

  function hasTranscriptWords() {
    return Boolean(state.project && state.project.words && state.project.words.length > 0);
  }

  function markGuidedFindDone(projectId) {
    if (projectId) {
      state.guidedFindDoneIds.add(String(projectId));
      saveGuidedFindDone(state.guidedFindDoneIds);
    }
    state.guidedFindPending = false;
    syncOnboardingGuides();
  }

  function syncOnboardingGuides() {
    const hasProj = Boolean(state.project);
    const hasWords = hasTranscriptWords();
    const isTranscribing = Boolean(state.activeTranscribeJob);
    const isDownloading = Boolean(state.activeDownloadJob);
    const hasAudio = Boolean(state.project && state.project.media && state.project.media.has_audio);

    const step1 = !hasProj;
    const step2 = hasProj && !hasWords && hasAudio && !isTranscribing && !isDownloading;
    const step3 = hasProj && hasWords && state.guidedFindPending && !isTranscribing;

    const btnOpen = $("btn-open-video");
    const emptyOpen = $("empty-open-video");
    const calloutBtn = $("callout-transcribe");
    const whisperBtn = $("btn-whisper-pop");
    const findBtn = $("btn-find-proposals");

    if (btnOpen) btnOpen.classList.toggle("guide-pulse", step1);
    if (emptyOpen) emptyOpen.classList.toggle("guide-pulse", step1);
    if (calloutBtn) calloutBtn.classList.toggle("guide-pulse", step2);
    if (whisperBtn) whisperBtn.classList.toggle("guide-pulse", step2);
    if (findBtn) findBtn.classList.toggle("guide-pulse", step3);

    syncActiveWordStatus();
  }

  function syncActiveWordStatus(activeWord) {
    const el = $("active-word-status");
    if (!el) return;
    if (!state.project) {
      el.textContent = "Ready — open a video to begin";
      return;
    }
    if (state.activeTranscribeJob) {
      el.textContent = "Transcribing locally…";
      return;
    }
    if (!hasTranscriptWords()) {
      const hasAudio = Boolean(state.project.media && state.project.media.has_audio);
      el.textContent = hasAudio
        ? "Video loaded — ready to transcribe"
        : "Video loaded — timeline editing ready";
      return;
    }
    const word = activeWord !== undefined ? activeWord : findActiveWord(state.playheadTime);
    el.textContent = word
      ? (word.speaker + ": “" + word.text + "”" + (word.cut ? " (cut)" : ""))
      : fmtTime(state.playheadTime);
  }

  function showCenterLoader(opts) {
    const loader = $("center-loader");
    if (!loader) return;
    $("center-loader-title").textContent = opts.title || "Working locally…";
    $("center-loader-model").textContent = opts.model || getActiveModelName();
    const gpuEl = $("center-loader-gpu");
    if (gpuEl) {
      gpuEl.textContent = opts.gpuLabel || (state.gpuStatus && state.gpuStatus.cuda_available && state.useGpuLocal ? "CUDA GPU" : "CPU mode");
      gpuEl.classList.toggle("gpu-ready", Boolean(opts.gpuReady));
    }
    $("center-loader-fill").style.width = Math.max(0, Math.min(100, Number(opts.pct || 0))) + "%";
    $("center-loader-msg").textContent = opts.message || "Starting…";
    $("center-loader-pct").textContent = Math.round(Number(opts.pct || 0)) + "%";
    loader.hidden = false;
  }

  function updateCenterLoader(pct, msg) {
    const loader = $("center-loader");
    if (!loader || loader.hidden) return;
    const safePct = Math.max(0, Math.min(100, Math.round(Number(pct || 0))));
    $("center-loader-fill").style.width = safePct + "%";
    $("center-loader-pct").textContent = safePct + "%";
    if (msg !== undefined) $("center-loader-msg").textContent = msg;
  }

  function hideCenterLoader() {
    const loader = $("center-loader");
    if (loader) loader.hidden = true;
  }

  function syncBeesJobState() {
    if (!bees) return;
    const busy = Boolean(state.activeTranscribeJob || state.activeDownloadJob || state.activeExportJob);
    bees.setJobActive(busy);
  }

  async function api(url, options) {
    const opts = options || {};
    const fetchOpts = {
      method: opts.method || "GET",
      headers: {}
    };
    if (opts.body !== undefined) {
      fetchOpts.headers["Content-Type"] = "application/json";
      fetchOpts.body = JSON.stringify(opts.body);
    }
    const resp = await fetch(url, fetchOpts);
    let data = null;
    try {
      data = await resp.json();
    } catch (_) {}
    if (!resp.ok) {
      const detail = (data && (data.detail || data.error)) || ("Request failed (" + resp.status + ")");
      throw new Error(detail);
    }
    return data;
  }

  function mergeIntervals(intervals) {
    const cleaned = intervals
      .map(c => ({ start: Number(c.start), end: Number(c.end), label: c.label || "" }))
      .filter(c => Number.isFinite(c.start) && Number.isFinite(c.end) && c.end > c.start)
      .sort((a, b) => a.start - b.start || a.end - b.end);
    if (!cleaned.length) return [];
    const out = [cleaned[0]];
    for (let i = 1; i < cleaned.length; i++) {
      const cur = cleaned[i];
      const prev = out[out.length - 1];
      if (cur.start <= prev.end + 0.002) {
        if (cur.end > prev.end) prev.end = cur.end;
      } else {
        out.push(cur);
      }
    }
    return out;
  }

  function getEditableAppliedCuts(project) {
    if (!project) return [];
    const list = [];
    (project.manual_cuts || []).forEach(c => {
      if (c.status !== "dismissed") {
        list.push({
          id: c.id,
          start: Number(c.start),
          end: Number(c.end),
          kind: c.kind || "manual",
          label: c.label || "Manual cut",
          status: c.status || "applied"
        });
      }
    });
    (project.applied_cuts || []).forEach(c => {
      if (c.status !== "dismissed") {
        list.push({
          id: c.id,
          start: Number(c.start),
          end: Number(c.end),
          kind: c.kind || "silence",
          label: c.label || c.kind || "Cut",
          status: c.status || "applied"
        });
      }
    });
    return list;
  }

  function getActiveCutIntervals(project) {
    if (!project) return [];
    const raw = [];
    const ownedWordIds = new Set();
    (project.manual_cuts || []).forEach(c => {
      if (c.status !== "dismissed" && c.action !== "beep") {
        raw.push({ start: c.start, end: c.end, label: c.label || "Manual cut" });
        (c.word_ids || []).forEach(wid => ownedWordIds.add(Number(wid)));
      }
    });
    (project.applied_cuts || []).forEach(c => {
      if (c.status !== "dismissed" && c.action !== "beep") {
        raw.push({ start: c.start, end: c.end, label: c.label || c.kind });
        (c.word_ids || []).forEach(wid => ownedWordIds.add(Number(wid)));
      }
    });
    (project.words || []).forEach(w => {
      if (w.cut && !w.beeped && !ownedWordIds.has(Number(w.id))) {
        raw.push({ start: w.start, end: w.end, label: w.text });
      }
    });
    return mergeIntervals(raw);
  }

  function getActiveBeepIntervals(project) {
    if (!project) return [];
    const raw = [];
    (project.manual_cuts || []).forEach(c => {
      if (c.status !== "dismissed" && c.action === "beep" && c.end > c.start) {
        raw.push({ start: c.start, end: c.end });
      }
    });
    (project.applied_cuts || []).forEach(c => {
      if (c.status !== "dismissed" && c.action === "beep" && c.end > c.start) {
        raw.push({ start: c.start, end: c.end });
      }
    });
    return mergeIntervals(raw);
  }

  function getAdvisoryWordSpans(project) {
    if (!project || !project.words || !project.words.length) return [];
    const wordMap = new Map();
    for (let i = 0; i < project.words.length; i++) {
      wordMap.set(Number(project.words[i].id), project.words[i]);
    }
    const spans = [];
    const allActive = [...(project.manual_cuts || []), ...(project.applied_cuts || [])];
    for (let i = 0; i < allActive.length; i++) {
      const c = allActive[i];
      if (c.status === "dismissed" || !c.word_ids || !c.word_ids.length) continue;
      let wStart = Infinity;
      let wEnd = -Infinity;
      const labels = [];
      for (let j = 0; j < c.word_ids.length; j++) {
        const w = wordMap.get(Number(c.word_ids[j]));
        if (!w) continue;
        if (w.start < wStart) wStart = w.start;
        if (w.end > wEnd) wEnd = w.end;
        if (labels.length < 3) labels.push(w.text);
      }
      if (!Number.isFinite(wStart) || !Number.isFinite(wEnd)) continue;
      const lbl = labels.join(" ");
      if (wStart < c.start - 0.02) {
        spans.push({ start: wStart, end: c.start, label: lbl });
      }
      if (wEnd > c.end + 0.02) {
        spans.push({ start: c.end, end: wEnd, label: lbl });
      }
    }
    return spans;
  }

  function getProposedCutByWord(project) {
    const map = new Map();
    if (!project) return map;
    (project.proposed_cuts || []).forEach(c => {
      (c.word_ids || []).forEach(wid => {
        map.set(Number(wid), c);
      });
    });
    return map;
  }

  function getWordSetFromSetting(enabled, list) {
    const set = new Set();
    if (!enabled) return set;
    (list || []).forEach(f => {
      const clean = String(f || "").trim().toLowerCase();
      if (clean && !clean.includes(" ")) set.add(clean);
    });
    return set;
  }

  function normalizeWordToken(text) {
    return String(text || "").toLowerCase().replace(/^[^a-z0-9']+|[^a-z0-9']+$/gi, "");
  }

  function findCutOverlapping(cuts, start, end) {
    for (const c of cuts) {
      if (c.status === "dismissed") continue;
      if (c.end > start + 0.04 && c.start < end - 0.04) return c;
    }
    return null;
  }

  function findCutOverlappingIncludeDismissed(cuts, start, end) {
    for (const c of cuts) {
      if (c.end > start + 0.04 && c.start < end - 0.04) return c;
    }
    return null;
  }

  function formatGainLabel(mode, targetDb) {
    const db = Number(targetDb || 0);
    const sign = db > 0 ? "+" : "";
    if (!mode || mode === "off") return "Off";
    if (mode === "adjust_gain") return "Adjust " + sign + db.toFixed(1) + " dB";
    if (mode === "normalize_max") return "Max Peak " + db.toFixed(1) + " dB";
    if (mode === "normalize_peaks") return "All Peaks " + db.toFixed(1) + " dB";
    if (mode === "loudnorm") return "YouTube −14 LUFS";
    return mode;
  }

  // ---------------- Hardware / GPU Status ----------------
  function updateGpuUI() {
    const cuda = Boolean(state.gpuStatus && state.gpuStatus.cuda_available);
    const nvenc = Boolean(state.hasNvenc);
    const useGpu = state.project && state.project.settings && state.project.settings.use_gpu !== undefined
      ? Boolean(state.project.settings.use_gpu)
      : state.useGpuLocal;

    $("chk-whisper-gpu").checked = useGpu;
    $("chk-exp-gpu").checked = useGpu;

    const statusParts = [];
    const gpu = state.gpuStatus || {};
    if (cuda) {
      statusParts.push("CUDA ready");
    } else if (gpu.nvidia_gpu_detected && !gpu.cuda_dlls_ready) {
      statusParts.push("NVIDIA GPU detected (CUDA pack optional)");
    } else {
      statusParts.push("CPU mode (no CUDA required)");
    }
    statusParts.push(nvenc ? "NVENC ready" : "CPU libx264");
    const statusLine = $("gpu-status-line");
    statusLine.textContent = statusParts.join(" · ");
    statusLine.classList.toggle("ready", cuda || nvenc);

    const dlBox = $("cuda-download-box");
    if (dlBox) {
      dlBox.hidden = !Boolean(gpu.can_download_cuda);
      const btn = $("btn-open-cuda-modal");
      if (btn) {
        const mb = Number(gpu.estimated_download_mb || 528);
        btn.textContent = "Download NVIDIA CUDA Pack (~" + mb + " MB)";
      }
    }
    const localRow = $("cuda-local-row");
    if (localRow) {
      localRow.hidden = !Boolean(gpu.downloaded_locally);
    }

    $("whisper-gpu-dot").hidden = !(cuda && useGpu);
    $("whisper-gpu-dot").title = cuda ? "CUDA GPU ready" : "CPU mode";

    const devBadge = $("device-badge");
    if (state.project && state.project.device_used) {
      devBadge.textContent = state.project.device_used;
      devBadge.classList.toggle("gpu-ready", state.project.device_used.includes("cuda"));
    } else {
      devBadge.textContent = (cuda && useGpu) ? "CUDA ready" : "CPU fallback";
      devBadge.classList.toggle("gpu-ready", cuda && useGpu);
    }

    const expGpuBadge = $("exp-gpu-badge");
    if (nvenc && useGpu) {
      expGpuBadge.textContent = "Encoder: NVENC GPU";
      expGpuBadge.classList.add("gpu-ready");
    } else {
      expGpuBadge.textContent = "Encoder: CPU (libx264)";
      expGpuBadge.classList.remove("gpu-ready");
    }
  }

  // ---------------- Project Apply / Sync ----------------
  function applyProject(project, options) {
    const opts = options || {};
    state.project = project;

    const hasProject = Boolean(project);
    $("btn-save-project").disabled = !hasProject;
    $("btn-export").disabled = !hasProject;
    $("btn-run-transcribe").disabled = !hasProject;
    $("btn-find-proposals").disabled = !hasProject;
    $("btn-reset-cuts").disabled = !hasProject;
    $("btn-play-pause").disabled = !hasProject;
    $("btn-step-back").disabled = !hasProject;
    $("btn-step-fwd").disabled = !hasProject;
    $("btn-mark-in").disabled = !hasProject;
    $("btn-mark-out").disabled = !hasProject;
    if ($("btn-layer-add")) $("btn-layer-add").disabled = !hasProject;
    $("btn-prev-cut").disabled = !hasProject;
    $("btn-next-cut").disabled = !hasProject;
    $("btn-undo").disabled = !(project && project.can_undo);
    $("btn-redo").disabled = !(project && project.can_redo);

    if (!project) {
      $("file-pill").classList.remove("loaded");
      $("file-pill-name").textContent = "No video open";
      $("file-pill").title = "No media open yet";
      $("video-placeholder").hidden = false;
      $("active-word-status").textContent = "Ready — open a video to begin";
      $("word-count-pill").textContent = "0 words";
      $("btn-proposals-toggle").hidden = true;
      $("proposals-drawer").hidden = true;
      $("gain-active-dot").hidden = true;
      state.markIn = null;
      state.markOut = null;
      state.guidedFindPending = false;
      syncMarkButtons();
      renderEmptyState();
      updateMetrics();
      updateGpuUI();
      syncOnboardingGuides();
      return;
    }

    // Top bar filename pill
    const srcName = (project.source_path || "").split(/[\\/]/).pop() || project.name || "Untitled";
    $("file-pill").classList.add("loaded");
    $("file-pill-name").textContent = srcName;
    $("file-pill").title = project.source_path || srcName;
    $("video-placeholder").hidden = Boolean(project.media && project.media.has_video);

    // Sync largest downloaded / project model unless user already picked a different one before transcribing
    if (project.model_name && (opts.loadMedia || state.modelPickedForProjectId !== project.project_id)) {
      const sel = $("whisper-model");
      if (sel && Array.from(sel.options).some(o => o.value === project.model_name)) {
        sel.value = project.model_name;
      }
      syncWhisperModelLabels(project.model_name);
    } else {
      syncWhisperModelLabels();
    }

    // Load video stream if new project
    if (opts.loadMedia) {
      state.modelPickedForProjectId = null;
      state.markIn = null;
      state.markOut = null;
      state.preferTimecodeClock = false;
      syncMarkButtons();
      waveform.setProjectId(project.project_id);
      if (project.media && project.media.fps) waveform.setFps(Number(project.media.fps));
      player.load(project.project_id);
      loadWaveform(project.project_id);
      state.selectedWordIds.clear();
      state.selectedSilence = null;
      state.lastSelectionSource = null;
      state.lastClickedWordId = null;
      hideWordPopover();
    } else {
      waveform.setProjectId(project.project_id);
      if (project.media && project.media.fps) waveform.setFps(Number(project.media.fps));
    }

    // Guided Step 3: pulse Find Proposed Cuts first time transcript loads with no proposals/cuts yet
    const hasWords = Boolean(project.words && project.words.length > 0);
    const hasProposals = Boolean(project.proposed_cuts && project.proposed_cuts.length > 0);
    const hasExistingCuts = Boolean((project.applied_cuts && project.applied_cuts.length) || (project.manual_cuts && project.manual_cuts.length));
    if (hasProposals) {
      state.guidedFindDoneIds.add(String(project.project_id));
      saveGuidedFindDone(state.guidedFindDoneIds);
      state.guidedFindPending = false;
    } else if (hasWords && !hasExistingCuts && !state.guidedFindDoneIds.has(String(project.project_id))) {
      state.guidedFindPending = true;
    } else {
      state.guidedFindPending = false;
    }

    // Sync active cuts, beeps, fade & audio gain to player + waveform
    const s = project.settings || {};
    const activeIntervals = getActiveCutIntervals(project);
    const activeBeeps = getActiveBeepIntervals(project);
    const editableApplied = getEditableAppliedCuts(project);
    const fadeMs = Number(s.fade_ms != null ? s.fade_ms : 20);
    const peakDb = project.media && project.media.peak_db != null ? Number(project.media.peak_db) : null;

    player.setActiveCuts(activeIntervals);
    player.setActiveBeeps(activeBeeps);
    player.setBeepConfig({
      freqHz: s.beep_frequency_hz != null ? Number(s.beep_frequency_hz) : 1000,
      volumeDb: Number(s.beep_volume_db != null ? s.beep_volume_db : -6.0),
      attackMs: Number(s.beep_attack_ms != null ? s.beep_attack_ms : 5.0),
      releaseMs: Number(s.beep_release_ms != null ? s.beep_release_ms : 15.0)
    });
    player.setFadeMs(fadeMs);
    player.setAudioGain(s.audio_norm_mode || "off", s.audio_norm_target_db || 0.0, peakDb);
    player.setAudioLayers(project.audio_layers || [], {
      muted: Boolean(project.main_audio_muted),
      solo: Boolean(project.main_audio_solo),
      mastering: project.main_mastering || null
    });

    if (project.profanity_stats) {
      updateProfanityStatusUI(project.profanity_stats);
    }

    waveform.setCuts(project.proposed_cuts || [], editableApplied, activeIntervals, fadeMs, getAdvisoryWordSpans(project));
    renderMultiTrackUI();

    if (s.use_gpu !== undefined) {
      state.useGpuLocal = Boolean(s.use_gpu);
    }

    if (!opts.skipSettingsUI) {
      syncSettingsUI(s);
    }

    updateGpuUI();
    updateMetrics();
    updateSelectionButtons();
    renderProposalsUI();
    renderTranscript();
    renderProfiles();
    syncOnboardingGuides();
  }

  async function loadWaveform(projectId) {
    const fps = (state.project && state.project.media && Number(state.project.media.fps)) || 30;
    try {
      const wf = await api("/api/waveform/" + encodeURIComponent(projectId) + "?bins=1400");
      const peakDb = wf.peak_db != null
        ? Number(wf.peak_db)
        : (state.project && state.project.media && state.project.media.peak_db != null ? Number(state.project.media.peak_db) : 0.0);
      waveform.setData(
        wf.peaks || [],
        wf.duration || (state.project && state.project.media ? state.project.media.duration : 0),
        { projectId, fps, peakDb }
      );
      if (state.project) {
        if (wf.peak_db != null && state.project.media) {
          state.project.media.peak_db = Number(wf.peak_db);
          const s = state.project.settings || {};
          player.setAudioGain(s.audio_norm_mode || "off", s.audio_norm_target_db || 0.0, Number(wf.peak_db));
        }
        waveform.setCuts(
          state.project.proposed_cuts || [],
          getEditableAppliedCuts(state.project),
          getActiveCutIntervals(state.project),
          Number(state.project.settings.fade_ms || 20),
          getAdvisoryWordSpans(state.project)
        );
      }
    } catch (_) {
      const dur = (state.project && state.project.media && state.project.media.duration) || 0;
      waveform.setData([], dur, { projectId, fps });
    }
  }

  function updateMetrics() {
    const p = state.project;
    const summary = (p && p.cut_summary) || {};
    const s = (p && p.settings) || {};
    const orig = Number(summary.original_duration || (p && p.media && p.media.duration) || 0);
    const edited = Number(summary.edited_duration !== undefined ? summary.edited_duration : orig);
    const saved = Math.max(0, orig - edited);
    const pct = orig > 0 ? Math.round((saved / orig) * 100) : 0;
    const fadeMs = Math.round(Number(s.fade_ms != null ? s.fade_ms : 20));

    $("metric-orig").textContent = fmtTime(orig);
    $("metric-edited").textContent = fmtTime(edited);
    $("metric-saved").textContent = saved.toFixed(1) + "s (" + pct + "%)";
    $("badge-saved-top").textContent = "Saved " + saved.toFixed(1) + "s";
    $("timeline-fade-badge").textContent = fadeMs + " ms fade";

    // Gain badge
    const gainMode = s.audio_norm_mode || "off";
    const gainLabel = formatGainLabel(gainMode, s.audio_norm_target_db);
    $("exp-gain-badge").textContent = "Audio Gain: " + gainLabel;
    $("exp-gain-badge").classList.toggle("gpu-ready", gainMode !== "off");
    $("gain-active-dot").hidden = gainMode === "off";

    // Export summary
    const cutCount = Number(summary.applied_count || 0) + Number(summary.manual_count || 0) + Number(summary.cut_word_count || 0);
    $("exp-orig").textContent = fmtTime(orig);
    $("exp-cuts").textContent = String(cutCount);
    $("exp-edited").textContent = fmtTime(edited);
    $("exp-fade").textContent = fadeMs + " ms";

    const wordCount = p && p.words ? p.words.length : 0;
    const cutWords = summary.cut_word_count || 0;
    $("word-count-pill").textContent = cutWords > 0
      ? (wordCount - cutWords) + " / " + wordCount + " words"
      : wordCount + (wordCount === 1 ? " word" : " words");
  }

  function findActiveCutAtTime(t) {
    const p = state.project;
    if (!p || !Number.isFinite(Number(t))) return null;
    const all = [...(p.manual_cuts || []), ...(p.applied_cuts || [])];
    for (let i = 0; i < all.length; i++) {
      const c = all[i];
      if (c.status === "dismissed") continue;
      if (t >= c.start - 0.02 && t <= c.end + 0.02) return c;
    }
    return null;
  }

  function updateSelectionButtons() {
    const hasWordSel = state.selectedWordIds.size > 0;
    const hasSilSel = Boolean(state.selectedSilence);
    const hasTimelineSel = Boolean(state.waveRange && state.waveRange.end > state.waveRange.start);
    const hasCutAtPlayhead = Boolean(state.project && findActiveCutAtTime(state.playheadTime));
    $("btn-sel-cut").disabled = !state.project || (!hasWordSel && !hasSilSel && !hasTimelineSel);
    $("btn-sel-restore").disabled = !state.project || (!hasWordSel && !hasSilSel && !hasTimelineSel && !hasCutAtPlayhead);
  }

  // ---------------- Dyslexia Visual Line Colouring (ZERO-JUMP) ----------------
  function applyLineColors() {
    const mode = (window.CutKingThemes && window.CutKingThemes.getPrefs().line_colors) || "off";
    const spans = $("transcript-content").querySelectorAll(".w");
    if (!spans.length) return;
    if (mode === "off") {
      for (let i = 0; i < spans.length; i++) {
        spans[i].removeAttribute("data-line-tone");
      }
      return;
    }

    const mod = mode === "alternating" ? 2 : 6;
    let lineIdx = -1;
    let lastTop = -99999;
    let lastParent = null;

    for (let i = 0; i < spans.length; i++) {
      const el = spans[i];
      if (el.offsetParent === null) continue; // hidden via Collapse Cuts
      const top = el.offsetTop;
      const parent = el.parentElement;
      if (parent !== lastParent || Math.abs(top - lastTop) > 6) {
        lineIdx += 1;
        lastTop = top;
        lastParent = parent;
      }
      el.setAttribute("data-line-tone", String(lineIdx % mod));
    }
  }

  function applyVisualLineBreaks() {
    const content = $("transcript-content");
    const scroller = $("transcript-scroll");
    if (!content || !scroller) return;
    const savedScrollTop = scroller.scrollTop;
    const existing = content.querySelectorAll(".visual-line-break");
    for (let i = 0; i < existing.length; i++) {
      existing[i].remove();
    }
    const enabled = Boolean(window.CutKingThemes && window.CutKingThemes.getPrefs().break_every_6_lines !== false);
    if (!enabled) {
      scroller.scrollTop = savedScrollTop;
      return;
    }

    const paras = content.querySelectorAll(".paragraph-text");
    for (let pIdx = 0; pIdx < paras.length; pIdx++) {
      const para = paras[pIdx];
      const words = para.querySelectorAll(".w");
      let lineCount = 0;
      let lastTop = -99999;
      for (let i = 0; i < words.length; i++) {
        const el = words[i];
        if (el.offsetParent === null) continue;
        const top = el.offsetTop;
        if (lastTop === -99999 || Math.abs(top - lastTop) > 6) {
          lineCount += 1;
          lastTop = top;
          if (lineCount > 1 && (lineCount - 1) % 6 === 0) {
            const brk = document.createElement("span");
            brk.className = "visual-line-break";
            brk.setAttribute("aria-hidden", "true");
            para.insertBefore(brk, el);
            // Measure new line's offsetTop after inserting the spacer
            lastTop = el.offsetTop;
          }
        }
      }
    }
    scroller.scrollTop = savedScrollTop;
  }

  let _lastLineBreakKey = "";
  function refreshVisualLayout(forceBreaks) {
    const content = $("transcript-content");
    if (!content) return;
    const prefs = (window.CutKingThemes && window.CutKingThemes.getPrefs()) || {};
    const layoutKey = [
      state.structureKey,
      content.clientWidth,
      prefs.font_size,
      prefs.line_height,
      prefs.col_width,
      prefs.font_family,
      prefs.open_spacing,
      prefs.collapse_cuts,
      prefs.break_every_6_lines !== false
    ].join("|");
    if (forceBreaks || layoutKey !== _lastLineBreakKey) {
      _lastLineBreakKey = layoutKey;
      applyVisualLineBreaks();
    }
    applyLineColors();
  }

  function scheduleLineColors() {
    if (state.lineColorTimer) cancelAnimationFrame(state.lineColorTimer);
    state.lineColorTimer = requestAnimationFrame(() => {
      state.lineColorTimer = null;
      refreshVisualLayout(false);
    });
  }

  // ---------------- Transcript Renderer (STRICT ZERO-JUMP) ----------------
  function buildStructureKey(project) {
    if (!project || !project.words || !project.words.length) return "EMPTY";
    const w = project.words;
    let hash = 2166136261;
    for (let i = 0; i < w.length; i++) {
      const s = w[i].id + ":" + w[i].text + ":" + w[i].speaker + ":" + Math.round(w[i].start * 100) + ":" + Math.round(w[i].end * 100) + "|";
      for (let j = 0; j < s.length; j++) {
        hash ^= s.charCodeAt(j);
        hash = Math.imul(hash, 16777619);
      }
    }
    return project.project_id + ":" + w.length + ":" + (hash >>> 0);
  }

  function renderEmptyState() {
    state.structureKey = "WELCOME";
    state.wordSpanMap.clear();
    state.wordIndexById.clear();
    state.silenceSpans = [];
    const container = $("transcript-content");
    container.innerHTML = `
      <div class="empty-state">
        <div class="empty-hero-banner">
          <img src="/splash-art.png" alt="CutKing banner">
          <div class="empty-hero-overlay">
            <img class="empty-state-icon" src="/cutking-logo.png" alt="CutKing">
          </div>
        </div>
        <div class="empty-state-inner">
          <h2>Edit video as calmly as reading text</h2>
          <p>Open any local video or audio file to transcribe it offline with GPU acceleration, trim pauses and fillers with zero layout jump, and hear smooth fades live.</p>
          <div class="empty-actions">
            <button id="empty-open-video" class="btn btn-primary" type="button">Open Video</button>
            <button id="empty-open-project" class="btn" type="button">Open Project</button>
          </div>
          <form id="empty-path-form" class="path-fallback">
            <input id="empty-path-input" type="text" placeholder="Or paste a local video/project path…">
            <button class="btn" type="submit">Load</button>
          </form>
          <div class="feature-grid">
            <div class="feature-item">
              <strong>GPU CUDA &amp; NVENC</strong>
              <span>Fast local transcription and MP4 exports with automatic CPU fallback.</span>
            </div>
            <div class="feature-item">
              <strong>Zero-Jump Drag Selection</strong>
              <span>Click or drag across sentences cleanly — nothing ever shifts or jumps.</span>
            </div>
            <div class="feature-item">
              <strong>Bottom-Up Waveform</strong>
              <span>Deep zoom audio contour, Volume Rainbow, Mark In/Out &amp; frame snapping.</span>
            </div>
            <div class="feature-item">
              <strong>10 Themes &amp; Dyslexia Lines</strong>
              <span>Classic '98, Sepia, Midnight Ink, Rainbow Lines &amp; Audio Gain tools.</span>
            </div>
          </div>
        </div>
      </div>
    `;
    $("empty-open-video").addEventListener("click", openVideoDialog);
    $("empty-open-project").addEventListener("click", openProjectDialog);
    $("empty-path-form").addEventListener("submit", async evt => {
      evt.preventDefault();
      const val = $("empty-path-input").value.trim().replace(/^["']|["']$/g, "");
      if (!val) return;
      if (val.toLowerCase().endsWith(".json")) {
        await loadProjectFromPath(val);
      } else {
        await openVideoFromPath(val);
      }
    });
    syncOnboardingGuides();
  }

  function renderNeedsTranscribeState() {
    state.structureKey = "NO_WORDS:" + (state.project ? state.project.project_id : "");
    state.wordSpanMap.clear();
    state.wordIndexById.clear();
    state.silenceSpans = [];
    const p = state.project;
    const container = $("transcript-content");
    const modelName = getActiveModelName();
    const hasAudio = p && p.media && p.media.has_audio;
    container.innerHTML = `
      <div class="transcribe-callout">
        <h3>${hasAudio ? "Ready to transcribe locally" : "No audio stream detected"}</h3>
        <p id="callout-transcribe-desc">${hasAudio
          ? "Generate word-accurate timestamps using faster-whisper (" + escapeHtml(modelName) + ") directly on your computer."
          : "This media file has no audio track to transcribe. You can still trim it visually on the waveform timeline."}</p>
        ${hasAudio ? `<button id="callout-transcribe" class="btn btn-primary" type="button">Transcribe Video (${escapeHtml(modelName)})</button>` : ""}
      </div>
    `;
    const btn = $("callout-transcribe");
    if (btn) btn.addEventListener("click", startTranscription);
    syncOnboardingGuides();
  }

  function renderTranscript() {
    const p = state.project;
    if (!p) {
      renderEmptyState();
      return;
    }
    if (!p.words || !p.words.length) {
      renderNeedsTranscribeState();
      return;
    }

    const scrollEl = $("transcript-scroll");
    const container = $("transcript-content");
    const key = buildStructureKey(p);

    if (key !== state.structureKey) {
      const savedScrollTop = scrollEl.scrollTop;
      state.structureKey = key;
      state.wordSpanMap.clear();
      state.wordIndexById.clear();
      state.silenceSpans = [];

      const frag = document.createDocumentFragment();
      const words = p.words;
      let currentSpeaker = null;
      let blockEl = null;
      let paraEl = null;

      function endsSentence(text) {
        return /[.!?…]["')\]”’]*$/.test(String(text || "").trim());
      }

      let paraWords = 0;
      let paraSentences = 0;

      function startParagraph() {
        paraEl = document.createElement("p");
        paraEl.className = "paragraph-text";
        blockEl.appendChild(paraEl);
        paraWords = 0;
        paraSentences = 0;
      }

      function startBlock(speaker, startTime) {
        blockEl = document.createElement("div");
        blockEl.className = "speaker-block";
        const hdr = document.createElement("div");
        hdr.className = "speaker-header";
        const sName = document.createElement("span");
        sName.className = "speaker-name";
        sName.textContent = speaker || "Speaker 1";
        const sTime = document.createElement("span");
        sTime.className = "speaker-time";
        sTime.textContent = fmtTime(startTime);
        sTime.title = "Seek to " + fmtTime(startTime);
        sTime.addEventListener("click", () => player.seek(startTime, { play: false }));
        hdr.appendChild(sName);
        hdr.appendChild(sTime);
        blockEl.appendChild(hdr);

        startParagraph();
        frag.appendChild(blockEl);
      }

      for (let i = 0; i < words.length; i++) {
        const w = words[i];
        const prev = i > 0 ? words[i - 1] : null;
        const gap = prev ? (w.start - prev.end) : 0;
        const speakerChanged = !prev || w.speaker !== currentSpeaker;

        if (speakerChanged || gap >= 2.8) {
          currentSpeaker = w.speaker || "Speaker 1";
          startBlock(currentSpeaker, w.start);
        } else if (
          prev && (
            gap >= 1.25 ||
            (endsSentence(prev.text) && gap >= 0.75) ||
            (endsSentence(prev.text) && paraSentences >= 3 && paraWords >= 38)
          )
        ) {
          startParagraph();
        }

        if (prev && gap >= 0.25) {
          const sil = document.createElement("span");
          sil.className = "sil";
          sil.dataset.silStart = String(prev.end);
          sil.dataset.silEnd = String(w.start);
          sil.textContent = gap.toFixed(1) + "s";
          sil.title = "Pause: " + gap.toFixed(2) + "s (" + fmtTime(prev.end) + " – " + fmtTime(w.start) + ")";
          sil.addEventListener("click", evt => handleSilenceClick(evt, prev.end, w.start, sil));
          if (paraEl.childNodes.length > 0) {
            paraEl.appendChild(document.createTextNode(" "));
          }
          paraEl.appendChild(sil);
          state.silenceSpans.push({ el: sil, start: prev.end, end: w.start });
        }

        if (paraEl.childNodes.length > 0) {
          paraEl.appendChild(document.createTextNode(" "));
        }

        const span = document.createElement("span");
        span.className = "w";
        span.dataset.id = String(w.id);
        span.dataset.idx = String(i);
        span.textContent = w.text;
        span.addEventListener("click", evt => handleWordClick(evt, w.id, span));
        paraEl.appendChild(span);
        state.wordSpanMap.set(Number(w.id), span);
        state.wordIndexById.set(Number(w.id), i);
        paraWords += 1;
        if (endsSentence(w.text)) paraSentences += 1;
      }

      container.innerHTML = "";
      container.appendChild(frag);
      scrollEl.scrollTop = savedScrollTop;
    }

    patchTranscriptClasses();
    refreshVisualLayout(false);
  }

  function patchTranscriptClasses() {
    const p = state.project;
    if (!p || !p.words) return;

    const s = p.settings || {};
    const proposedByWord = getProposedCutByWord(p);
    const fillerEnabled = s.cut_fillers !== undefined ? Boolean(s.cut_fillers) : (s.detect_fillers !== false);
    const unnecEnabled = Boolean(s.cut_unnecessary);
    const fillerSet = getWordSetFromSetting(fillerEnabled, s.filler_words || []);
    const unnecSet = getWordSetFromSetting(unnecEnabled, s.unnecessary_words || []);
    const searchMatchSet = new Set(state.searchMatches);
    const currentSearchWordId = state.searchIndex >= 0 ? state.searchMatches[state.searchIndex] : null;
    const allApplied = [...(p.manual_cuts || []), ...(p.applied_cuts || [])];
    const allProposed = p.proposed_cuts || [];

    for (let i = 0; i < p.words.length; i++) {
      const w = p.words[i];
      const el = state.wordSpanMap.get(Number(w.id));
      if (!el) continue;

      const prop = proposedByWord.get(Number(w.id));
      const tok = normalizeWordToken(w.text);
      const isFiller = fillerSet.has(tok);
      const isUnnec = unnecSet.has(tok);
      const isSelected = state.selectedWordIds.has(Number(w.id));
      const isPlayhead = state.playheadWordId === Number(w.id);
      const isSearch = searchMatchSet.has(Number(w.id));
      const isSearchCur = currentSearchWordId === Number(w.id);

      el.classList.toggle("is-cut", Boolean(w.cut));
      el.classList.toggle("is-beeped", Boolean(w.beeped && !w.cut));
      el.classList.toggle("is-corrected", Boolean(w.corrected));
      el.classList.toggle("is-filler", !w.cut && !w.beeped && isFiller);
      el.classList.toggle("is-unnecessary", !w.cut && !w.beeped && !isFiller && isUnnec);
      el.classList.toggle("is-proposed", !w.cut && !w.beeped && Boolean(prop && prop.status === "proposed"));
      el.classList.toggle("kind-unnecessary", Boolean(prop && prop.kind === "unnecessary"));
      el.classList.toggle("kind-profanity", Boolean(prop && prop.kind === "profanity"));
      el.classList.toggle("is-dismissed", !w.cut && !w.beeped && Boolean(prop && prop.status === "dismissed"));
      el.classList.toggle("is-selected", isSelected);
      el.classList.toggle("is-playhead", isPlayhead);
      el.classList.toggle("is-search", isSearch);
      el.classList.toggle("is-search-current", isSearchCur);
    }

    for (let i = 0; i < state.silenceSpans.length; i++) {
      const sl = state.silenceSpans[i];
      const appliedHit = findCutOverlapping(allApplied, sl.start, sl.end);
      const propHit = findCutOverlappingIncludeDismissed(allProposed, sl.start, sl.end);
      const isSel = Boolean(
        state.selectedSilence &&
        Math.abs(state.selectedSilence.start - sl.start) < 0.05 &&
        Math.abs(state.selectedSilence.end - sl.end) < 0.05
      );
      sl.el.classList.toggle("is-cut", Boolean(appliedHit));
      sl.el.classList.toggle("is-proposed", !appliedHit && Boolean(propHit && propHit.status === "proposed"));
      sl.el.classList.toggle("is-dismissed", !appliedHit && Boolean(propHit && propHit.status === "dismissed"));
      sl.el.classList.toggle("is-selected", isSel);
    }
  }

  // ---------------- Zero-Jump Click-and-Drag Multi-Word Selection ----------------
  function findWordElAtPoint(clientX, clientY) {
    const hit = document.elementFromPoint(clientX, clientY);
    if (hit) {
      const direct = hit.closest ? hit.closest(".w") : null;
      if (direct && direct.dataset.idx !== undefined) return direct;
    }
    // Fallback: nearest .w on the same visual row by horizontal distance
    const container = $("transcript-content");
    const cRect = container.getBoundingClientRect();
    if (clientY < cRect.top - 12 || clientY > cRect.bottom + 12) return null;
    const words = container.querySelectorAll(".w");
    let bestEl = null;
    let bestDist = Infinity;
    for (let i = 0; i < words.length; i++) {
      const el = words[i];
      const r = el.getBoundingClientRect();
      if (r.height === 0) continue;
      if (clientY >= r.top - 6 && clientY <= r.bottom + 6) {
        const dx = clientX < r.left ? (r.left - clientX) : (clientX > r.right ? (clientX - r.right) : 0);
        if (dx < bestDist) {
          bestDist = dx;
          bestEl = el;
        }
      }
    }
    return bestEl;
  }

  function applyDragSelectionRange(idxA, idxB) {
    const p = state.project;
    if (!p || !p.words) return;
    const lo = Math.max(0, Math.min(idxA, idxB));
    const hi = Math.min(p.words.length - 1, Math.max(idxA, idxB));
    state.selectedWordIds.clear();
    for (let i = 0; i < p.words.length; i++) {
      const w = p.words[i];
      const sel = i >= lo && i <= hi;
      if (sel) state.selectedWordIds.add(Number(w.id));
      const el = state.wordSpanMap.get(Number(w.id));
      if (el) el.classList.toggle("is-selected", sel);
    }
  }

  function bindTranscriptDragSelection() {
    const container = $("transcript-content");

    container.addEventListener("pointerdown", evt => {
      if (evt.button !== 0 || evt.shiftKey || evt.ctrlKey || evt.metaKey) return;
      const wEl = evt.target && evt.target.closest ? evt.target.closest(".w") : null;
      if (!wEl || wEl.dataset.idx === undefined) return;
      const idx = Number(wEl.dataset.idx);
      state.dragSel = {
        active: true,
        moved: false,
        anchorIdx: idx,
        curIdx: idx,
        startX: evt.clientX,
        startY: evt.clientY,
        anchorEl: wEl
      };
    });

    window.addEventListener("pointermove", evt => {
      const ds = state.dragSel;
      if (!ds || !ds.active) return;
      const dist = Math.hypot(evt.clientX - ds.startX, evt.clientY - ds.startY);
      if (!ds.moved && dist < 5) return;
      ds.moved = true;
      state.selectedSilence = null;
    state.lastSelectionSource = "word";
      const hitEl = findWordElAtPoint(evt.clientX, evt.clientY);
      if (!hitEl || hitEl.dataset.idx === undefined) return;
      const curIdx = Number(hitEl.dataset.idx);
      if (curIdx !== ds.curIdx || state.selectedWordIds.size <= 1) {
        ds.curIdx = curIdx;
        applyDragSelectionRange(ds.anchorIdx, curIdx);
        updateSelectionButtons();
      }
    });

    window.addEventListener("pointerup", () => {
      const ds = state.dragSel;
      if (!ds || !ds.active) return;
      state.dragSel = null;
      if (!ds.moved) return;

      // Multi-word drag finished!
      state.suppressNextWordClick = true;
      state.suppressDocClickUntil = performance.now() + 220;
      setTimeout(() => { state.suppressNextWordClick = false; }, 120);

      const p = state.project;
      if (!p || !p.words) return;
      const lo = Math.min(ds.anchorIdx, ds.curIdx);
      const hi = Math.max(ds.anchorIdx, ds.curIdx);
      applyDragSelectionRange(lo, hi);
      state.lastClickedWordId = Number(p.words[hi].id);
      updateSelectionButtons();

      const anchorSpan = state.wordSpanMap.get(Number(p.words[hi].id)) || ds.anchorEl;
      if (anchorSpan) {
        showWordPopover(anchorSpan, { type: "word", word: p.words[hi] });
      }
    });
  }

  // ---------------- Word & Silence Selection + Floating Popover ----------------
  function getSelectedWordsBounds() {
    const p = state.project;
    if (!p || !p.words || !state.selectedWordIds.size) return null;
    let minS = Infinity;
    let maxE = -Infinity;
    let count = 0;
    for (const w of p.words) {
      if (state.selectedWordIds.has(Number(w.id))) {
        count += 1;
        if (w.start < minS) minS = w.start;
        if (w.end > maxE) maxE = w.end;
      }
    }
    if (!count) return null;
    return { start: minS, end: maxE, count, dur: Math.max(0, maxE - minS) };
  }

  function handleWordClick(evt, wordId, spanEl) {
    evt.stopPropagation();
    if (state.suppressNextWordClick) {
      state.suppressNextWordClick = false;
      return;
    }
    const p = state.project;
    if (!p || !p.words) return;
    const id = Number(wordId);
    const word = p.words.find(w => Number(w.id) === id);
    if (!word) return;

    state.selectedSilence = null;
    state.lastSelectionSource = "word";

    if (evt.shiftKey && state.lastClickedWordId !== null) {
      const idxA = p.words.findIndex(w => Number(w.id) === state.lastClickedWordId);
      const idxB = p.words.findIndex(w => Number(w.id) === id);
      if (idxA !== -1 && idxB !== -1) {
        const lo = Math.min(idxA, idxB);
        const hi = Math.max(idxA, idxB);
        state.selectedWordIds.clear();
        for (let i = lo; i <= hi; i++) {
          state.selectedWordIds.add(Number(p.words[i].id));
        }
      }
    } else if (evt.ctrlKey || evt.metaKey) {
      if (state.selectedWordIds.has(id)) {
        state.selectedWordIds.delete(id);
      } else {
        state.selectedWordIds.add(id);
      }
      state.lastClickedWordId = id;
    } else {
      state.selectedWordIds.clear();
      state.selectedWordIds.add(id);
      state.lastClickedWordId = id;
    }

    // NEVER call scrollIntoView! Seek video calmly.
    player.seek(word.start, { play: false });
    patchTranscriptClasses();
    updateSelectionButtons();
    showWordPopover(spanEl, { type: "word", word });
  }

  function handleSilenceClick(evt, start, end, silEl) {
    evt.stopPropagation();
    const p = state.project;
    if (!p) return;

    state.selectedWordIds.clear();
    state.lastSelectionSource = "silence";
    const allApplied = [...(p.manual_cuts || []), ...(p.applied_cuts || [])];
    const appliedHit = findCutOverlapping(allApplied, start, end);
    const propHit = findCutOverlappingIncludeDismissed(p.proposed_cuts || [], start, end);

    state.selectedSilence = {
      start,
      end,
      cutId: appliedHit ? appliedHit.id : (propHit ? propHit.id : null),
      status: appliedHit ? "applied" : (propHit ? propHit.status : "kept"),
      kind: propHit ? propHit.kind : "silence",
      label: (end - start).toFixed(2) + "s pause"
    };

    player.seek(start, { play: false });
    patchTranscriptClasses();
    updateSelectionButtons();
    showWordPopover(silEl, { type: "silence", sil: state.selectedSilence });
  }

  function showWordPopover(anchorEl, target) {
    const pop = $("word-popover");
    state.popoverAnchorEl = anchorEl;
    state.popoverTarget = target;
    $("wp-edit-form").hidden = true;

    const p = state.project;
    if (target.type === "word") {
      const bounds = getSelectedWordsBounds();
      const selCount = bounds ? bounds.count : state.selectedWordIds.size;
      const w = target.word;
      const prop = getProposedCutByWord(p).get(Number(w.id));
      $("wp-title").textContent = selCount > 1
        ? (selCount + " words selected (" + bounds.dur.toFixed(1) + "s)")
        : w.text;
      $("wp-time").textContent = bounds && selCount > 1
        ? (fmtTime(bounds.start) + " – " + fmtTime(bounds.end))
        : (fmtTime(w.start) + " – " + fmtTime(w.end));
      $("wp-cut").hidden = false;
      $("wp-beep").hidden = false;
      $("wp-restore").hidden = false;
      $("wp-edit-btn").hidden = selCount !== 1;
      $("wp-edit-input").value = w.text;

      if (selCount === 1 && prop && prop.status === "proposed") {
        $("wp-proposal-row").hidden = false;
        $("wp-accept-prop").textContent = "Apply Proposal";
        $("wp-dismiss-prop").textContent = "Dismiss";
        $("wp-dismiss-prop").dataset.nextStatus = "dismissed";
        $("wp-proposal-row").dataset.cutId = prop.id;
      } else if (selCount === 1 && prop && prop.status === "dismissed") {
        $("wp-proposal-row").hidden = false;
        $("wp-accept-prop").textContent = "Apply Proposal";
        $("wp-dismiss-prop").textContent = "Re-propose";
        $("wp-dismiss-prop").dataset.nextStatus = "proposed";
        $("wp-proposal-row").dataset.cutId = prop.id;
      } else {
        $("wp-proposal-row").hidden = true;
      }
    } else {
      const sil = target.sil;
      $("wp-title").textContent = "Silence " + (sil.end - sil.start).toFixed(2) + "s";
      $("wp-time").textContent = fmtTime(sil.start) + " – " + fmtTime(sil.end);
      $("wp-edit-btn").hidden = true;
      $("wp-cut").hidden = sil.status === "applied";
      $("wp-beep").hidden = true;
      $("wp-restore").hidden = sil.status !== "applied";

      if (sil.status === "proposed" && sil.cutId) {
        $("wp-proposal-row").hidden = false;
        $("wp-accept-prop").textContent = "Apply Cut";
        $("wp-dismiss-prop").textContent = "Dismiss";
        $("wp-dismiss-prop").dataset.nextStatus = "dismissed";
        $("wp-proposal-row").dataset.cutId = sil.cutId;
      } else if (sil.status === "dismissed" && sil.cutId) {
        $("wp-proposal-row").hidden = false;
        $("wp-accept-prop").textContent = "Apply Cut";
        $("wp-dismiss-prop").textContent = "Re-propose";
        $("wp-dismiss-prop").dataset.nextStatus = "proposed";
        $("wp-proposal-row").dataset.cutId = sil.cutId;
      } else {
        $("wp-proposal-row").hidden = true;
      }
    }

    pop.hidden = false;
    positionWordPopover(anchorEl);
  }

  function positionWordPopover(anchorEl) {
    if (!anchorEl) return;
    const pop = $("word-popover");
    const rect = anchorEl.getBoundingClientRect();
    const popRect = pop.getBoundingClientRect();
    const margin = 10;

    let left = rect.left + rect.width / 2 - popRect.width / 2;
    left = Math.max(margin, Math.min(window.innerWidth - popRect.width - margin, left));

    let top = rect.top - popRect.height - 8;
    if (top < 56) {
      top = rect.bottom + 8;
    }
    top = Math.max(margin, Math.min(window.innerHeight - popRect.height - margin, top));

    pop.style.left = Math.round(left) + "px";
    pop.style.top = Math.round(top) + "px";
  }

  function hideWordPopover() {
    $("word-popover").hidden = true;
    $("wp-edit-form").hidden = true;
    state.popoverAnchorEl = null;
    state.popoverTarget = null;
  }

  function clearSelection() {
    state.selectedWordIds.clear();
    state.selectedSilence = null;
    state.lastSelectionSource = null;
    patchTranscriptClasses();
    updateSelectionButtons();
    hideWordPopover();
  }

  // ---------------- Shared [?] Help Tooltips ----------------
  function bindHelpTooltips() {
    const tipEl = $("help-tooltip");
    if (!tipEl) return;

    function showTip(target) {
      const text = target.getAttribute("data-tip");
      if (!text) return;
      tipEl.textContent = text;
      tipEl.hidden = false;
      const r = target.getBoundingClientRect();
      const tw = tipEl.offsetWidth || 220;
      const th = tipEl.offsetHeight || 40;
      const margin = 10;
      let left = r.left + r.width / 2 - tw / 2;
      left = Math.max(margin, Math.min(window.innerWidth - tw - margin, left));
      let top = r.top - th - 8;
      if (top < margin) top = r.bottom + 8;
      top = Math.max(margin, Math.min(window.innerHeight - th - margin, top));
      tipEl.style.left = Math.round(left) + "px";
      tipEl.style.top = Math.round(top) + "px";
    }

    function hideTip() {
      tipEl.hidden = true;
    }

    document.addEventListener("mouseenter", evt => {
      const t = evt.target && evt.target.closest ? evt.target.closest(".help-tip") : null;
      if (t) showTip(t);
    }, true);
    document.addEventListener("mouseleave", evt => {
      const t = evt.target && evt.target.closest ? evt.target.closest(".help-tip") : null;
      if (t) hideTip();
    }, true);
    document.addEventListener("focusin", evt => {
      const t = evt.target && evt.target.closest ? evt.target.closest(".help-tip") : null;
      if (t) showTip(t);
    });
    document.addEventListener("focusout", evt => {
      const t = evt.target && evt.target.closest ? evt.target.closest(".help-tip") : null;
      if (t) hideTip();
    });
  }

  // ---------------- Proposals Drawer ----------------
  function renderProposalsUI() {
    const p = state.project;
    const proposals = (p && p.proposed_cuts) || [];
    const activeProps = proposals.filter(c => c.status === "proposed");
    const toggleBtn = $("btn-proposals-toggle");
    const drawer = $("proposals-drawer");

    $("btn-apply-proposals").textContent = "Apply All (" + activeProps.length + ")";
    $("btn-apply-proposals").disabled = activeProps.length === 0;
    $("btn-clear-proposals").disabled = proposals.length === 0;
    $("btn-drawer-apply").textContent = "Apply All (" + activeProps.length + ")";
    $("btn-drawer-apply").disabled = activeProps.length === 0;

    if (!proposals.length) {
      toggleBtn.hidden = true;
      drawer.hidden = true;
      state.drawerOpen = false;
      return;
    }

    toggleBtn.hidden = false;
    toggleBtn.classList.toggle("active", state.drawerOpen);
    $("proposals-pill-text").textContent = "Review " + activeProps.length + (state.drawerOpen ? " ▴" : " ▾");
    drawer.hidden = !state.drawerOpen;

    if (!state.drawerOpen) return;

    const list = $("proposals-list");
    list.innerHTML = "";
    const totalSec = activeProps.reduce((acc, c) => acc + Math.max(0, c.end - c.start), 0);
    $("proposals-drawer-summary").textContent =
      activeProps.length + " active proposed cuts (" + totalSec.toFixed(1) + "s) — nothing removed until applied";

    proposals.forEach(c => {
      const row = document.createElement("div");
      row.className = "proposal-row" + (c.status === "dismissed" ? " dismissed" : "");

      const badge = document.createElement("span");
      const kind = c.kind === "profanity"
        ? "profanity"
        : (c.kind === "unnecessary" ? "unnecessary" : (c.kind === "filler" ? "filler" : "silence"));
      badge.className = "proposal-badge " + kind;
      badge.textContent = (c.kind === "profanity" && c.action === "beep") ? "beep" : kind;

      const meta = document.createElement("div");
      meta.className = "proposal-meta";
      const dur = Math.max(0, c.end - c.start).toFixed(2) + "s";
      meta.innerHTML = escapeHtml(c.label || kind) +
        "<span>" + fmtTime(c.start) + " – " + fmtTime(c.end) + " (" + dur + ")</span>";

      const seekBtn = document.createElement("button");
      seekBtn.className = "btn btn-xs btn-ghost";
      seekBtn.type = "button";
      seekBtn.textContent = "Seek";
      seekBtn.addEventListener("click", () => {
        const prefWordId = c.word_ids && c.word_ids.length ? c.word_ids[0] : null;
        jumpToTranscriptAtTime(c.start, prefWordId);
      });

      const toggleStatusBtn = document.createElement("button");
      toggleStatusBtn.className = "btn btn-xs";
      toggleStatusBtn.type = "button";
      toggleStatusBtn.textContent = c.status === "proposed" ? "Dismiss" : "Keep";
      toggleStatusBtn.addEventListener("click", () =>
        setProposalStatus(c.id, c.status === "proposed" ? "dismissed" : "proposed")
      );

      const applyOneBtn = document.createElement("button");
      applyOneBtn.className = "btn btn-xs btn-warn";
      applyOneBtn.type = "button";
      applyOneBtn.textContent = "Apply";
      applyOneBtn.disabled = c.status === "dismissed";
      applyOneBtn.addEventListener("click", () => applyProposals([c.id]));

      row.appendChild(badge);
      row.appendChild(meta);
      row.appendChild(seekBtn);
      row.appendChild(toggleStatusBtn);
      row.appendChild(applyOneBtn);
      list.appendChild(row);
    });
  }

  // ---------------- Search ----------------
  function runSearch(query) {
    state.searchQuery = String(query || "").trim().toLowerCase();
    state.searchMatches = [];
    state.searchIndex = -1;
    const p = state.project;
    if (p && p.words && state.searchQuery) {
      for (const w of p.words) {
        if (w.text.toLowerCase().includes(state.searchQuery)) {
          state.searchMatches.push(Number(w.id));
        }
      }
      if (state.searchMatches.length) state.searchIndex = 0;
    }
    updateSearchCount();
    patchTranscriptClasses();
  }

  function stepSearch(dir) {
    if (!state.searchMatches.length) return;
    state.searchIndex = (state.searchIndex + dir + state.searchMatches.length) % state.searchMatches.length;
    updateSearchCount();
    patchTranscriptClasses();
    const wid = state.searchMatches[state.searchIndex];
    const el = state.wordSpanMap.get(wid);
    if (el) {
      const scroller = $("transcript-scroll");
      const sRect = scroller.getBoundingClientRect();
      const eRect = el.getBoundingClientRect();
      if (eRect.top < sRect.top + 24 || eRect.bottom > sRect.bottom - 24) {
        scroller.scrollTop += (eRect.top - sRect.top) - sRect.height * 0.4;
      }
    }
  }

  function updateSearchCount() {
    const el = $("search-count");
    if (!state.searchQuery) {
      el.textContent = "";
    } else if (!state.searchMatches.length) {
      el.textContent = "0/0";
    } else {
      el.textContent = (state.searchIndex + 1) + "/" + state.searchMatches.length;
    }
  }

  // ---------------- Profiles & Sliders ----------------
  function syncSettingsUI(s) {
    const minSil = Number(s.min_silence_sec != null ? s.min_silence_sec : 0.55);
    const keepPause = Math.min(Number(s.keep_pause_sec != null ? s.keep_pause_sec : 0.20), Math.max(0, minSil - 0.05));
    const padMs = Number(s.word_padding_ms != null ? s.word_padding_ms : 60);
    const fadeMs = Number(s.fade_ms != null ? s.fade_ms : 20);
    const db = Number(s.silence_threshold_db != null ? s.silence_threshold_db : -38);
    const fillerMinPause = Number(s.filler_min_pause_sec != null ? s.filler_min_pause_sec : 0.00);

    $("sl-min-silence").value = String(minSil);
    $("val-min-silence").textContent = minSil.toFixed(2) + "s";

    $("sl-keep-pause").value = String(keepPause);
    $("val-keep-pause").textContent = keepPause.toFixed(2) + "s";

    $("sl-word-pad").value = String(padMs);
    $("val-word-pad").textContent = Math.round(padMs) + " ms";

    $("sl-fade-ms").value = String(fadeMs);
    $("val-fade-ms").textContent = Math.round(fadeMs) + " ms";

    $("sl-threshold-db").value = String(db);
    $("val-threshold-db").textContent = Math.round(db) + " dB";

    $("sl-filler-min-pause").value = String(fillerMinPause);
    $("val-filler-min-pause").textContent = fillerMinPause.toFixed(2) + "s";

    $("chk-cut-silences").checked = s.cut_silences !== false;
    $("chk-cut-fillers").checked = s.cut_fillers !== undefined ? Boolean(s.cut_fillers) : (s.detect_fillers !== false);
    $("chk-cut-unnecessary").checked = Boolean(s.cut_unnecessary);
    $("chk-cut-profanity").checked = Boolean(s.cut_profanity);
    const pmode = s.profanity_mode === "cut" ? "cut" : "beep";
    $("btn-prof-mode-beep").classList.toggle("active", pmode === "beep");
    $("btn-prof-mode-cut").classList.toggle("active", pmode === "cut");
    if ($("sel-beep-freq")) {
      $("sel-beep-freq").value = String(s.beep_frequency_hz != null ? Number(s.beep_frequency_hz) : 1000);
    }
    $("chk-filler-require-pause").checked = s.filler_require_pause !== false;

    if (document.activeElement !== $("ta-fillers")) {
      $("ta-fillers").value = (s.filler_words || []).join(", ");
    }
    if (document.activeElement !== $("ta-unnecessary")) {
      $("ta-unnecessary").value = (s.unnecessary_words || []).join(", ");
    }

    document.querySelectorAll(".fade-preset").forEach(btn => {
      btn.classList.toggle("active", Math.round(Number(btn.dataset.fade)) === Math.round(fadeMs));
    });
  }

  function gatherSettingsPatch() {
    let minSil = Number($("sl-min-silence").value);
    let keepPause = Number($("sl-keep-pause").value);
    if (keepPause >= minSil) {
      keepPause = Math.max(0, Number((minSil - 0.05).toFixed(2)));
      $("sl-keep-pause").value = String(keepPause);
      $("val-keep-pause").textContent = keepPause.toFixed(2) + "s";
    }
    const fillers = $("ta-fillers").value.split(",").map(s => s.trim().toLowerCase()).filter(Boolean);
    const unnec = $("ta-unnecessary").value.split(",").map(s => s.trim().toLowerCase()).filter(Boolean);

    return {
      min_silence_sec: minSil,
      keep_pause_sec: keepPause,
      word_padding_ms: Number($("sl-word-pad").value),
      fade_ms: Number($("sl-fade-ms").value),
      silence_threshold_db: Number($("sl-threshold-db").value),
      cut_silences: $("chk-cut-silences").checked,
      cut_fillers: $("chk-cut-fillers").checked,
      detect_fillers: $("chk-cut-fillers").checked,
      cut_unnecessary: $("chk-cut-unnecessary").checked,
      cut_profanity: $("chk-cut-profanity").checked,
      profanity_mode: $("btn-prof-mode-cut").classList.contains("active") ? "cut" : "beep",
      beep_frequency_hz: $("sel-beep-freq").value !== "" ? Number($("sel-beep-freq").value) : 1000,
      filler_require_pause: $("chk-filler-require-pause").checked,
      filler_min_pause_sec: Number($("sl-filler-min-pause").value),
      filler_words: fillers,
      unnecessary_words: unnec,
      use_gpu: state.useGpuLocal
    };
  }

  function scheduleSettingsSave(extraPatch) {
    const patch = Object.assign(gatherSettingsPatch(), extraPatch || {});
    player.setFadeMs(patch.fade_ms);
    $("timeline-fade-badge").textContent = Math.round(patch.fade_ms) + " ms fade";
    $("exp-fade").textContent = Math.round(patch.fade_ms) + " ms";
    document.querySelectorAll(".fade-preset").forEach(btn => {
      btn.classList.toggle("active", Math.round(Number(btn.dataset.fade)) === Math.round(patch.fade_ms));
    });
    if (!state.project) return;
    if (state.settingsTimer) clearTimeout(state.settingsTimer);
    state.settingsTimer = setTimeout(async () => {
      try {
        const updated = await api("/api/settings", { method: "POST", body: patch });
        applyProject(updated, { skipSettingsUI: true });
      } catch (_) {}
    }, 180);
  }

  async function setUseGpu(enabled) {
    state.useGpuLocal = Boolean(enabled);
    if (state.project && state.project.settings) {
      state.project.settings.use_gpu = state.useGpuLocal;
    }
    updateGpuUI();
    if (state.project) {
      try {
        const updated = await api("/api/settings", { method: "POST", body: { use_gpu: state.useGpuLocal } });
        applyProject(updated, { skipSettingsUI: true });
      } catch (_) {}
    }
  }

  async function loadProfiles() {
    try {
      const data = await api("/api/profiles");
      state.profiles = data.profiles || [];
      renderProfiles();
    } catch (_) {}
  }

  function renderProfiles() {
    const row = $("profiles-row");
    row.innerHTML = "";
    const activeName = (state.project && state.project.settings && state.project.settings.active_profile) || "";

    state.profiles.forEach(prof => {
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = "profile-pill" + (prof.name === activeName ? " active" : "");
      pill.title = prof.description || prof.name;

      const label = document.createElement("span");
      label.textContent = prof.name;
      pill.appendChild(label);

      pill.addEventListener("click", async evt => {
        if (evt.target.classList.contains("profile-del")) return;
        const s = Object.assign({}, prof.settings, { active_profile: prof.name });
        syncSettingsUI(s);
        player.setFadeMs(s.fade_ms);
        if (state.project) {
          try {
            const updated = await api("/api/settings", { method: "POST", body: s });
            applyProject(updated);
            showToast("Profile: " + prof.name);
          } catch (err) {
            showToast(err.message, true);
          }
        }
      });

      if (!prof.builtin) {
        const del = document.createElement("button");
        del.type = "button";
        del.className = "profile-del";
        del.textContent = "×";
        del.title = "Delete custom profile";
        del.addEventListener("click", async evt => {
          evt.stopPropagation();
          try {
            const res = await api("/api/profiles/" + encodeURIComponent(prof.name), { method: "DELETE" });
            state.profiles = res.profiles || [];
            renderProfiles();
            showToast("Deleted profile: " + prof.name);
          } catch (err) {
            showToast(err.message, true);
          }
        });
        pill.appendChild(del);
      }

      row.appendChild(pill);
    });
  }

  // ---------------- API Actions ----------------
  async function openVideoDialog() {
    try {
      const res = await api("/api/dialog/open-video", { method: "POST" });
      if (res.path) await openVideoFromPath(res.path);
    } catch (_) {
      showToast("Native picker unavailable — paste a path in the box", true);
    }
  }

  async function openVideoFromPath(filePath) {
    try {
      showToast("Opening media…");
      const proj = await api("/api/project/open", { method: "POST", body: { path: filePath } });
      applyProject(proj, { loadMedia: true });
      showToast("Opened " + proj.name);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function openProjectDialog() {
    try {
      const res = await api("/api/dialog/open-project", { method: "POST" });
      if (res.path) await loadProjectFromPath(res.path);
    } catch (_) {
      showToast("Native picker unavailable", true);
    }
  }

  async function loadProjectFromPath(filePath) {
    try {
      showToast("Loading project…");
      const proj = await api("/api/project/load", { method: "POST", body: { path: filePath } });
      applyProject(proj, { loadMedia: true });
      showToast("Loaded project " + proj.name);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function saveProjectDialog() {
    if (!state.project) return;
    try {
      let targetPath = state.project.project_path || "";
      if (!targetPath) {
        const res = await api("/api/dialog/save-project", { method: "POST", body: {} });
        if (!res.path) return;
        targetPath = res.path;
      }
      const saved = await api("/api/project/save", { method: "POST", body: { path: targetPath } });
      state.project.project_path = saved.path;
      showToast("Project saved");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function cutSelected(forceSource) {
    if (!state.project) return;
    const src = forceSource || state.lastSelectionSource;
    const hasWave = Boolean(state.waveRange && state.waveRange.end > state.waveRange.start);
    const hasWords = state.selectedWordIds.size > 0;
    const hasSil = Boolean(state.selectedSilence);

    const doCutWave = async () => {
      const { start, end } = state.waveRange;
      const proj = await api("/api/edit/cut-range", {
        method: "POST",
        body: { start, end, label: "Manual range", snap_to_frames: isSnapEnabled() }
      });
      waveform.clearSelection();
      applyProject(proj);
      showToast("Cut " + (end - start).toFixed(2) + "s range");
    };
    const doCutWords = async () => {
      const proj = await api("/api/edit/cut-words", {
        method: "POST",
        body: { word_ids: Array.from(state.selectedWordIds) }
      });
      applyProject(proj);
    };
    const doCutSilence = async () => {
      const proj = await api("/api/edit/cut-range", {
        method: "POST",
        body: {
          start: state.selectedSilence.start,
          end: state.selectedSilence.end,
          label: state.selectedSilence.label || "silence",
          snap_to_frames: isSnapEnabled()
        }
      });
      state.selectedSilence.status = "applied";
      applyProject(proj);
    };

    try {
      if (src === "word" && hasWords) {
        await doCutWords();
      } else if (src === "silence" && hasSil) {
        await doCutSilence();
      } else if (src === "timeline" && hasWave) {
        await doCutWave();
      } else if (hasWords) {
        await doCutWords();
      } else if (hasSil) {
        await doCutSilence();
      } else if (hasWave) {
        await doCutWave();
      }
      hideWordPopover();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function restoreSelected(forceSource) {
    if (!state.project) return;
    const src = forceSource || state.lastSelectionSource;
    const hasWave = Boolean(state.waveRange && state.waveRange.end > state.waveRange.start);
    const hasWords = state.selectedWordIds.size > 0;
    const hasSil = Boolean(state.selectedSilence);

    const doRestoreWave = async () => {
      const { start, end } = state.waveRange;
      const proj = await api("/api/edit/restore-interval", {
        method: "POST",
        body: { start, end }
      });
      waveform.clearSelection();
      applyProject(proj);
      showToast("Restored " + (end - start).toFixed(2) + "s range");
    };
    const doRestoreWords = async () => {
      const proj = await api("/api/edit/restore-words", {
        method: "POST",
        body: { word_ids: Array.from(state.selectedWordIds) }
      });
      applyProject(proj);
    };
    const doRestoreSilence = async () => {
      if (state.selectedSilence.cutId) {
        const proj = await api("/api/edit/restore-range", {
          method: "POST",
          body: { cut_id: state.selectedSilence.cutId }
        });
        state.selectedSilence.status = "kept";
        state.selectedSilence.cutId = null;
        applyProject(proj);
      } else {
        const proj = await api("/api/edit/restore-interval", {
          method: "POST",
          body: { start: state.selectedSilence.start, end: state.selectedSilence.end }
        });
        state.selectedSilence.status = "kept";
        applyProject(proj);
      }
    };

    try {
      if (src === "word" && hasWords) {
        await doRestoreWords();
      } else if (src === "silence" && hasSil) {
        await doRestoreSilence();
      } else if (src === "timeline" && hasWave) {
        await doRestoreWave();
      } else if (hasWords) {
        await doRestoreWords();
      } else if (hasSil) {
        await doRestoreSilence();
      } else if (hasWave) {
        await doRestoreWave();
      } else {
        const hit = findActiveCutAtTime(state.playheadTime);
        if (hit) {
          const proj = await api("/api/edit/restore-range", {
            method: "POST",
            body: { cut_id: hit.id }
          });
          applyProject(proj);
          showToast("Restored cut");
        }
      }
      hideWordPopover();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function correctSelectedWord(newText) {
    if (!state.project || state.selectedWordIds.size !== 1) return;
    const wid = Array.from(state.selectedWordIds)[0];
    try {
      const proj = await api("/api/edit/correct-word", {
        method: "POST",
        body: { word_id: wid, text: newText.trim() }
      });
      applyProject(proj);
      hideWordPopover();
      showToast("Word updated");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function updateCutFromTimeline(cutId, start, end) {
    if (!state.project || !cutId) return;
    try {
      const proj = await api("/api/edit/update-cut", {
        method: "POST",
        body: { cut_id: cutId, start, end, snap_to_frames: isSnapEnabled() }
      });
      applyProject(proj);
      showToast("Cut resized (" + (end - start).toFixed(2) + "s)");
    } catch (err) {
      showToast(err.message, true);
      if (state.project) applyProject(state.project);
    }
  }

  async function resetAllCuts() {
    if (!state.project) return;
    try {
      const proj = await api("/api/edit/reset", { method: "POST" });
      state.selectedWordIds.clear();
      state.selectedSilence = null;
      state.lastSelectionSource = null;
      hideWordPopover();
      waveform.clearSelection();
      applyProject(proj);
      showToast("All cuts reset (Ctrl+Z to undo)");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function doUndo() {
    if (!state.project || !state.project.can_undo) return;
    try {
      const proj = await api("/api/edit/undo", { method: "POST" });
      applyProject(proj);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function doRedo() {
    if (!state.project || !state.project.can_redo) return;
    try {
      const proj = await api("/api/edit/redo", { method: "POST" });
      applyProject(proj);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function findProposedCuts() {
    if (!state.project) return;
    markGuidedFindDone(state.project.project_id);
    try {
      const patch = gatherSettingsPatch();
      const proj = await api("/api/propose", { method: "POST", body: patch });
      state.drawerOpen = true;
      applyProject(proj);
      const count = (proj.cut_summary && proj.cut_summary.proposed_count) || 0;
      showToast(count > 0 ? ("Found " + count + " proposed cuts to review") : "No matching cuts found");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function setProposalStatus(cutId, status) {
    try {
      const proj = await api("/api/proposals/status", {
        method: "POST",
        body: { cut_id: cutId, status }
      });
      applyProject(proj);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function applyProposals(cutIds) {
    try {
      const proj = await api("/api/proposals/apply", {
        method: "POST",
        body: cutIds ? { cut_ids: cutIds } : {}
      });
      hideWordPopover();
      applyProject(proj);
      showToast(cutIds ? "Applied cut" : "Applied proposed cuts");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function clearProposals() {
    try {
      const proj = await api("/api/proposals/clear", { method: "POST" });
      hideWordPopover();
      applyProject(proj);
      showToast("Cleared proposals");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  // ---------------- Audio Gain Modal (Premiere-Style, Per-Layer!) ----------------
  function findLayerById(layerId) {
    if (!state.project) return null;
    if (layerId === "main") return null;
    return (state.project.audio_layers || []).find(l => l.id === layerId) || null;
  }

  function openAudioGainModal(targetLayerId) {
    closeTopPopovers();
    hideWordPopover();
    const lid = (typeof targetLayerId === "string" && targetLayerId) ? targetLayerId : "main";
    state.gainTargetLayerId = lid;
    const isMain = lid === "main";
    const layer = isMain ? null : findLayerById(lid);
    const layerIdx = layer && state.project ? (state.project.audio_layers || []).indexOf(layer) : -1;
    const titleEl = $("audio-gain-title");
    if (titleEl) {
      titleEl.textContent = isMain
        ? "Audio Gain — A1 (Main)"
        : ("Audio Gain — A" + (layerIdx + 2) + " (" + layer.name + ")");
    }

    const s = (state.project && state.project.settings) || {};
    const mode = isMain ? (s.audio_norm_mode || "off") : ((layer && layer.audio_norm_mode) || "off");
    const targetDb = Number(
      isMain
        ? (s.audio_norm_target_db != null ? s.audio_norm_target_db : 0.0)
        : (layer && layer.audio_norm_target_db != null ? layer.audio_norm_target_db : 0.0)
    );
    const peakDb = isMain
      ? (state.project && state.project.media && state.project.media.peak_db != null ? Number(state.project.media.peak_db) : null)
      : (layer && layer.peak_db != null ? Number(layer.peak_db) : null);

    $("gain-peak-readout").textContent = peakDb !== null
      ? (peakDb.toFixed(1) + " dB")
      : (isMain ? "Open a video to measure" : "Add audio clip to measure");

    document.querySelectorAll('input[name="gain-mode"]').forEach(r => {
      r.checked = r.value === mode;
    });
    $("gain-input-adjust").value = mode === "adjust_gain" ? targetDb.toFixed(1) : "0.0";
    $("gain-input-max").value = mode === "normalize_max" ? targetDb.toFixed(1) : "0.0";
    $("gain-input-peaks").value = mode === "normalize_peaks" ? targetDb.toFixed(1) : "0.0";

    $("audio-gain-backdrop").hidden = false;
  }

  function closeAudioGainModal() {
    $("audio-gain-backdrop").hidden = true;
  }

  async function saveAudioGainModal() {
    const lid = state.gainTargetLayerId || "main";
    const selected = document.querySelector('input[name="gain-mode"]:checked');
    const mode = selected ? selected.value : "off";
    let targetDb = 0.0;
    if (mode === "adjust_gain") {
      targetDb = Number($("gain-input-adjust").value) || 0.0;
    } else if (mode === "normalize_max") {
      targetDb = Number($("gain-input-max").value) || 0.0;
    } else if (mode === "normalize_peaks") {
      targetDb = Number($("gain-input-peaks").value) || 0.0;
    }

    if (lid === "main") {
      const peakDb = state.project && state.project.media && state.project.media.peak_db != null
        ? Number(state.project.media.peak_db)
        : null;
      player.setAudioGain(mode, targetDb, peakDb);
    } else {
      player.setLiveLayerGain(lid, mode, targetDb);
    }

    if (state.project) {
      try {
        const updated = await api("/api/audio-layers/" + encodeURIComponent(lid), {
          method: "PATCH",
          body: { audio_norm_mode: mode, audio_norm_target_db: targetDb }
        });
        applyProject(updated, { skipSettingsUI: lid !== "main" });
        showToast("Audio Gain (" + (lid === "main" ? "A1" : "layer") + "): " + formatGainLabel(mode, targetDb));
      } catch (err) {
        showToast(err.message, true);
      }
    } else {
      showToast("Open a video to save Audio Gain", true);
    }
    closeAudioGainModal();
  }

  // ---------------- Multi-Track Independent Audio Layers UI ----------------
  function syncTimelineHeight() {
    const root = document.documentElement;
    if (state.userTimelineHeight !== null) {
      root.style.setProperty("--timeline-height", state.userTimelineHeight + "px");
      return;
    }
    const extraCount = (state.project && state.project.audio_layers) ? state.project.audio_layers.length : 0;
    const h = extraCount === 0 ? 214 : Math.min(324, 214 + Math.min(extraCount, 2) * 53);
    root.style.setProperty("--timeline-height", h + "px");
  }

  function openMasteringForLayer(layerId) {
    if (!state.project || !masteringModal) return;
    closeTopPopovers();
    hideWordPopover();
    if (layerId === "main") {
      masteringModal.open("main", "A1 (Main)", state.project.main_mastering || {});
      return;
    }
    const layer = findLayerById(layerId);
    if (!layer) return;
    const idx = (state.project.audio_layers || []).indexOf(layer);
    masteringModal.open(layer.id, "A" + (idx + 2) + " (" + layer.name + ")", layer.mastering || {});
  }

  async function addNewAudioLayer() {
    if (!state.project) return;
    try {
      const res = await api("/api/audio-layers", { method: "POST", body: {} });
      if (res.created_layer_id) state.selectedLayerId = res.created_layer_id;
      applyProject(res, { skipSettingsUI: true });
      showToast("Added independent audio layer");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function reorderSelectedLayer(direction) {
    if (!state.project || !state.selectedLayerId) return;
    try {
      const proj = await api("/api/audio-layers/reorder", {
        method: "POST",
        body: { layer_id: state.selectedLayerId, direction }
      });
      applyProject(proj, { skipSettingsUI: true });
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function toggleLayerFlag(layerId, field, nextVal) {
    if (!state.project) return;
    try {
      const proj = await api("/api/audio-layers/" + encodeURIComponent(layerId), {
        method: "PATCH",
        body: { [field]: Boolean(nextVal) }
      });
      applyProject(proj, { skipSettingsUI: true });
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function deleteAudioLayerById(layerId) {
    if (!state.project || layerId === "main") return;
    try {
      const proj = await api("/api/audio-layers/" + encodeURIComponent(layerId), { method: "DELETE" });
      if (state.selectedLayerId === layerId) {
        state.selectedLayerId = (proj.audio_layers && proj.audio_layers[0]) ? proj.audio_layers[0].id : null;
      }
      applyProject(proj, { skipSettingsUI: true });
      showToast("Removed audio layer");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function pickAndAddAudioClip(layerId) {
    if (!state.project) return;
    let filePath = "";
    try {
      const res = await api("/api/dialog/open-audio", { method: "POST" });
      filePath = res && res.path ? String(res.path) : "";
    } catch (_) {
      filePath = window.prompt("Enter full path to an audio or video file (MP3, WAV, M4A, FLAC, OGG, MP4):") || "";
    }
    if (!filePath.trim()) return;
    try {
      const startSec = player && Number.isFinite(player.sourceToEditedTime(state.playheadTime))
        ? Number(player.sourceToEditedTime(state.playheadTime).toFixed(2))
        : 0.0;
      const proj = await api("/api/audio-layers/" + encodeURIComponent(layerId) + "/clips", {
        method: "POST",
        body: { path: filePath.trim(), start_sec: startSec }
      });
      if (proj.added_clip_id && Array.isArray(proj.added_clip_peaks)) {
        state.clipPeaksCache.set(proj.added_clip_id, proj.added_clip_peaks);
      }
      applyProject(proj, { skipSettingsUI: true });
      showToast("Added audio clip to layer");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function ensureClipPeaks(clipId) {
    if (state.clipPeaksCache.has(clipId) || state.clipPeaksLoading.has(clipId)) return;
    state.clipPeaksLoading.add(clipId);
    try {
      const data = await api("/api/audio-clips/" + encodeURIComponent(clipId) + "/waveform");
      if (Array.isArray(data.peaks)) {
        state.clipPeaksCache.set(clipId, data.peaks);
        drawExtraTrackWaveforms();
      }
    } catch (_) {
    } finally {
      state.clipPeaksLoading.delete(clipId);
    }
  }

  function drawClipMiniWaveform(canvas, clip, color) {
    const peaks = state.clipPeaksCache.get(clip.id);
    if (!peaks || !peaks.length) return;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(8, Math.floor(rect.width));
    const h = Math.max(12, Math.floor(rect.height));
    const dpr = Math.max(1, window.devicePixelRatio || 1);
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const dur = Math.max(0.01, Number(clip.duration_sec) || 1);
    const tIn = Math.max(0, Number(clip.trim_in_sec) || 0);
    const tOut = Number(clip.trim_out_sec) > tIn ? Number(clip.trim_out_sec) : dur;
    const i0 = Math.max(0, Math.floor((tIn / dur) * peaks.length));
    const i1 = Math.max(i0 + 1, Math.min(peaks.length, Math.ceil((tOut / dur) * peaks.length)));
    const sliceLen = i1 - i0;

    ctx.fillStyle = color;
    ctx.globalAlpha = 0.42;
    ctx.beginPath();
    ctx.moveTo(0, h);
    for (let x = 0; x <= w; x += 2) {
      const pIdx = Math.min(peaks.length - 1, i0 + Math.floor((x / Math.max(1, w)) * sliceLen));
      const amp = Math.pow(Math.max(0, Math.min(1, Math.abs(peaks[pIdx] || 0))), 0.65);
      ctx.lineTo(x, h - Math.max(2, amp * (h - 6)));
    }
    ctx.lineTo(w, h);
    ctx.closePath();
    ctx.fill();
  }

  function drawExtraTrackWaveforms() {
    const lanes = $("extra-tracks-lanes");
    if (!lanes || !state.project) return;
    const mapLayer = new Map((state.project.audio_layers || []).map(l => [l.id, l]));
    lanes.querySelectorAll(".audio-clip-block").forEach(blk => {
      const lid = blk.dataset.layerId;
      const cid = blk.dataset.clipId;
      const layer = mapLayer.get(lid);
      const clip = layer && (layer.clips || []).find(c => c.id === cid);
      const cvs = blk.querySelector("canvas");
      if (layer && clip && cvs) {
        drawClipMiniWaveform(cvs, clip, layer.color || "#0D9488");
      }
    });
  }

  function updateExtraLanesPlayhead() {
    const lanes = $("extra-tracks-lanes");
    if (!lanes || !waveform || waveform.duration <= 0) return;
    const editedT = player ? player.sourceToEditedTime(state.playheadTime) : state.playheadTime;
    const span = Math.max(0.01, waveform.viewEnd - waveform.viewStart);
    const pct = ((editedT - waveform.viewStart) / span) * 100;
    const visible = pct >= 0 && pct <= 100;
    lanes.querySelectorAll(".extra-lane-playhead").forEach(ph => {
      ph.style.display = visible ? "block" : "none";
      ph.style.left = pct.toFixed(3) + "%";
    });
  }

  function renderMultiTrackUI() {
    const p = state.project;
    const layers = (p && Array.isArray(p.audio_layers)) ? p.audio_layers : [];

    // Main A1 header button states
    const mainM = $("btn-main-mute");
    const mainS = $("btn-main-solo");
    const mainG = $("btn-main-gain");
    const mainFX = $("btn-main-fx");
    if (mainM) mainM.classList.toggle("is-muted", Boolean(p && p.main_audio_muted));
    if (mainS) mainS.classList.toggle("is-solo", Boolean(p && p.main_audio_solo));
    if (mainG) mainG.classList.toggle("is-active", Boolean(p && p.settings && p.settings.audio_norm_mode && p.settings.audio_norm_mode !== "off"));
    if (mainFX) mainFX.classList.toggle("is-active", Boolean(p && p.main_mastering && p.main_mastering.enabled));

    // Up/Down buttons
    if (state.selectedLayerId && !layers.some(l => l.id === state.selectedLayerId)) {
      state.selectedLayerId = layers.length ? layers[0].id : null;
    } else if (!state.selectedLayerId && layers.length) {
      state.selectedLayerId = layers[0].id;
    }
    const selIdx = layers.findIndex(l => l.id === state.selectedLayerId);
    if ($("btn-layer-up")) $("btn-layer-up").disabled = selIdx <= 0;
    if ($("btn-layer-down")) $("btn-layer-down").disabled = selIdx < 0 || selIdx >= layers.length - 1;

    syncTimelineHeight();

    const headersEl = $("extra-track-headers");
    const lanesEl = $("extra-tracks-lanes");
    if (!headersEl || !lanesEl) return;

    headersEl.innerHTML = "";
    lanesEl.innerHTML = "";

    const viewStart = waveform ? waveform.viewStart : 0;
    const viewSpan = waveform ? Math.max(0.01, waveform.viewEnd - waveform.viewStart) : 10;

    layers.forEach((layer, idx) => {
      const isSel = layer.id === state.selectedLayerId;
      const trackLabel = "A" + (idx + 2);
      const gainActive = layer.audio_norm_mode && layer.audio_norm_mode !== "off";
      const fxActive = Boolean(layer.mastering && layer.mastering.enabled);

      // Left header
      const hdr = document.createElement("div");
      hdr.className = "track-header track-extra" + (isSel ? " is-selected" : "");
      hdr.dataset.layerId = layer.id;
      hdr.addEventListener("click", evt => {
        if (evt.target.closest("button")) return;
        state.selectedLayerId = layer.id;
        renderMultiTrackUI();
      });

      const topRow = document.createElement("div");
      topRow.className = "track-header-top";
      const badge = document.createElement("span");
      badge.className = "track-badge";
      badge.style.background = layer.color || "#0D9488";
      badge.textContent = trackLabel;
      const name = document.createElement("span");
      name.className = "track-name";
      name.textContent = layer.name;
      name.title = layer.name + " (double-click to rename)";
      name.addEventListener("dblclick", async () => {
        const next = window.prompt("Rename audio layer:", layer.name);
        if (next && next.trim()) {
          await toggleLayerFlag(layer.id, "name", next.trim());
        }
      });
      const addBtn = document.createElement("button");
      addBtn.className = "btn-trk-add-audio";
      addBtn.type = "button";
      addBtn.textContent = "+ Audio";
      addBtn.title = "Add music or sound file to " + trackLabel;
      addBtn.addEventListener("click", () => pickAndAddAudioClip(layer.id));
      const delBtn = document.createElement("button");
      delBtn.className = "btn-trk-del";
      delBtn.type = "button";
      delBtn.textContent = "✕";
      delBtn.title = "Remove layer " + trackLabel;
      delBtn.addEventListener("click", () => deleteAudioLayerById(layer.id));
      topRow.append(badge, name, addBtn, delBtn);

      const actRow = document.createElement("div");
      actRow.className = "track-header-actions";
      const mBtn = document.createElement("button");
      mBtn.className = "btn-trk" + (layer.muted ? " is-muted" : "");
      mBtn.type = "button";
      mBtn.textContent = "M";
      mBtn.title = "Mute " + trackLabel;
      mBtn.addEventListener("click", () => toggleLayerFlag(layer.id, "muted", !layer.muted));
      const sBtn = document.createElement("button");
      sBtn.className = "btn-trk" + (layer.solo ? " is-solo" : "");
      sBtn.type = "button";
      sBtn.textContent = "S";
      sBtn.title = "Solo " + trackLabel;
      sBtn.addEventListener("click", () => toggleLayerFlag(layer.id, "solo", !layer.solo));
      const gBtn = document.createElement("button");
      gBtn.className = "btn-trk btn-trk-wide" + (gainActive ? " is-active" : "");
      gBtn.type = "button";
      gBtn.textContent = "Gain";
      gBtn.title = "Audio Gain for " + trackLabel;
      gBtn.addEventListener("click", () => openAudioGainModal(layer.id));
      const fxBtn = document.createElement("button");
      fxBtn.className = "btn-trk btn-trk-wide" + (fxActive ? " is-active" : "");
      fxBtn.type = "button";
      fxBtn.textContent = fxActive ? "FX•" : "FX";
      fxBtn.title = "Audio Mastering for " + trackLabel + (fxActive && window.CutKingMastering ? " (" + window.CutKingMastering.getMasteringLabel(layer.mastering) + ")" : "");
      fxBtn.addEventListener("click", () => openMasteringForLayer(layer.id));
      actRow.append(mBtn, sBtn, gBtn, fxBtn);

      hdr.append(topRow, actRow);
      headersEl.appendChild(hdr);

      // Right lane
      const lane = document.createElement("div");
      lane.className = "extra-lane" + (layer.muted ? " is-muted" : "") + (isSel ? " is-selected" : "");
      lane.dataset.layerId = layer.id;

      const clips = Array.isArray(layer.clips) ? layer.clips : [];
      if (!clips.length) {
        const emptyBtn = document.createElement("button");
        emptyBtn.className = "extra-lane-empty-btn";
        emptyBtn.type = "button";
        emptyBtn.textContent = "+ Add music / sound track to " + trackLabel + " (stays uncut when A1 is edited)";
        emptyBtn.addEventListener("click", () => pickAndAddAudioClip(layer.id));
        lane.appendChild(emptyBtn);
      } else {
        clips.forEach(clip => {
          ensureClipPeaks(clip.id);
          const start = Number(clip.start_sec) || 0;
          const trimIn = Math.max(0, Number(clip.trim_in_sec) || 0);
          const durFull = Math.max(0.05, Number(clip.duration_sec) || 1);
          const trimOut = Number(clip.trim_out_sec) > trimIn ? Number(clip.trim_out_sec) : durFull;
          const effDur = Math.max(0.05, trimOut - trimIn);
          const leftPct = ((start - viewStart) / viewSpan) * 100;
          const widthPct = (effDur / viewSpan) * 100;

          const blk = document.createElement("div");
          blk.className = "audio-clip-block";
          blk.dataset.layerId = layer.id;
          blk.dataset.clipId = clip.id;
          blk.style.borderColor = layer.color || "#0D9488";
          blk.style.background = (layer.color || "#0D9488") + "28";
          blk.style.left = leftPct.toFixed(3) + "%";
          blk.style.width = Math.max(0.8, widthPct).toFixed(3) + "%";
          blk.title = clip.name + " · Starts " + start.toFixed(2) + "s · Duration " + effDur.toFixed(2) + "s (drag to move, drag edges to trim)";

          const cvs = document.createElement("canvas");
          cvs.className = "audio-clip-canvas";
          blk.appendChild(cvs);

          const lbl = document.createElement("div");
          lbl.className = "audio-clip-label";
          const txt = document.createElement("span");
          txt.textContent = clip.name + " · " + start.toFixed(1) + "s";
          const rm = document.createElement("button");
          rm.className = "audio-clip-del";
          rm.type = "button";
          rm.textContent = "✕";
          rm.title = "Remove clip";
          rm.addEventListener("pointerdown", evt => evt.stopPropagation());
          rm.addEventListener("click", async evt => {
            evt.stopPropagation();
            try {
              const proj = await api("/api/audio-layers/" + encodeURIComponent(layer.id) + "/clips/" + encodeURIComponent(clip.id), { method: "DELETE" });
              applyProject(proj, { skipSettingsUI: true });
              showToast("Removed clip");
            } catch (err) {
              showToast(err.message, true);
            }
          });
          lbl.append(txt, rm);
          blk.appendChild(lbl);

          const hL = document.createElement("div");
          hL.className = "clip-trim-handle clip-trim-left";
          const hR = document.createElement("div");
          hR.className = "clip-trim-handle clip-trim-right";
          blk.append(hL, hR);

          // Drag-to-move and edge-trim handler
          blk.addEventListener("pointerdown", evt => {
            if (evt.button !== 0 || evt.target.classList.contains("audio-clip-del")) return;
            evt.stopPropagation();
            state.selectedLayerId = layer.id;
            const mode = evt.target.classList.contains("clip-trim-left")
              ? "trim-left"
              : (evt.target.classList.contains("clip-trim-right") ? "trim-right" : "move");
            const laneRect = lane.getBoundingClientRect();
            const startX = evt.clientX;
            const origStart = start;
            const origIn = trimIn;
            const origOut = trimOut;
            let curStart = origStart;
            let curIn = origIn;
            let curOut = origOut;
            blk.classList.add("is-dragging");
            blk.setPointerCapture(evt.pointerId);

            const onMove = me => {
              const dx = me.clientX - startX;
              const dt = (dx / Math.max(1, laneRect.width)) * viewSpan;
              if (mode === "move") {
                curStart = Math.max(0, origStart + dt);
                if (isSnapEnabled()) curStart = snapTimeIfEnabled(curStart);
                blk.style.left = (((curStart - viewStart) / viewSpan) * 100).toFixed(3) + "%";
                txt.textContent = clip.name + " · " + curStart.toFixed(1) + "s";
              } else if (mode === "trim-left") {
                const delta = Math.max(-origIn, Math.min(origOut - origIn - 0.1, dt));
                curIn = origIn + delta;
                curStart = Math.max(0, origStart + delta);
                const newDur = Math.max(0.1, origOut - curIn);
                blk.style.left = (((curStart - viewStart) / viewSpan) * 100).toFixed(3) + "%";
                blk.style.width = Math.max(0.8, (newDur / viewSpan) * 100).toFixed(3) + "%";
              } else {
                curOut = Math.max(origIn + 0.1, Math.min(durFull, origOut + dt));
                const newDur = Math.max(0.1, curOut - origIn);
                blk.style.width = Math.max(0.8, (newDur / viewSpan) * 100).toFixed(3) + "%";
              }
            };
            const onUp = async ue => {
              blk.classList.remove("is-dragging");
              blk.removeEventListener("pointermove", onMove);
              blk.removeEventListener("pointerup", onUp);
              blk.removeEventListener("pointercancel", onUp);
              try { blk.releasePointerCapture(ue.pointerId); } catch (_) {}
              const changed =
                Math.abs(curStart - origStart) > 0.005 ||
                Math.abs(curIn - origIn) > 0.005 ||
                Math.abs(curOut - origOut) > 0.005;
              if (changed) {
                try {
                  const proj = await api(
                    "/api/audio-layers/" + encodeURIComponent(layer.id) + "/clips/" + encodeURIComponent(clip.id),
                    {
                      method: "PATCH",
                      body: {
                        start_sec: Number(curStart.toFixed(3)),
                        trim_in_sec: Number(curIn.toFixed(3)),
                        trim_out_sec: Number(curOut.toFixed(3))
                      }
                    }
                  );
                  applyProject(proj, { skipSettingsUI: true });
                } catch (err) {
                  showToast(err.message, true);
                  renderMultiTrackUI();
                }
              }
            };
            blk.addEventListener("pointermove", onMove);
            blk.addEventListener("pointerup", onUp);
            blk.addEventListener("pointercancel", onUp);
          });

          lane.appendChild(blk);
        });
      }

      const ph = document.createElement("div");
      ph.className = "extra-lane-playhead";
      lane.appendChild(ph);
      lanesEl.appendChild(lane);
    });

    requestAnimationFrame(() => {
      drawExtraTrackWaveforms();
      updateExtraLanesPlayhead();
    });
  }

  // ---------------- Transcription & Model Pre-Download ----------------
  async function startTranscription() {
    if (!state.project) return;
    closeTopPopovers();
    const model = getActiveModelName();
    const lang = $("whisper-lang").value || null;
    const useGpu = $("chk-whisper-gpu").checked;
    const gpuReady = Boolean(state.gpuStatus && state.gpuStatus.cuda_available && useGpu);
    try {
      const res = await api("/api/transcribe", {
        method: "POST",
        body: { model, language: lang, use_gpu: useGpu }
      });
      state.activeTranscribeJob = res.job_id;
      syncBeesJobState();
      syncOnboardingGuides();
      showCenterLoader({
        title: "Transcribing locally with " + model + "…",
        model,
        gpuLabel: gpuReady ? "CUDA GPU" : "CPU mode",
        gpuReady,
        pct: 2,
        message: gpuReady ? "Starting on GPU…" : "Starting on CPU…"
      });
      $("job-banner").hidden = true;
      pollTranscribeJob(res.job_id);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function pollTranscribeJob(jobId) {
    while (state.activeTranscribeJob === jobId) {
      await new Promise(r => setTimeout(r, 420));
      try {
        const job = await api("/api/jobs/" + encodeURIComponent(jobId));
        const pct = Math.round(job.progress || 0);
        const msg = job.message || job.status;
        updateCenterLoader(pct, msg);

        if (job.status === "done") {
          state.activeTranscribeJob = null;
          syncBeesJobState();
          const proj = await api("/api/project");
          hideCenterLoader();
          applyProject(proj);
          if (job.result && job.result.fallback_notice) {
            showToast(job.result.fallback_notice, true);
          } else {
            showToast(job.message || "Transcription complete");
          }
          return;
        }
        if (job.status === "error" || job.status === "cancelled") {
          state.activeTranscribeJob = null;
          syncBeesJobState();
          hideCenterLoader();
          syncOnboardingGuides();
          showToast(job.error || job.message || "Transcription stopped", job.status === "error");
          return;
        }
      } catch (_) {
        state.activeTranscribeJob = null;
        syncBeesJobState();
        hideCenterLoader();
        syncOnboardingGuides();
        return;
      }
    }
  }

  async function startModelDownload(modelName) {
    if (state.activeDownloadJob) {
      showToast("Another model download is already running");
      return;
    }
    try {
      const res = await api("/api/models/download", {
        method: "POST",
        body: { model: modelName }
      });
      state.activeDownloadJob = res.job_id;
      state.downloadingModelName = modelName;
      syncBeesJobState();
      syncOnboardingGuides();
      renderModelDownloadList();

      if (!hasTranscriptWords()) {
        showCenterLoader({
          title: "Downloading offline model " + modelName + "…",
          model: modelName,
          gpuLabel: "Offline cache",
          gpuReady: false,
          pct: 5,
          message: "Preparing offline model…"
        });
        $("job-banner").hidden = true;
      } else {
        $("job-banner").hidden = false;
        $("job-banner-title").textContent = "Downloading " + modelName + "…";
        $("job-banner-fill").style.width = "5%";
        $("job-banner-msg").textContent = "Preparing offline model…";
        $("job-banner-pct").textContent = "5%";
      }
      pollModelDownloadJob(res.job_id, modelName);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function pollModelDownloadJob(jobId, modelName) {
    while (state.activeDownloadJob === jobId) {
      await new Promise(r => setTimeout(r, 450));
      try {
        const job = await api("/api/jobs/" + encodeURIComponent(jobId));
        const pct = Math.round(job.progress || 0);
        const msg = job.message || job.status;
        updateCenterLoader(pct, msg);
        $("job-banner-fill").style.width = pct + "%";
        $("job-banner-pct").textContent = pct + "%";
        $("job-banner-msg").textContent = msg;

        if (job.status === "done") {
          state.activeDownloadJob = null;
          state.downloadingModelName = null;
          syncBeesJobState();
          let nextDefault = state.defaultModel;
          if (job.result && Array.isArray(job.result.models)) {
            state.models = job.result.models;
            if (job.result.default_model) {
              nextDefault = job.result.default_model;
              state.defaultModel = nextDefault;
            }
          } else {
            const h = await api("/api/health");
            state.models = h.models || state.models;
            if (h.default_model) {
              nextDefault = h.default_model;
              state.defaultModel = nextDefault;
            }
          }
          populateWhisperModels(state.models, nextDefault);
          if (!state.activeTranscribeJob) hideCenterLoader();
          setTimeout(() => {
            if (!state.activeTranscribeJob && !state.activeDownloadJob) $("job-banner").hidden = true;
          }, 900);
          syncOnboardingGuides();
          showToast(modelName + " ready for offline use!");
          return;
        }
        if (job.status === "error" || job.status === "cancelled") {
          state.activeDownloadJob = null;
          state.downloadingModelName = null;
          syncBeesJobState();
          if (!state.activeTranscribeJob) hideCenterLoader();
          renderModelDownloadList();
          if (!state.activeTranscribeJob) $("job-banner").hidden = true;
          syncOnboardingGuides();
          showToast(job.error || job.message || "Download stopped", job.status === "error");
          return;
        }
      } catch (_) {
        state.activeDownloadJob = null;
        state.downloadingModelName = null;
        syncBeesJobState();
        if (!state.activeTranscribeJob) hideCenterLoader();
        renderModelDownloadList();
        if (!state.activeTranscribeJob) $("job-banner").hidden = true;
        syncOnboardingGuides();
        return;
      }
    }
  }

  function renderModelDownloadList() {
    const listEl = $("model-download-list");
    if (!listEl) return;
    listEl.innerHTML = "";
    const models = state.models || [];
    models.forEach(m => {
      const row = document.createElement("div");
      row.className = "model-dl-row";

      const meta = document.createElement("div");
      meta.className = "model-dl-meta";
      const sizeText = m.size_mb >= 1000 ? (m.size_mb / 1000).toFixed(1) + " GB" : m.size_mb + " MB";
      meta.innerHTML = "<strong>" + escapeHtml(m.name) + "</strong><span>~" + escapeHtml(sizeText) + (m.multilingual ? " · multilingual" : " · English") + "</span>";
      row.appendChild(meta);

      if (m.cached) {
        const badge = document.createElement("span");
        badge.className = "model-ready-badge";
        badge.textContent = "Ready ✓";
        row.appendChild(badge);
      } else if (state.downloadingModelName === m.name) {
        const busy = document.createElement("span");
        busy.className = "mini-badge";
        busy.textContent = "Downloading…";
        row.appendChild(busy);
      } else {
        const btn = document.createElement("button");
        btn.className = "btn btn-xs btn-primary";
        btn.type = "button";
        btn.textContent = "Download";
        btn.addEventListener("click", () => startModelDownload(m.name));
        row.appendChild(btn);
      }

      listEl.appendChild(row);
    });
  }

  function populateWhisperModels(models, preferredDefault) {
    const sel = $("whisper-model");
    const prevVal = sel.value || "";
    sel.innerHTML = "";
    const list = (models && models.length) ? models : [
      { name: "tiny.en", size_mb: 75, cached: false },
      { name: "base.en", size_mb: 145, cached: false },
      { name: "small.en", size_mb: 465, cached: false },
      { name: "large-v3-turbo", size_mb: 1600, cached: false, multilingual: true }
    ];
    state.models = list;
    list.forEach(m => {
      const opt = document.createElement("option");
      opt.value = m.name;
      opt.textContent = m.name + " (~" + m.size_mb + " MB)" + (m.cached ? " · Ready ✓" : "");
      sel.appendChild(opt);
    });
    const wanted = preferredDefault || state.defaultModel || prevVal || "base.en";
    if (list.some(m => m.name === wanted)) {
      sel.value = wanted;
    } else if (prevVal && list.some(m => m.name === prevVal)) {
      sel.value = prevVal;
    } else if (list.some(m => m.name === "base.en")) {
      sel.value = "base.en";
    } else {
      sel.value = list[0].name;
    }
    syncWhisperModelLabels(sel.value);
    renderModelDownloadList();
  }

  // ---------------- Export Modal + Celebration ----------------
  function getSelectedExportFmt() {
    if (state.exportTab === "video") return $("exp-video-fmt").value;
    if (state.exportTab === "audio") return $("exp-audio-fmt").value;
    return $("exp-tr-fmt").value;
  }

  function refreshExportDefaultPath() {
    const p = state.project;
    if (!p || !p.source_path) return;
    const fmt = getSelectedExportFmt();
    const base = p.source_path.replace(/\.[^.\\/]+$/, "");
    $("exp-output-path").value = base + ".cutking." + fmt;
  }

  function openCudaLicenseModal() {
    closeTopPopovers();
    const lic = (state.gpuStatus && state.gpuStatus.license) || {};
    $("cuda-lic-pkg").textContent = (lic.package || "nvidia-cublas-cu12") + "==" + (lic.version || "12.9.2.10");
    $("cuda-lic-size").textContent = "~" + Number(lic.size_mb || 528) + " MB";
    $("cuda-lic-name").textContent = lic.license_name || "NVIDIA CUDA Toolkit EULA";
    $("cuda-lic-sha").textContent = lic.sha256 || "—";
    if (lic.license_url) $("cuda-lic-link").href = lic.license_url;
    $("chk-accept-nvidia-eula").checked = false;
    $("btn-cuda-lic-accept").disabled = true;
    $("cuda-license-modal-backdrop").hidden = false;
  }

  function closeCudaLicenseModal() {
    $("cuda-license-modal-backdrop").hidden = true;
  }

  async function startCudaDownload() {
    if (!$("chk-accept-nvidia-eula").checked) {
      showToast("Please accept NVIDIA's licence agreement first.", true);
      return;
    }
    if (state.activeDownloadJob) {
      showToast("Another download is already running.");
      return;
    }
    closeCudaLicenseModal();
    try {
      const res = await api("/api/gpu/download-cuda", {
        method: "POST",
        body: { accepted_license: true }
      });
      if (res.already_ready) {
        if (res.gpu) state.gpuStatus = res.gpu;
        updateGpuUI();
        showToast("NVIDIA CUDA acceleration is already ready!");
        return;
      }
      state.activeDownloadJob = res.job_id;
      syncBeesJobState();
      showCenterLoader({
        title: "Downloading NVIDIA CUDA Pack…",
        model: "nvidia-cublas-cu12",
        gpuLabel: "SHA-256 verified",
        gpuReady: true,
        pct: 2,
        message: "Connecting to official PyPI mirror…"
      });
      $("job-banner").hidden = true;
      pollCudaDownloadJob(res.job_id);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function pollCudaDownloadJob(jobId) {
    while (state.activeDownloadJob === jobId) {
      await new Promise(r => setTimeout(r, 450));
      try {
        const job = await api("/api/jobs/" + encodeURIComponent(jobId));
        const pct = Math.round(job.progress || 0);
        const msg = job.message || job.status;
        updateCenterLoader(pct, msg);

        if (job.status === "done") {
          state.activeDownloadJob = null;
          syncBeesJobState();
          if (job.result && job.result.gpu) {
            state.gpuStatus = job.result.gpu;
          } else {
            const gs = await api("/api/gpu/status");
            if (gs && gs.gpu) state.gpuStatus = gs.gpu;
          }
          if (!state.activeTranscribeJob) hideCenterLoader();
          updateGpuUI();
          showToast("NVIDIA GPU acceleration pack installed and ready!");
          return;
        }
        if (job.status === "error" || job.status === "cancelled") {
          state.activeDownloadJob = null;
          syncBeesJobState();
          if (!state.activeTranscribeJob) hideCenterLoader();
          updateGpuUI();
          showToast(job.error || job.message || "CUDA download stopped", job.status === "error");
          return;
        }
      } catch (_) {
        state.activeDownloadJob = null;
        syncBeesJobState();
        if (!state.activeTranscribeJob) hideCenterLoader();
        return;
      }
    }
  }

  async function handleRemoveCudaPack() {
    try {
      const res = await api("/api/gpu/remove-cuda", { method: "POST" });
      if (res && res.gpu) state.gpuStatus = res.gpu;
      updateGpuUI();
      showToast("Downloaded NVIDIA GPU pack removed. Switched to CPU mode.");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function showExportCongrats(outputPath, encoderUsed) {
    const msg = encoderUsed
      ? ("Saved cleanly with " + encoderUsed + ". Your original file is untouched.")
      : "Your edited media is ready and your original file is untouched.";
    $("exp-congrats-sub").textContent = msg;
    $("exp-congrats-banner").hidden = false;

    $("congrats-toast-sub").textContent = outputPath
      ? outputPath.split(/[\\/]/).pop()
      : "Your edited media is saved cleanly.";
    $("btn-congrats-reveal").hidden = !outputPath;
    $("congrats-toast").hidden = false;
  }

  function openExportModal() {
    if (!state.project) return;
    closeTopPopovers();
    hideWordPopover();
    updateMetrics();
    updateGpuUI();
    $("exp-progress-wrap").hidden = true;
    $("exp-congrats-banner").hidden = true;
    $("btn-exp-reveal").hidden = true;
    $("btn-exp-cancel-job").hidden = true;
    $("btn-exp-download").hidden = true;
    $("btn-exp-start").disabled = false;
    state.lastExportOutputPath = null;
    state.lastTranscriptResult = null;
    refreshExportDefaultPath();
    $("export-modal-backdrop").hidden = false;
  }

  function closeExportModal() {
    $("export-modal-backdrop").hidden = true;
  }

  function setExportTab(tab) {
    state.exportTab = tab;
    document.querySelectorAll(".export-tab").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.tab === tab);
    });
    $("exp-panel-video").hidden = tab !== "video";
    $("exp-panel-audio").hidden = tab !== "audio";
    $("exp-panel-transcript").hidden = tab !== "transcript";
    $("btn-exp-reveal").hidden = true;
    $("btn-exp-download").hidden = true;
    $("exp-progress-wrap").hidden = true;
    $("exp-congrats-banner").hidden = true;
    refreshExportDefaultPath();
  }

  async function startExport() {
    if (!state.project) return;
    const fmt = getSelectedExportFmt();
    const outPath = $("exp-output-path").value.trim() || null;
    const resolution = state.exportTab === "video" ? $("exp-video-res").value : "original";
    const fadeMs = Number($("sl-fade-ms").value);
    const s = state.project.settings || {};
    const useGpu = $("chk-exp-gpu").checked;

    $("btn-exp-reveal").hidden = true;
    $("btn-exp-download").hidden = true;
    $("exp-congrats-banner").hidden = true;

    try {
      if (state.exportTab === "transcript") {
        const res = await api("/api/export", {
          method: "POST",
          body: { fmt, output_path: outPath || null }
        });
        if (res.output_path) {
          state.lastExportOutputPath = res.output_path;
          $("btn-exp-reveal").hidden = false;
          showExportCongrats(res.output_path, "transcript");
        } else if (res.content !== undefined) {
          state.lastTranscriptResult = res;
          triggerBrowserDownload(res.filename, res.content);
          $("btn-exp-download").hidden = false;
          showExportCongrats(null, "transcript");
        }
        return;
      }

      const res = await api("/api/export", {
        method: "POST",
        body: {
          fmt,
          resolution,
          fade_ms: fadeMs,
          output_path: outPath,
          use_gpu: useGpu,
          audio_norm_mode: s.audio_norm_mode || "off",
          audio_norm_target_db: Number(s.audio_norm_target_db || 0.0)
        }
      });
      state.activeExportJob = res.job_id;
      syncBeesJobState();
      $("exp-progress-wrap").hidden = false;
      $("exp-progress-fill").style.width = "2%";
      $("exp-progress-pct").textContent = "2%";
      $("exp-progress-msg").textContent = "Exporting " + fmt.toUpperCase() + "…";
      $("btn-exp-start").disabled = true;
      $("btn-exp-cancel-job").hidden = false;
      pollExportJob(res.job_id);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function triggerBrowserDownload(filename, content) {
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function pollExportJob(jobId) {
    while (state.activeExportJob === jobId) {
      await new Promise(r => setTimeout(r, 380));
      try {
        const job = await api("/api/jobs/" + encodeURIComponent(jobId));
        const pct = Math.round(job.progress || 0);
        $("exp-progress-fill").style.width = pct + "%";
        $("exp-progress-pct").textContent = pct + "%";
        $("exp-progress-msg").textContent = job.message || job.status;

        if (job.status === "done") {
          state.activeExportJob = null;
          syncBeesJobState();
          $("btn-exp-start").disabled = false;
          $("btn-exp-cancel-job").hidden = true;
          const outPath = (job.result && job.result.output_path) || null;
          const enc = (job.result && job.result.encoder_used) || null;
          state.lastExportOutputPath = outPath;
          if (outPath) {
            $("btn-exp-reveal").hidden = false;
          }
          showExportCongrats(outPath, enc);
          if (job.result && job.result.fallback_notice) {
            showToast(job.result.fallback_notice, true);
          }
          return;
        }
        if (job.status === "error" || job.status === "cancelled") {
          state.activeExportJob = null;
          syncBeesJobState();
          $("btn-exp-start").disabled = false;
          $("btn-exp-cancel-job").hidden = true;
          showToast(job.error || job.message || "Export stopped", job.status === "error");
          return;
        }
      } catch (_) {
        state.activeExportJob = null;
        syncBeesJobState();
        $("btn-exp-start").disabled = false;
        $("btn-exp-cancel-job").hidden = true;
        return;
      }
    }
  }

  // ---------------- Dedicated View Popup (10 Themes + Line Colouring) ----------------
  function buildViewPopover() {
    const grid = $("theme-grid");
    grid.innerHTML = "";
    window.CutKingThemes.THEMES.forEach(t => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "theme-swatch";
      btn.dataset.themeId = t.id;
      btn.innerHTML = `
        <span class="swatch-chip" style="background:${t.swatch};border-color:${t.swatchBorder}">
          <i style="background:${t.swatchAccent}"></i>
        </span>
        <span class="swatch-info">
          <strong>${escapeHtml(t.name)}</strong>
          <span>${escapeHtml(t.tag)}</span>
        </span>
      `;
      btn.addEventListener("click", () => {
        window.CutKingThemes.updatePrefs({ theme: t.id });
      });
      grid.appendChild(btn);
    });
  }

  function syncThemeControls(prefs) {
    document.querySelectorAll(".theme-swatch").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.themeId === prefs.theme);
    });
    const fsz = Math.round(Number(prefs.font_size || 16));
    $("sl-tr-font-size").value = String(fsz);
    $("val-tr-font-size").textContent = fsz + "px";

    document.querySelectorAll("#seg-col-width .seg-btn").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.cw === (prefs.col_width || "comfort"));
    });
    document.querySelectorAll("#seg-line-height .seg-btn").forEach(btn => {
      btn.classList.toggle("active", Math.abs(Number(btn.dataset.lh) - Number(prefs.line_height)) < 0.05);
    });
    document.querySelectorAll("#seg-para-spacing .seg-btn").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.ps === prefs.para_spacing);
    });
    document.querySelectorAll("#seg-font-family .seg-btn").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.ff === prefs.font_family);
    });
    document.querySelectorAll("#seg-line-colors .seg-btn").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.lc === (prefs.line_colors || "off"));
    });
    document.querySelectorAll("#seg-wave-color .seg-btn").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.wc === (prefs.wave_rainbow ? "rainbow" : "theme"));
    });
    $("chk-break-6-lines").checked = prefs.break_every_6_lines !== false;
    $("chk-open-spacing").checked = Boolean(prefs.open_spacing);
    $("chk-bees-enabled").checked = prefs.bees_enabled !== false;

    const snapOn = prefs.snap_to_frames !== false;
    const snapBtn = $("btn-snap-frames");
    if (snapBtn) {
      snapBtn.classList.toggle("active", snapOn);
      snapBtn.setAttribute("aria-pressed", snapOn ? "true" : "false");
    }
    if (waveform) {
      waveform.setRainbow(Boolean(prefs.wave_rainbow));
      waveform.setSnapToFrames(snapOn);
    }

    if (bees) bees.setEnabled(prefs.bees_enabled !== false);

    // Cut display toggles
    const tr = $("transcript-content");
    const dim = prefs.dim_cuts !== false;
    const collapse = Boolean(prefs.collapse_cuts);
    tr.classList.toggle("dim-cuts", dim && !collapse);
    tr.classList.toggle("collapse-cuts", collapse);
    $("btn-dim-cuts").classList.toggle("active", dim && !collapse);
    $("btn-collapse-cuts").classList.toggle("active", collapse);
    $("btn-follow").classList.toggle("active", Boolean(prefs.follow_playhead));

    refreshVisualLayout(false);
  }

  function toggleTopPopover(popoverId, anchorBtn) {
    const target = $(popoverId);
    const wasHidden = target.hidden;
    closeTopPopovers();
    if (wasHidden) {
      target.hidden = false;
      const rect = anchorBtn.getBoundingClientRect();
      const popWidth = target.offsetWidth || 356;
      const left = Math.max(12, Math.min(window.innerWidth - popWidth - 12, rect.right - popWidth));
      target.style.left = Math.round(left) + "px";
      target.style.top = Math.round(rect.bottom + 6) + "px";
    }
  }

  function closeTopPopovers() {
    $("whisper-popover").hidden = true;
    $("view-popover").hidden = true;
  }

  function cancelSmoothScroll() {
    if (state.smoothScrollRaf) {
      cancelAnimationFrame(state.smoothScrollRaf);
      state.smoothScrollRaf = null;
    }
  }

  function smoothScrollTranscriptTo(targetTop, durationMs = 500) {
    const scroller = $("transcript-scroll");
    if (!scroller) return;
    cancelSmoothScroll();
    const maxScroll = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
    const dest = Math.max(0, Math.min(maxScroll, targetTop));
    const start = scroller.scrollTop;
    const dist = dest - start;
    if (Math.abs(dist) < 1) {
      scroller.scrollTop = dest;
      return;
    }
    const startTs = performance.now();
    const dur = Math.max(80, Number(durationMs) || 500);
    const step = now => {
      const elapsed = now - startTs;
      const t = Math.min(1, elapsed / dur);
      const eased = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      scroller.scrollTop = start + dist * eased;
      if (t < 1) {
        state.smoothScrollRaf = requestAnimationFrame(step);
      } else {
        state.smoothScrollRaf = null;
      }
    };
    state.smoothScrollRaf = requestAnimationFrame(step);
  }

  function findClosestWordAtTime(timeSec) {
    const active = findActiveWord(timeSec);
    if (active) return active;
    const p = state.project;
    if (!p || !p.words || !p.words.length) return null;
    let best = p.words[0];
    let bestDist = Infinity;
    for (let i = 0; i < p.words.length; i++) {
      const w = p.words[i];
      const mid = 0.5 * (w.start + w.end);
      const d = Math.abs(timeSec - mid);
      if (d < bestDist) {
        bestDist = d;
        best = w;
      }
    }
    return best;
  }

  function updateProfanityStatusUI(stats) {
    const el = $("profanity-filter-status");
    const clr = $("btn-clear-custom-profanity");
    if (!stats || !el) return;
    const bCount = Number(stats.builtin_count || 0);
    const cCount = Number(stats.custom_count || 0);
    el.textContent = cCount > 0
      ? ("Hidden filter active • +" + cCount + " custom")
      : (bCount > 0 ? "Hidden filter active" : "Filter unavailable");
    if (clr) clr.hidden = cCount <= 0;
  }

  async function refreshProfanityStatus() {
    try {
      const stats = await api("/api/profanity/status");
      updateProfanityStatusUI(stats);
    } catch (_) {}
  }

  async function handleAddCustomProfanity() {
    const inp = $("inp-add-profanity");
    const msg = $("profanity-add-msg");
    if (!inp) return;
    const raw = inp.value.trim();
    if (!raw) return;
    try {
      const res = await api("/api/profanity/add", {
        method: "POST",
        body: { words: raw }
      });
      inp.value = "";
      updateProfanityStatusUI(res);
      const parts = [];
      if (res.added > 0) parts.push("Added " + res.added + " new term(s)");
      if (res.duplicates > 0) parts.push(res.duplicates + " already in hidden list");
      if (res.invalid > 0) parts.push(res.invalid + " skipped (invalid)");
      if (msg) {
        msg.textContent = parts.join(" • ") || "No changes made.";
        msg.classList.toggle("is-warn", res.added === 0);
        msg.hidden = false;
      }
      showToast(res.added > 0 ? ("Added " + res.added + " term(s) to hidden filter") : "Already in hidden filter");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function handleClearCustomProfanity() {
    try {
      const res = await api("/api/profanity/clear-custom", { method: "POST" });
      updateProfanityStatusUI(res);
      const msg = $("profanity-add-msg");
      if (msg) {
        msg.textContent = "Custom terms cleared (built-in filter remains active).";
        msg.classList.remove("is-warn");
        msg.hidden = false;
      }
      showToast("Custom profanity entries cleared");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function beepSelectedWords() {
    if (!state.project || !state.selectedWordIds.size) return;
    try {
      const proj = await api("/api/edit/beep-words", {
        method: "POST",
        body: { word_ids: Array.from(state.selectedWordIds) }
      });
      hideWordPopover();
      applyProject(proj);
      showToast("Added censor beep");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function jumpToTranscriptAtTime(t, preferredWordId) {
    if (!state.project) return;
    if (player && state.isPlaying) player.pause();
    player.seek(t, { play: false });
    let targetWord = null;
    if (preferredWordId !== null && preferredWordId !== undefined) {
      targetWord = (state.project.words || []).find(w => Number(w.id) === Number(preferredWordId)) || null;
    }
    if (!targetWord) {
      targetWord = findClosestWordAtTime(t);
    }
    if (!targetWord) return;
    const el = state.wordSpanMap.get(Number(targetWord.id));
    if (!el) return;

    const scroller = $("transcript-scroll");
    const sRect = scroller.getBoundingClientRect();
    const eRect = el.getBoundingClientRect();
    const targetTop = scroller.scrollTop + (eRect.top - sRect.top) - sRect.height * 0.35;
    smoothScrollTranscriptTo(targetTop, 500);

    // Subtle visual flash highlight without layout shift
    document.querySelectorAll(".w.is-jump-flash").forEach(n => n.classList.remove("is-jump-flash"));
    el.classList.add("is-jump-flash");
    if (state.jumpFlashTimer) clearTimeout(state.jumpFlashTimer);
    state.jumpFlashTimer = setTimeout(() => {
      el.classList.remove("is-jump-flash");
    }, 1100);
    const toastText = targetWord.beeped ? "Jumped to beeped word" : ("Jumped to “" + targetWord.text + "”");
    showToast(toastText);
  }

  // ---------------- Playhead Tracking ----------------
  function findActiveWord(timeSec) {
    const p = state.project;
    if (!p || !p.words || !p.words.length) return null;
    const words = p.words;
    let lo = 0;
    let hi = words.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const w = words[mid];
      if (timeSec < w.start) {
        hi = mid - 1;
      } else if (timeSec > w.end) {
        lo = mid + 1;
      } else {
        return w;
      }
    }
    return null;
  }

  function handlePlayerTime(t) {
    state.playheadTime = t;
    $("playhead-clock").textContent = formatClockDisplay(t);
    waveform.setCurrentTime(t);
    updateExtraLanesPlayhead();
    updateSelectionButtons();

    const active = findActiveWord(t);
    const newId = active ? Number(active.id) : null;
    if (newId !== state.playheadWordId) {
      if (state.playheadWordId !== null) {
        const oldEl = state.wordSpanMap.get(state.playheadWordId);
        if (oldEl) oldEl.classList.remove("is-playhead");
      }
      state.playheadWordId = newId;
      if (newId !== null) {
        const newEl = state.wordSpanMap.get(newId);
        if (newEl) {
          newEl.classList.add("is-playhead");
          if (state.isPlaying && window.CutKingThemes.getPrefs().follow_playhead) {
            const scroller = $("transcript-scroll");
            const sRect = scroller.getBoundingClientRect();
            const eRect = newEl.getBoundingClientRect();
            if (eRect.top < sRect.top + 36 || eRect.bottom > sRect.bottom - 56) {
              scroller.scrollTop += (eRect.top - sRect.top) - sRect.height * 0.35;
            }
          }
        }
      }
      syncActiveWordStatus(active);
    }
  }

  // ---------------- Cut Navigation, Frame Step & Mark In/Out ----------------
  function jumpToCut(dir) {
    if (!state.project) return;
    const cuts = getActiveCutIntervals(state.project);
    if (!cuts.length) return;
    const t = state.playheadTime;
    if (dir > 0) {
      const next = cuts.find(c => c.start > t + 0.08) || cuts[0];
      player.seek(next.start, { play: false });
    } else {
      const prevs = cuts.filter(c => c.start < t - 0.15);
      const prev = prevs.length ? prevs[prevs.length - 1] : cuts[cuts.length - 1];
      player.seek(prev.start, { play: false });
    }
  }

  function stepFrames(delta) {
    if (!state.project) return;
    const fps = getProjectFps();
    const cur = player.getCurrentTime();
    const dur = player.getDuration() || (state.project.media && Number(state.project.media.duration)) || 0;
    const curFrame = Math.round(cur * fps);
    let target = (curFrame + delta) / fps;
    target = Math.max(0, dur > 0 ? Math.min(dur, target) : target);
    state.preferTimecodeClock = true;
    player.seek(Number(target.toFixed(4)), { play: false });
  }

  function syncMarkButtons() {
    const btnIn = $("btn-mark-in");
    const btnOut = $("btn-mark-out");
    if (btnIn) btnIn.classList.toggle("has-mark", state.markIn !== null);
    if (btnOut) btnOut.classList.toggle("has-mark", state.markOut !== null);
  }

  function getAuthoritativePlayheadTime() {
    if (state.isPlaying && player) {
      return player.getCurrentTime();
    }
    if (waveform && Number.isFinite(waveform.currentTime)) {
      return waveform.currentTime;
    }
    if (Number.isFinite(state.playheadTime)) {
      return state.playheadTime;
    }
    return player ? player.getCurrentTime() : 0;
  }

  function handleMarkIn() {
    if (!state.project) return;
    if ($("btn-mark-in")) $("btn-mark-in").blur();
    const t = snapTimeIfEnabled(getAuthoritativePlayheadTime());
    state.markIn = t;
    if (state.markOut !== null && state.markOut <= t + 0.005) {
      state.markOut = null;
      waveform.setMarks(state.markIn, null);
      syncMarkButtons();
      showToast("Mark In { " + formatClockDisplay(t) + " — move playhead and press } (O) for Mark Out");
      return;
    }
    waveform.setMarks(state.markIn, state.markOut);
    syncMarkButtons();
    showToast(
      state.markOut !== null
        ? ("Range marked: " + formatClockDisplay(state.markIn) + " – " + formatClockDisplay(state.markOut))
        : ("Mark In { " + formatClockDisplay(t) + " — set Mark Out } (O)")
    );
  }

  function handleMarkOut() {
    if (!state.project) return;
    if ($("btn-mark-out")) $("btn-mark-out").blur();
    const t = snapTimeIfEnabled(getAuthoritativePlayheadTime());
    state.markOut = t;
    if (state.markIn !== null && state.markIn >= t - 0.005) {
      state.markIn = null;
      waveform.setMarks(null, state.markOut);
      syncMarkButtons();
      showToast("Mark Out } " + formatClockDisplay(t) + " — move playhead and press { (I) for Mark In");
      return;
    }
    waveform.setMarks(state.markIn, state.markOut);
    syncMarkButtons();
    showToast(
      state.markIn !== null
        ? ("Range marked: " + formatClockDisplay(state.markIn) + " – " + formatClockDisplay(state.markOut))
        : ("Mark Out } " + formatClockDisplay(t) + " — set Mark In { (I)")
    );
  }

  // ---------------- Event Wiring ----------------
  function bindUI() {
    // Top bar
    $("btn-open-video").addEventListener("click", openVideoDialog);
    $("btn-open-project").addEventListener("click", openProjectDialog);
    $("btn-save-project").addEventListener("click", saveProjectDialog);
    $("btn-undo").addEventListener("click", doUndo);
    $("btn-redo").addEventListener("click", doRedo);
    $("btn-whisper-pop").addEventListener("click", () => toggleTopPopover("whisper-popover", $("btn-whisper-pop")));
    $("btn-audio-gain").addEventListener("click", () => openAudioGainModal("main"));
    $("btn-view-pop").addEventListener("click", () => toggleTopPopover("view-popover", $("btn-view-pop")));
    $("btn-bees-toggle").addEventListener("click", () => {
      if (!bees) return;
      const active = bees.toggleManual();
      $("btn-bees-toggle").classList.toggle("active", active);
    });
    $("btn-export").addEventListener("click", openExportModal);
    $("btn-credits").addEventListener("click", () => {
      closeTopPopovers();
      $("credits-modal-backdrop").hidden = false;
    });

    // Transcript toolbar
    $("search-input").addEventListener("input", evt => runSearch(evt.target.value));
    $("search-input").addEventListener("keydown", evt => {
      if (evt.key === "Enter") {
        evt.preventDefault();
        stepSearch(evt.shiftKey ? -1 : 1);
      }
    });
    $("btn-search-prev").addEventListener("click", () => stepSearch(-1));
    $("btn-search-next").addEventListener("click", () => stepSearch(1));

    $("btn-follow").addEventListener("click", () => {
      const cur = window.CutKingThemes.getPrefs().follow_playhead;
      window.CutKingThemes.updatePrefs({ follow_playhead: !cur });
    });
    $("btn-dim-cuts").addEventListener("click", () => {
      window.CutKingThemes.updatePrefs({ dim_cuts: true, collapse_cuts: false });
    });
    $("btn-collapse-cuts").addEventListener("click", () => {
      const cur = window.CutKingThemes.getPrefs().collapse_cuts;
      window.CutKingThemes.updatePrefs({ collapse_cuts: !cur });
    });

    $("btn-proposals-toggle").addEventListener("click", () => {
      state.drawerOpen = !state.drawerOpen;
      renderProposalsUI();
    });
    $("btn-drawer-apply").addEventListener("click", () => applyProposals());
    $("btn-drawer-clear").addEventListener("click", clearProposals);

    // Floating word popover
    $("wp-play").addEventListener("click", () => {
      if (!state.popoverTarget) return;
      const t = state.popoverTarget.type === "word"
        ? (getSelectedWordsBounds() ? getSelectedWordsBounds().start : state.popoverTarget.word.start)
        : state.popoverTarget.sil.start;
      player.seek(t, { play: true });
    });
    $("wp-cut").addEventListener("click", () => {
      const src = state.popoverTarget && state.popoverTarget.type === "silence" ? "silence" : "word";
      cutSelected(src);
    });
    $("wp-beep").addEventListener("click", beepSelectedWords);
    $("wp-restore").addEventListener("click", () => {
      const src = state.popoverTarget && state.popoverTarget.type === "silence" ? "silence" : "word";
      restoreSelected(src);
    });
    $("wp-clear").addEventListener("click", clearSelection);
    $("wp-edit-btn").addEventListener("click", () => {
      const form = $("wp-edit-form");
      form.hidden = !form.hidden;
      if (!form.hidden) {
        $("wp-edit-input").focus();
        $("wp-edit-input").select();
      }
    });
    $("wp-edit-form").addEventListener("submit", evt => {
      evt.preventDefault();
      const val = $("wp-edit-input").value.trim();
      if (val) correctSelectedWord(val);
    });
    $("wp-accept-prop").addEventListener("click", () => {
      const cutId = $("wp-proposal-row").dataset.cutId;
      if (cutId) applyProposals([cutId]);
    });
    $("wp-dismiss-prop").addEventListener("click", () => {
      const cutId = $("wp-proposal-row").dataset.cutId;
      const next = $("wp-dismiss-prop").dataset.nextStatus || "dismissed";
      if (cutId) {
        setProposalStatus(cutId, next);
        hideWordPopover();
      }
    });

    // Right pane What-to-Cut & sliders
    $("chk-cut-silences").addEventListener("change", () => scheduleSettingsSave());
    $("chk-cut-fillers").addEventListener("change", () => scheduleSettingsSave());
    $("chk-cut-unnecessary").addEventListener("change", () => scheduleSettingsSave());
    $("chk-cut-profanity").addEventListener("change", () => scheduleSettingsSave());
    $("btn-prof-mode-beep").addEventListener("click", () => {
      $("btn-prof-mode-beep").classList.add("active");
      $("btn-prof-mode-cut").classList.remove("active");
      scheduleSettingsSave({ profanity_mode: "beep" });
    });
    $("btn-prof-mode-cut").addEventListener("click", () => {
      $("btn-prof-mode-cut").classList.add("active");
      $("btn-prof-mode-beep").classList.remove("active");
      scheduleSettingsSave({ profanity_mode: "cut" });
    });
    $("sel-beep-freq").addEventListener("change", evt => {
      const hz = evt.target.value !== "" ? Number(evt.target.value) : 1000;
      player.setBeepConfig({ freqHz: hz });
      scheduleSettingsSave({ beep_frequency_hz: hz });
    });
    $("btn-add-profanity").addEventListener("click", handleAddCustomProfanity);
    $("inp-add-profanity").addEventListener("keydown", evt => {
      if (evt.key === "Enter") {
        evt.preventDefault();
        handleAddCustomProfanity();
      }
    });
    $("btn-clear-custom-profanity").addEventListener("click", handleClearCustomProfanity);
    $("chk-filler-require-pause").addEventListener("change", () => scheduleSettingsSave());
    $("sl-filler-min-pause").addEventListener("input", evt => {
      $("val-filler-min-pause").textContent = Number(evt.target.value).toFixed(2) + "s";
      scheduleSettingsSave();
    });

    $("sl-min-silence").addEventListener("input", evt => {
      $("val-min-silence").textContent = Number(evt.target.value).toFixed(2) + "s";
      scheduleSettingsSave();
    });
    $("sl-keep-pause").addEventListener("input", evt => {
      $("val-keep-pause").textContent = Number(evt.target.value).toFixed(2) + "s";
      scheduleSettingsSave();
    });
    $("sl-word-pad").addEventListener("input", evt => {
      $("val-word-pad").textContent = Math.round(Number(evt.target.value)) + " ms";
      scheduleSettingsSave();
    });
    $("sl-fade-ms").addEventListener("input", evt => {
      $("val-fade-ms").textContent = Math.round(Number(evt.target.value)) + " ms";
      scheduleSettingsSave();
    });
    document.querySelectorAll(".fade-preset").forEach(btn => {
      btn.addEventListener("click", () => {
        const ms = Number(btn.dataset.fade);
        $("sl-fade-ms").value = String(ms);
        $("val-fade-ms").textContent = ms + " ms";
        scheduleSettingsSave();
      });
    });
    $("sl-threshold-db").addEventListener("input", evt => {
      $("val-threshold-db").textContent = Math.round(Number(evt.target.value)) + " dB";
      scheduleSettingsSave();
    });
    $("ta-fillers").addEventListener("change", () => scheduleSettingsSave());
    $("ta-unnecessary").addEventListener("change", () => scheduleSettingsSave());

    // Custom profiles
    $("btn-show-save-profile").addEventListener("click", () => {
      $("save-profile-form").hidden = false;
      $("save-profile-name").focus();
    });
    $("btn-cancel-save-profile").addEventListener("click", () => {
      $("save-profile-form").hidden = true;
      $("save-profile-name").value = "";
    });
    $("save-profile-form").addEventListener("submit", async evt => {
      evt.preventDefault();
      const name = $("save-profile-name").value.trim();
      if (!name) return;
      try {
        const res = await api("/api/profiles", {
          method: "POST",
          body: { name, description: "Custom profile", settings: gatherSettingsPatch() }
        });
        state.profiles = res.profiles || [];
        if (state.project) state.project.settings.active_profile = name;
        $("save-profile-form").hidden = true;
        $("save-profile-name").value = "";
        renderProfiles();
        showToast("Saved profile: " + name);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Propose & Reset actions
    $("btn-find-proposals").addEventListener("click", findProposedCuts);
    $("btn-apply-proposals").addEventListener("click", () => applyProposals());
    $("btn-clear-proposals").addEventListener("click", clearProposals);
    $("btn-reset-cuts").addEventListener("click", resetAllCuts);

    // Whisper popover & GPU checkbox (live-sync top bar + centered callout!)
    $("whisper-model").addEventListener("change", evt => {
      if (state.project && !hasTranscriptWords()) {
        state.modelPickedForProjectId = state.project.project_id;
      }
      syncWhisperModelLabels(evt.target.value);
    });
    $("chk-whisper-gpu").addEventListener("change", evt => setUseGpu(evt.target.checked));
    $("chk-exp-gpu").addEventListener("change", evt => setUseGpu(evt.target.checked));
    $("btn-run-transcribe").addEventListener("click", startTranscription);

    const cancelActiveJob = async () => {
      const jid = state.activeTranscribeJob || state.activeDownloadJob;
      if (jid) {
        try { await api("/api/jobs/" + encodeURIComponent(jid) + "/cancel", { method: "POST" }); } catch (_) {}
      }
    };
    const toggleBeesBtn = () => {
      if (!bees) return;
      const active = bees.toggleManual();
      $("btn-bees-toggle").classList.toggle("active", active);
    };

    $("btn-job-bees").addEventListener("click", toggleBeesBtn);
    $("btn-job-cancel").addEventListener("click", cancelActiveJob);
    $("btn-center-loader-bees").addEventListener("click", toggleBeesBtn);
    $("btn-center-loader-cancel").addEventListener("click", cancelActiveJob);

    // View & Dyslexia comfort controls
    $("sl-tr-font-size").addEventListener("input", evt => {
      window.CutKingThemes.updatePrefs({ font_size: Number(evt.target.value) });
    });
    $("btn-font-dec").addEventListener("click", () => {
      const cur = Number(window.CutKingThemes.getPrefs().font_size || 16);
      window.CutKingThemes.updatePrefs({ font_size: Math.max(14, cur - 1) });
    });
    $("btn-font-inc").addEventListener("click", () => {
      const cur = Number(window.CutKingThemes.getPrefs().font_size || 16);
      window.CutKingThemes.updatePrefs({ font_size: Math.min(26, cur + 1) });
    });
    $("btn-view-reset-font").addEventListener("click", () => {
      window.CutKingThemes.updatePrefs({ font_size: 16 });
    });
    document.querySelectorAll("#seg-col-width .seg-btn").forEach(btn => {
      btn.addEventListener("click", () => window.CutKingThemes.updatePrefs({ col_width: btn.dataset.cw }));
    });
    document.querySelectorAll("#seg-line-height .seg-btn").forEach(btn => {
      btn.addEventListener("click", () => window.CutKingThemes.updatePrefs({ line_height: Number(btn.dataset.lh) }));
    });
    document.querySelectorAll("#seg-para-spacing .seg-btn").forEach(btn => {
      btn.addEventListener("click", () => window.CutKingThemes.updatePrefs({ para_spacing: btn.dataset.ps }));
    });
    document.querySelectorAll("#seg-font-family .seg-btn").forEach(btn => {
      btn.addEventListener("click", () => window.CutKingThemes.updatePrefs({ font_family: btn.dataset.ff }));
    });
    document.querySelectorAll("#seg-line-colors .seg-btn").forEach(btn => {
      btn.addEventListener("click", () => window.CutKingThemes.updatePrefs({ line_colors: btn.dataset.lc }));
    });
    document.querySelectorAll("#seg-wave-color .seg-btn").forEach(btn => {
      btn.addEventListener("click", () => window.CutKingThemes.updatePrefs({ wave_rainbow: btn.dataset.wc === "rainbow" }));
    });
    $("chk-break-6-lines").addEventListener("change", evt => {
      window.CutKingThemes.updatePrefs({ break_every_6_lines: evt.target.checked });
    });
    $("chk-open-spacing").addEventListener("change", evt => {
      window.CutKingThemes.updatePrefs({ open_spacing: evt.target.checked });
    });
    $("chk-bees-enabled").addEventListener("change", evt => {
      window.CutKingThemes.updatePrefs({ bees_enabled: evt.target.checked });
    });

    // Audio Gain modal
    $("btn-gain-close").addEventListener("click", closeAudioGainModal);
    $("btn-gain-cancel").addEventListener("click", closeAudioGainModal);
    $("btn-gain-ok").addEventListener("click", saveAudioGainModal);
    $("audio-gain-backdrop").addEventListener("click", evt => {
      if (evt.target === $("audio-gain-backdrop")) closeAudioGainModal();
    });

    // Transport & waveform range pill controls
    $("btn-play-pause").addEventListener("click", () => player.toggle());
    $("btn-prev-cut").addEventListener("click", () => jumpToCut(-1));
    $("btn-step-back").addEventListener("click", () => stepFrames(-1));
    $("btn-step-fwd").addEventListener("click", () => stepFrames(1));
    $("btn-next-cut").addEventListener("click", () => jumpToCut(1));
    $("btn-mark-in").addEventListener("click", handleMarkIn);
    $("btn-mark-out").addEventListener("click", handleMarkOut);

    // Multi-track rail & main A1 header controls
    if ($("btn-layer-add")) $("btn-layer-add").addEventListener("click", addNewAudioLayer);
    if ($("btn-layer-up")) $("btn-layer-up").addEventListener("click", () => reorderSelectedLayer("up"));
    if ($("btn-layer-down")) $("btn-layer-down").addEventListener("click", () => reorderSelectedLayer("down"));
    if ($("btn-main-mute")) $("btn-main-mute").addEventListener("click", () => toggleLayerFlag("main", "muted", !(state.project && state.project.main_audio_muted)));
    if ($("btn-main-solo")) $("btn-main-solo").addEventListener("click", () => toggleLayerFlag("main", "solo", !(state.project && state.project.main_audio_solo)));
    if ($("btn-main-gain")) $("btn-main-gain").addEventListener("click", () => openAudioGainModal("main"));
    if ($("btn-main-fx")) $("btn-main-fx").addEventListener("click", () => openMasteringForLayer("main"));

    // Keep left track headers and right track lanes vertically scroll-synced
    const hdrScroll = $("extra-track-headers");
    const laneScroll = $("extra-tracks-lanes");
    if (hdrScroll && laneScroll) {
      let syncingScroll = false;
      laneScroll.addEventListener("scroll", () => {
        if (syncingScroll) return;
        syncingScroll = true;
        hdrScroll.scrollTop = laneScroll.scrollTop;
        syncingScroll = false;
      }, { passive: true });
      hdrScroll.addEventListener("scroll", () => {
        if (syncingScroll) return;
        syncingScroll = true;
        laneScroll.scrollTop = hdrScroll.scrollTop;
        syncingScroll = false;
      }, { passive: true });
    }

    // Timeline top drag-resizer
    const resizer = $("timeline-resizer");
    if (resizer) {
      resizer.addEventListener("pointerdown", evt => {
        if (evt.button !== 0) return;
        const startY = evt.clientY;
        const dock = resizer.closest(".timeline-dock");
        const startH = dock ? dock.getBoundingClientRect().height : 214;
        resizer.setPointerCapture(evt.pointerId);
        const onMove = me => {
          const dy = startY - me.clientY;
          const nextH = Math.max(180, Math.min(window.innerHeight - 260, Math.round(startH + dy)));
          state.userTimelineHeight = nextH;
          document.documentElement.style.setProperty("--timeline-height", nextH + "px");
          if (waveform) waveform.resize();
          drawExtraTrackWaveforms();
        };
        const onUp = ue => {
          resizer.removeEventListener("pointermove", onMove);
          resizer.removeEventListener("pointerup", onUp);
          resizer.removeEventListener("pointercancel", onUp);
          try { resizer.releasePointerCapture(ue.pointerId); } catch (_) {}
        };
        resizer.addEventListener("pointermove", onMove);
        resizer.addEventListener("pointerup", onUp);
        resizer.addEventListener("pointercancel", onUp);
      });
    }
    $("btn-snap-frames").addEventListener("click", () => {
      const next = !isSnapEnabled();
      window.CutKingThemes.updatePrefs({ snap_to_frames: next });
      showToast(next ? "Frame Snap ON" : "Frame Snap OFF");
    });
    $("btn-sel-cut").addEventListener("click", () => cutSelected());
    $("btn-sel-restore").addEventListener("click", () => restoreSelected());
    $("btn-zoom-in").addEventListener("click", () => waveform.zoomBy(0.65));
    $("btn-zoom-out").addEventListener("click", () => waveform.zoomBy(1.55));
    $("btn-zoom-fit").addEventListener("click", () => {
      state.preferTimecodeClock = false;
      waveform.fit();
    });

    $("btn-wave-cut-range").addEventListener("click", async () => {
      if (!state.project || !state.waveRange) return;
      const { start, end } = state.waveRange;
      try {
        const proj = await api("/api/edit/cut-range", {
          method: "POST",
          body: { start, end, label: "Manual range", snap_to_frames: isSnapEnabled() }
        });
        waveform.clearSelection();
        applyProject(proj);
        showToast("Cut " + (end - start).toFixed(2) + "s range");
      } catch (err) {
        showToast(err.message, true);
      }
    });
    $("btn-wave-beep-range").addEventListener("click", async () => {
      if (!state.project || !state.waveRange) return;
      const { start, end } = state.waveRange;
      try {
        const proj = await api("/api/edit/beep-range", {
          method: "POST",
          body: { start, end, label: "Manual Beep", snap_to_frames: isSnapEnabled() }
        });
        waveform.clearSelection();
        applyProject(proj);
        showToast("Beeped " + (end - start).toFixed(2) + "s range");
      } catch (err) {
        showToast(err.message, true);
      }
    });
    $("btn-wave-keep-range").addEventListener("click", async () => {
      if (!state.project || !state.waveRange) return;
      const { start, end } = state.waveRange;
      try {
        const proj = await api("/api/edit/restore-interval", {
          method: "POST",
          body: { start, end }
        });
        waveform.clearSelection();
        applyProject(proj);
        showToast("Restored " + (end - start).toFixed(2) + "s range");
      } catch (err) {
        showToast(err.message, true);
      }
    });
    $("btn-wave-play-range").addEventListener("click", () => {
      if (!state.project || !state.waveRange) return;
      player.seek(state.waveRange.start, { play: true, stopAt: state.waveRange.end, skipCutCheck: true });
    });
    $("btn-wave-clear-range").addEventListener("click", () => waveform.clearSelection());

    // Export modal & congrats toast
    $("btn-export-close").addEventListener("click", closeExportModal);
    document.querySelectorAll(".export-tab").forEach(btn => {
      btn.addEventListener("click", () => setExportTab(btn.dataset.tab));
    });
    $("exp-video-fmt").addEventListener("change", refreshExportDefaultPath);
    $("exp-audio-fmt").addEventListener("change", refreshExportDefaultPath);
    $("exp-tr-fmt").addEventListener("change", refreshExportDefaultPath);
    $("btn-exp-browse").addEventListener("click", async () => {
      const fmt = getSelectedExportFmt();
      try {
        const res = await api("/api/dialog/save-export", { method: "POST", body: { fmt } });
        if (res.path) $("exp-output-path").value = res.path;
      } catch (_) {
        showToast("Native picker unavailable — enter output path manually", true);
      }
    });
    $("btn-exp-start").addEventListener("click", startExport);
    $("btn-exp-cancel-job").addEventListener("click", async () => {
      if (state.activeExportJob) {
        try { await api("/api/jobs/" + encodeURIComponent(state.activeExportJob) + "/cancel", { method: "POST" }); } catch (_) {}
      }
    });
    const revealExport = async () => {
      if (!state.lastExportOutputPath) return;
      try {
        await api("/api/reveal", { method: "POST", body: { path: state.lastExportOutputPath } });
      } catch (err) {
        showToast(err.message, true);
      }
    };
    $("btn-exp-reveal").addEventListener("click", revealExport);
    $("btn-congrats-reveal").addEventListener("click", revealExport);
    $("btn-congrats-dismiss").addEventListener("click", () => { $("congrats-toast").hidden = true; });
    $("btn-exp-download").addEventListener("click", () => {
      if (state.lastTranscriptResult) {
        triggerBrowserDownload(state.lastTranscriptResult.filename, state.lastTranscriptResult.content);
      }
    });
    $("export-modal-backdrop").addEventListener("click", evt => {
      if (evt.target === $("export-modal-backdrop")) closeExportModal();
    });

    // Credits modal
    const closeCredits = () => { $("credits-modal-backdrop").hidden = true; };
    $("btn-credits-close").addEventListener("click", closeCredits);
    $("btn-credits-ok").addEventListener("click", closeCredits);
    $("credits-modal-backdrop").addEventListener("click", evt => {
      if (evt.target === $("credits-modal-backdrop")) closeCredits();
    });

    // Optional NVIDIA CUDA pack licence modal & controls
    $("btn-open-cuda-modal").addEventListener("click", openCudaLicenseModal);
    $("btn-cuda-lic-close").addEventListener("click", closeCudaLicenseModal);
    $("btn-cuda-lic-cancel").addEventListener("click", closeCudaLicenseModal);
    $("cuda-license-modal-backdrop").addEventListener("click", evt => {
      if (evt.target === $("cuda-license-modal-backdrop")) closeCudaLicenseModal();
    });
    $("chk-accept-nvidia-eula").addEventListener("change", evt => {
      $("btn-cuda-lic-accept").disabled = !evt.target.checked;
    });
    $("btn-cuda-lic-accept").addEventListener("click", startCudaDownload);
    $("btn-remove-cuda").addEventListener("click", handleRemoveCudaPack);

    // Hide popovers when clicking outside
    document.addEventListener("click", evt => {
      if (state.suppressNextWordClick || performance.now() < state.suppressDocClickUntil) {
        return;
      }
      const wp = $("word-popover");
      if (!wp.hidden && !wp.contains(evt.target) && !evt.target.classList.contains("w") && !evt.target.classList.contains("sil")) {
        hideWordPopover();
      }
      if (!$("whisper-popover").hidden && !$("whisper-popover").contains(evt.target) && !$("btn-whisper-pop").contains(evt.target)) {
        $("whisper-popover").hidden = true;
      }
      if (!$("view-popover").hidden && !$("view-popover").contains(evt.target) && !$("btn-view-pop").contains(evt.target)) {
        $("view-popover").hidden = true;
      }
    });

    // Reposition popover calmly on scroll without touching scrollTop
    $("transcript-scroll").addEventListener("scroll", () => {
      if (!$("word-popover").hidden && state.popoverAnchorEl) {
        positionWordPopover(state.popoverAnchorEl);
      }
    }, { passive: true });
    $("transcript-scroll").addEventListener("wheel", cancelSmoothScroll, { passive: true });
    $("transcript-scroll").addEventListener("pointerdown", cancelSmoothScroll, { passive: true });

    // Recompute visual line colors on resize
    window.addEventListener("resize", scheduleLineColors);
    if (window.ResizeObserver) {
      const ro = new ResizeObserver(scheduleLineColors);
      ro.observe($("transcript-content"));
    }

    // Drag & drop visual hint
    let dragCounter = 0;
    document.addEventListener("dragenter", evt => {
      evt.preventDefault();
      dragCounter++;
      $("drop-overlay").hidden = false;
    });
    document.addEventListener("dragover", evt => evt.preventDefault());
    document.addEventListener("dragleave", () => {
      dragCounter = Math.max(0, dragCounter - 1);
      if (dragCounter === 0) $("drop-overlay").hidden = true;
    });
    document.addEventListener("drop", evt => {
      evt.preventDefault();
      dragCounter = 0;
      $("drop-overlay").hidden = true;
      const file = evt.dataTransfer && evt.dataTransfer.files && evt.dataTransfer.files[0];
      if (file) {
        if (file.path) {
          if (file.path.toLowerCase().endsWith(".json")) {
            loadProjectFromPath(file.path);
          } else {
            openVideoFromPath(file.path);
          }
        } else {
          showToast("Browser security hides full disk path — use Open Video or paste path");
        }
      }
    });

    // Global keyboard shortcuts
    document.addEventListener("keydown", evt => {
      const tag = (evt.target && evt.target.tagName) ? evt.target.tagName.toLowerCase() : "";
      const typing = tag === "input" || tag === "textarea" || tag === "select";

      if (evt.key === "Escape") {
        hideWordPopover();
        closeTopPopovers();
        closeExportModal();
        closeAudioGainModal();
        if (masteringModal) masteringModal.close();
        $("credits-modal-backdrop").hidden = true;
        return;
      }

      if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === "s") {
        evt.preventDefault();
        saveProjectDialog();
        return;
      }
      if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === "z" && !typing) {
        evt.preventDefault();
        if (evt.shiftKey) doRedo(); else doUndo();
        return;
      }
      if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === "y" && !typing) {
        evt.preventDefault();
        doRedo();
        return;
      }

      if (typing) return;

      if (evt.code === "Space" && state.project) {
        evt.preventDefault();
        player.toggle();
      } else if (evt.key === "ArrowLeft" && state.project) {
        evt.preventDefault();
        if (evt.shiftKey) jumpToCut(-1); else stepFrames(-1);
      } else if (evt.key === "ArrowRight" && state.project) {
        evt.preventDefault();
        if (evt.shiftKey) jumpToCut(1); else stepFrames(1);
      } else if (evt.key.toLowerCase() === "i" && !evt.ctrlKey && !evt.metaKey && !evt.altKey && state.project) {
        evt.preventDefault();
        handleMarkIn();
      } else if (evt.key.toLowerCase() === "o" && !evt.ctrlKey && !evt.metaKey && !evt.altKey && state.project) {
        evt.preventDefault();
        handleMarkOut();
      } else if (evt.key.toLowerCase() === "x" && evt.altKey && state.project) {
        evt.preventDefault();
        waveform.clearSelection();
        showToast("Cleared Mark In / Out");
      } else if ((evt.key === "Delete" || evt.key === "Backspace") && (state.selectedWordIds.size || state.selectedSilence || (state.waveRange && state.waveRange.end > state.waveRange.start))) {
        evt.preventDefault();
        cutSelected();
      } else if (evt.key.toLowerCase() === "r" && (state.selectedWordIds.size || state.selectedSilence || (state.waveRange && state.waveRange.end > state.waveRange.start) || (state.project && findActiveCutAtTime(state.playheadTime)))) {
        evt.preventDefault();
        restoreSelected();
      } else if (evt.key.toLowerCase() === "c" && state.selectedWordIds.size === 1) {
        evt.preventDefault();
        const wid = Array.from(state.selectedWordIds)[0];
        const span = state.wordSpanMap.get(wid);
        const w = state.project && state.project.words.find(x => Number(x.id) === wid);
        if (span && w) {
          showWordPopover(span, { type: "word", word: w });
          $("wp-edit-form").hidden = false;
          $("wp-edit-input").focus();
          $("wp-edit-input").select();
        }
      }
    });

    bindTranscriptDragSelection();
    bindHelpTooltips();
  }

  function dismissBootSplash() {
    const splash = $("boot-splash");
    if (!splash || splash.hidden) return;
    splash.classList.add("is-leaving");
    setTimeout(() => {
      splash.hidden = true;
    }, 390);
  }

  // ---------------- Boot ----------------
  async function boot() {
    // Safety fallback so web startup splash never blocks interaction
    const splashFallbackTimer = setTimeout(dismissBootSplash, 2600);

    player = new window.CutKingPlayer($("preview-video"), {
      onTimeUpdate: handlePlayerTime,
      onPlayState: playing => {
        state.isPlaying = playing;
        if (playing) state.preferTimecodeClock = false;
        $("icon-play").hidden = playing;
        $("icon-pause").hidden = !playing;
        const lbl = $("play-pause-label");
        if (lbl) lbl.textContent = playing ? "Pause" : "Play";
        const btn = $("btn-play-pause");
        if (btn) {
          btn.setAttribute("aria-pressed", playing ? "true" : "false");
          btn.title = playing ? "Pause (Space)" : "Play (Space)";
        }
      },
      onDuration: dur => {
        if (waveform && waveform.duration <= 0 && dur > 0) {
          if (waveform.peaks && waveform.peaks.length > 0) {
            waveform.setDurationOnly(dur);
          } else {
            waveform.setData(waveform.peaks, dur, {
              projectId: state.project ? state.project.project_id : null,
              fps: getProjectFps()
            });
          }
        }
      },
      onAudioMode: mode => {
        $("badge-audio-mode").textContent = mode === "webaudio" ? "Live fade ON" : "Native audio";
      }
    });

    waveform = new window.CutKingWaveform($("waveform-canvas"), $("wave-tooltip"), {
      scrollTrack: $("wave-scrollbar"),
      scrollThumb: $("wave-scrollbar-thumb"),
      onStopPlayback: () => {
        if (player && state.isPlaying) player.pause();
      },
      onSeek: t => {
        if (player && state.isPlaying) player.pause();
        state.selectedWordIds.clear();
        state.selectedSilence = null;
        state.lastSelectionSource = null;
        patchTranscriptClasses();
        updateSelectionButtons();
        player.seek(t, { play: false });
      },
      onUpdateCut: updateCutFromTimeline,
      onJumpToWord: jumpToTranscriptAtTime,
      onViewChange: () => {
        const clock = $("playhead-clock");
        if (clock) clock.textContent = formatClockDisplay(state.playheadTime);
        renderMultiTrackUI();
      },
      onMarksChange: marks => {
        state.markIn = marks.inTime;
        state.markOut = marks.outTime;
        syncMarkButtons();
        const pill = $("wave-range-pill");
        const hasFullRange = marks.inTime !== null && marks.outTime !== null && marks.outTime > marks.inTime;
        if (!hasFullRange && (marks.inTime !== null || marks.outTime !== null)) {
          $("wave-range-label").textContent = marks.inTime !== null
            ? ("In " + formatClockDisplay(marks.inTime) + " — set Out }")
            : ("Out " + formatClockDisplay(marks.outTime) + " — set In {");
          $("btn-wave-cut-range").disabled = true;
          $("btn-wave-beep-range").disabled = true;
          $("btn-wave-keep-range").disabled = true;
          $("btn-wave-play-range").disabled = true;
          pill.hidden = false;
        }
      },
      onRangeSelect: range => {
        state.waveRange = range;
        if (waveform) {
          const marks = waveform.getMarks();
          state.markIn = marks.inTime;
          state.markOut = marks.outTime;
          syncMarkButtons();
        }
        const pill = $("wave-range-pill");
        if (!range) {
          if (state.markIn === null && state.markOut === null) {
            pill.hidden = true;
          }
          $("btn-wave-cut-range").disabled = true;
          $("btn-wave-beep-range").disabled = true;
          $("btn-wave-keep-range").disabled = true;
          $("btn-wave-play-range").disabled = true;
          updateSelectionButtons();
          return;
        }
        $("btn-wave-cut-range").disabled = false;
        $("btn-wave-beep-range").disabled = false;
        $("btn-wave-keep-range").disabled = false;
        $("btn-wave-play-range").disabled = false;
        $("wave-range-label").textContent = (range.end - range.start).toFixed(2) + "s";
        state.selectedWordIds.clear();
        state.selectedSilence = null;
        state.lastSelectionSource = "timeline";
        patchTranscriptClasses();
        pill.hidden = false;
        updateSelectionButtons();
      }
    });

    if (window.CutKingMastering) {
      window.CutKingMastering.loadPresetsFromApi();
      masteringModal = new window.CutKingMastering.MasteringModal({
        onLiveChange: (lid, cfg) => {
          if (player) player.setLiveMastering(lid, cfg);
        },
        onCancel: (lid, origCfg) => {
          if (player) player.setLiveMastering(lid, origCfg);
        },
        onSave: async (lid, finalCfg) => {
          if (!state.project) return;
          try {
            const proj = await api("/api/audio-layers/" + encodeURIComponent(lid), {
              method: "PATCH",
              body: { mastering: finalCfg }
            });
            applyProject(proj, { skipSettingsUI: true });
            showToast("Mastering saved (" + window.CutKingMastering.getMasteringLabel(finalCfg) + ")");
          } catch (err) {
            showToast(err.message, true);
          }
        }
      });
    }

    bees = new window.CutKingBees($("bees-canvas"), $("bees-badge"), {
      onStateChange: (running, manualActive) => {
        $("btn-bees-toggle").classList.toggle("active", manualActive);
      }
    });
    // Expose lightweight handles for QA verification
    window.CutKingBeesInstance = bees;
    window.CutKingWaveformInstance = waveform;
    window.CutKingMasteringModal = masteringModal;

    buildViewPopover();
    window.CutKingThemes.onChange(prefs => {
      syncThemeControls(prefs);
      if (waveform) waveform.render();
    });
    await window.CutKingThemes.initPrefs();

    bindUI();
    renderEmptyState();

    const [healthRes] = await Promise.allSettled([
      api("/api/health"),
      loadProfiles()
    ]);

    if (healthRes.status === "fulfilled" && healthRes.value) {
      const h = healthRes.value;
      state.models = h.models || [];
      state.defaultModel = h.default_model || state.defaultModel || "base.en";
      state.gpuStatus = h.gpu || state.gpuStatus;
      state.hasNvenc = Boolean(h.has_nvenc);
      populateWhisperModels(state.models, state.defaultModel);
      if (h.profanity_stats) updateProfanityStatusUI(h.profanity_stats);
      updateGpuUI();
      if (h.active_project) {
        try {
          const proj = await api("/api/project");
          applyProject(proj, { loadMedia: true });
        } catch (_) {}
      }
    } else {
      populateWhisperModels([], state.defaultModel);
      updateGpuUI();
    }

    syncOnboardingGuides();
    clearTimeout(splashFallbackTimer);
    setTimeout(dismissBootSplash, 220);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
