"""Comprehensive v1.4 QA: 7 viewports x {light, dark} x 11 views, rendered-DOM contrast audit,
horizontal overflow, console errors, tap targets <48px, scrollbar counts, and OA0758 rebound check.
Uses a clean temp SQLite DB so Welcome/Beat never show stale 'Last used', '1 saved', or '1 revisit'.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "qa_v14_screenshots"
CHROME = Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright\chromium-1148\chrome-win\chrome.exe"))
PORT, CDP_PORT = 8061, 9261
BASE = f"http://127.0.0.1:{PORT}"

VIEWPORTS = [
    (360, 640, 2, True),
    (390, 844, 2, True),
    (768, 1024, 1, True),
    (1024, 768, 1, False),
    (1366, 768, 1, False),
    (1920, 1080, 1, False),
    (2560, 1440, 1, False),
]

CONTRAST_JS = r"""
(() => {
  function parseColor(str) {
    if (!str) return null;
    const m = str.match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,\/\s]+([\d.]+))?\s*\)/);
    if (!m) return null;
    return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
  }
  function blend(fg, bg) {
    const a = fg[3];
    return [
      fg[0] * a + bg[0] * (1 - a),
      fg[1] * a + bg[1] * (1 - a),
      fg[2] * a + bg[2] * (1 - a),
      1,
    ];
  }
  function lum(rgb) {
    const f = (c) => {
      const s = c / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
  }
  function ratio(a, b) {
    const l1 = lum(a), l2 = lum(b);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    const tag = el.tagName.toLowerCase();
    if (["script", "style", "svg", "option"].includes(tag)) return false;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    // Skip elements fully off-screen or hidden in closed details
    if (el.closest("details:not([open])") && !el.closest("summary")) return false;
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const cs = getComputedStyle(cur);
      if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) === 0) return false;
      cur = cur.parentElement;
    }
    return true;
  }
  function effectiveBg(el) {
    const stack = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const c = parseColor(getComputedStyle(cur).backgroundColor);
      if (c && c[3] > 0) stack.push(c);
      if (c && c[3] >= 0.999) break;
      cur = cur.parentElement;
    }
    let bg = [255, 255, 255, 1];
    const themeBg = parseColor(getComputedStyle(document.body).backgroundColor);
    if (themeBg && themeBg[3] >= 0.999) bg = themeBg;
    for (let i = stack.length - 1; i >= 0; i--) {
      bg = blend(stack[i], bg);
    }
    return bg;
  }
  function hex(rgb) {
    return "#" + rgb.slice(0, 3).map((x) => Math.round(x).toString(16).padStart(2, "0")).join("");
  }
  const fails = [];
  let checked = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const txt = (node.nodeValue || "").trim();
    if (!txt) continue;
    const el = node.parentElement;
    if (!isVisible(el)) continue;
    if (el.closest("svg")) continue;
    const cs = getComputedStyle(el);
    const fgRaw = parseColor(cs.color);
    if (!fgRaw) continue;
    const bg = effectiveBg(el);
    const fg = fgRaw[3] < 1 ? blend(fgRaw, bg) : fgRaw;
    const cr = ratio(fg, bg);
    const fs = parseFloat(cs.fontSize) || 16;
    const fw = parseInt(cs.fontWeight, 10) || 400;
    const isLarge = fs >= 24 || (fs >= 18.66 && fw >= 700);
    const req = isLarge ? 3.0 : 4.5;
    checked++;
    if (cr < req - 0.01) {
      fails.push({
        text: txt.slice(0, 36),
        tag: el.tagName.toLowerCase(),
        cls: (el.className || "").toString().slice(0, 40),
        fg: hex(fg),
        bg: hex(bg),
        ratio: Number(cr.toFixed(2)),
        req,
        fs: Number(fs.toFixed(1)),
      });
    }
  }
  // Dedupe by (cls, fg, bg) keeping worst
  const uniq = {};
  for (const f of fails) {
    const k = f.tag + "|" + f.cls + "|" + f.fg + "|" + f.bg;
    if (!uniq[k] || f.ratio < uniq[k].ratio) uniq[k] = f;
  }
  const worst = Object.values(uniq).sort((a, b) => a.ratio - b.ratio).slice(0, 8);
  return { checked, fail_nodes: fails.length, unique_pairs: Object.keys(uniq).length, worst };
})()
"""

METRICS_JS = r"""
(() => {
  const sw = document.documentElement.scrollWidth;
  const iw = window.innerWidth;
  const docScrollY = document.documentElement.scrollHeight > window.innerHeight + 2;
  const innerScrolls = [];
  for (const el of document.querySelectorAll("*")) {
    const cs = getComputedStyle(el);
    if (el === document.documentElement || el === document.body) continue;
    if ((cs.overflowY === "auto" || cs.overflowY === "scroll") && el.scrollHeight > el.clientHeight + 2) {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && cs.display !== "none" && cs.visibility !== "hidden") {
        innerScrolls.push(el.id || (el.className || "").toString().split(" ")[0] || el.tagName);
      }
    }
  }
  const smallTaps = [];
  for (const el of document.querySelectorAll("button, a, select, input[type='checkbox'], input[type='radio'], summary")) {
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    if (el.closest("details:not([open])") && !el.closest("summary")) continue;
    if (el.closest("svg")) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (el.tagName.toLowerCase() === "a" && el.closest("p, li, td")) continue; // inline text links
    if (r.height < 47.5) {
      smallTaps.push({ tag: el.tagName.toLowerCase(), id: el.id || "", txt: (el.textContent || "").trim().slice(0, 24), w: Math.round(r.width), h: Math.round(r.height) });
    }
  }
  return {
    sw, iw, overflow: sw > iw,
    scrollbars: (docScrollY ? 1 : 0) + innerScrolls.length,
    docScrollY,
    innerScrolls,
    smallTapCount: smallTaps.length,
    smallTaps: smallTaps.slice(0, 6),
  };
})()
"""


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self._id = 0
        self.console_errors: list[str] = []
        self.exceptions: list[str] = []
        self._pending: dict[int, asyncio.Future] = {}
        self._task = asyncio.create_task(self._loop())

    async def _loop(self):
        async for raw in self.ws:
            m = json.loads(raw)
            if "id" in m:
                f = self._pending.pop(m["id"], None)
                if f and not f.done():
                    if "error" in m:
                        f.set_exception(RuntimeError(str(m["error"])))
                    else:
                        f.set_result(m.get("result", {}))
            elif m.get("method") == "Runtime.exceptionThrown":
                self.exceptions.append(m["params"].get("exceptionDetails", {}).get("text", "exc"))
            elif m.get("method") == "Runtime.consoleAPICalled" and m["params"].get("type") == "error":
                self.console_errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in m["params"].get("args", [])))

    async def call(self, m: str, p: dict | None = None):
        self._id += 1
        cid = self._id
        f = asyncio.get_running_loop().create_future()
        self._pending[cid] = f
        await self.ws.send(json.dumps({"id": cid, "method": m, "params": p or {}}))
        return await asyncio.wait_for(f, timeout=25)

    async def eval(self, expr: str):
        r = await self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in r:
            raise RuntimeError(str(r["exceptionDetails"]))
        return r.get("result", {}).get("value")

    async def wait_for(self, cond: str, timeout: float = 12.0):
        dl = time.time() + timeout
        while time.time() < dl:
            if await self.eval(f"Boolean({cond})"):
                return
            await asyncio.sleep(0.12)
        raise AssertionError(f"Timeout: {cond}")

    async def set_theme(self, theme: str):
        await self.eval(f'localStorage.setItem("cc_theme", "{theme}"); if (window.CC_UI) window.CC_UI.applyTheme("{theme}"); else document.documentElement.setAttribute("data-theme", "{theme}");')
        await asyncio.sleep(0.08)

    async def capture(self, name: str, is_touch: bool):
        await asyncio.sleep(0.18)
        m = await self.eval(METRICS_JS)
        c = await self.eval(CONTRAST_JS)
        r = await self.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        (OUT / f"{name}.png").write_bytes(base64.b64decode(r["data"]))
        return {
            "view": name,
            "overflow": m["overflow"],
            "sw": m["sw"],
            "iw": m["iw"],
            "scrollbars": m["scrollbars"],
            "docScrollY": m["docScrollY"],
            "innerScrolls": m["innerScrolls"],
            "smallTaps": m["smallTapCount"] if is_touch else 0,
            "smallTapList": m["smallTaps"] if is_touch else [],
            "contrast_checked": c["checked"],
            "contrast_fail_nodes": c["fail_nodes"],
            "contrast_worst": c["worst"],
        }

    async def close(self):
        self._task.cancel()


def wait_http(url: str):
    for _ in range(60):
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"No response: {url}")


async def open_tab(url: str):
    req = urllib.request.Request(f"http://127.0.0.1:{CDP_PORT}/json/new?{url}", method="PUT")
    info = json.loads(urllib.request.urlopen(req, timeout=5).read().decode())
    ws = await websockets.connect(info["webSocketDebuggerUrl"], max_size=25 * 1024 * 1024)
    c = CDP(ws)
    await c.call("Page.enable")
    await c.call("Runtime.enable")
    await c.call("Browser.grantPermissions", {"permissions": ["geolocation"], "origin": BASE})
    await c.call("Emulation.setGeolocationOverride", {"latitude": 9.886453, "longitude": 78.094188, "accuracy": 12})
    return c, ws


def start_server(db_path: Path):
    code = (
        f"from pathlib import Path; import uvicorn; "
        f"from app.main import create_app; "
        f"uvicorn.run(create_app(Path(r'{db_path}'), '2026-07-31'), host='127.0.0.1', port={PORT}, log_level='warning')"
    )
    return subprocess.Popen(
        [sys.executable, "-c", code],
        cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


async def run_all():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mkdtemp(prefix="kp_v14_qa_"))
    clean_db = tmp / "clean.db"
    visit_db = tmp / "visit.db"

    sys.path.insert(0, str(ROOT))
    from app.config import CLEAN_DIR
    from app.db import seed_db
    seed_db(db_path=clean_db, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)
    shutil.copy2(clean_db, visit_db)

    chrome_proc = subprocess.Popen(
        [str(CHROME), "--headless=new", "--no-sandbox", f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={tmp / 'prof'}", "--no-first-run", "--disable-gpu", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    wait_http(f"http://127.0.0.1:{CDP_PORT}/json/version")

    results: list[dict] = []
    console_issues: list[str] = []
    exceptions_all: list[str] = []
    oa0758_check: dict = {}

    # Phase 1: Clean DB (welcome, beat, briefs, live_demo, analytics 4 tabs)
    srv = start_server(clean_db)
    wait_http(f"{BASE}/api/health")
    try:
        c, ws = await open_tab(f"{BASE}/")
        for w, h, dpr, is_touch in VIEWPORTS:
            await c.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": dpr, "mobile": is_touch})
            for theme in ("light", "dark"):
                tag = f"{w}x{h}_{theme}"
                # 1. Welcome (fresh localStorage, clean DB — NO Last used / 1 saved / 1 revisit!)
                await c.eval("try{window.dispatchEvent(new Event('beforeunload'));localStorage.clear();}catch(e){}")
                await c.eval(f'localStorage.setItem("cc_theme", "{theme}");')
                await c.call("Page.navigate", {"url": f"{BASE}/"})
                await c.wait_for("document.querySelector('#btn-open-bdm002') && document.getElementById('kp-stat-active') && !document.getElementById('kp-stat-active').innerText.includes('—')")
                await c.set_theme(theme)
                w_txt = await c.eval("document.body.innerText")
                assert "Last used" not in w_txt, f"Unexpected 'Last used' on clean welcome {tag}"
                assert "1 saved" not in w_txt, f"Unexpected '1 saved' on clean welcome {tag}"
                assert "1 revisit" not in w_txt, f"Unexpected '1 revisit' on clean welcome {tag}"
                results.append(await c.capture(f"{tag}_welcome", is_touch))

                # 2. Beat (BDM002)
                await c.eval("document.querySelector('#btn-open-bdm002').click()")
                await c.wait_for("document.querySelectorAll('.kp-beat-row').length >= 7")
                results.append(await c.capture(f"{tag}_beat", is_touch))

                # 3. Brief OA0812 (search & open via show all)
                await c.eval("""(() => {
                  const s = document.querySelector('#beat-search');
                  s.value = 'OA0812';
                  s.dispatchEvent(new Event('input', {bubbles:true}));
                })()""")
                await c.wait_for("document.querySelector('.kp-beat-row[data-outlet=\"OA0812\"]')", timeout=8)
                await c.eval("document.querySelector('.kp-beat-row[data-outlet=\"OA0812\"]').click()")
                await c.wait_for("document.body.innerText.includes('Meenakshi Traders') && document.querySelector('#btn-start-visit')")
                results.append(await c.capture(f"{tag}_brief_oa0812", is_touch))

                # 4. Brief OA0758 (rebound consistency check)
                await c.call("Page.navigate", {"url": f"{BASE}/?outlet=OA0758"})
                await c.wait_for("document.body.innerText.includes('OA0758') && document.querySelector('#btn-start-visit')")
                await c.set_theme(theme)
                oa_txt = await c.eval("document.getElementById('pane-detail').innerText")
                if not oa0758_check:
                    oa0758_check = {
                        "has_rebounded": "Rebounded" in oa_txt,
                        "no_steady_partner": "Steady partner" not in oa_txt,
                        "no_1150": "+1150%" not in oa_txt,
                    }
                assert "Rebounded" in oa_txt, f"OA0758 missing 'Rebounded' on {tag}: {oa_txt[:300]}"
                assert "Steady partner" not in oa_txt, f"OA0758 still says 'Steady partner' on {tag}"
                assert "+1150%" not in oa_txt, f"OA0758 still shows '+1150%' on {tag}"
                results.append(await c.capture(f"{tag}_brief_oa0758", is_touch))

                # 5. Live Board with DEMO replay
                await c.call("Page.navigate", {"url": f"{BASE}/live"})
                await c.wait_for("document.querySelector('#btn-demo-start')")
                await c.set_theme(theme)
                await c.eval("document.querySelector('#btn-demo-start').click()")
                await c.wait_for("document.querySelectorAll('.demo-row').length >= 1", timeout=10)
                await asyncio.sleep(0.5)
                results.append(await c.capture(f"{tag}_live_demo", is_touch))
                await c.eval("document.querySelector('#btn-demo-stop').click()")

                # 6-9. Analytics 4 tabs (navigate once, then click each tab so DOM truly switches)
                await c.call("Page.navigate", {"url": f"{BASE}/analytics#tab=overview"})
                await c.wait_for("document.querySelectorAll('.tab-btn').length === 4 && document.querySelector('#analytics-content .card:not(.skeleton-card)')", timeout=10)
                await c.set_theme(theme)
                for tab, marker in (
                    ("overview", "Revenue by month"),
                    ("outlets", "Visits vs value"),
                    ("bdms", "Coaching scorecard"),
                    ("quality", "Open duplicate"),
                ):
                    await c.eval(f"document.querySelector('[data-tab=\"{tab}\"]').click()")
                    await c.wait_for(f"document.querySelector('[data-tab=\"{tab}\"].active') && document.getElementById('analytics-content').innerText.includes({json.dumps(marker)})", timeout=10)
                    results.append(await c.capture(f"{tag}_analytics_{tab}", is_touch))
                print(f"[DONE] Phase1 {tag}", flush=True)

        console_issues.extend(c.console_errors)
        exceptions_all.extend(c.exceptions)
        await c.close()
        await ws.close()
    finally:
        srv.terminate()
        srv.wait(timeout=5)

    # Phase 2: Visit DB (OA0812 check-in ambiguous + saved receipt mm:ss)
    srv2 = start_server(visit_db)
    wait_http(f"{BASE}/api/health")
    try:
        c, ws = await open_tab(f"{BASE}/?outlet=OA0812")
        for w, h, dpr, is_touch in VIEWPORTS:
            await c.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": dpr, "mobile": is_touch})
            for theme in ("light", "dark"):
                tag = f"{w}x{h}_{theme}"
                # Check-in ambiguous (OA0812 @ Madurai exact coords -> 0.0m pair -> 2-button confirm)
                await c.call("Page.navigate", {"url": f"{BASE}/?outlet=OA0812"})
                await c.wait_for("document.querySelector('#btn-start-visit')")
                await c.set_theme(theme)
                await c.eval("document.querySelector('#btn-start-visit').click()")
                await c.wait_for("document.querySelectorAll('[data-confirm]').length >= 2", timeout=10)
                results.append(await c.capture(f"{tag}_checkin_ambig", is_touch))

                await c.eval("document.querySelector('[data-confirm^=\"OA0812\"]').click()")
                await asyncio.sleep(0.15)
                await c.wait_for("document.getElementById('btn-save-visit') && !document.getElementById('btn-save-visit').disabled", timeout=5)
                await c.eval("document.getElementById('btn-save-visit').click()")
                await c.wait_for("document.querySelector('.kp-receipt')", timeout=10)
                s_txt = await c.eval("document.getElementById('pane-detail').innerText")
                assert "BDM-declared" in s_txt, f"Missing BDM-declared on saved {tag}"
                results.append(await c.capture(f"{tag}_saved", is_touch))
                print(f"[DONE] Phase2 {tag}", flush=True)

        console_issues.extend(c.console_errors)
        exceptions_all.extend(c.exceptions)
        await c.close()
        await ws.close()
    finally:
        srv2.terminate()
        srv2.wait(timeout=5)
        chrome_proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)

    # Summarize
    overflows = [r for r in results if r["overflow"]]
    tap_fails = [r for r in results if r["smallTaps"] > 0]
    contrast_fails = [r for r in results if r["contrast_fail_nodes"] > 0]
    summary = {
        "total_views": len(results),
        "viewports": [f"{w}x{h}" for w, h, _, _ in VIEWPORTS],
        "console_errors": console_issues,
        "exceptions": exceptions_all,
        "oa0758_check": oa0758_check,
        "overflow_count": len(overflows),
        "overflows": overflows,
        "touch_tap_fail_views": len(tap_fails),
        "touch_tap_fails": [{"view": r["view"], "count": r["smallTaps"], "sample": r["smallTapList"]} for r in tap_fails],
        "contrast_fail_views": len(contrast_fails),
        "contrast_fails": [{"view": r["view"], "nodes": r["contrast_fail_nodes"], "worst": r["contrast_worst"]} for r in contrast_fails],
        "max_scrollbars": max(r["scrollbars"] for r in results),
        "scrollbar_summary": {
            f"{w}x{h}": sorted({r["scrollbars"] for r in results if r["view"].startswith(f"{w}x{h}_")})
            for w, h, _, _ in VIEWPORTS
        },
        "two_pane_doc_scroll": [r["view"] for r in results if r["docScrollY"] and any(r["view"].startswith(p) for p in ("1024x768_", "1366x768_", "1920x1080_", "2560x1440_")) and not any(x in r["view"] for x in ("analytics_", "live_"))],
    }
    (OUT / "qa_v14_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({
        "total_views": summary["total_views"],
        "console_errors": len(console_issues),
        "exceptions": len(exceptions_all),
        "oa0758_check": oa0758_check,
        "overflow_count": summary["overflow_count"],
        "touch_tap_fail_views": summary["touch_tap_fail_views"],
        "contrast_fail_views": summary["contrast_fail_views"],
        "scrollbar_summary": summary["scrollbar_summary"],
        "two_pane_doc_scroll": summary["two_pane_doc_scroll"][:10],
    }, indent=2))
    if contrast_fails:
        print("=== WORST CONTRAST OFFENDERS (deduped) ===")
        seen = set()
        for cf in contrast_fails:
            for w in cf["worst"]:
                key = (w["tag"], w["cls"], w["fg"], w["bg"], w["ratio"])
                if key not in seen:
                    seen.add(key)
                    print(f"  [{cf['view']}] {w['ratio']}:1 (req {w['req']}) {w['fg']} on {w['bg']} <{w['tag']} class='{w['cls']}'> '{w['text']}'")
    if tap_fails:
        print("=== TOUCH TAP TARGETS < 48px (sample) ===")
        seen_t = set()
        for tf in tap_fails:
            for s in tf["sample"]:
                key = (s["tag"], s["id"], s["txt"], s["h"])
                if key not in seen_t:
                    seen_t.add(key)
                    print(f"  [{tf['view']}] {s['w']}x{s['h']} <{s['tag']} id='{s['id']}'> '{s['txt']}'")


if __name__ == "__main__":
    asyncio.run(run_all())
