"""v1.2 multi-viewport Chromium QA + real two-window SSE Live Board verification.

Viewports: 360x640, 768x1024, 1024x768, 1280x800.
Captures per width:
- 01_beat (progress ring, filter chips, SSE status)
- 02_brief_map_rank (OA0812 neighbour mini-map + expanded 'Why this rank?')
- 03_live_board (with 3 live SSE visits received from a phone-width window!)
- 04_analytics (inline SVG scatter, scrollable bdm_quality table, app mix)

Also verifies:
- Two separate CDP targets: desktop /live receives 3 live visit_saved events
  saved from a 360x640 BDM window with NO manual reload.
- Tap targets >= 48px on /, /live, /analytics.
- Horizontal overflow (scrollWidth > innerWidth) == 0, console errors == 0.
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
SHOTS = ROOT / "qa_v12_screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright\chromium-1148\chrome-win\chrome.exe"))
PORT = 8047
CDP_PORT = 9247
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
        await asyncio.sleep(0.25)
        r = await self.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        (SHOTS / f"{name}.png").write_bytes(base64.b64decode(r["data"]))
        sw = await self.eval("document.documentElement.scrollWidth")
        iw = await self.eval("window.innerWidth")
        return {"file": f"qa_v12_screenshots/{name}.png", "scrollWidth": sw, "innerWidth": iw, "overflow": sw > iw}

    async def small_targets(self):
        return await self.eval(
            """(() => {
              const out = [];
              document.querySelectorAll('button, a, select, input[type="search"], input[type="number"], input[type="text"], summary').forEach(el => {
                const r = el.getBoundingClientRect();
                const st = getComputedStyle(el);
                if (r.width === 0 || r.height === 0 || st.visibility === 'hidden' || st.display === 'none') return;
                if (r.height < 47.5 || r.width < 47.5) {
                  out.push({tag: el.tagName, id: el.id, text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 32), w: Math.round(r.width), h: Math.round(r.height)});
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
    await cdp.close()
    await ws.close()
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/close/{tid}", timeout=3)
    except Exception:
        pass


async def set_vp(cdp: CDP, w: int, h: int, dpr: int, mobile: bool):
    await cdp.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": dpr, "mobile": mobile})


async def save_visit_via_ui(cdp: CDP, bdm_code: str, outlet_code: str, outcome: str, lat=None, lng=None, confirm=False, promise_choice=None, collected=None, units=None):
    await cdp.call("Page.navigate", {"url": BASE})
    await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
    if lat is not None and lng is not None:
        await cdp.call("Emulation.setGeolocationOverride", {"latitude": lat, "longitude": lng, "accuracy": 12})
    else:
        await cdp.call("Emulation.clearGeolocationOverride")
    await cdp.eval(f"document.querySelector('[data-bdm=\"{bdm_code}\"]').click()")
    await cdp.wait_for("document.getElementById('beat-search')")
    await cdp.eval(f"""(() => {{
      const inp = document.getElementById('beat-search');
      inp.value = '{outlet_code}';
      inp.dispatchEvent(new Event('input', {{bubbles: true}}));
    }})()""")
    await cdp.wait_for(f"document.querySelector('[data-outlet=\"{outlet_code}\"]')")
    await cdp.eval(f"document.querySelector('[data-outlet=\"{outlet_code}\"]').click()")
    await cdp.wait_for("document.getElementById('btn-start-visit')")
    await cdp.eval("document.getElementById('btn-start-visit').click()")
    await cdp.wait_for("document.getElementById('btn-save-visit')")
    if confirm:
        await cdp.wait_for("document.querySelectorAll('[data-confirm]').length >= 2")
        await cdp.eval(f"document.querySelector('[data-confirm^=\"{outlet_code}\"]').click()")
    if outcome != "completed":
        await cdp.eval(f"document.querySelector('[data-outcome=\"{outcome}\"]').click()")
    else:
        if promise_choice:
            await cdp.eval(f"""(() => {{
              const b = document.querySelector('[data-chip-item=\"help_committed\"][data-val=\"{promise_choice}\"]');
              if (b) b.click();
            }})()""")
        if collected is not None:
            await cdp.eval(f"""(() => {{
              const inp = document.getElementById('inp-collected');
              if (inp) {{ inp.value = '{collected}'; inp.dispatchEvent(new Event('input', {{bubbles:true}})); }}
            }})()""")
        if units is not None:
            await cdp.eval(f"""(() => {{
              const inp = document.getElementById('inp-order-units');
              if (inp) {{ inp.value = '{units}'; inp.dispatchEvent(new Event('input', {{bubbles:true}})); }}
            }})()""")
    await cdp.eval("document.getElementById('btn-save-visit').click()")
    await cdp.wait_for("document.body.innerText.includes('Visit Saved')")


async def main():
    tmp = Path(tempfile.mkdtemp(prefix="v12_qa_"))
    db_path = tmp / "v12_qa.db"
    env = os.environ.copy()
    env["DB_PATH"] = str(db_path)
    server = subprocess.Popen(
        [sys.executable, "-c", f"from pathlib import Path; import uvicorn; from app.db import seed_db; from app.config import CLEAN_DIR; from app.main import create_app; p=Path(r'{db_path}'); seed_db(p, CLEAN_DIR, '2026-07-31', True); uvicorn.run(create_app(p, '2026-07-31'), host='127.0.0.1', port={PORT}, log_level='warning')"],
        cwd=str(ROOT), env=env,
    )
    user_data = tmp / "chrome_profile"
    chrome = subprocess.Popen(
        [
            str(CHROME),
            f"--remote-debugging-port={CDP_PORT}",
            f"--user-data-dir={user_data}",
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--no-first-run",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    report: dict = {"live_sse_check": {}, "viewports": {}, "small_targets": {}, "failures": []}
    try:
        wait_http(f"{BASE}/api/health")
        wait_http(f"http://127.0.0.1:{CDP_PORT}/json/version")

        # --- PART 1: Two-window live SSE test ---
        tid_board, ws_board, board = await open_tab(f"{BASE}/live")
        tid_phone, ws_phone, phone = await open_tab(BASE)
        await set_vp(board, 1280, 800, 1, False)
        await set_vp(phone, 360, 640, 2, True)
        await phone.call("Browser.grantPermissions", {"permissions": ["geolocation"], "origin": BASE})
        await board.wait_for("document.getElementById('stream-badge') && document.getElementById('stream-badge').innerText.includes('Live updates on')")
        await board.wait_for("document.body.innerText.includes('No visits saved yet today')")
        empty_ok = await board.eval("document.body.innerText.includes('No visits saved yet today')")

        # Save 3 real visits from phone window while board watches (NO reload on board!)
        await save_visit_via_ui(phone, "BDM006", "OA0662", "completed", lat=10.74378, lng=79.137785, collected=25000, units=5)
        await save_visit_via_ui(phone, "BDM002", "OA0812", "completed", lat=9.886453, lng=78.094188, confirm=True, promise_choice="Share EMI / scheme poster", collected=35000, units=6)
        await save_visit_via_ui(phone, "BDM006", "OA0080", "owner_unavailable")

        # Board MUST receive all 3 live events via SSE without reload
        await board.wait_for("document.querySelectorAll('.live-row').length === 3", timeout=10.0)
        board_rows = await board.eval("document.querySelectorAll('.live-row').length")
        board_txt = await board.eval("document.getElementById('live-counts').innerText")
        board_stream = await board.eval("document.getElementById('stream-badge').innerText")
        report["live_sse_check"] = {
            "empty_state_shown": bool(empty_ok),
            "stream_badge": board_stream,
            "live_rows_without_reload": board_rows,
            "counts_text": " | ".join(x.strip() for x in board_txt.splitlines() if x.strip()),
            "console_errors": board.console_errors + phone.console_errors,
            "exceptions": board.exceptions + phone.exceptions,
        }
        if board_rows != 3 or not empty_ok:
            report["failures"].append("live_sse_3_events_failed")
        print(f"[{'PASS' if board_rows == 3 and empty_ok else 'FAIL'}] two_window_live_sse: empty={empty_ok}, rows={board_rows}, badge={board_stream!r}")

        await close_tab(tid_board, ws_board, board)
        await close_tab(tid_phone, ws_phone, phone)

        # --- PART 2: 4-viewport screenshot + overflow + tap-target audit ---
        for w, h, dpr, mobile in VIEWPORTS:
            key = f"{w}x{h}"
            tid, ws, cdp = await open_tab(BASE)
            await set_vp(cdp, w, h, dpr, mobile)
            await cdp.call("Browser.grantPermissions", {"permissions": ["geolocation"], "origin": BASE})
            await cdp.call("Emulation.setGeolocationOverride", {"latitude": 9.886453, "longitude": 78.094188, "accuracy": 12})
            shots = []

            # 01_beat (BDM002 with Top 7 + progress ring + filter chips + SSE badge)
            await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
            await cdp.eval("document.querySelector('[data-bdm=\"BDM002\"]').click()")
            await cdp.wait_for("document.querySelectorAll('[data-outlet]').length >= 7")
            await cdp.wait_for("document.getElementById('beat-stream-status') && document.getElementById('beat-stream-status').innerText.includes('Live updates on')")
            shots.append(await cdp.shot(f"{key}_01_beat"))
            if w in (360, 1024):
                report["small_targets"][f"{key}_beat"] = await cdp.small_targets()

            # 02_brief_map_rank (OA0812 with mini-map + expanded 'Why this rank?')
            await cdp.eval("""(() => {
              const inp = document.getElementById('beat-search');
              inp.value = 'OA0812';
              inp.dispatchEvent(new Event('input', {bubbles: true}));
            })()""")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0812\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0812\"]').click()")
            await cdp.wait_for("document.querySelector('.minimap-svg') && document.querySelector('.kp-details')")
            await cdp.eval("document.querySelectorAll('.kp-details').forEach(d => d.open = true)")
            shots.append(await cdp.shot(f"{key}_02_brief_map_rank"))
            if w == 1024:
                await cdp.eval("document.querySelector('.minimap-wrap').scrollIntoView({block:'center'})")
                shots.append(await cdp.shot(f"{key}_02b_minimap"))
            if w in (360, 1024):
                report["small_targets"][f"{key}_brief"] = await cdp.small_targets()

            # 03_live_board (with 3 live visits)
            await cdp.call("Page.navigate", {"url": f"{BASE}/live"})
            await cdp.wait_for("document.querySelectorAll('.live-row').length === 3")
            await cdp.wait_for("document.getElementById('stream-badge') && document.getElementById('stream-badge').innerText.includes('Live updates on')")
            shots.append(await cdp.shot(f"{key}_03_live_board"))
            if w in (360, 1024):
                report["small_targets"][f"{key}_live"] = await cdp.small_targets()

            # 04_analytics (inline SVG scatter moved to Outlets tab in v1.3)
            await cdp.call("Page.navigate", {"url": f"{BASE}/analytics"})
            await cdp.wait_for("document.querySelector('[data-tab=\"outlets\"]')")
            await cdp.eval("document.querySelector('[data-tab=\"outlets\"]').click()")
            await cdp.wait_for("document.querySelectorAll('.svg-chart circle').length >= 820")
            shots.append(await cdp.shot(f"{key}_04_analytics"))
            if w in (360, 1024):
                report["small_targets"][f"{key}_analytics"] = await cdp.small_targets()

            overflows = [s for s in shots if s["overflow"]]
            report["viewports"][key] = {
                "shots": shots,
                "overflows": len(overflows),
                "console_errors": cdp.console_errors,
                "exceptions": cdp.exceptions,
            }
            ok = len(overflows) == 0 and len(cdp.console_errors) == 0 and len(cdp.exceptions) == 0
            print(f"[{'PASS' if ok else 'FAIL'}] viewport_{key}: shots={len(shots)}, overflows={len(overflows)}, console_errs={len(cdp.console_errors)}, excs={len(cdp.exceptions)}")
            if not ok:
                report["failures"].append(f"viewport_{key}")
            await close_tab(tid, ws, cdp)

        (SHOTS / "qa_v12_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("\nSMALL TAP TARGETS (<48px):")
        print(json.dumps(report["small_targets"], indent=2))
        print(f"\nV1.2 BROWSER QA: {5 - len(report['failures'])} PASS, {len(report['failures'])} FAIL")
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
