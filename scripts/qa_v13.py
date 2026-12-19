"""v1.3 multi-viewport light + dark Chromium QA.

Viewports: 360x640, 768x1024, 1024x768, 1280x800 x {light, dark}.
Covers:
- Beat with follow-ups due (Partly promise) + progress ring + Start-here on picker
- Brief with Talk-track + fixed OA0812 mini-map (no label overlap)
- Saved screen with WhatsApp recap (wa.me) + Nearby next
- Live Board with in-memory DEMO replay (DEMO badge + DB untouched)
- All 4 Analytics 2.0 tabs (Overview, Outlets, BDMs, Quality)

Reports horizontal overflow, console errors, exceptions, and tap targets <48px.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "qa_v13_screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright\chromium-1148\chrome-win\chrome.exe"))
PORT = 8051
CDP_PORT = 9251
BASE = f"http://127.0.0.1:{PORT}"

VIEWPORTS = [
    (360, 640, 2, True),
    (768, 1024, 1, True),
    (1024, 768, 1, False),
    (1280, 800, 1, False),
]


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
                self.console_errors.append(
                    " ".join(str(a.get("value", a.get("description", ""))) for a in m["params"].get("args", []))
                )

    async def call(self, method: str, params: dict | None = None):
        self._id += 1
        cid = self._id
        f = asyncio.get_running_loop().create_future()
        self._pending[cid] = f
        await self.ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
        return await asyncio.wait_for(f, timeout=20)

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
            await asyncio.sleep(0.15)
        txt = await self.eval("document.body ? document.body.innerText.slice(0,220) : ''")
        raise AssertionError(f"Timeout: {cond} | body={txt!r}")

    async def shot(self, name: str):
        await asyncio.sleep(0.2)
        r = await self.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        (SHOTS / f"{name}.png").write_bytes(base64.b64decode(r["data"]))
        sw = await self.eval("document.documentElement.scrollWidth")
        iw = await self.eval("window.innerWidth")
        return {"file": f"qa_v13_screenshots/{name}.png", "sw": sw, "iw": iw, "overflow": sw > iw}

    async def small_targets(self):
        return await self.eval(
            """(() => {
              const out = [];
              document.querySelectorAll('button, a, select, input[type="search"], input[type="number"], input[type="text"], summary').forEach(el => {
                if (el.closest('svg')) return;
                const r = el.getBoundingClientRect();
                const st = getComputedStyle(el);
                if (r.width === 0 || r.height === 0 || st.visibility === 'hidden' || st.display === 'none') return;
                if (r.height < 47.5 || r.width < 47.5) {
                  out.push({tag: el.tagName, id: el.id, text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 28), w: Math.round(r.width), h: Math.round(r.height)});
                }
              });
              return out;
            })()"""
        )

    async def close(self):
        self._task.cancel()


def wait_http(url: str, timeout: float = 20.0):
    dl = time.time() + timeout
    while time.time() < dl:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Server did not answer: {url}")


async def open_tab(url: str):
    req = urllib.request.Request(f"http://127.0.0.1:{CDP_PORT}/json/new?{url}", method="PUT")
    with urllib.request.urlopen(req, timeout=5) as resp:
        info = json.loads(resp.read().decode())
    ws = await websockets.connect(info["webSocketDebuggerUrl"], max_size=25 * 1024 * 1024)
    cdp = CDP(ws)
    await cdp.call("Page.enable")
    await cdp.call("Runtime.enable")
    return info["id"], ws, cdp


async def close_tab(tid: str, ws, cdp: CDP):
    try:
        await cdp.eval("window.dispatchEvent(new Event('beforeunload'))")
    except Exception:
        pass
    await cdp.close()
    await ws.close()
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/close/{tid}", timeout=3)
    except Exception:
        pass


async def set_theme(cdp: CDP, theme: str):
    await cdp.eval(f"localStorage.setItem('cc_theme', '{theme}'); window.CC_UI && window.CC_UI.applyTheme('{theme}');")


async def main():
    tmp = Path(tempfile.mkdtemp(prefix="v13_qa_"))
    db_path = tmp / "v13_qa.db"
    server = subprocess.Popen(
        [sys.executable, "-c", f"from pathlib import Path; import uvicorn; from app.db import seed_db; from app.config import CLEAN_DIR; from app.main import create_app; p=Path(r'{db_path}'); seed_db(p, CLEAN_DIR, '2026-07-31', True); uvicorn.run(create_app(p, '2026-07-31'), host='127.0.0.1', port={PORT}, log_level='warning')"],
        cwd=str(ROOT),
    )
    chrome = subprocess.Popen(
        [
            str(CHROME),
            f"--remote-debugging-port={CDP_PORT}",
            f"--user-data-dir={tmp / 'prof'}",
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--no-first-run",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    report: dict = {"views": {}, "small_targets": {}, "demo_db_check": {}, "failures": []}
    try:
        wait_http(f"{BASE}/api/health")
        wait_http(f"http://127.0.0.1:{CDP_PORT}/json/version")

        # Seed one real visit on OA0812 with Partly promise so Follow-ups due & Last promise both populate
        tid0, ws0, c0 = await open_tab(BASE)
        await c0.call("Browser.grantPermissions", {"permissions": ["geolocation"], "origin": BASE})
        await c0.call("Emulation.setGeolocationOverride", {"latitude": 9.886453, "longitude": 78.094188, "accuracy": 12})
        await c0.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
        await c0.eval("document.querySelector('[data-bdm=\"BDM002\"]').click()")
        await c0.wait_for("document.getElementById('beat-search')")
        await c0.eval("(()=>{const i=document.getElementById('beat-search');i.value='OA0812';i.dispatchEvent(new Event('input',{bubbles:true}));})()")
        await c0.wait_for("document.querySelector('[data-outlet=\"OA0812\"]')")
        await c0.eval("document.querySelector('[data-outlet=\"OA0812\"]').click()")
        await c0.wait_for("document.getElementById('btn-start-visit')")
        await c0.eval("document.getElementById('btn-start-visit').click()")
        await c0.wait_for("document.querySelectorAll('[data-confirm]').length >= 2")
        await c0.eval("document.querySelector('[data-confirm^=\"OA0812\"]').click()")
        await c0.eval("(()=>{const b=document.querySelector('[data-chip-item=\"help_committed\"][data-val=\"Share EMI / scheme poster\"]'); if(b) b.click();})()")
        await c0.eval("(()=>{const i=document.getElementById('inp-collected'); if(i){i.value='35000';i.dispatchEvent(new Event('input',{bubbles:true}));}})()")
        await c0.eval("(()=>{const i=document.getElementById('inp-order-units'); if(i){i.value='6';i.dispatchEvent(new Event('input',{bubbles:true}));}})()")
        await c0.eval("document.getElementById('btn-save-visit').click()")
        await c0.wait_for("document.body.innerText.includes('Visit Saved')")
        # Mark follow-up Partly via a quick API POST so Follow-ups due renders immediately
        await c0.eval("""fetch('/api/visits', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({
            client_visit_id:'qa13-partly-1', bdm_code:'BDM002', outlet_code:'OA0812',
            started_at:new Date(Date.now()-60000).toISOString(), saved_at:new Date().toISOString(),
            outcome_status:'completed', confirmed_outlet_ref:'OA0812 — Meenakshi Traders - Branch',
            last_promise_text:'Share EMI / scheme poster', last_promise_status:'Partly', checklist:{}
          })
        })""")
        await close_tab(tid0, ws0, c0)

        before_cnt = json.loads(urllib.request.urlopen(f"{BASE}/api/health").read().decode())["new_visits"]

        # Capture 4 viewports x {light, dark}
        for w, h, dpr, mobile in VIEWPORTS:
            key = f"{w}x{h}"
            tid, ws, cdp = await open_tab(BASE)
            await cdp.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": dpr, "mobile": mobile})
            await cdp.call("Browser.grantPermissions", {"permissions": ["geolocation"], "origin": BASE})
            await cdp.call("Emulation.setGeolocationOverride", {"latitude": 9.886453, "longitude": 78.094188, "accuracy": 12})

            for theme in ("light", "dark"):
                tk = f"{key}_{theme}"
                shots = []

                # 1. Start-here + picker (only 360 & 1280 to keep count tidy)
                await cdp.call("Page.navigate", {"url": BASE})
                await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
                await set_theme(cdp, theme)
                if w in (360, 1280):
                    shots.append(await cdp.shot(f"{tk}_00_start"))

                # 2. Beat with Follow-ups due
                await cdp.eval("document.querySelector('[data-bdm=\"BDM002\"]').click()")
                await cdp.wait_for("document.getElementById('follow-ups-due')")
                shots.append(await cdp.shot(f"{tk}_01_beat_followups"))

                # 3. Brief OA0812 with Talk-track + fixed mini-map
                await cdp.eval("(()=>{const i=document.getElementById('beat-search');i.value='OA0812';i.dispatchEvent(new Event('input',{bubbles:true}));})()")
                await cdp.wait_for("document.querySelector('[data-outlet=\"OA0812\"]')")
                await cdp.eval("document.querySelector('[data-outlet=\"OA0812\"]').click()")
                await cdp.wait_for("document.querySelector('.talk-track') && document.querySelector('.minimap-svg')")
                shots.append(await cdp.shot(f"{tk}_02_brief_talktrack"))
                if w == 1024 and theme == "light":
                    await cdp.eval("document.querySelector('.minimap-wrap').scrollIntoView({block:'center'})")
                    shots.append(await cdp.shot(f"{tk}_02b_minimap_fixed"))

                # 4. Save -> WhatsApp recap + Nearby next
                await cdp.eval("document.getElementById('btn-start-visit').click()")
                await cdp.wait_for("document.querySelectorAll('[data-confirm]').length >= 2")
                await cdp.eval("document.querySelector('[data-confirm^=\"OA0812\"]').click()")
                await cdp.eval("document.getElementById('btn-save-visit').click()")
                await cdp.wait_for("document.getElementById('btn-whatsapp-recap') && document.getElementById('nearby-next-card')")
                shots.append(await cdp.shot(f"{tk}_03_saved_recap_nearby"))

                # 5. Live Board + DEMO replay
                await cdp.call("Page.navigate", {"url": f"{BASE}/live"})
                await cdp.wait_for("document.getElementById('btn-demo-start')")
                await set_theme(cdp, theme)
                await cdp.eval("document.getElementById('btn-demo-start').click()")
                await cdp.wait_for("document.querySelectorAll('.demo-row').length >= 1", timeout=10.0)
                await asyncio.sleep(0.9)
                shots.append(await cdp.shot(f"{tk}_04_live_demo"))
                await cdp.eval("document.getElementById('btn-demo-stop').click()")

                # 6. All 4 Analytics tabs
                await cdp.call("Page.navigate", {"url": f"{BASE}/analytics"})
                await cdp.wait_for("document.querySelectorAll('.tab-btn').length === 4")
                await set_theme(cdp, theme)
                for tab in ("overview", "outlets", "bdms", "quality"):
                    await cdp.eval(f"document.querySelector('[data-tab=\"{tab}\"]').click()")
                    await cdp.wait_for("document.querySelector('#analytics-content section')")
                    shots.append(await cdp.shot(f"{tk}_05_analytics_{tab}"))
                    if w in (360, 1024) and theme == "light" and tab == "overview":
                        report["small_targets"][f"{key}_analytics"] = await cdp.small_targets()

                overflows = [s for s in shots if s["overflow"]]
                report["views"][tk] = {
                    "shots": len(shots),
                    "overflows": len(overflows),
                    "overflow_files": [s["file"] for s in overflows],
                    "console_errors": list(cdp.console_errors),
                    "exceptions": list(cdp.exceptions),
                }
                ok = len(overflows) == 0 and len(cdp.console_errors) == 0 and len(cdp.exceptions) == 0
                print(f"[{'PASS' if ok else 'FAIL'}] {tk}: shots={len(shots)}, overflows={len(overflows)}, errs={len(cdp.console_errors)}, excs={len(cdp.exceptions)}")
                if not ok:
                    report["failures"].append(tk)
                cdp.console_errors.clear()
                cdp.exceptions.clear()

            await close_tab(tid, ws, cdp)

        after_cnt = json.loads(urllib.request.urlopen(f"{BASE}/api/health").read().decode())["new_visits"]
        report["demo_db_check"] = {"before_loop": before_cnt, "after_loop": after_cnt}
        (SHOTS / "qa_v13_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("\nSMALL TAP TARGETS (<48px):", json.dumps(report["small_targets"]))
        print(f"V1.3 BROWSER QA: {len(report['views']) - len(report['failures'])} PASS, {len(report['failures'])} FAIL")
        sys.exit(1 if report["failures"] else 0)
    finally:
        chrome.terminate()
        server.terminate()
        try:
            chrome.wait(timeout=3)
        except Exception:
            chrome.kill()
        try:
            server.wait(timeout=3)
        except Exception:
            server.kill()


if __name__ == "__main__":
    asyncio.run(main())
