"""Automated Phase 5 mobile-browser QA using installed Chromium-1148 + CDP.

Viewport: 360x640, mobile=True, deviceScaleFactor=2.
Runs against a fresh temporary SQLite DB (never touches data/app.db).
"""
from __future__ import annotations

import asyncio
import base64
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
SHOTS = ROOT / "qa_screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright\chromium-1148\chrome-win\chrome.exe"))
PORT = 8021
CDP_PORT = 9229
BASE_URL = f"http://127.0.0.1:{PORT}"


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self._id = 0
        self.console_errors: list[str] = []
        self.exceptions: list[str] = []
        self._pending: dict[int, asyncio.Future] = {}
        self._reader = asyncio.create_task(self._read_loop())

    async def _read_loop(self):
        async for raw in self.ws:
            msg = json.loads(raw)
            if "id" in msg:
                fut = self._pending.pop(msg["id"], None)
                if fut and not fut.done():
                    if "error" in msg:
                        fut.set_exception(RuntimeError(str(msg["error"])))
                    else:
                        fut.set_result(msg.get("result", {}))
            else:
                m = msg.get("method")
                p = msg.get("params", {})
                if m == "Runtime.exceptionThrown":
                    self.exceptions.append(p.get("exceptionDetails", {}).get("text", str(p)))
                elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
                    args = [a.get("value", a.get("description", "")) for a in p.get("args", [])]
                    self.console_errors.append(" ".join(str(x) for x in args))

    async def call(self, method: str, params: dict | None = None):
        self._id += 1
        cid = self._id
        fut = asyncio.get_running_loop().create_future()
        self._pending[cid] = fut
        await self.ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
        return await asyncio.wait_for(fut, timeout=15)

    async def eval(self, expr: str):
        r = await self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in r:
            raise RuntimeError(f"JS error: {r['exceptionDetails']}")
        return r.get("result", {}).get("value")

    async def wait_for(self, js_cond: str, timeout: float = 8.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            val = await self.eval(f"Boolean({js_cond})")
            if val:
                return True
            await asyncio.sleep(0.15)
        txt = await self.eval("document.body ? document.body.innerText.slice(0, 300) : ''")
        raise AssertionError(f"Timed out waiting for: {js_cond} | page={txt!r}")

    async def shot(self, name: str):
        await asyncio.sleep(0.25)
        r = await self.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        out = SHOTS / f"{name}.png"
        out.write_bytes(base64.b64decode(r["data"]))
        sw = await self.eval("document.documentElement.scrollWidth")
        iw = await self.eval("window.innerWidth")
        return {"file": str(out.relative_to(ROOT)), "scrollWidth": sw, "innerWidth": iw, "overflow": sw > iw}

    async def close(self):
        self._reader.cancel()


def wait_http(url: str, timeout: float = 15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Server did not start at {url}")


async def run_qa() -> dict:
    tmp_dir = Path(tempfile.mkdtemp(prefix="cc_qa_"))
    db_file = tmp_dir / "qa.db"
    env = os.environ.copy()
    env["APP_DB_PATH"] = str(db_file)
    env["AS_OF_DATE"] = "2026-07-31"

    srv = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    chrome_prof = tmp_dir / "chrome_prof"
    chrome_prof.mkdir()
    ch = subprocess.Popen(
        [
            str(CHROME), "--headless=new", f"--remote-debugging-port={CDP_PORT}",
            f"--user-data-dir={chrome_prof}", "--no-sandbox", "--disable-gpu",
            "--disable-dev-shm-usage", "about:blank",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    results: dict = {"checks": [], "screenshots": [], "console_errors": [], "exceptions": []}

    def check(name: str, ok: bool, detail: str = ""):
        results["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    try:
        wait_http(f"{BASE_URL}/api/health")
        wait_http(f"{CDP_PORT and f'http://127.0.0.1:{CDP_PORT}/json/list'}")
        targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list").read().decode())
        page_ws = next(t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page")

        async with websockets.connect(page_ws, max_size=20 * 1024 * 1024) as ws:
            cdp = CDP(ws)
            await cdp.call("Page.enable")
            await cdp.call("Runtime.enable")
            await cdp.call("Network.enable")
            await cdp.call("Emulation.setDeviceMetricsOverride", {
                "width": 360, "height": 640, "deviceScaleFactor": 2, "mobile": True,
            })

            async def snap(n: str):
                info = await cdp.shot(n)
                results["screenshots"].append(info)
                check(f"no_overflow:{n}", not info["overflow"], f"scrollWidth={info['scrollWidth']} vs innerWidth={info['innerWidth']}")

            async def mock_geo(lat: float, lng: float, acc: float):
                await cdp.call("Browser.grantPermissions", {"permissions": ["geolocation"], "origin": BASE_URL})
                await cdp.call("Emulation.setGeolocationOverride", {"latitude": lat, "longitude": lng, "accuracy": acc})

            async def deny_geo():
                await cdp.call("Browser.resetPermissions", {"origin": BASE_URL})
                await cdp.call("Emulation.clearGeolocationOverride")
                await cdp.eval("""(() => {
                    Object.defineProperty(navigator, 'geolocation', {
                        configurable: true,
                        value: {
                            getCurrentPosition: (ok, err) => setTimeout(() => err({ code: 1, message: 'User denied Geolocation' }), 30),
                            watchPosition: () => 0,
                            clearWatch: () => {},
                        },
                    });
                })()""")

            async def search_outlet(code: str):
                await cdp.eval(f"(() => {{ const i=document.getElementById('beat-search'); i.value={json.dumps(code)}; i.dispatchEvent(new Event('input')); }})()")

            async def go_home():
                await cdp.call("Page.navigate", {"url": BASE_URL})
                await cdp.wait_for("document.querySelectorAll('[data-bdm]').length === 12")

            # 1. S1 Pick BDM
            await go_home()
            asof_txt = await cdp.eval("document.getElementById('asof-badge').textContent")
            check("S1_asof_default", "2026-07-31" in asof_txt, asof_txt)
            bdm6_txt = await cdp.eval("document.querySelector('[data-bdm=\"BDM006\"]').textContent")
            check("S1_BDM006_fewest_51", "51 shops" in bdm6_txt, bdm6_txt.strip().replace("\n", " "))
            await snap("01_bdm_picker")

            # 2. S2 Top 7 Beat BDM006
            await cdp.eval("document.querySelector('[data-bdm=\"BDM006\"]').click()")
            await cdp.wait_for("document.querySelectorAll('[data-outlet]').length === 7")
            await snap("02_beat_top7_bdm006")

            # 3. Empty search state
            await search_outlet("ZZZZNONEXISTENT")
            await cdp.wait_for("document.body.textContent.includes('No outlets matched')")
            await snap("03_empty_search")

            # 4. V00002 / OA0662 Brief
            await search_outlet("OA0662")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0662\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0662\"]').click()")
            await cdp.wait_for("document.body.textContent.includes('Not recorded')")
            b662_txt = await cdp.eval("document.getElementById('shell').textContent")
            check("OA0662_credit_not_recorded", "Not recorded" in b662_txt, "credit terms honest")
            check("OA0662_no_amount_owed_fake", "Rs 0 owed" not in b662_txt.lower(), "no fake balance")
            await snap("04_brief_oa0662")

            # 5. Verified case on OA0662
            await mock_geo(10.74378, 79.137785, 22.0)
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.body.textContent.includes('Check-in: Verified')")
            await snap("05_visit_verified")

            # 6. Page reload mid-checklist -> draft restored!
            await cdp.eval("document.querySelector('[data-chip-item=\"blocker\"]').click()")
            await cdp.eval("const n=document.querySelector('[data-note-item=\"blocker\"]'); n.value='Reload test note'; n.dispatchEvent(new Event('input'));")
            await asyncio.sleep(0.2)
            await cdp.call("Page.reload")
            await cdp.wait_for("document.querySelector('[data-bdm=\"BDM006\"]')")
            await cdp.eval("document.querySelector('[data-bdm=\"BDM006\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0662")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0662\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0662\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            resume_lbl = await cdp.eval("document.getElementById('btn-start-visit').textContent")
            check("reload_shows_resume_draft", "Draft Saved" in resume_lbl, resume_lbl)
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.querySelector('[data-note-item=\"blocker\"]')")
            restored = await cdp.eval("document.querySelector('[data-note-item=\"blocker\"]').value")
            check("reload_draft_note_restored", restored == "Reload test note", f"value={restored!r}")
            await snap("16_reload_draft_restored")

            # 7. Owner not available -> Revisit badge
            await cdp.eval("document.querySelector('[data-outcome=\"owner_unavailable\"]').click()")
            await cdp.wait_for("document.getElementById('quick-note')")
            await cdp.eval("document.getElementById('btn-save-visit').click()")
            await cdp.wait_for("document.body.textContent.includes('Revisit')")
            await snap("06_saved_oa0662_revisit")
            await cdp.eval("document.getElementById('btn-back-beat-2').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0662")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0662\"]').textContent.includes('Revisit')")
            check("OA0662_stays_in_beat_as_Revisit", True, "Revisit pill shown")

            # 8. No valid phone OA0011 (BDM005, raw='0')
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM005\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0011")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0011\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0011\"]').click()")
            await cdp.wait_for("document.body.textContent.includes('No valid phone')")
            await snap("07_brief_no_phone_oa0011")

            # 9. Failure cases on OA0011 (clean valid coords: let's read its coords via API)
            b11 = json.loads(urllib.request.urlopen(f"{BASE_URL}/api/outlets/OA0011/brief").read().decode())
            lat11, lng11 = b11["outlet"]["latitude"], b11["outlet"]["longitude"]
            # GPS denied (override BEFORE starting check-in so initial GPS call is denied!)
            await deny_geo()
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.body.textContent.includes('permission denied')")
            check("gps_denied_unverifiable", True, "GPS permission denied shown")
            await snap("13_gps_denied")

            # Accuracy > 100m
            await cdp.eval("localStorage.clear()")
            await mock_geo(lat11, lng11, 145.0)
            await cdp.call("Page.reload")
            await cdp.wait_for("document.querySelector('[data-bdm=\"BDM005\"]')")
            await cdp.eval("document.querySelector('[data-bdm=\"BDM005\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0011")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0011\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0011\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.body.textContent.includes('145 m')")
            check("gps_accuracy_over_100m_unverifiable", True, "accuracy 145m rejected")
            await snap("14_gps_low_accuracy")

            # Distance > 250m (offset ~0.004 deg lat ~= 445m)
            await mock_geo(lat11 + 0.004, lng11, 20.0)
            await cdp.eval("document.getElementById('btn-retry-gps').click()")
            await cdp.wait_for("document.body.textContent.includes('445 m') || document.body.textContent.includes('444 m')")
            check("gps_distance_over_250m_unverifiable", True, "distance ~445m flagged unverifiable")
            await snap("15_gps_far_over_250m")

            # 10. No-coord non-duplicate OA0006 (BDM009)
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM009\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0006")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0006\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0006\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.body.textContent.includes('No GPS coordinates on file')")
            check("no_coords_OA0006_unverifiable", True, "No GPS coordinates on file")
            await snap("08_visit_no_coords_oa0006")

            # 11. OA0329 / OA0801 (no-coord name+phone duplicate, BDM002)
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM002\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0329")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0329\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0329\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.querySelectorAll('[data-confirm]').length === 2")
            check("OA0329_two_button_confirm", True, "2 confirm buttons (OA0329 & OA0801)")
            await snap("09_visit_oa0329_ambig")

            # 12. OA0812 / OA0169 (0.0m pair -> BDM-declared)
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM002\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0812")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0812\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0812\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.querySelectorAll('[data-confirm]').length === 2")
            await cdp.eval("document.querySelector('[data-confirm^=\"OA0812\"]').click()")
            await asyncio.sleep(0.15)
            await snap("10_visit_oa0812_ambig_declared")
            await cdp.eval("document.getElementById('btn-save-visit').click()")
            await cdp.wait_for("document.body.textContent.includes('BDM-declared')")
            check("OA0812_saved_BDM_declared", True, "BDM-declared badge shown")

            # 13. OA0280 / OA0620 (Erode 45.3m pair, BDM011)
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM011\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0280")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0280\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0280\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.querySelectorAll('[data-confirm]').length === 2")
            check("OA0280_erode_45m_ambiguous", True, "OA0280/OA0620 2-button confirm")
            await snap("11_visit_oa0280_erode_45m")

            # 14. Both-billed folded pair OA0815 / OA0234 (BDM001)
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM001\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0815")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0815\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0815\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.querySelectorAll('[data-confirm]').length === 2")
            # Intentionally tap OA0234 (the secondary!) to check what saves in DB
            await cdp.eval("document.querySelector('[data-confirm^=\"OA0234\"]').click()")
            await cdp.eval("document.getElementById('btn-save-visit').click()")
            await cdp.wait_for("document.body.textContent.includes('Visit Saved')")
            await snap("12_saved_oa0815_secondary_tap")
            conn = sqlite3.connect(str(db_file))
            row_815 = conn.execute("SELECT outlet_code, confirmed_outlet_ref, confirmation_source FROM new_visits WHERE outlet_code='OA0815'").fetchone()
            conn.close()
            check("OA0815_saved_under_code", row_815 is not None, f"saved row={row_815}")

            # 15. Offline mid-visit -> reconnect -> exactly 1 saved row
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM001\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0741")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0741\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0741\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.getElementById('btn-save-visit')")
            await cdp.call("Network.emulateNetworkConditions", {"offline": True, "latency": 0, "downloadThroughput": 0, "uploadThroughput": 0})
            await cdp.eval("document.getElementById('btn-save-visit').click()")
            await cdp.wait_for("document.body.textContent.includes('Saved offline')")
            await snap("17_offline_mid_visit_sync")
            await cdp.call("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})
            await cdp.eval("document.getElementById('btn-sync').click()")
            await asyncio.sleep(1.0)
            conn = sqlite3.connect(str(db_file))
            cnt_741 = conn.execute("SELECT COUNT(*) FROM new_visits WHERE outlet_code='OA0741'").fetchone()[0]
            conn.close()
            check("offline_sync_exactly_one_row", cnt_741 == 1, f"count={cnt_741}")

            # 16. Double-tap Save -> exactly 1 row
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM001\"]').click()")
            await cdp.wait_for("document.getElementById('beat-search')")
            await search_outlet("OA0796")
            await cdp.wait_for("document.querySelector('[data-outlet=\"OA0796\"]')")
            await cdp.eval("document.querySelector('[data-outlet=\"OA0796\"]').click()")
            await cdp.wait_for("document.getElementById('btn-start-visit')")
            await cdp.eval("document.getElementById('btn-start-visit').click()")
            await cdp.wait_for("document.getElementById('btn-save-visit')")
            await cdp.eval("(() => { const b=document.getElementById('btn-save-visit'); b.click(); b.click(); })()")
            await cdp.wait_for("document.body.textContent.includes('Visit Saved')")
            await asyncio.sleep(0.4)
            conn = sqlite3.connect(str(db_file))
            cnt_796 = conn.execute("SELECT COUNT(*) FROM new_visits WHERE outlet_code='OA0796'").fetchone()[0]
            conn.close()
            check("double_tap_save_one_row", cnt_796 == 1, f"count={cnt_796}")

            # 17. Long outlet & owner names stress test (60+ chars)
            await go_home()
            await cdp.eval("document.querySelector('[data-bdm=\"BDM006\"]').click()")
            await cdp.wait_for("document.querySelector('[data-outlet]')")
            await cdp.eval("""(() => {
                const card = document.querySelector('[data-outlet]');
                card.querySelector('.outlet-title').textContent = '#1 · Sri Venkatachalapathy Super Mega Mobile World Communications Pvt Ltd - Main Counter';
            })()""")
            await snap("19_long_names_stress")

            results["console_errors"] = cdp.console_errors
            results["exceptions"] = cdp.exceptions
            await cdp.close()
    finally:
        ch.terminate()
        srv.terminate()
        try:
            ch.wait(timeout=5)
            srv.wait(timeout=5)
        except Exception:
            pass

    # 18. Separate server boot with AS_OF_DATE=2026-06-30
    env2 = os.environ.copy()
    db2 = Path(tempfile.mkdtemp(prefix="cc_qa2_")) / "qa2.db"
    env2["APP_DB_PATH"] = str(db2)
    env2["AS_OF_DATE"] = "2026-06-30"
    srv2 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8022"],
        cwd=str(ROOT), env=env2, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        wait_http("http://127.0.0.1:8022/api/health")
        h2 = json.loads(urllib.request.urlopen("http://127.0.0.1:8022/api/health").read().decode())
        check("as_of_date_override_2026_06_30", h2["as_of_date"] == "2026-06-30", f"as_of={h2['as_of_date']}")
    finally:
        srv2.terminate()
        try:
            srv2.wait(timeout=5)
        except Exception:
            pass

    (ROOT / "qa_screenshots" / "qa_report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    passed = sum(1 for c in results["checks"] if c["ok"])
    failed = sum(1 for c in results["checks"] if not c["ok"])
    print(f"\n=== QA SUMMARY: {passed} PASS, {failed} FAIL, console_errors={len(results['console_errors'])}, exceptions={len(results['exceptions'])} ===")
    return results


if __name__ == "__main__":
    asyncio.run(run_qa())
