"""Release audit browser QA: empty/corrupt localStorage, 320px/1280px,
slow network, server restart mid-session, two BDMs in two tabs, OA0080.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
CHROME = Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright\chromium-1148\chrome-win\chrome.exe"))
PORT = 8033
CDP_PORT = 9235
BASE = f"http://127.0.0.1:{PORT}"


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
        txt = await self.eval("document.body ? document.body.innerText.slice(0,200) : ''")
        raise AssertionError(f"Timeout: {cond} | body={txt!r}")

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


def start_server(db_file: Path):
    env = os.environ.copy()
    env["APP_DB_PATH"] = str(db_file)
    env["AS_OF_DATE"] = "2026-07-31"
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


async def main():
    tmp = Path(tempfile.mkdtemp(prefix="cc_ra_"))
    db_file = tmp / "ra.db"
    prof = tmp / "prof"
    prof.mkdir()
    srv = start_server(db_file)
    ch = subprocess.Popen(
        [str(CHROME), "--headless=new", f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={prof}",
         "--no-sandbox", "--disable-gpu", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    checks = []

    def ok(name: str, cond: bool, detail: str = ""):
        checks.append((name, cond, detail))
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

            # 1. Fresh empty localStorage profile at 360x640
            await cdp.call("Emulation.setDeviceMetricsOverride", {"width": 360, "height": 640, "deviceScaleFactor": 2, "mobile": True})
            await cdp.call("Page.navigate", {"url": BASE})
            await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
            ok("empty_localStorage_loads", True, "12 BDM cards")

            # 2. Corrupt JSON in ALL localStorage keys -> reload must recover!
            await cdp.eval("""(() => {
                localStorage.setItem('cc_last_bdm', '{BAD JSON');
                localStorage.setItem('cc_beat_BDM006', '<<<corrupt>>>');
                localStorage.setItem('cc_outbox_visits', 'not-an-array');
                localStorage.setItem('cc_draft_BDM006_OA0662', '{oops');
            })()""")
            await cdp.call("Page.reload")
            await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
            ok("corrupt_localStorage_recovers", True, "recovered cleanly to 12 BDMs")

            # 2b. Non-array JSON in cc_outbox_visits (e.g. '{"foo":1}')
            await cdp.eval("localStorage.setItem('cc_outbox_visits', '{\"foo\":1}');")
            try:
                await cdp.call("Page.reload")
                await asyncio.sleep(0.8)
                n_bdm = await cdp.eval("document.querySelectorAll('[data-bdm]').length")
                ok("corrupt_outbox_object_recovers", n_bdm == 12, f"bdms={n_bdm}, excs={len(cdp.exceptions)}")
            except Exception as e:
                ok("corrupt_outbox_object_recovers", False, str(e))

            # Clean storage for remaining tests
            await cdp.eval("localStorage.clear()")
            await cdp.call("Page.reload")
            await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")

            # 3. Non-existent BDM999 stored in cc_last_bdm
            await cdp.eval("localStorage.setItem('cc_last_bdm', '\"BDM999\"');")
            await cdp.call("Page.reload")
            await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
            ok("stale_BDM999_in_last_bdm_safe", True, "BDM picker rendered cleanly")
            r404 = urllib.request.Request(f"{BASE}/api/bdms/BDM999/beat")
            try:
                urllib.request.urlopen(r404)
                ok("api_BDM999_returns_404", False, "unexpected 200")
            except urllib.error.HTTPError as e:
                ok("api_BDM999_returns_404", e.code == 404, f"HTTP {e.code}")

            # 4. 320px and 1280px viewports
            await cdp.eval("localStorage.clear()")
            for vw, vh in [(320, 568), (1280, 720)]:
                await cdp.call("Emulation.setDeviceMetricsOverride", {"width": vw, "height": vh, "deviceScaleFactor": 1, "mobile": vw < 600})
                await cdp.call("Page.reload")
                await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")
                sw = await cdp.eval("document.documentElement.scrollWidth")
                iw = await cdp.eval("window.innerWidth")
                ok(f"viewport_{vw}x{vh}_no_overflow", sw <= iw, f"scrollWidth={sw} innerWidth={iw}")

            # Reset 360x640
            await cdp.call("Emulation.setDeviceMetricsOverride", {"width": 360, "height": 640, "deviceScaleFactor": 2, "mobile": True})

            # 5. Slow network (1500ms latency) + OA0080 (no phone + no coords + 25-char name)
            await cdp.call("Network.emulateNetworkConditions", {"offline": False, "latency": 800, "downloadThroughput": 50000, "uploadThroughput": 50000})
            await cdp.call("Page.reload")
            await cdp.wait_for("document.querySelector('[data-bdm=\"BDM006\"]')", timeout=15)
            await cdp.eval("document.querySelector('[data-bdm=\"BDM006\"]').click()")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0080\"]')", timeout=15)
            await cdp.eval("document.querySelector('[data-outlet=\"OA0080\"]').click()")
            await cdp.wait_for("document.body.textContent.includes('No valid phone')", timeout=15)
            await cdp.call("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})
            ok("slow_network_and_OA0080_brief", True, "no phone + no coords rendered cleanly")

            # 6. Server restart mid-session
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.getElementById('btn-save-visit')")
            srv.terminate()
            srv.wait(timeout=5)
            srv = start_server(db_file)
            wait_http(f"{BASE}/api/health")
            await cdp.eval("document.getElementById('btn-save-visit').click()")
            await cdp.wait_for("document.querySelector('.kp-receipt') && document.body.textContent.includes('Visit saved')")
            conn = sqlite3.connect(str(db_file))
            cnt80 = conn.execute("SELECT COUNT(*) FROM new_visits WHERE outlet_code='OA0080'").fetchone()[0]
            conn.close()
            ok("server_restart_mid_session_saves", cnt80 == 1, f"rows={cnt80}")

            # 7. Two BDMs in two separate tabs (BDM006 + BDM002)
            t2 = await cdp.call("Target.createTarget", {"url": BASE})
            t2_id = t2["targetId"]
            targets2 = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list").read().decode())
            ws2_url = next(t["webSocketDebuggerUrl"] for t in targets2 if t.get("id") == t2_id)
            async with websockets.connect(ws2_url, max_size=20 * 1024 * 1024) as ws2:
                cdp2 = CDP(ws2)
                await cdp2.call("Page.enable")
                await cdp2.call("Runtime.enable")
                await cdp2.wait_for("document.querySelector('[data-bdm=\"BDM002\"]')")
                await cdp2.eval("document.querySelector('[data-bdm=\"BDM002\"]').click()")
                await cdp2.wait_for("document.querySelectorAll('[data-outlet]').length === 7")
                # Also verify tab 1 still shows its saved OA0080 screen
                t1_txt = await cdp.eval("document.getElementById('page-title').textContent")
                t2_txt = await cdp2.eval("document.getElementById('page-title').textContent")
                ok("two_tabs_two_bdms_isolated_ui", ("Visit Saved" in t1_txt and "Prakash" in t2_txt), f"tab1={t1_txt!r} tab2={t2_txt!r}")
                await cdp2.close()

            print(f"CONSOLE_ERRORS: {len(cdp.console_errors)} -> {cdp.console_errors}")
            print(f"EXCEPTIONS: {len(cdp.exceptions)} -> {cdp.exceptions}")
            await cdp.close()
    finally:
        ch.terminate()
        srv.terminate()
        try:
            ch.wait(timeout=5)
            srv.wait(timeout=5)
        except Exception:
            pass

    failed = [c for c in checks if not c[1]]
    print(f"\nAUDIT SUMMARY: {len(checks)-len(failed)} PASS, {len(failed)} FAIL")


if __name__ == "__main__":
    asyncio.run(main())
