#!/usr/bin/env python3
"""Two-profile IndexedDB isolation + storage-fallback verification (Phase 5 §8).

Profile A and Profile B are separate browser contexts (fully isolated storage,
equivalent to two browser profiles). Also verifies the in-memory fallback when
IndexedDB is unavailable.
"""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parent.parent
s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
BASE = f"http://127.0.0.1:{PORT}"
env = dict(os.environ); env.update({
    "ESPS_DB_PATH": "/tmp/esps_profiles.db", "ESPS_SECRET_KEY": "x",
    "ESPS_ADMIN_USER": "a", "ESPS_ADMIN_PASSWORD": "B12345678!", "ESPS_ADMIN_EMAIL": "a@b.c"})
_log = open("/tmp/esps_profiles_server.log", "w")
srv = subprocess.Popen([sys.executable, "-c",
    f"from app import app; app.run('127.0.0.1',{PORT},debug=False,use_reloader=False)"],
    cwd=str(ROOT), env=env, stdout=_log, stderr=subprocess.STDOUT)

def health():
    for _ in range(150):  # ~model warmup can take 30-60s on slow CI runners
        try:
            urllib.request.urlopen(BASE + "/api/health", timeout=2); return True
        except Exception: time.sleep(0.4)
    _log.flush()
    print("SERVER LOG:", open("/tmp/esps_profiles_server.log").read()[-2000:])
    return False

def make_prediction(page):
    page.goto(BASE + "/", wait_until="networkidle")
    page.locator('.nav-item[data-tab="predict"]').click()
    page.locator("#predictForm button[type=submit]").click()
    expect(page.locator("#salText")).not_to_have_text("—", timeout=30000)

def hist_count(page):
    page.locator('.nav-item[data-tab="history"]').click()
    page.wait_for_timeout(400)
    return page.locator("#historyBody tr").count()

ok = True
def check(name, cond, detail=""):
    global ok
    ok = ok and cond
    print(("PASS" if cond else "FAIL"), name, detail)

try:
    assert health(), "server did not start"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        # ---------- Profile A ----------
        ctxA = browser.new_context()
        pA = ctxA.new_page()
        make_prediction(pA)
        nA = hist_count(pA)
        check("A: prediction saved to IndexedDB", nA >= 1, f"rows={nA}")
        # inspect actual IDB contents
        idb = pA.evaluate("""() => new Promise(res => {
            const r = indexedDB.open('esps-local', 1);
            r.onsuccess = () => {
                const d = r.result;
                const tx = d.transaction('predictions').objectStore('predictions').getAll();
                tx.onsuccess = () => res(tx.result.length); tx.onerror = () => res(-1);
            }; r.onerror = () => res(-2);
        })""")
        check("A: IndexedDB store populated", idb == nA, f"idb={idb} ui={nA}")
        # reload persistence
        pA.reload(wait_until="networkidle")
        check("A: survives reload", hist_count(pA) == nA)

        # ---------- Profile B (independent context = separate profile) ----------
        ctxB = browser.new_context()
        pB = ctxB.new_page()
        pB.goto(BASE + "/", wait_until="networkidle")
        nB = hist_count(pB)
        check("B: no visibility of A's history", nB == 0, f"B rows={nB}")
        # B makes its own prediction
        make_prediction(pB)
        nB2 = hist_count(pB)
        check("B: own history independent", nB2 == 1, f"B rows={nB2}")
        # A unaffected by B
        pA.reload(wait_until="networkidle")
        check("A: unaffected by B", hist_count(pA) == nA)

        # ---------- A clears all; B unaffected ----------
        pA.locator('.nav-item[data-tab="history"]').click()
        pA.on("dialog", lambda d: d.accept())
        pA.locator("#btnClearHistory").click()
        pA.wait_for_timeout(500)
        check("A: clear-all empties A", hist_count(pA) == 0)
        pB.reload(wait_until="networkidle")
        check("B: unaffected by A's clear", hist_count(pB) == 1)
        ctxA.close(); ctxB.close()

        # ---------- IndexedDB unavailable → in-memory fallback ----------
        ctxC = browser.new_context()
        pC = ctxC.new_page()
        pC.add_init_script("delete window.indexedDB;")
        pC.goto(BASE + "/", wait_until="networkidle")
        make_prediction(pC)
        nC = hist_count(pC)
        check("C: fallback stores in-session", nC >= 1, f"rows={nC}")
        note = pC.locator("#historyStorageNote")
        check("C: storage-unavailable notice shown", note.is_visible())
        pC.reload(wait_until="networkidle")
        pC.locator('.nav-item[data-tab="history"]').click()
        pC.wait_for_timeout(400)
        nC2 = pC.locator("#historyBody tr").count()
        check("C: fallback does not survive reload", nC2 == 0, f"after reload rows={nC2}")
        ctxC.close()
        browser.close()
finally:
    srv.terminate()
    try: srv.wait(timeout=5)
    except Exception: srv.kill()

sys.exit(0 if ok else 1)
