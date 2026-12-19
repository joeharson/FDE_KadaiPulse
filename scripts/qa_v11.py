"""v1.1 multi-viewport Chromium QA & tap-target DOM audit.

Tests 4 widths: 360x640, 768x1024, 1024x768, 1280x800.
Captures: beat, brief with carried-forward promise, OA0812 ambiguous check-in,
saved screen, offline banner. Measures every visible tap target >= 48px.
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
SHOTS = ROOT / "qa_v11_screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright\chromium-1148\chrome-win\chrome.exe"))
PORT = 8041
CDP_PORT = 9241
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
                self.console_errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in m["params"].get("args", [])))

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

    async def wait_for(self, cond: str, timeout: float = 10.0):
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
        return {"file": f"qa_v11_screenshots/{name}.png", "scrollWidth": sw, "innerWidth": iw, "overflow": sw > iw}

    async def close(self):
        self._task.cancel()


def wait_http(url: str, timeout: float = 15.0):
    dl = time.time() + timeout
    while time.time() < dl:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"Unreachable: {url}")


async def measure_tap_targets(cdp: CDP) -> list[dict]:
    return await cdp.eval("""(() => {
        const els = Array.from(document.querySelectorAll('button, a, input'));
        const small = [];
        for (const el of els) {
            const st = getComputedStyle(el);
            if (st.display === 'none' || st.visibility === 'hidden' || el.closest('.hidden')) continue;
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) continue;
            if (r.height < 48 || r.width < 48) {
                small.push({
                    tag: el.tagName,
                    id: el.id || '',
                    text: (el.textContent || el.placeholder || '').trim().slice(0, 35),
                    w: Math.round(r.width * 10) / 10,
                    h: Math.round(r.height * 10) / 10,
                });
            }
        }
        return small;
    })()""")


async def main():
    tmp = Path(tempfile.mkdtemp(prefix="cc_v11_"))
    db_file = tmp / "v11.db"
    prof = tmp / "prof"
    prof.mkdir()
    env = os.environ.copy()
    env["APP_DB_PATH"] = str(db_file)
    env["AS_OF_DATE"] = "2026-07-31"
    srv = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    ch = subprocess.Popen(
        [str(CHROME), "--headless=new", f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={prof}",
         "--no-sandbox", "--disable-gpu", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    report: dict = {"widths": {}, "small_tap_targets": {}, "checks": []}

    def ok(name: str, cond: bool, detail: str = ""):
        report["checks"].append({"name": name, "ok": bool(cond), "detail": detail})
        print(f"[{'PASS' if cond else 'FAIL'}] {name}: {detail}")

    try:
        wait_http(f"{BASE}/api/health")
        wait_http(f"http://127.0.0.1:{CDP_PORT}/json/list")
        targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list").read().decode())
        ws_url = next(t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page")

        async with websockets.connect(ws_url, max_size=20 * 1024 * 1024) as ws:
            cdp = CDP(ws)
            await cdp.call("Page.enable")
            await cdp.call("Runtime.enable")
            await cdp.call("Network.enable")

            for vw, vh, dpr, is_mob in VIEWPORTS:
                tag = f"{vw}x{vh}"
                err_start = len(cdp.console_errors)
                exc_start = len(cdp.exceptions)
                shots = []

                await cdp.call("Emulation.setDeviceMetricsOverride", {
                    "width": vw, "height": vh, "deviceScaleFactor": dpr, "mobile": is_mob,
                })
                await cdp.call("Browser.grantPermissions", {"permissions": ["geolocation"], "origin": BASE})
                await cdp.call("Emulation.setGeolocationOverride", {"latitude": 9.886453, "longitude": 78.094188, "accuracy": 18.0})
                await cdp.call("Page.navigate", {"url": BASE})
                await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
                await cdp.eval("localStorage.clear()")

                # Seed 1 prior visit via API ONLY on first viewport, keep it for all 4 widths
                # so every width shows a real carried-forward promise!
                if vw == 360:
                    payload = {
                        "client_visit_id": "v11-seed-promise-001",
                        "bdm_code": "BDM002",
                        "outlet_code": "OA0812",
                        "started_at": "2026-12-19T10:00:00+05:30",
                        "saved_at": "2026-12-19T10:06:00+05:30",
                        "outcome_status": "completed",
                        "confirmed_outlet_ref": "OA0812 — Meenakshi Traders - Branch",
                        "checklist": {
                            "blocker": {"choice": "All good", "note": ""},
                            "help_committed": {"choice": "Share EMI / scheme poster", "note": "WhatsApp PDF"},
                        },
                        "collected_amount_rs": 35000,
                        "next_order_units": 6,
                    }
                    req = urllib.request.Request(
                        f"{BASE}/api/visits",
                        data=json.dumps(payload).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urllib.request.urlopen(req).read()

                # 1. Beat screen (with Day Tally strip!)
                await cdp.eval("document.querySelector('[data-bdm=\"BDM002\"]').click()")
                await cdp.wait_for("document.getElementById('day-tally') && document.querySelectorAll('[data-outlet]').length === 7")
                shots.append(await cdp.shot(f"{tag}_01_beat"))

                # Search OA0812
                await cdp.eval("(() => { const i=document.getElementById('beat-search'); i.value='OA0812'; i.dispatchEvent(new Event('input')); })()")
                await cdp.wait_for("document.querySelector('[data-outlet=\"OA0812\"]')")

                # 2. Brief with carried-forward promise
                await cdp.eval("document.querySelector('[data-outlet=\"OA0812\"]').click()")
                await cdp.wait_for("document.getElementById('last-promise-card')")
                shots.append(await cdp.shot(f"{tag}_02_brief_promise"))

                if vw in (360, 1024):
                    report["small_tap_targets"][f"{tag}_brief"] = await measure_tap_targets(cdp)

                # 3. Check-in ambiguous on OA0812 with 2-button confirm + Draft saved pill
                await cdp.eval("document.getElementById('btn-start-visit').click()")
                await cdp.wait_for("document.querySelectorAll('[data-confirm]').length === 2 && document.getElementById('draft-status')")
                await cdp.eval("document.querySelector('[data-confirm^=\"OA0812\"]').click()")
                await asyncio.sleep(0.1)
                shots.append(await cdp.shot(f"{tag}_03_checkin_ambig"))

                if vw in (360, 1024):
                    report["small_tap_targets"][f"{tag}_visit"] = await measure_tap_targets(cdp)

                # 4. Save visit (online for 360/768/1024/1280, offline banner shot separately)
                await cdp.eval("document.getElementById('btn-save-visit').click()")
                await cdp.wait_for("document.querySelector('.kp-receipt') && document.body.textContent.includes('BDM-declared')")
                shots.append(await cdp.shot(f"{tag}_04_saved"))

                # 5. Offline banner with queued visit count (on already-loaded page — no service worker!)
                await cdp.eval("""(() => {
                    localStorage.setItem('cc_outbox_visits', JSON.stringify([{
                        client_visit_id: 'offline-demo-1', bdm_code: 'BDM002', outlet_code: 'OA0329'
                    }]));
                    window.dispatchEvent(new Event('offline'));
                })()""")
                await cdp.wait_for("document.body.textContent.includes('Offline queue: 1 visit')")
                shots.append(await cdp.shot(f"{tag}_05_offline_banner"))
                await cdp.eval("localStorage.removeItem('cc_outbox_visits'); window.dispatchEvent(new Event('online'));")

                overflows = [s for s in shots if s["overflow"]]
                report["widths"][tag] = {
                    "shots": len(shots),
                    "overflows": overflows,
                    "console_errors": cdp.console_errors[err_start:],
                    "exceptions": cdp.exceptions[exc_start:],
                }
                ok(
                    f"viewport_{tag}",
                    len(overflows) == 0 and len(cdp.console_errors[err_start:]) == 0 and len(cdp.exceptions[exc_start:]) == 0,
                    f"shots={len(shots)}, overflows={len(overflows)}, console_errs={len(cdp.console_errors[err_start:])}, excs={len(cdp.exceptions[exc_start:])}",
                )

            await cdp.close()
    finally:
        ch.terminate()
        srv.terminate()
        try:
            ch.wait(timeout=5)
            srv.wait(timeout=5)
        except Exception:
            pass

    (SHOTS / "qa_v11_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\nSMALL TAP TARGETS (<48px):")
    print(json.dumps(report["small_tap_targets"], indent=2))
    passed = sum(1 for c in report["checks"] if c["ok"])
    failed = sum(1 for c in report["checks"] if not c["ok"])
    print(f"\nV1.1 BROWSER QA: {passed} PASS, {failed} FAIL")


if __name__ == "__main__":
    asyncio.run(main())
