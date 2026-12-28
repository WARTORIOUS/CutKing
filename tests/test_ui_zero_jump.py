"""Stage-2 headless browser UI, zero-jump, v2.5 feature, and screenshot QA tests for CutKing."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import wavfile

from tests.conftest import REPO_ROOT, generate_speech_wav, run_cmd

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

_SCRIPT_SEGMENTS: list[tuple[str, float]] = [
    (
        "Welcome back everyone. Today we are walking through how CutKing version two point five makes editing talking head videos feel calm and effortless.",
        0.80,
    ),
    (
        "Um, most video editors force you to stare at a tiny timeline while, uh, trying to hunt down every awkward pause.",
        1.40,
    ),
    (
        "Basically, with CutKing you read your transcript like a quiet paper document, and every word stays perfectly still on the screen.",
        0.40,
    ),
    (
        "Uh, clicking or dragging across a sentence never shifts the paragraph, never bolds the font, and never jumps your scroll position.",
        1.55,
    ),
    (
        "You know, when you trim a filler word or a long silence, you can hear smooth headphone fades right in the live preview.",
        0.90,
    ),
    (
        "Um, let us also talk about profiles. You can choose Snappy for tight tutorials, Natural for balanced conversations, or Relaxed for gentle pacing.",
        1.30,
    ),
    (
        "Basically, Headphone Smooth adds a generous eighty millisecond crossfade with protective padding so every splice sounds invisible.",
        0.70,
    ),
    (
        "And, uh, everything runs offline on your GPU using local CUDA Whisper transcription and fast NVENC MP4 export.",
        1.45,
    ),
    (
        "So whether you are recording a lesson, a family story, or a product walkthrough, CutKing keeps the entire workflow calm and private.",
        0.95,
    ),
    (
        "Um, notice how silences are red, hesitation fillers are yellow, and optional unnecessary words stay blue and off by default.",
        1.15,
    ),
    (
        "That means you stay in full creative control from the very first sentence all the way through your final exported video.",
        0.60,
    ),
    (
        "Before we wrap up, remember you can switch between ten themes including Classic ninety-eight, Warm Sepia, and Rainbow Lines.",
        1.20,
    ),
    (
        "You can also zoom deep into the bottom-up waveform, toggle Volume Rainbow colours, and click fluttering Rainbow Honey Bees while waiting.",
        0.85,
    ),
    (
        "Every preference is saved locally on your computer so CutKing feels familiar and ready the very next time you open the app.",
        0.60,
    ),
    (
        "Finally, when everything sounds smooth and natural, click Export to save frame exact video, lossless audio, or retimed captions.",
        0.45,
    ),
]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _http_json(
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _build_talking_head_mp4(tmp_dir: Path) -> Path:
    """Create a crisp ~65s synthetic talking-head MP4 with SAPI speech, fillers, and pauses."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = tmp_dir / "talking_head_v25_qa.mp4"
    sample_rate = 16000
    chunks: list[np.ndarray] = [np.zeros(int(0.35 * sample_rate), dtype=np.float32)]

    for idx, (text, pause_after) in enumerate(_SCRIPT_SEGMENTS):
        seg_wav = tmp_dir / f"seg_{idx:02d}.wav"
        generate_speech_wav(text, seg_wav)
        sr, raw = wavfile.read(str(seg_wav))
        if raw.ndim > 1:
            raw = raw.mean(axis=1)
        if raw.dtype == np.int16:
            audio = raw.astype(np.float32) / 32768.0
        elif raw.dtype == np.int32:
            audio = raw.astype(np.float32) / 2147483648.0
        else:
            audio = raw.astype(np.float32)
        if sr != sample_rate:
            n_out = max(1, int(round(len(audio) * sample_rate / sr)))
            audio = np.interp(
                np.linspace(0.0, 1.0, n_out),
                np.linspace(0.0, 1.0, len(audio)),
                audio,
            ).astype(np.float32)
        chunks.append(audio)
        chunks.append(np.zeros(int(round(pause_after * sample_rate)), dtype=np.float32))
        seg_wav.unlink(missing_ok=True)

    full_audio = np.concatenate(chunks)
    peak = float(np.max(np.abs(full_audio))) if full_audio.size else 1.0
    if peak > 0:
        full_audio = full_audio * (0.67 / peak)
    full_wav = tmp_dir / "full_speech.wav"
    wavfile.write(str(full_wav), sample_rate, np.clip(full_audio * 32767.0, -32768, 32767).astype(np.int16))
    duration_sec = len(full_audio) / float(sample_rate)

    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    font_bold = windir / "Fonts" / "segoeuib.ttf"
    font_reg = windir / "Fonts" / "segoeui.ttf"
    font_arg_b = str(font_bold).replace("\\", "/").replace(":", r"\:")
    font_arg_r = str(font_reg).replace("\\", "/").replace(":", r"\:")

    vf = (
        "drawbox=x=0:y=0:w=iw:h=ih:color=0x1e2438@1.0:t=fill,"
        "drawbox=x=0:y=0:w=iw:h=8:color=0x7c5bc4@1.0:t=fill,"
        "drawbox=x=72:y=96:w=320:h=292:color=0x2a3250@1.0:t=fill,"
        "drawbox=x=72:y=96:w=320:h=292:color=0x6d52ab@0.55:t=3,"
        "drawbox=x=184:y=142:w=96:h=96:color=0xd9b89c@1.0:t=fill,"
        "drawbox=x=136:y=252:w=192:h=112:color=0x5e3a99@1.0:t=fill,"
        "drawbox=x=136:y=344:w=192:h=14:color=0xe0c47c@0.90:t=fill,"
        f"drawtext=fontfile='{font_arg_b}':text='CutKing v2.5 Studio':fontcolor=0xf4f1ea:fontsize=40:x=444:y=144,"
        f"drawtext=fontfile='{font_arg_r}':text='CUDA Whisper  ·  NVENC Export':fontcolor=0xb9bfd3:fontsize=22:x=444:y=204,"
        "drawbox=x=444:y=258:w=220:h=58:color=0x2a3250@1.0:t=fill,"
        "drawbox=x=444:y=258:w=220:h=58:color=0x8d6fd1@0.75:t=2,"
        f"drawtext=fontfile='{font_arg_b}':text='%{{pts\\:hms}}':fontcolor=0xe0c47c:fontsize=30:x=468:y=273,"
        f"drawtext=fontfile='{font_arg_r}':text='100% OFFLINE · FRAME-EXACT · PREMIERE TIMELINE':fontcolor=0x8f99b8:fontsize=16:x=72:y=432"
    )

    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x1e2438:s=960x540:r=30:d={duration_sec:.3f}",
            "-i",
            str(full_wav),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "24",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-shortest",
            str(out_mp4),
        ]
    )
    full_wav.unlink(missing_ok=True)
    return out_mp4


def _find_playwright_python() -> str:
    """Return a Python executable capable of importing playwright."""
    try:
        subprocess.run(
            [sys.executable, "-c", "import playwright"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=_NO_WINDOW,
        )
        return sys.executable
    except Exception:
        pass

    sys_py = shutil.which("python")
    if sys_py:
        proc = subprocess.run(
            [sys_py, "-c", "import playwright"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=_NO_WINDOW,
        )
        if proc.returncode == 0:
            return sys_py
    raise RuntimeError("No Python interpreter with playwright installed was found.")


def _playwright_driver_code() -> str:
    return r'''
import json
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

url = sys.argv[1]
shot_dir = Path(sys.argv[2])
video_path = sys.argv[3]
shot_dir.mkdir(parents=True, exist_ok=True)

BROWSER_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]
exec_path = next((p for p in BROWSER_CANDIDATES if Path(p).is_file()), None)

console_errors = []
page_errors = []
failed_requests = []
waveform_slice_urls = []

def max_rect_delta(a, b):
    return max(
        abs(a["top"] - b["top"]),
        abs(a["left"] - b["left"]),
        abs(a["width"] - b["width"]),
        abs(a["height"] - b["height"]),
    )

def snapshot_neighbors(page, ids):
    return page.evaluate(
        """(ids) => {
            const out = {};
            for (const id of ids) {
                const el = document.querySelector(`.w[data-id="${id}"]`);
                if (!el) continue;
                const r = el.getBoundingClientRect();
                out[String(id)] = { top: r.top, left: r.left, width: r.width, height: r.height };
            }
            return out;
        }""",
        ids,
    )

def compare_snapshots(before, after, exclude_ids=None):
    excl = set(str(x) for x in (exclude_ids or []))
    worst = 0.0
    for k, b in before.items():
        if k in excl or k not in after:
            continue
        worst = max(worst, max_rect_delta(b, after[k]))
    return worst

with sync_playwright() as p:
    launch_kw = {"headless": True}
    if exec_path:
        launch_kw["executable_path"] = exec_path
    browser = p.chromium.launch(**launch_kw)
    context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page = context.new_page()

    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

    def _on_response(resp):
        if resp.status >= 400:
            failed_requests.append(f"{resp.status} {resp.url}")
        if "/api/waveform/" in resp.url and "start=" in resp.url and "end=" in resp.url:
            waveform_slice_urls.append(resp.url)

    page.on("response", _on_response)

    # ================================================================
    # PHASE 1: Fresh Launch (NO video open) — Welcome Brand Screenshot
    # ================================================================
    page.goto(url, wait_until="networkidle")
    page.evaluate("() => localStorage.clear()")
    page.reload(wait_until="networkidle")
    # Wait for brief boot-splash fade-out
    page.wait_for_function(
        "() => { const s = document.getElementById('boot-splash'); return !s || s.hidden || s.classList.contains('is-hidden') || parseFloat(getComputedStyle(s).opacity) < 0.05; }",
        timeout=8000,
    )
    page.wait_for_timeout(350)

    welcome_state = page.evaluate("""() => {
        const openBtn = document.getElementById('btn-open-video');
        const emptyOpenBtn = document.getElementById('empty-open-video');
        const whisperLbl = document.getElementById('whisper-btn-label');
        const imgs = Array.from(document.querySelectorAll('img')).map(im => ({
            src: im.getAttribute('src') || '',
            complete: im.complete,
            naturalWidth: im.naturalWidth,
            naturalHeight: im.naturalHeight
        }));
        const logoImg = imgs.find(i => i.src.includes('cutking-logo.png'));
        const splashImg = imgs.find(i => i.src.includes('splash-art.png'));
        return {
            whisperLabel: whisperLbl ? whisperLbl.textContent.trim() : '',
            openBtnHasPulse: openBtn ? openBtn.classList.contains('guide-pulse') : false,
            emptyOpenHasPulse: emptyOpenBtn ? emptyOpenBtn.classList.contains('guide-pulse') : false,
            logoLoaded: Boolean(logoImg && logoImg.complete && logoImg.naturalWidth > 0),
            splashLoaded: Boolean(splashImg && splashImg.complete && splashImg.naturalWidth > 0),
            logoWidth: logoImg ? logoImg.naturalWidth : 0,
            splashWidth: splashImg ? splashImg.naturalWidth : 0
        };
    }""")

    # --- Screenshot 1: Welcome Screen with Brand Art, medium default & Open Video pulse ---
    shot1 = shot_dir / "cutking_v25_welcome_brand.png"
    page.screenshot(path=str(shot1), full_page=False)

    # ================================================================
    # PHASE 2: Open Video (pre-transcription) — Callout + Live Model Sync
    # ================================================================
    page.evaluate("""async (vp) => {
        const resp = await fetch('/api/project/open', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: vp })
        });
        if (!resp.ok) throw new Error('Failed to open video: ' + resp.status);
    }""", video_path)
    page.reload(wait_until="networkidle")
    page.wait_for_function(
        "() => { const s = document.getElementById('boot-splash'); return !s || s.hidden || s.classList.contains('is-hidden') || parseFloat(getComputedStyle(s).opacity) < 0.05; }",
        timeout=8000,
    )
    page.wait_for_selector("#callout-transcribe", state="visible", timeout=15000)
    page.wait_for_timeout(250)

    pre_tr_state = page.evaluate("""() => {
        const ct = document.getElementById('callout-transcribe');
        const wp = document.getElementById('btn-whisper-pop');
        return {
            calloutText: ct ? ct.textContent.trim() : '',
            calloutHasPulse: ct ? ct.classList.contains('guide-pulse') : false,
            whisperHasPulse: wp ? wp.classList.contains('guide-pulse') : false
        };
    }""")

    # Switch model medium -> base.en and assert LIVE text sync in #callout-transcribe
    # (Then keep base.en for fast GPU CUDA transcription inside automated QA, ~2-4s!)
    page.locator("#btn-whisper-pop").click()
    page.wait_for_timeout(150)
    page.locator("#whisper-model").select_option("base.en")
    page.wait_for_timeout(120)
    live_sync_base = page.evaluate("""() => ({
        calloutText: document.getElementById('callout-transcribe').textContent.trim(),
        whisperLabel: document.getElementById('whisper-btn-label').textContent.trim()
    })""")
    page.keyboard.press("Escape")
    page.wait_for_timeout(100)

    # ================================================================
    # PHASE 3: Active GPU CUDA Transcription + Centered Loader + Bees Fade
    # ================================================================
    # Start transcription with base.en on GPU CUDA and immediately verify centered loader + bees
    page.locator("#callout-transcribe").click()
    page.wait_for_function("() => !document.getElementById('center-loader').hidden", timeout=15000)

    # Capture centered loading card & bees immediately while active (wait ~480ms for vibrant smooth fade-in!)
    page.wait_for_timeout(480)
    center_loader_state = page.evaluate("""() => {
        const cl = document.getElementById('center-loader');
        const mod = document.getElementById('center-loader-model');
        const logo = cl ? cl.querySelector('img') : null;
        return {
            visible: cl ? !cl.hidden : false,
            modelText: mod ? mod.textContent.trim() : '',
            logoLoaded: Boolean(logo && logo.complete && logo.naturalWidth > 0),
            beesActive: window.CutKingBeesInstance ? window.CutKingBeesInstance.isActive() : false,
            beesAlpha: window.CutKingBeesInstance ? window.CutKingBeesInstance.getAlpha() : 0
        };
    }""")

    # --- Screenshot 4: Centered Loading Card + Rainbow Honey Bees Drifting Smoothly ---
    shot4 = shot_dir / "cutking_v25_bees_centered_load.png"
    page.screenshot(path=str(shot4), full_page=False)

    # Wait for real RTX 3060 CUDA transcription (base.en) to complete and populate transcript
    try:
        page.wait_for_selector(".w[data-id]", timeout=60000)
    except Exception as exc:
        diag = page.evaluate("""() => ({
            centerHidden: document.getElementById('center-loader')?.hidden,
            centerPct: document.getElementById('center-loader-pct')?.textContent,
            centerMsg: document.getElementById('center-loader-msg')?.textContent,
            toastHidden: document.getElementById('toast')?.hidden,
            toastText: document.getElementById('toast')?.textContent,
            wordCount: document.querySelectorAll('.w[data-id]').length,
            wordPill: document.getElementById('word-count-pill')?.textContent
        })""")
        raise RuntimeError(
            f"wait_for_selector(.w[data-id]) failed: {exc}\n"
            f"DIAG={json.dumps(diag)}\n"
            f"CONSOLE_ERRORS={console_errors}\n"
            f"PAGE_ERRORS={page_errors}\n"
            f"FAILED_REQ={failed_requests}"
        ) from exc
    page.wait_for_function("() => document.querySelectorAll('.w[data-id]').length >= 60", timeout=20000)
    page.wait_for_function("() => { const v = document.getElementById('preview-video'); return v && v.readyState >= 1; }", timeout=20000)

    # Explicitly test FULL smooth fade-in (0 -> >0.2 -> >=0.95) and smooth fade-out (<0.95 -> 0 & hidden)
    page.evaluate("() => window.CutKingBeesInstance.setManualActive(false)")
    page.wait_for_timeout(1100)
    page.evaluate("() => window.CutKingBeesInstance.setManualActive(true)")
    bees_fade_in_samples = []
    for dt in [140, 180, 240, 340]:
        page.wait_for_timeout(dt)
        bees_fade_in_samples.append(round(float(page.evaluate("() => window.CutKingBeesInstance.getAlpha()")), 4))
    page.evaluate("() => window.CutKingBeesInstance.setManualActive(false)")
    bees_fade_out_samples = []
    for dt in [140, 220, 300, 340]:
        page.wait_for_timeout(dt)
        bees_fade_out_samples.append(round(float(page.evaluate("() => window.CutKingBeesInstance.getAlpha()")), 4))
    bees_canvas_hidden_after_fade = page.evaluate("() => document.getElementById('bees-canvas').hidden")

    # ================================================================
    # PHASE 4: Classic Paper, Find Proposed Cuts at TOP + Pulse, Premiere Waveform + In/Out Bracket
    # ================================================================
    initial_theme = page.evaluate("() => document.documentElement.dataset.theme")
    layout_metrics = page.evaluate("""() => {
        const rp = document.querySelector('.right-pane');
        const findBtn = document.getElementById('btn-find-proposals');
        const profRow = document.getElementById('profiles-row');
        const wfCanvas = document.getElementById('waveform-canvas');
        const sb = document.getElementById('wave-scrollbar');
        const thumb = document.getElementById('wave-scrollbar-thumb');
        const snapBtn = document.getElementById('btn-snap-frames');
        const markInBtn = document.getElementById('btn-mark-in');
        const markOutBtn = document.getElementById('btn-mark-out');
        const stepBackBtn = document.getElementById('btn-step-back');
        const stepFwdBtn = document.getElementById('btn-step-fwd');
        const fr = findBtn.getBoundingClientRect();
        const pr = profRow.getBoundingClientRect();
        return {
            rightScrollHeight: rp.scrollHeight,
            rightClientHeight: rp.clientHeight,
            findBottom: fr.bottom,
            profilesTop: pr.top,
            findStrictlyAboveProfiles: fr.bottom <= pr.top + 4,
            findHasPulseBeforeClick: findBtn.classList.contains('guide-pulse'),
            waveformHeight: wfCanvas ? wfCanvas.getBoundingClientRect().height : 0,
            hasWaveScrollbar: Boolean(sb && thumb && sb.getBoundingClientRect().height > 0),
            snapActive: snapBtn ? snapBtn.classList.contains('active') : false,
            hasMarkIn: Boolean(markInBtn),
            hasMarkOut: Boolean(markOutBtn),
            hasStepBack: Boolean(stepBackBtn),
            hasStepFwd: Boolean(stepFwdBtn),
            wtcSilChecked: document.getElementById('chk-cut-silences').checked,
            wtcFilChecked: document.getElementById('chk-cut-fillers').checked,
            wtcUnnChecked: document.getElementById('chk-cut-unnecessary').checked
        };
    }""")

    # Test +1 Frame and -1 Frame transport buttons
    page.evaluate("() => { const v = document.getElementById('preview-video'); v.currentTime = 5.0; }")
    page.wait_for_timeout(120)
    t_before_step = page.evaluate("() => document.getElementById('preview-video').currentTime")
    page.locator("#btn-step-fwd").click()
    page.wait_for_timeout(120)
    t_after_fwd = page.evaluate("() => document.getElementById('preview-video').currentTime")
    page.locator("#btn-step-back").click()
    page.wait_for_timeout(120)
    t_after_back = page.evaluate("() => document.getElementById('preview-video').currentTime")

    # Set Mark In { (I) at 6.0s and Mark Out } (O) at 14.0s for crisp Premiere bracket
    page.evaluate("() => { const v = document.getElementById('preview-video'); v.currentTime = 6.0; }")
    page.wait_for_timeout(100)
    page.keyboard.press("i")
    page.wait_for_timeout(100)
    page.evaluate("() => { const v = document.getElementById('preview-video'); v.currentTime = 14.0; }")
    page.wait_for_timeout(100)
    page.keyboard.press("o")
    page.wait_for_timeout(150)
    in_out_pill_visible = page.evaluate("() => !document.getElementById('wave-range-pill').hidden")
    page.evaluate("() => { document.getElementById('transcript-scroll').scrollTop = 0; }")
    page.wait_for_timeout(180)
    # Wait for any toast to hide for clean screenshot
    page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.hidden = true; }")

    # --- Screenshot 2: Classic Paper + Find Proposed Cuts at TOP + Bottom-Up Waveform + { } Bracket ---
    shot2 = shot_dir / "cutking_v25_classic_premiere.png"
    page.screenshot(path=str(shot2), full_page=False)

    # Clear range pill and click Find Proposed Cuts -> assert pulse STOPS!
    page.locator("#btn-wave-clear-range").click()
    page.wait_for_timeout(80)
    with page.expect_response(lambda r: "/api/propose" in r.url and r.status == 200, timeout=15000) as prop_resp:
        page.locator("#btn-find-proposals").click()
    prop_json = prop_resp.value.json()
    proposals_count = len(prop_json.get("proposed_cuts") or [])
    page.wait_for_timeout(180)
    find_has_pulse_after_click = page.evaluate("() => document.getElementById('btn-find-proposals').classList.contains('guide-pulse')")

    # Apply first 2 proposals so both applied & proposed cuts show nicely
    if proposals_count >= 2:
        apply_ids = [c["id"] for c in prop_json["proposed_cuts"][:2]]
        page.evaluate("""async (ids) => {
            await fetch('/api/proposals/apply', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ cut_ids: ids })
            });
        }""", apply_ids)
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".w[data-id]", timeout=15000)
        page.wait_for_timeout(300)

    # ================================================================
    # PHASE 5: Strict 0.0px Zero-Jump Checks Across ALL Interactions
    # ================================================================
    scroll_metrics = page.evaluate("""() => {
        const sc = document.getElementById('transcript-scroll');
        return { scrollHeight: sc.scrollHeight, clientHeight: sc.clientHeight };
    }""")
    page.evaluate("() => { document.getElementById('transcript-scroll').scrollTop = 180; }")
    page.wait_for_timeout(120)
    base_scroll = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")

    word_info = page.evaluate("""() => {
        const sc = document.getElementById('transcript-scroll');
        const sr = sc.getBoundingClientRect();
        const spans = Array.from(document.querySelectorAll('.w[data-id]'));
        const vis = [];
        for (const el of spans) {
            const r = el.getBoundingClientRect();
            if (r.top >= sr.top + 48 && r.bottom <= sr.bottom - 48) {
                vis.push({
                    id: Number(el.dataset.id),
                    text: el.textContent,
                    isCut: el.classList.contains('is-cut'),
                    left: r.left, right: r.right, top: r.top, bottom: r.bottom
                });
            }
        }
        return vis;
    }""")
    assert len(word_info) >= 16, f"Expected >=16 visible words mid-scroll, got {len(word_info)}"
    vis_ids = [w["id"] for w in word_info]
    neighbor_ids = vis_ids[:24]

    # Single word clicks
    step = max(1, (len(vis_ids) - 2) // 5)
    click_ids = [vis_ids[1 + i * step] for i in range(5)]
    max_click_scroll_delta = 0.0
    max_click_rect_delta = 0.0
    for wid in click_ids:
        before_rects = snapshot_neighbors(page, neighbor_ids)
        page.locator(f'.w[data-id="{wid}"]').click()
        page.wait_for_timeout(90)
        after_scroll = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
        max_click_scroll_delta = max(max_click_scroll_delta, abs(after_scroll - base_scroll))
        max_click_rect_delta = max(max_click_rect_delta, compare_snapshots(before_rects, snapshot_neighbors(page, neighbor_ids)))
        page.keyboard.press("Escape")
        page.wait_for_timeout(40)

    # Multi-word drag selection (8 words)
    start_w = word_info[1]
    end_w = word_info[8]
    before_drag_rects = snapshot_neighbors(page, neighbor_ids)
    page.mouse.move((start_w["left"] + start_w["right"]) / 2, (start_w["top"] + start_w["bottom"]) / 2)
    page.mouse.down(button="left")
    page.mouse.move((end_w["left"] + end_w["right"]) / 2, (end_w["top"] + end_w["bottom"]) / 2, steps=12)
    page.mouse.up(button="left")
    page.wait_for_timeout(120)
    drag_scroll_delta = abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_scroll)
    drag_rect_delta = compare_snapshots(before_drag_rects, snapshot_neighbors(page, neighbor_ids))
    drag_sel_state = page.evaluate("""() => ({
        selectedCount: document.querySelectorAll('.w.is-selected').length,
        popHidden: document.getElementById('word-popover').hidden
    })""")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)

    # Cut & Restore
    max_edit_scroll_delta = 0.0
    max_edit_rect_delta = 0.0
    cut_targets = [w["id"] for w in word_info if not w["isCut"]][2:4]
    for wid in cut_targets:
        before_rects = snapshot_neighbors(page, neighbor_ids)
        page.locator(f'.w[data-id="{wid}"]').click()
        page.wait_for_timeout(120)
        try:
            with page.expect_response(lambda r: "/api/edit/" in r.url, timeout=8000) as cw_resp:
                page.locator("#wp-cut").click()
            assert "/api/edit/cut-words" in cw_resp.value.url and cw_resp.value.status == 200, f"Unexpected edit call: {cw_resp.value.url} {cw_resp.value.status}: {cw_resp.value.text()}"
        except Exception as exc:
            diag = page.evaluate("""() => ({
                popHidden: document.getElementById('word-popover')?.hidden,
                wpTitle: document.getElementById('wp-title')?.textContent,
                selected: document.querySelectorAll('.w.is-selected').length,
                toast: document.getElementById('toast')?.textContent,
                wpCutHidden: document.getElementById('wp-cut')?.hidden,
                wpCutDisabled: document.getElementById('wp-cut')?.disabled,
                wpCutRect: (() => {
                    const r = document.getElementById('wp-cut')?.getBoundingClientRect();
                    return r ? { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } : null;
                })(),
                hitEl: (() => {
                    const r = document.getElementById('wp-cut')?.getBoundingClientRect();
                    if (!r) return null;
                    const el = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2);
                    return el ? (el.tagName + '#' + el.id + '.' + el.className) : null;
                })(),
            })""")
            raise RuntimeError(f"wp-cut failed on wid={wid}: {exc} DIAG={json.dumps(diag)} CONSOLE={console_errors} PAGE={page_errors} FAILED={failed_requests}") from exc
        page.wait_for_timeout(100)
        max_edit_scroll_delta = max(max_edit_scroll_delta, abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_scroll))
        max_edit_rect_delta = max(max_edit_rect_delta, compare_snapshots(before_rects, snapshot_neighbors(page, neighbor_ids)))
    before_rects = snapshot_neighbors(page, neighbor_ids)
    page.locator(f'.w[data-id="{cut_targets[0]}"]').click()
    page.wait_for_timeout(80)
    with page.expect_response(lambda r: "/api/edit/restore-words" in r.url and r.status == 200, timeout=8000):
        page.locator("#wp-restore").click()
    page.wait_for_timeout(100)
    max_edit_scroll_delta = max(max_edit_scroll_delta, abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_scroll))
    max_edit_rect_delta = max(max_edit_rect_delta, compare_snapshots(before_rects, snapshot_neighbors(page, neighbor_ids)))

    # Proposal toggle
    max_prop_scroll_delta = 0.0
    prop_toggled = False
    if page.locator("#btn-proposals-toggle").is_visible():
        page.locator("#btn-proposals-toggle").click()
        page.wait_for_timeout(140)
        base_prop_scroll = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
        with page.expect_response(lambda r: "/api/proposals/status" in r.url and r.status == 200):
            page.locator("#proposals-list .proposal-row button").nth(1).click()
        page.wait_for_timeout(100)
        max_prop_scroll_delta = max(max_prop_scroll_delta, abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_prop_scroll))
        with page.expect_response(lambda r: "/api/proposals/status" in r.url and r.status == 200):
            page.locator("#proposals-list .proposal-row button").nth(1).click()
        page.wait_for_timeout(100)
        max_prop_scroll_delta = max(max_prop_scroll_delta, abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_prop_scroll))
        prop_toggled = True
        page.locator("#btn-proposals-toggle").click()
        page.wait_for_timeout(100)

    # Profile switch
    page.evaluate("() => { document.getElementById('transcript-scroll').scrollTop = 180; }")
    page.wait_for_timeout(80)
    base_prof_scroll = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    max_prof_scroll_delta = 0.0
    for prof_name in ["Snappy", "Relaxed", "Headphone Smooth"]:
        with page.expect_response(lambda r: "/api/settings" in r.url and r.status == 200):
            page.locator(".profile-pill", has_text=prof_name).first.click()
        page.wait_for_timeout(120)
        max_prof_scroll_delta = max(max_prof_scroll_delta, abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_prof_scroll))

    # View popup zero-jump: Classic '98, Warm Sepia, Rainbow Lines, Alternating Lines, spacing, Volume Rainbow!
    page.evaluate("() => { document.getElementById('transcript-scroll').scrollTop = 180; }")
    page.wait_for_timeout(100)
    base_view_scroll = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    view_before_rects = snapshot_neighbors(page, neighbor_ids)
    max_view_scroll_delta = 0.0
    max_view_rect_delta = 0.0
    page.locator("#btn-view-pop").click()
    page.wait_for_timeout(120)

    for theme_label in ["Classic '98", "Warm Sepia"]:
        page.locator("#theme-grid button", has_text=theme_label).click()
        page.wait_for_timeout(100)
        max_view_scroll_delta = max(max_view_scroll_delta, abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_view_scroll))
        max_view_rect_delta = max(max_view_rect_delta, compare_snapshots(view_before_rects, snapshot_neighbors(page, neighbor_ids)))

    for lc_val in ["rainbow", "alternating"]:
        page.locator(f'#seg-line-colors button[data-lc="{lc_val}"]').click()
        page.wait_for_timeout(110)
        max_view_scroll_delta = max(max_view_scroll_delta, abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_view_scroll))
        max_view_rect_delta = max(max_view_rect_delta, compare_snapshots(view_before_rects, snapshot_neighbors(page, neighbor_ids)))

    spacing_scroll_deltas = {}
    for lh_val in ["1.35", "1.90", "2.30"]:
        page.locator(f'#seg-line-height button[data-lh="{lh_val}"]').click()
        page.wait_for_timeout(90)
        spacing_scroll_deltas[lh_val] = abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - base_view_scroll)

    # Restore Normal spacing first, snapshot, then toggle Volume Rainbow and verify 0.0px shift!
    page.locator('#seg-line-height button[data-lh="1.55"]').click()
    page.wait_for_timeout(120)
    rainbow_before_scroll = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    rainbow_before_rects = snapshot_neighbors(page, neighbor_ids)
    page.locator('#seg-wave-color button[data-wc="rainbow"]').click()
    page.wait_for_timeout(140)
    wave_rainbow_scroll_delta = abs(page.evaluate("() => document.getElementById('transcript-scroll').scrollTop") - rainbow_before_scroll)
    wave_rainbow_rect_delta = compare_snapshots(rainbow_before_rects, snapshot_neighbors(page, neighbor_ids))

    # ================================================================
    # PHASE 6: Deep-Zoom Waveform Slice API + HH:MM:SS:FF Ruler Screenshot
    # ================================================================
    page.locator('#seg-line-colors button[data-lc="off"]').click()
    page.locator("#theme-grid button", has_text="Classic Paper").click()
    page.wait_for_timeout(150)

    # Deep zoom into ~5.5s window around 10s so HH:MM:SS:FF ruler AND slice fetch trigger!
    waveform_slice_urls.clear()
    page.evaluate("""() => {
        const wf = window.CutKingWaveformInstance;
        const targetSpan = Math.min(wf.duration, 5.5);
        const factor = targetSpan / Math.max(0.5, wf.duration);
        wf.fit();
        wf.zoomBy(factor, 10.5);
        wf.setViewStart(8.0);
    }""")
    page.wait_for_timeout(600)
    zoom_view_state = page.evaluate("() => window.CutKingWaveformInstance.getViewState()")
    page.evaluate("() => { document.getElementById('transcript-scroll').scrollTop = 0; const t = document.getElementById('toast'); if (t) t.hidden = true; }")
    page.wait_for_timeout(160)

    # --- Screenshot 3: Zoomed Volume Rainbow Waveform + HH:MM:SS:FF Ruler + View Popup Open ---
    shot3 = shot_dir / "cutking_v25_rainbow_wave_zoom.png"
    page.screenshot(path=str(shot3), full_page=False)

    # ================================================================
    # PHASE 7: v2.6 Upgrades (dB tooltip, stop-on-click, Play/Pause,
    #          Cut/Restore buttons, Shift-extend, edge auto-scroll,
    #          paragraphs invariant, Jules Webpage)
    # ================================================================
    page.locator("#btn-view-pop").click()
    page.wait_for_timeout(120)

    # 7a. Hover waveform shows time index AND dB on line 2
    wf_box = page.locator("#waveform-canvas").bounding_box()
    page.mouse.move(wf_box["x"] + wf_box["width"] * 0.28, wf_box["y"] + wf_box["height"] * 0.65)
    page.wait_for_timeout(120)
    v26_tooltip = page.evaluate("""() => {
        const tip = document.getElementById('wave-tooltip');
        return {
            hidden: tip.hidden,
            text: tip.textContent,
            timeText: tip.querySelector('.wt-time')?.textContent || '',
            dbText: tip.querySelector('.wt-db')?.textContent || ''
        };
    }""")

    # 7b. Natural paragraphs preserved across applying silence cuts
    para_count_before = page.evaluate("() => document.querySelectorAll('#transcript-content .paragraph-text').length")
    page.evaluate("""() => {
        document.getElementById('transcript-scroll').scrollTop = 0;
    }""")
    page.wait_for_timeout(80)
    # Screenshot v2.6 #1: Natural paragraphs + Volume Rainbow + 2-line time/dB hover tooltip + Play/Cut/Restore
    shot_v26_main = shot_dir / "cutking_v26_paragraphs_tooltip.png"
    page.screenshot(path=str(shot_v26_main), full_page=False)

    # 7c. Play/Pause toggle & click bottom bar stops playback
    page.locator("#btn-play-pause").click()
    page.wait_for_timeout(280)
    play_state_active = page.evaluate("""() => ({
        label: document.getElementById('play-pause-label')?.textContent,
        pauseHidden: document.getElementById('icon-pause')?.hidden,
        playHidden: document.getElementById('icon-play')?.hidden
    })""")
    page.mouse.click(wf_box["x"] + wf_box["width"] * 0.5, wf_box["y"] + wf_box["height"] * 0.65)
    page.wait_for_timeout(200)
    play_state_after_click = page.evaluate("""() => ({
        label: document.getElementById('play-pause-label')?.textContent,
        pauseHidden: document.getElementById('icon-pause')?.hidden,
        playHidden: document.getElementById('icon-play')?.hidden
    })""")

    # 7d. Timeline drag selection + Shift+Click extend + bottom-bar Cut & Restore buttons
    page.evaluate("""() => {
        const wf = window.CutKingWaveformInstance;
        wf.fit();
        wf.setMarks(10.0, 11.0);
    }""")
    page.wait_for_timeout(120)
    sel_before_shift = page.evaluate("() => window.CutKingWaveformInstance.getSelection()")
    x14 = wf_box["x"] + (14.0 / page.evaluate("() => window.CutKingWaveformInstance.duration")) * wf_box["width"]
    y_mid = wf_box["y"] + wf_box["height"] * 0.65
    page.keyboard.down("Shift")
    page.mouse.click(x14, y_mid)
    page.keyboard.up("Shift")
    page.wait_for_timeout(140)
    sel_after_shift = page.evaluate("() => window.CutKingWaveformInstance.getSelection()")
    cut_btn_enabled = not page.locator("#btn-sel-cut").is_disabled()
    with page.expect_response(lambda r: "/api/edit/cut-range" in r.url and r.status == 200, timeout=8000):
        page.locator("#btn-sel-cut").click()
    page.wait_for_timeout(150)

    # Move playhead inside the newly cut 10..14s range -> bottom-bar Restore must enable & work!
    page.evaluate("() => { window.CutKingWaveformInstance.onSeek(12.0, { dragging: false }); }")
    page.wait_for_timeout(150)
    restore_btn_enabled = not page.locator("#btn-sel-restore").is_disabled()
    with page.expect_response(lambda r: "/api/edit/restore-range" in r.url and r.status == 200, timeout=8000):
        page.locator("#btn-sel-restore").click()
    page.wait_for_timeout(150)

    para_count_after_cuts = page.evaluate("() => document.querySelectorAll('#transcript-content .paragraph-text').length")

    # 7e. Edge auto-scroll when dragging past right margin of zoomed timeline
    page.evaluate("""() => {
        const wf = window.CutKingWaveformInstance;
        wf.fit();
        wf.zoomBy(6.0 / Math.max(1.0, wf.duration), 5.0);
        wf.setViewStart(2.0);
    }""")
    page.wait_for_timeout(150)
    edge_view_before = page.evaluate("() => window.CutKingWaveformInstance.getViewState().viewStart")
    page.mouse.move(wf_box["x"] + wf_box["width"] * 0.5, wf_box["y"] + wf_box["height"] * 0.65)
    page.mouse.down(button="left")
    page.mouse.move(wf_box["x"] + wf_box["width"] - 4, wf_box["y"] + wf_box["height"] * 0.65, steps=6)
    page.wait_for_timeout(520)
    edge_view_after = page.evaluate("() => window.CutKingWaveformInstance.getViewState().viewStart")
    page.mouse.up(button="left")
    page.wait_for_timeout(100)

    # 7f. v2.7: Default min pause around filler = 0.00s, 6-line breaks ON by default,
    #     right-click bottom bar smoothly scrolls left transcript over ~0.5s
    v27_defaults = page.evaluate("""() => ({
        fillerMinPause: Number(document.getElementById('sl-filler-min-pause')?.value ?? -1),
        break6Checked: Boolean(document.getElementById('chk-break-6-lines')?.checked),
        breakCount: document.querySelectorAll('#transcript-content .visual-line-break').length,
        hasAdvisorySetter: typeof window.CutKingWaveformInstance?.advisorySpans !== 'undefined'
    })""")
    page.evaluate("() => { window.CutKingWaveformInstance.fit(); document.getElementById('transcript-scroll').scrollTop = 0; }")
    page.wait_for_timeout(160)
    # Right-click near ~82% across the full waveform timeline -> should smooth-scroll transcript down over ~0.5s!
    jump_scroll_before = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    page.mouse.click(wf_box["x"] + wf_box["width"] * 0.82, wf_box["y"] + wf_box["height"] * 0.65, button="right")
    page.wait_for_timeout(160)
    jump_scroll_mid = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    page.wait_for_timeout(560)
    jump_scroll_after = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    shot_v27 = shot_dir / "cutking_v27_breaks_and_jump.png"
    page.screenshot(path=str(shot_v27), full_page=False)

    # 7h. v2.8: Hidden Profanity controls, zero right-pane overflow, disclaimer, & Seek -> smooth scroll
    page.evaluate("() => { document.getElementById('transcript-scroll').scrollTop = 0; }")
    page.wait_for_timeout(120)
    v28_state = page.evaluate("""() => {
        const rp = document.getElementById('right-pane');
        const bodyText = document.body.innerText.toLowerCase();
        const adv = document.querySelector('details.advanced-box');
        return {
            hasProfCheck: Boolean(document.getElementById('chk-cut-profanity')),
            profCheckedDefault: Boolean(document.getElementById('chk-cut-profanity')?.checked),
            beepModeActive: Boolean(document.getElementById('btn-prof-mode-beep')?.classList.contains('active')),
            hasCutModeBtn: Boolean(document.getElementById('btn-prof-mode-cut')),
            hasBeepFreqSel: Boolean(document.getElementById('sel-beep-freq')),
            hasDisclaimer: Boolean(document.querySelector('.profanity-disclaimer')?.textContent?.includes('hidden')),
            rightScrollHeight: rp.scrollHeight,
            rightClientHeight: rp.clientHeight,
            leaksBadWords: ['sh' + 'it', 'fu' + 'ck', 'cu' + 'nt'].some(w => bodyText.includes(w)),
            advWasOpen: Boolean(adv?.open),
        };
    }""")
    # Open proposals drawer and click the LAST 'Seek' button -> must smoothly scroll transcript down!
    page.locator("#btn-proposals-toggle").click()
    page.wait_for_timeout(180)
    seek_scroll_before = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    page.locator("#proposals-list .proposal-row button", has_text="Seek").last.click()
    page.wait_for_timeout(160)
    seek_scroll_mid = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    page.wait_for_timeout(560)
    seek_scroll_after = page.evaluate("() => document.getElementById('transcript-scroll').scrollTop")
    shot_v28 = shot_dir / "cutking_v28_profanity_and_seek.png"
    page.screenshot(path=str(shot_v28), full_page=False)
    page.locator("#btn-proposals-toggle").click()
    page.wait_for_timeout(100)

    # 7g. Credits modal says 'Jules Webpage' (not 'Memorial Website')
    page.locator("#btn-credits").click()
    page.wait_for_timeout(150)
    credits_text = page.locator("#credits-modal-backdrop").inner_text()
    shot_v26_credits = shot_dir / "cutking_v26_credits_jules.png"
    page.screenshot(path=str(shot_v26_credits), full_page=False)
    page.locator("#btn-credits-ok").click()

    browser.close()

report = {
    "welcome_state": welcome_state,
    "pre_tr_state": pre_tr_state,
    "live_sync_base": live_sync_base,
    "center_loader_state": center_loader_state,
    "bees_fade_in_samples": bees_fade_in_samples,
    "bees_fade_out_samples": bees_fade_out_samples,
    "bees_canvas_hidden_after_fade": bees_canvas_hidden_after_fade,
    "initial_theme": initial_theme,
    "layout_metrics": layout_metrics,
    "step_times": {
        "before": t_before_step,
        "after_fwd": t_after_fwd,
        "after_back": t_after_back
    },
    "in_out_pill_visible": in_out_pill_visible,
    "proposals_count": proposals_count,
    "find_has_pulse_after_click": find_has_pulse_after_click,
    "scroll_metrics": scroll_metrics,
    "overflow_px": scroll_metrics["scrollHeight"] - scroll_metrics["clientHeight"],
    "max_click_scroll_delta": max_click_scroll_delta,
    "max_click_rect_delta": max_click_rect_delta,
    "drag_scroll_delta": drag_scroll_delta,
    "drag_rect_delta": drag_rect_delta,
    "drag_sel_state": drag_sel_state,
    "max_edit_scroll_delta": max_edit_scroll_delta,
    "max_edit_rect_delta": max_edit_rect_delta,
    "prop_toggled": prop_toggled,
    "max_prop_scroll_delta": max_prop_scroll_delta,
    "max_prof_scroll_delta": max_prof_scroll_delta,
    "max_view_scroll_delta": max_view_scroll_delta,
    "max_view_rect_delta": max_view_rect_delta,
    "spacing_scroll_deltas": spacing_scroll_deltas,
    "wave_rainbow_scroll_delta": wave_rainbow_scroll_delta,
    "wave_rainbow_rect_delta": wave_rainbow_rect_delta,
    "zoom_view_state": zoom_view_state,
    "waveform_slice_urls": waveform_slice_urls,
    "v26": {
        "tooltip": v26_tooltip,
        "para_count_before": para_count_before,
        "para_count_after_cuts": para_count_after_cuts,
        "play_state_active": play_state_active,
        "play_state_after_click": play_state_after_click,
        "sel_before_shift": sel_before_shift,
        "sel_after_shift": sel_after_shift,
        "cut_btn_enabled": cut_btn_enabled,
        "restore_btn_enabled": restore_btn_enabled,
        "edge_view_before": edge_view_before,
        "edge_view_after": edge_view_after,
        "credits_has_jules_webpage": "Jules Webpage" in credits_text,
        "credits_has_memorial": "Memorial Website" in credits_text,
    },
    "v27": {
        "defaults": v27_defaults,
        "jump_scroll_before": jump_scroll_before,
        "jump_scroll_mid": jump_scroll_mid,
        "jump_scroll_after": jump_scroll_after,
    },
    "v28": {
        "state": v28_state,
        "seek_scroll_before": seek_scroll_before,
        "seek_scroll_mid": seek_scroll_mid,
        "seek_scroll_after": seek_scroll_after,
    },
    "console_errors": console_errors,
    "page_errors": page_errors,
    "failed_requests": failed_requests,
    "screenshots": [str(shot1), str(shot2), str(shot3), str(shot4), str(shot_v26_main), str(shot_v26_credits), str(shot_v27), str(shot_v28)],
}
print("CUTKING_V25_UI_REPORT:" + json.dumps(report))
'''


def test_ui_zero_jump_and_visual_qa() -> None:
    tmp_dir = Path(__file__).resolve().parent / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    shot_dir = Path(os.environ.get("CUTKING_SCREENSHOT_DIR") or (tmp_dir / "screenshots"))
    shot_dir.mkdir(parents=True, exist_ok=True)

    prefs_path = REPO_ROOT / "data" / "ui_prefs.json"
    prefs_existed = prefs_path.is_file()
    prefs_backup = prefs_path.read_text(encoding="utf-8") if prefs_existed else None

    server_proc: subprocess.Popen[bytes] | None = None
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"

    try:
        if prefs_existed:
            prefs_path.unlink()

        video_path = _build_talking_head_mp4(tmp_dir)
        assert video_path.is_file() and video_path.stat().st_size > 100_000

        # Launch CutKing with NO initial video so we test the fresh Welcome brand screen first!
        server_proc = subprocess.Popen(
            [
                sys.executable,
                str(REPO_ROOT / "cutking.pyw"),
                "--headless",
                "--port",
                str(port),
            ],
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=_NO_WINDOW,
        )

        deadline = time.time() + 45.0
        while time.time() < deadline:
            if server_proc.poll() is not None:
                out, err = server_proc.communicate(timeout=5)
                raise RuntimeError(
                    f"CutKing server exited early (rc={server_proc.returncode}): "
                    f"{err.decode('utf-8', 'replace')}\n{out.decode('utf-8', 'replace')}"
                )
            try:
                health = _http_json(f"{base_url}/api/health", timeout=2.0)
                if health.get("status") == "ok":
                    expected_default_model = health.get("default_model")
                    assert health.get("version") == "2.5.0"
                    assert expected_default_model in {"tiny.en", "base.en", "small.en", "tiny", "base", "small", "medium", "large-v3-turbo"}
                    break
            except Exception:
                pass
            time.sleep(0.25)
        else:
            raise TimeoutError("Timed out waiting for CutKing headless server.")

        pw_python = _find_playwright_python()
        driver_script = tmp_dir / "pw_driver_v25.py"
        driver_script.write_text(_playwright_driver_code(), encoding="utf-8")

        proc = subprocess.run(
            [pw_python, str(driver_script), base_url, str(shot_dir), str(video_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=240,
            creationflags=_NO_WINDOW,
        )
        stdout_text = proc.stdout.decode("utf-8", "replace")
        stderr_text = proc.stderr.decode("utf-8", "replace")
        if proc.returncode != 0:
            raise RuntimeError(f"Playwright driver failed (rc={proc.returncode}):\n{stderr_text}\n{stdout_text}")

        report_line = next(
            (ln for ln in stdout_text.splitlines() if ln.startswith("CUTKING_V25_UI_REPORT:")),
            None,
        )
        assert report_line is not None, f"Missing report line:\n{stdout_text}\n{stderr_text}"
        report = json.loads(report_line.split("CUTKING_V25_UI_REPORT:", 1)[1])
        print("\n=== CUTKING V2.5 UI ZERO-JUMP QA REPORT ===")
        print(json.dumps(report, indent=2))

        # 1. Fresh Welcome Brand assertions
        ws = report["welcome_state"]
        assert ws["whisperLabel"] == expected_default_model, f"Expected default model {expected_default_model!r}, got {ws}"
        assert ws["openBtnHasPulse"] is True, f"Expected #btn-open-video guide-pulse: {ws}"
        assert ws["logoLoaded"] is True, f"Expected cutking-logo.png loaded: {ws}"
        assert ws["splashLoaded"] is True, f"Expected splash-art.png loaded: {ws}"

        # 2. Pre-transcription guided callout + LIVE model sync
        pt = report["pre_tr_state"]
        assert f"Transcribe Video ({expected_default_model})" in pt["calloutText"], f"Expected callout {expected_default_model}: {pt}"
        assert pt["calloutHasPulse"] is True, f"Expected #callout-transcribe guide-pulse: {pt}"
        assert pt["whisperHasPulse"] is True, f"Expected #btn-whisper-pop guide-pulse: {pt}"
        assert "Transcribe Video (base.en)" in report["live_sync_base"]["calloutText"]
        assert report["live_sync_base"]["whisperLabel"] == "base.en"

        # 3. Centered Loading Card + Rainbow Honey Bees Smooth Fade-In/Out
        cl = report["center_loader_state"]
        assert cl["visible"] is True, f"Expected centered loading card visible: {cl}"
        assert cl["logoLoaded"] is True

        fi = report["bees_fade_in_samples"]
        fo = report["bees_fade_out_samples"]
        assert max(fi) >= 0.90, f"Expected bees fade-in to reach >=0.90, got {fi}"
        assert any(0.0 < a < 0.95 for a in fi) or fi[0] >= 0.2, f"Expected smooth fade-in ramp, got {fi}"
        assert any(a < 0.95 for a in fo), f"Expected bees fade-out decay <0.95, got {fo}"
        assert fo[-1] <= 0.05, f"Expected bees faded out near 0.0, got {fo}"
        assert report["bees_canvas_hidden_after_fade"] is True

        # 4. Layout, Find Proposed Cuts TOP + Pulse, Premiere Waveform & Transport
        assert report["initial_theme"] == "classic-paper"
        lm = report["layout_metrics"]
        assert lm["rightScrollHeight"] <= lm["rightClientHeight"] + 1, f"Right pane overflows at 1440x900: {lm}"
        assert lm["findStrictlyAboveProfiles"] is True, f"#btn-find-proposals must sit above #profiles-row: {lm}"
        assert lm["findHasPulseBeforeClick"] is True, f"Expected #btn-find-proposals guide-pulse before click: {lm}"
        assert report["find_has_pulse_after_click"] is False, "Expected guide-pulse cleared after clicking Find Proposed Cuts"
        assert lm["waveformHeight"] >= 96, f"Expected tall Premiere waveform >=96px, got {lm['waveformHeight']}"
        assert lm["hasWaveScrollbar"] is True
        assert lm["snapActive"] is True
        assert lm["hasMarkIn"] is True and lm["hasMarkOut"] is True
        assert lm["hasStepBack"] is True and lm["hasStepFwd"] is True
        assert lm["wtcSilChecked"] is True and lm["wtcFilChecked"] is True and lm["wtcUnnChecked"] is False
        assert report["in_out_pill_visible"] is True
        assert report["proposals_count"] >= 3

        st = report["step_times"]
        assert st["after_fwd"] > st["before"] + 0.015, f"+1 Frame did not advance: {st}"
        assert abs(st["after_back"] - st["before"]) < 0.06, f"-1 Frame did not return near start: {st}"

        # 5. Strict 0.0px Zero-Jump assertions
        assert report["overflow_px"] > 150
        assert report["max_click_scroll_delta"] == 0
        assert report["max_click_rect_delta"] < 0.5
        assert report["drag_scroll_delta"] == 0
        assert report["drag_rect_delta"] < 0.5
        assert report["drag_sel_state"]["selectedCount"] >= 6
        assert not report["drag_sel_state"]["popHidden"]
        assert report["max_edit_scroll_delta"] == 0
        assert report["max_edit_rect_delta"] < 0.5
        assert report["prop_toggled"] is True
        assert report["max_prop_scroll_delta"] == 0
        assert report["max_prof_scroll_delta"] == 0
        assert report["max_view_scroll_delta"] == 0
        assert report["max_view_rect_delta"] < 0.5
        for lh_key, sd in report["spacing_scroll_deltas"].items():
            assert sd == 0, f"Spacing switch {lh_key} jumped scrollTop by {sd}"
        assert report["wave_rainbow_scroll_delta"] == 0
        assert report["wave_rainbow_rect_delta"] < 0.5

        # 6. Deep zoom slice API call + HH:MM:SS:FF ruler range
        zvs = report["zoom_view_state"]
        assert zvs["viewEnd"] - zvs["viewStart"] <= 15.0, f"Expected zoomed span <=15s for HH:MM:SS:FF ruler: {zvs}"
        assert len(report["waveform_slice_urls"]) >= 1, "Expected deep zoom to call /api/waveform/{id}?start=...&end=..."

        # 6b. v2.6 upgrade assertions
        v26 = report["v26"]
        assert not v26["tooltip"]["hidden"], f"Expected hover tooltip visible: {v26}"
        assert "dB" in v26["tooltip"]["dbText"], f"Expected dB readout on line 2: {v26['tooltip']}"
        assert v26["para_count_before"] >= 2, f"Expected natural multi-paragraph transcript: {v26}"
        assert v26["para_count_after_cuts"] == v26["para_count_before"], f"Cuts altered paragraph breaks: {v26}"
        assert v26["play_state_active"]["label"] == "Pause", f"Expected Pause label while playing: {v26['play_state_active']}"
        assert v26["play_state_after_click"]["label"] == "Play", f"Expected Play after clicking bottom bar: {v26['play_state_after_click']}"
        assert v26["sel_after_shift"]["end"] > v26["sel_before_shift"]["end"] + 1.5, f"Shift+Click did not extend selection: {v26}"
        assert v26["cut_btn_enabled"] is True, "Expected bottom-bar Cut enabled on timeline selection"
        assert v26["restore_btn_enabled"] is True, "Expected bottom-bar Restore enabled on cut at playhead"
        assert v26["edge_view_after"] > v26["edge_view_before"] + 0.2, f"Edge drag did not auto-scroll timeline: {v26}"
        assert v26["credits_has_jules_webpage"] is True, "Expected 'Jules Webpage' in Credits modal"
        assert v26["credits_has_memorial"] is False, "Unexpected 'Memorial Website' still in Credits modal"

        # 6c. v2.7 upgrade assertions
        v27 = report["v27"]
        assert abs(v27["defaults"]["fillerMinPause"] - 0.0) < 1e-6, f"Expected default filler min pause 0.00s: {v27}"
        assert v27["defaults"]["break6Checked"] is True, f"Expected break_every_6_lines checked by default: {v27}"
        assert v27["jump_scroll_after"] > v27["jump_scroll_before"] + 50, f"Right-click waveform did not scroll transcript: {v27}"

        # 6d. v2.8 upgrade assertions (Hidden profanity filter, Beep/Cut, Seek -> smooth scroll)
        v28 = report["v28"]
        vs = v28["state"]
        assert vs["hasProfCheck"] is True and vs["profCheckedDefault"] is False
        assert vs["beepModeActive"] is True and vs["hasCutModeBtn"] is True
        assert vs["hasBeepFreqSel"] is True and vs["hasDisclaimer"] is True
        assert vs["leaksBadWords"] is False, f"UI leaked raw profanity words: {vs}"
        assert vs["rightScrollHeight"] <= vs["rightClientHeight"] + 1, f"Right pane overflows @ 1440x900 after v2.8: {vs}"
        assert v28["seek_scroll_after"] > v28["seek_scroll_before"] + 50, f"Seek button did not scroll transcript: {v28}"

        # 7. Zero errors & valid screenshots
        assert report["console_errors"] == [], f"Console errors: {report['console_errors']}"
        assert report["page_errors"] == [], f"Page errors: {report['page_errors']}"
        assert report["failed_requests"] == [], f"Failed requests: {report['failed_requests']}"

        for sp in report["screenshots"]:
            p = Path(sp)
            assert p.is_file() and p.stat().st_size > 20_000, f"Screenshot missing or too small: {sp}"

    finally:
        if server_proc is not None and server_proc.poll() is None:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(server_proc.pid)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=_NO_WINDOW,
                )
            else:
                server_proc.terminate()
            try:
                server_proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                server_proc.kill()
                server_proc.wait(timeout=5)
        if prefs_existed and prefs_backup is not None:
            prefs_path.write_text(prefs_backup, encoding="utf-8")
        elif not prefs_existed and prefs_path.exists():
            prefs_path.unlink(missing_ok=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)

    close_deadline = time.time() + 3.0
    while time.time() < close_deadline and _port_open(port):
        time.sleep(0.15)
    assert not _port_open(port), f"Orphan server still listening on port {port}"
