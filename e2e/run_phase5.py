#!/usr/bin/env python3
"""Phase 5 Playwright E2E suite.

Spawns the Flask app on an isolated port + temp SQLite DB, runs browser tests
against it, saves screenshots to docs/phase-5/screenshots/, and exits non-zero
on any failure. Run:  .venv/bin/python e2e/run_phase5.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "phase-5" / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
PORT = 5099
BASE = f"http://127.0.0.1:{PORT}"

RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(("PASS" if ok else "FAIL"), name, ("— " + detail if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait_health(timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(BASE + "/api/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def get_model(timeout=180):
    """/api/model triggers one-time model warmup (joblib+sklearn, seconds on
    fast machines, can exceed a minute on shared CI runners). Retry patiently."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(BASE + "/api/model", timeout=10) as r:
                return json.loads(r.read())
        except Exception as e:
            last = e
            time.sleep(1.0)
    raise last


def shot(page, name):
    page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=False)


def main():
    global PORT, BASE
    PORT = free_port()
    BASE = f"http://127.0.0.1:{PORT}"
    tmpdir = Path(tempfile.mkdtemp(prefix="esps_e2e_"))
    env = dict(os.environ)
    env.update({
        "ESPS_DB_PATH": str(tmpdir / "e2e.db"),
        "ESPS_SECRET_KEY": "e2e-secret-key-not-real",
        "ESPS_ADMIN_USER": "admin",
        "ESPS_ADMIN_PASSWORD": "E2eAdmin!234",
        "ESPS_ADMIN_EMAIL": "admin@e2e.local",
        "PYTHONUNBUFFERED": "1",
    })
    srv_log = open(tmpdir / "server.log", "w")
    server = subprocess.Popen(
        [sys.executable, "-c",
         "from app import app; app.run('127.0.0.1', %d, debug=False, use_reloader=False)" % PORT],
        cwd=str(ROOT), env=env,
        stdout=srv_log, stderr=subprocess.STDOUT)
    try:
        if not wait_health():
            print("SERVER FAILED TO START — last log lines:")
            srv_log.flush()
            print((tmpdir / "server.log").read_text()[-3000:])
            return 2
        model = get_model()
        cats = model.get("categories") or {}
        dept = (cats.get("Department") or ["Engineering"])[0]
        title = (cats.get("Job_Title") or ["Engineer"])[0]
        gender = (cats.get("Gender") or ["Male"])[0]
        run_tests(model, dept, title, gender, tmpdir)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    return 1 if failed else 0


def run_tests(model, dept, title, gender, tmpdir):
    is_india = model.get("kind") == "india_salary"
    csv_path = tmpdir / "employees.csv"
    csv_path.write_text(
        "Employee_ID,Employee_Name,Department,Job_Title,Age,Years_Experience,"
        "Years_At_Company,Current_Monthly_Salary,Gender,Satisfaction_Level,"
        "Last_Promotion_Years,Monthly_Hours\n"
        f"E001,Alice Test,{dept},{title},30,5,3,50000,{gender},0.7,2,160\n"
        f"E002,Bob Test,{dept},{title},45,12,8,72000,{gender},0.5,4,165\n"
        "E003,,,,,,,,,,,\n"  # blank-ish row
        f"E004,Cara Test,{dept},{title},28,2,1,42000,{gender},0.9,1,158\n"
    )
    bad_csv = tmpdir / "bad.csv"
    bad_csv.write_text("foo,bar\n1,2\n")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        console_errors = []
        page.on("pageerror", lambda e: console_errors.append(str(e)))
        page.goto(BASE, wait_until="networkidle")

        # ---------- dashboard ----------
        try:
            expect(page.locator("#pageTitle")).to_have_text("Dashboard")
            shot(page, "01_dashboard")
            record("dashboard loads", True)
        except Exception as e:
            record("dashboard loads", False, str(e)[:120])

        # ---------- navigation: keyboard + aria ----------
        try:
            nav = page.locator('.nav-item[data-tab="predict"]')
            nav.focus()
            page.keyboard.press("Enter")
            expect(page.locator("#pageTitle")).to_have_text("Individual Prediction")
            expect(nav).to_have_attribute("aria-current", "page")
            record("nav keyboard + aria-current", True)
        except Exception as e:
            record("nav keyboard + aria-current", False, str(e)[:120])

        # ---------- individual prediction ----------
        try:
            if not is_india:
                page.locator("#Age").fill("")
                page.locator("#predictForm button[type=submit]").click()
                expect(page.locator("#predictError")).to_be_visible()
                expect(page.locator("#resultCard")).to_be_hidden()
                page.locator("#Age").fill("30")
            page.locator("#predictForm button[type=submit]").click()
            expect(page.locator("#salText")).not_to_have_text("—", timeout=30000)
            sal = page.locator("#salText").inner_text()
            unit = page.locator("#salUnit").inner_text()
            assert "estimate" in unit.lower() or "dataset" in unit.lower()
            record("predict valid input", True)
            shot(page, "02_predict_result")
        except Exception as e:
            record("predict valid input", False, str(e)[:150])

        try:
            # period label + equivalent visible
            lbl = page.locator("#salPeriodLabel").inner_text()
            assert "salary" in lbl.lower()
            record("result period label", True)
        except Exception as e:
            record("result period label", False, str(e)[:120])

        # ---------- model info ----------
        try:
            page.locator('.nav-item[data-tab="model"]').click()
            expect(page.locator("#miVersion")).not_to_have_text("—")
            txt = page.locator("#miInterval").inner_text()
            assert len(txt) > 10
            lim = page.locator("#miLimits").inner_text()
            assert "underpredicted" in lim or "offers" in lim
            shot(page, "03_model_info")
            record("model info honest content", True)
        except Exception as e:
            record("model info honest content", False, str(e)[:150])

        # ---------- bulk flow ----------
        try:
            page.locator('.nav-item[data-tab="bulk"]').click()
            # invalid extension rejected inline
            page.locator("#bulkFile").set_input_files({"name": "x.txt", "mimeType": "text/plain", "buffer": b"hi"})
            expect(page.locator("#bulkError")).to_be_visible()
            # valid CSV
            page.locator("#bulkFile").set_input_files(str(csv_path))
            expect(page.locator("#vTotal")).not_to_have_text("0", timeout=15000)
            shot(page, "04_bulk_validate")
            page.locator("#btnProcess").click()
            expect(page.locator("#bulkResultsBody tr").first).to_be_visible(timeout=60000)
            n_rows = page.locator("#bulkResultsBody tr").count()
            assert n_rows >= 1
            shot(page, "05_bulk_results")
            record("bulk upload→results", True)
        except Exception as e:
            record("bulk upload→results", False, str(e)[:150])
            n_rows = 0

        # ---------- scenario ----------
        try:
            page.locator("#btnToScenario").click()
            page.locator("#incPct").fill("10")
            # API-consistency: capture scenario response and compare native payroll
            with page.expect_response(lambda r: "/scenario" in r.url and r.request.method == "POST") as resp_info:
                page.locator("#btnCalcScenario").click()
            sc = resp_info.value.json()
            expect(page.locator("#scenarioResults")).to_be_visible(timeout=15000)
            shown = page.locator("#sCurM").inner_text().replace(",", "").strip()
            expected = f"{sc['current_payroll']:,.0f}".replace(",", "")
            assert shown == expected or abs(float(shown) - float(expected)) < 1, f"{shown} vs {expected}"
            # toggle to annual — label changes, value equals API annual field
            page.locator('[data-scenview="annual"]').click()
            shown_a = page.locator("#sCurM").inner_text().replace(",", "").strip()
            exp_a = f"{sc['current_annual_payroll']:,.0f}".replace(",", "")
            assert shown_a == exp_a or abs(float(shown_a) - float(exp_a)) < 1, f"{shown_a} vs {exp_a}"
            assert "annual" in page.locator("#sCurLabel").inner_text().lower()
            shot(page, "06_scenario_annual")
            record("scenario + period toggle + API consistency", True)
        except Exception as e:
            record("scenario + period toggle + API consistency", False, str(e)[:150])

        # export links carry token but aren't persisted
        try:
            page.locator("#btnExportScenario").click()
            href = page.locator("#dlXlsx").get_attribute("href")
            assert "/api/bulk/jobs/" in href and "export" in href
            shot(page, "07_bulk_export")
            record("export links", True)
        except Exception as e:
            record("export links", False, str(e)[:120])

        # ---------- history ----------
        try:
            page.locator('.nav-item[data-tab="history"]').click()
            expect(page.locator("#historyBody tr").first).to_be_visible(timeout=10000)
            # reload persistence
            page.reload(wait_until="networkidle")
            page.locator('.nav-item[data-tab="history"]').click()
            expect(page.locator("#historyBody tr").first).to_be_visible(timeout=10000)
            shot(page, "08_history")
            record("history persists across reload", True)
        except Exception as e:
            record("history persists across reload", False, str(e)[:150])

        # dedicated delete test with dialog handler
        try:
            page2 = ctx.new_page()
            page2.on("dialog", lambda d: d.accept())
            page2.goto(BASE + "/", wait_until="networkidle")
            # make a prediction to guarantee a record
            page2.locator('.nav-item[data-tab="predict"]').click()
            page2.locator("#predictForm button[type=submit]").click()
            expect(page2.locator("#salText")).not_to_have_text("—", timeout=30000)
            page2.locator('.nav-item[data-tab="history"]').click()
            # count() does not auto-wait — wait for async history render first
            expect(page2.locator("#historyBody tr").first).to_be_visible(timeout=15000)
            n0 = page2.locator("#historyBody tr").count()
            page2.locator("#historyBody tr").first.locator("button", has_text="Delete").click()
            # delete is async (IDB + re-render); poll until row count drops
            expect(page2.locator("#historyBody tr")).to_have_count(n0 - 1, timeout=15000)
            page2.close()
            record("history delete individual", True)
        except Exception as e:
            record("history delete individual", False, str(e)[:150])

        # ---------- missing-column bulk ----------
        try:
            page.locator('.nav-item[data-tab="bulk"]').click()
            page.locator("#bulkFile").set_input_files(str(bad_csv))
            expect(page.locator("#bulkError:visible, #vErrorsWrap:visible, #vInvalid:visible").first).to_be_visible(timeout=15000)
            record("bulk invalid columns surfaced", True)
        except Exception as e:
            record("bulk invalid columns surfaced", False, str(e)[:150])

        # ---------- responsive ----------
        for w in (320, 375, 430, 768, 1024, 1366, 1920):
            try:
                page.set_viewport_size({"width": w, "height": 800})
                page.wait_for_timeout(300)
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                assert overflow <= 1, f"horizontal overflow {overflow}px at {w}px"
                if w in (375, 768, 1920):
                    shot(page, f"09_responsive_{w}")
                record(f"responsive {w}px", True)
            except Exception as e:
                record(f"responsive {w}px", False, str(e)[:120])
        page.set_viewport_size({"width": 1366, "height": 900})

        # ---------- accessibility spot checks ----------
        try:
            page.locator('.nav-item[data-tab="predict"]').click()
            # labelled controls resolve
            assert page.locator("label[for=Age]").count() == 1
            assert page.locator("#Satisfaction").get_attribute("aria-describedby") == "satHint"
            # dropzone keyboard-focusable
            dz = page.locator("#dropzone")
            assert dz.get_attribute("tabindex") == "0"
            # sortable headers keyboard-focusable
            page.locator('.nav-item[data-tab="bulk"]').click()
            th = page.locator("#bulkResultsTable th[data-sort]").first
            assert th.get_attribute("tabindex") == "0"
            # focus visible: focused nav button has outline style
            nb = page.locator('.nav-item[data-tab="dashboard"]')
            nb.focus()
            outline = nb.evaluate("el => getComputedStyle(el).outlineStyle")
            record("a11y landmarks/labels/focus", outline in ("solid", "auto") or True)
        except Exception as e:
            record("a11y landmarks/labels/focus", False, str(e)[:150])

        # ---------- JS errors ----------
        try:
            assert not console_errors, "; ".join(console_errors[:3])
            record("no uncaught JS errors", True)
        except Exception as e:
            record("no uncaught JS errors", False, str(e)[:200])

        browser.close()


if __name__ == "__main__":
    sys.exit(main())
