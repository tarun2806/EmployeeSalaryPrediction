// Employee Salary Prediction System — frontend
let importanceChart, dashDeptChart;
let modelSchema = null;
let historyPage = 1, historySearchTerm = "", allHistoryItems = [];
const HISTORY_PAGE_SIZE = 20;

// Bulk workflow state — jobs are EPHEMERAL: the token below is the only key,
// held in memory for this page session. Nothing is listed or shared server-side.
let bulkFile = null, bulkValid = [], bulkErrors = [], bulkAllValid = null, currentJobToken = null;
let bulkResultsAll = [], bulkResultsPage = 1, bulkSort = {key: "Estimated_Salary", dir: -1};
const BULK_PAGE_SIZE = 25;

const PAGE_META = {
    dashboard: ["Dashboard", "Company-wide salary planning overview"],
    predict: ["Individual Prediction", "Estimate a salary benchmark for one employee"],
    bulk: ["Bulk Salary Planning", "Upload → validate → estimate → plan increments → export"],
    history: ["Prediction History", "Stored predictions and bulk jobs"],
    model: ["Model Information", "Active model, data and honest metrics"],
};

async function api(path, options = {}) {
    const opts = { ...options };
    opts.headers = { ...(opts.headers || {}) };
    if (opts.body && typeof opts.body === "string") opts.headers["Content-Type"] = "application/json";
    const res = await fetch(path, { credentials: "same-origin", ...opts });
    let data = null;
    try { data = await res.json(); } catch (_) {}
    if (!res.ok) {
        const err = new Error((data && data.error) || `Request failed (${res.status})`);
        err.status = res.status; err.data = data; throw err;
    }
    return data;
}

// User-facing error text — never raw stack traces or internal details.
function friendlyError(err) {
    if (!err) return "Something went wrong. Please try again.";
    if (err.status === 429) return "Rate limit reached — please wait a moment and try again.";
    if (err.status === 404) return "This item was not found — it may have expired or been deleted.";
    if (err.status === 503) return "The service is busy or temporarily unavailable — please retry shortly.";
    if (err.status === 0 || err instanceof TypeError) return "Network problem — check your connection and try again.";
    return err.message || "Something went wrong. Please try again.";
}
function bulkError(msg) {
    const el = document.getElementById("bulkError");
    if (!msg) { el.classList.add("hidden"); el.textContent = ""; return; }
    el.textContent = msg; el.classList.remove("hidden");
}

const fmt = (v, cur = true) => v == null ? "—" : (cur ? Number(v).toLocaleString(undefined, {maximumFractionDigits: 0}) : v);
// Salary unit label for bulk/scenario displays. Backend is authoritative;
// this only formats the unit string the API returns.
function salaryUnitLabel(salaryUnit, period) {
    const per = period === "annual" ? "/yr" : "/mo";
    if (salaryUnit === "inr_annual") return "₹" + per;
    if (salaryUnit === "inr_monthly") return "₹" + per;
    if (salaryUnit === "monthly_income_dataset_currency") return "USD" + per + " (dataset)";
    return (salaryUnit || "salary") + per;
}
// Currency symbol — "" when the unit's currency is unspecified (never guess ₹/$).
function salaryCurrencySymbol(unit) {
    const u = (unit || "").toLowerCase();
    if (u.includes("inr")) return "₹";
    return "";
}
// Human label for salary displays; backend salary_unit is authoritative.
function salaryDisplayLabel(unit, period) {
    const u = (unit || "").toLowerCase();
    if (u === "monthly_income_dataset_currency") return "USD / month (dataset currency)";
    if (u.includes("inr")) return "₹ / " + (period === "annual" ? "year" : "month") + " (INR)";
    if (u.includes("annual")) return "dataset units / year (currency unspecified)";
    return "dataset units / " + (period === "annual" ? "year" : "month") + " (unspecified)";
}

// ---------- Boot ----------
function boot() {
    loadModelSchema(); loadDashboard(); checkHealth();
}

// ---------- Navigation ----------
document.querySelectorAll(".nav-item").forEach(i => i.addEventListener("click", () => switchTab(i.dataset.tab)));
document.querySelectorAll("[data-goto]").forEach(b => b.addEventListener("click", () => switchTab(b.dataset.goto)));
function switchTab(tab) {
    document.querySelectorAll(".nav-item").forEach(i => {
        const on = i.dataset.tab === tab;
        i.classList.toggle("active", on);
        if (on) i.setAttribute("aria-current", "page"); else i.removeAttribute("aria-current");
    });
    document.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));
    document.getElementById(tab).classList.add("active");
    const [t, s] = PAGE_META[tab] || [tab, ""];
    document.getElementById("pageTitle").textContent = t;
    document.getElementById("pageSub").textContent = s;
    if (tab === "history") { historyPage = 1; fetchHistory(); fetchJobs(); }
    if (tab === "dashboard") loadDashboard();
}

// ---------- Model schema ----------
async function loadModelSchema() {
    try {
        modelSchema = await api("/api/model");
        populateSelect("Department", modelSchema.categories.Department);
        populateSelect("Job_Title", modelSchema.categories.Job_Title);
        populateSelect("Gender", modelSchema.categories.Gender);
        if (modelSchema.features && !modelSchema.features.includes("Hours"))
            document.getElementById("hoursBlock").classList.add("hidden");
        document.getElementById("modelBadge").textContent = modelSchema.active_version.toUpperCase();
        document.getElementById("modelCaveat").textContent = (modelSchema.caveats || [""])[0];
        document.getElementById("tplModel").textContent = modelSchema.active_version;
        const isIndia = modelSchema.kind === "india_salary";
        document.getElementById("standardFields").classList.toggle("hidden", isIndia);
        document.getElementById("indiaFields").classList.toggle("hidden", !isIndia);
        if (isIndia) {
            const cats = modelSchema.categories || {};
            populateSelect("Job_TitleI", cats.Job_Title || []);
            populateSelect("CityI", [{v:"",t:"Other / not listed"}, ...(cats.City || []).map(c => ({v:c,t:c}))]);
            populateSelect("SeniorityI", [{v:"",t:"Auto (from experience)"}, ...(cats.Seniority || []).map(c => ({v:c,t:c}))]);
            const jt = document.getElementById("Job_TitleI");
            jt.addEventListener("change", e => {
                const fam = (modelSchema.job_families || {})[e.target.value];
                document.getElementById("jobFamilyHint") && (document.getElementById("jobFamilyHint").textContent = fam ? "Family: " + fam : "");
            });
        }
        document.getElementById("miVersion").textContent = modelSchema.active_version;
        document.getElementById("miDataset").textContent = modelSchema.dataset || "—";
        document.getElementById("miUnit").textContent = isIndia ? "₹ / year (annual INR, dataset)" : salaryDisplayLabel(modelSchema.salary_unit, modelSchema.salary_period);
        document.getElementById("miPeriod").textContent = modelSchema.salary_period === "annual" ? "Annual" : modelSchema.salary_period === "monthly" ? "Monthly" : (modelSchema.salary_period || "—");
        document.getElementById("miTrained").textContent = modelSchema.trained_at ? String(modelSchema.trained_at).slice(0, 10) : "—";
        document.getElementById("miFingerprint").textContent = modelSchema.dataset_fingerprint ? String(modelSchema.dataset_fingerprint).slice(0, 16) + "…" : "—";
        document.getElementById("miFeatures").textContent = modelSchema.features.join(", ");
        // interval methodology
        const miI = document.getElementById("miInterval"); miI.innerHTML = "";
        const iv = modelSchema.interval;
        if (iv) {
            const rows = [
                ["Method", iv.calibration === "split_conformal_abs_nonconformity"
                    ? "Quantile models (p10–p90) + split-conformal adjustment" : (iv.type || "—")],
                ["Target coverage", iv.target_coverage != null ? Math.round(iv.target_coverage * 100) + "%" : "—"],
                ["Measured coverage (held-out)", iv.holdout_coverage != null ? (iv.holdout_coverage * 100).toFixed(1) + "%" : "—"],
                ["Mean interval width", iv.holdout_mean_width_inr != null ? "₹" + Number(iv.holdout_mean_width_inr).toLocaleString("en-IN") : "—"],
                ["Calibration", iv.note || "—"],
            ];
            rows.forEach(([k, v]) => {
                const d = document.createElement("div"); d.className = "flex justify-between gap-4";
                const a = document.createElement("span"); a.style.color = "var(--faint)"; a.textContent = k;
                const b = document.createElement("span"); b.className = "font-semibold text-right"; b.textContent = v;
                d.appendChild(a); d.appendChild(b); miI.appendChild(d);
            });
        } else {
            const p = document.createElement("p"); p.textContent = "No prediction interval is provided by the active model — point estimates only.";
            miI.appendChild(p);
        }
        // limitations — honest, static disclosure (never invented metrics)
        const miL = document.getElementById("miLimits"); miL.innerHTML = "";
        [
            "Salary postings are advertised ranges, not necessarily accepted offers — predictions estimate typical postings for a profile.",
            "High salaries tend to be underpredicted and low salaries overpredicted (regression toward the mean).",
            "Error differs by seniority group; some seniority bands have substantially wider intervals.",
            "Predictions reflect the training period; they do not account for market changes after training.",
            "Estimates are decision support only — not a basis for employment decisions on their own.",
        ].forEach(t => { const li = document.createElement("li"); li.textContent = "• " + t; miL.appendChild(li); });
        document.getElementById("miCaveats").innerHTML = "";
        (modelSchema.caveats || []).forEach(c => {
            const li = document.createElement("li"); li.textContent = "• " + c;
            document.getElementById("miCaveats").appendChild(li);
        });
        const isInd = isIndiaModel();
        const unitSym = isInd ? "₹" : salaryCurrencySymbol(modelSchema.salary_unit);
        const unitLbl = isInd ? "₹ / year (annual, dataset)" : salaryDisplayLabel(modelSchema.salary_unit, modelSchema.salary_period);
        document.getElementById("dUnit1").textContent = unitLbl + (isInd ? "" : " · estimate");
        document.getElementById("salUnit").textContent = unitLbl + " · benchmark estimate";
        // categories
        const fill = (id, vals) => { const el = document.getElementById(id); el.innerHTML = "";
            (vals || []).forEach(v => { const d = document.createElement("div"); d.textContent = v; el.appendChild(d); }); };
        fill("miDepts", modelSchema.categories.Department);
        fill("miGenders", modelSchema.categories.Gender);
        const titles = document.getElementById("miTitles"); titles.innerHTML = "";
        (modelSchema.categories.Job_Title || []).forEach(t => {
            const fam = (modelSchema.job_families || {})[t] || "Other";
            const d = document.createElement("div");
            d.innerHTML = "";
            const s1 = document.createElement("span"); s1.textContent = t;
            const s2 = document.createElement("span"); s2.style.color = "var(--faint)"; s2.textContent = " · " + fam;
            d.appendChild(s1); d.appendChild(s2); titles.appendChild(d);
        });
        // metrics
        const mets = document.getElementById("miMetrics"); mets.innerHTML = "";
        const ev = modelSchema.metrics || {};
        const cards = [["Salary R²", ev.salary_test_r2], ["Salary MAE", ev.salary_test_mae],
                       ["Salary RMSE", ev.salary_test_rmse], ["Salary MedAE", ev.salary_test_medae],
                       ["Attrition ROC-AUC", ev.attrition_test_roc_auc], ["Attrition PR-AUC", ev.attrition_test_pr_auc]];
        cards.forEach(([label, val]) => {
            if (val == null) return;
            const d = document.createElement("div"); d.className = "card p-4 text-center";
            const p = document.createElement("p"); p.className = "stat-label"; p.textContent = label;
            const n = document.createElement("p"); n.className = "stat-num mt-1"; n.textContent = Number(val).toFixed(3);
            d.appendChild(p); d.appendChild(n); mets.appendChild(d);
        });
        if (!mets.children.length) { const p = document.createElement("p"); p.className = "text-xs"; p.style.color = "var(--dim)"; p.textContent = "No evaluation metrics recorded for this version."; mets.appendChild(p); }
        // template column guide — {name, required, note} objects from /api/model
        const tc = document.getElementById("tplColumns"); tc.innerHTML = "";
        (modelSchema.template_columns || []).forEach(c => {
            const d = document.createElement("div");
            const name = document.createElement("span");
            name.className = "font-semibold"; name.style.color = "var(--text)";
            name.textContent = (c.required ? "• " : "◦ ") + c.name + (c.required ? " *" : "");
            d.appendChild(name);
            if (c.note) {
                const n = document.createElement("span"); n.style.color = "var(--faint)";
                n.textContent = " — " + c.note; d.appendChild(n);
            }
            tc.appendChild(d);
        });
        if (modelSchema.bulk_limits) {
            const lim = document.createElement("div");
            lim.style.marginTop = "6px"; lim.style.color = "var(--faint)";
            lim.textContent = `Limits: ${modelSchema.bulk_limits.formats.join("/")} · max ${modelSchema.bulk_limits.max_file_mb} MB · ${modelSchema.bulk_limits.max_rows.toLocaleString()} rows. * = required.`;
            tc.appendChild(lim);
        }
        // dept hint for scenario overrides
        const hint = document.getElementById("deptIncHint");
        if (hint) hint.textContent = "Departments: " + (modelSchema.categories.Department || []).join(", ");
    } catch (err) { console.error("schema:", err); }
}
function populateSelect(id, values) {
    const sel = document.getElementById(id);
    if (!sel || !values || !values.length) return;
    sel.innerHTML = "";
    values.forEach(v => {
        const o = document.createElement("option");
        if (typeof v === "object" && v !== null) { o.value = v.v ?? v.value ?? ""; o.textContent = v.t ?? v.label ?? v.v; }
        else { o.value = o.textContent = v; }
        sel.appendChild(o);
    });
}
const isIndiaModel = () => modelSchema && modelSchema.kind === "india_salary";
// Pre-flight checks mirroring backend bounds; returns a message or null.
function validatePredictPayload(p, isInd) {
    const num = (v, lo, hi, label) => {
        if (!Number.isFinite(v)) return label + " must be a number.";
        if (v < lo || v > hi) return label + " must be between " + lo + " and " + hi + ".";
        return null;
    };
    if (isInd) {
        if (!p.Job_Title) return "Please select a supported job title.";
        return num(p.Experience, 0, 40, "Experience");
    }
    return num(p.Age, 16, 100, "Age") || num(p.Experience, 0, 60, "Experience")
        || num(p.Hours, 0, 500, "Monthly hours") || num(p.Satisfaction, 0, 1, "Satisfaction score");
}
const fmtSalary = (v) => v == null ? "—" : "₹" + Number(v).toLocaleString("en-IN", {maximumFractionDigits: 0});
document.getElementById("Job_Title").addEventListener("change", e => {
    const fam = (modelSchema && modelSchema.job_families || {})[e.target.value];
    document.getElementById("jobFamilyHint").textContent = fam ? "Family: " + fam : "";
});

// ---------- Health ----------
async function checkHealth() {
    try {
        const h = await api("/api/health");
        const ok = h.status === "ok";
        document.getElementById("statusDot").style.background = ok ? "var(--green)" : "var(--amber)";
        document.getElementById("statusText").textContent = ok ? "Engine online" : "Degraded";
    } catch (_) {
        document.getElementById("statusDot").style.background = "var(--red)";
        document.getElementById("statusText").textContent = "Offline";
    }
}

// ---------- Dashboard (browser-local data only) ----------
async function loadDashboard() {
    try {
        const [preds, bulks] = await Promise.all([LocalHistory.listPredictions(), LocalHistory.listBulks()]);
        document.getElementById("dPredictions").textContent = preds.length;
        const latest = bulks.sort((a, b) => (b.ts || 0) - (a.ts || 0))[0];
        if (!latest) {
            document.getElementById("dashOnboarding").classList.remove("hidden");
            document.getElementById("dashData").classList.add("hidden");
            return;
        }
        document.getElementById("dashOnboarding").classList.add("hidden");
        document.getElementById("dashData").classList.remove("hidden");
        const s = latest.summary || {};
        document.getElementById("dEmployees").textContent = latest.valid_rows ?? s.succeeded ?? "—";
        document.getElementById("dCurrent").textContent = fmt(s.avg_current_salary);
        document.getElementById("dBenchmark").textContent = fmt(s.avg_estimated_salary);
        document.getElementById("dIncrement").textContent = "—";
        document.getElementById("dPayroll").textContent = "—";
        // dept chart from stored aggregate stats (no per-employee rows kept)
        const dept = s.dept_stats || {};
        const labels = Object.keys(dept);
        if (dashDeptChart) dashDeptChart.destroy();
        dashDeptChart = new Chart(document.getElementById("dashDeptChart"), {
            type: "bar",
            data: { labels,
                datasets: [
                    { label: "Avg benchmark", data: labels.map(k => dept[k].avg_estimated_salary ?? 0), backgroundColor: "rgba(91,140,255,.75)", borderRadius: 6 },
                    { label: "Avg current", data: labels.map(k => dept[k].avg_current_salary ?? 0), backgroundColor: "rgba(124,91,255,.55)", borderRadius: 6 }] },
            options: { responsive: true, maintainAspectRatio: false,
                plugins: { legend: { labels: { color: "#8b95a5", font: { size: 11 } } } },
                scales: { y: { grid: { color: "rgba(255,255,255,.05)" }, border: { display: false }, ticks: { color: "#8b95a5", font: { size: 10 } } },
                          x: { grid: { display: false }, ticks: { color: "#8b95a5", font: { size: 10 } } } } },
        });
        // recent bulk summaries (this browser only)
        const jb = document.getElementById("dashJobs"); jb.innerHTML = "";
        bulks.sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 4).forEach(j => {
            const d = document.createElement("div");
            d.className = "flex justify-between items-center py-1.5 border-b"; d.style.borderColor = "var(--border)";
            const l = document.createElement("span"); l.className = "truncate"; l.style.color = "var(--text)";
            l.textContent = j.filename || "bulk upload";
            const r = document.createElement("span"); r.style.color = "var(--dim)"; r.className = "text-xs mono";
            r.textContent = `${j.valid_rows ?? "—"}/${j.total_rows ?? "—"} rows · ${new Date(j.ts || 0).toISOString().slice(5, 10)}`;
            d.appendChild(l); d.appendChild(r); jb.appendChild(d);
        });
    } catch (err) { console.error("dashboard:", err); }
}

// ---------- Individual prediction ----------
document.getElementById("Satisfaction").addEventListener("input", e => {
    document.getElementById("satValue").textContent = parseFloat(e.target.value).toFixed(2);
});
document.getElementById("predictForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("predictError"); errEl.classList.add("hidden");
    const btn = document.getElementById("btnPredict"); btn.disabled = true;
    document.getElementById("btnPredictLabel").textContent = "Running…";
    const isInd = isIndiaModel();
    const payload = isInd ? {
        Name: document.getElementById("NameI").value || "Anonymous",
        Job_Title: document.getElementById("Job_TitleI").value,
        Experience: parseFloat(document.getElementById("ExperienceI").value) || 0,
        City: document.getElementById("CityI").value || null,
        Seniority: document.getElementById("SeniorityI").value || null,
        Industry: document.getElementById("IndustryI").value || null,
    } : {
        Name: document.getElementById("Name").value || "Anonymous",
        Age: parseInt(document.getElementById("Age").value, 10),
        Gender: document.getElementById("Gender").value,
        Department: document.getElementById("Department").value,
        Job_Title: document.getElementById("Job_Title").value,
        Experience: parseInt(document.getElementById("Experience").value, 10),
        Hours: parseInt(document.getElementById("Hours").value || "160", 10),
        Promotion: document.querySelector('input[name="Promotion"]:checked').value,
        Satisfaction: parseFloat(document.getElementById("Satisfaction").value),
    };
    // Client-side pre-validation (backend remains authoritative).
    const vErr = validatePredictPayload(payload, isInd);
    if (vErr) { errEl.textContent = vErr; errEl.classList.remove("hidden"); btn.disabled = false; document.getElementById("btnPredictLabel").textContent = "Run prediction"; return; }
    try {
        const result = await api("/api/predict", { method: "POST", body: JSON.stringify(payload) });
        document.getElementById("resultEmpty").classList.add("hidden");
        const card = document.getElementById("resultCard"); card.classList.remove("hidden");
        document.getElementById("riskBlock").classList.toggle("hidden", isInd);
        document.getElementById("explainBlock").classList.toggle("hidden", isInd);
        document.getElementById("riskBadge").classList.add("hidden");
        if (isInd) {
            document.getElementById("salPeriodLabel").textContent = "Estimated annual salary (INR)";
            document.getElementById("salText").textContent = fmtSalary(result.salary_annual_inr);
            document.getElementById("salRangeLine").classList.remove("hidden");
            document.getElementById("salRangeLine").textContent =
                `Model range (p10–p90): ${fmtSalary(result.salary_p10_inr)} – ${fmtSalary(result.salary_p90_inr)} · ~80% target coverage on held-out data, not a guaranteed range · ${result.market_observations ?? "?"} supporting postings`;
            const eq = result.salary_annual_inr != null ? Math.round(result.salary_annual_inr / 12) : null;
            const eqEl = document.getElementById("salEquivalent");
            eqEl.classList.remove("hidden");
            eqEl.textContent = eq != null ? `≈ ${fmtSalary(eq)} /month equivalent` : "";
            document.getElementById("resultProvenance").classList.remove("hidden");
            document.getElementById("resultProvenance").textContent =
                `Title: ${result.canonical_title} · Family: ${result.job_family} · Support: ${result.support_level} · ${result.range_note || ""}`;
            document.getElementById("resultModel").textContent = "model: " + (result.model_version || "") + " · " + (result.disclaimer || "");
            if (importanceChart) { importanceChart.destroy(); importanceChart = null; }
            document.getElementById("shapList").innerHTML = "";
        } else {
            document.getElementById("riskBlock").classList.remove("hidden");
            document.getElementById("explainBlock").classList.remove("hidden");
            document.getElementById("riskBadge").classList.remove("hidden");
            document.getElementById("salRangeLine").classList.add("hidden");
            document.getElementById("salEquivalent").classList.add("hidden");
            document.getElementById("salEquivalent").textContent = "";
            const period = result.salary_period === "annual" ? "annual" : "monthly";
            document.getElementById("salPeriodLabel").textContent = "Estimated " + period + " salary";
            const unitSym = isIndiaModel() ? "₹" : salaryCurrencySymbol(result.salary_unit);
            document.getElementById("salText").textContent = unitSym + fmt(result.salary);
            document.getElementById("salUnit").textContent = salaryDisplayLabel(result.salary_unit, result.salary_period) + " · benchmark estimate";
            // Equivalent in the other period — display conversion of the API value only.
            if (result.salary != null) {
                const eqEl = document.getElementById("salEquivalent");
                eqEl.classList.remove("hidden");
                eqEl.textContent = period === "annual"
                    ? `≈ ${unitSym}${fmt(Math.round(result.salary / 12))} /month equivalent`
                    : `≈ ${unitSym}${fmt(Math.round(result.salary * 12))} /year equivalent`;
            }
            document.getElementById("riskText").textContent = (result.risk * 100).toFixed(1) + "%";
            const fill = document.getElementById("riskBarFill");
            fill.style.width = (result.risk * 100) + "%";
            fill.style.background = result.risk > 0.5 ? "var(--red)" : result.risk > 0.3 ? "var(--amber)" : "var(--green)";
            const badge = document.getElementById("riskBadge");
            badge.className = "badge " + (result.risk > 0.5 ? "badge-red" : result.risk > 0.3 ? "badge-amber" : "badge-green");
            badge.textContent = result.risk > 0.5 ? "HIGH RISK" : result.risk > 0.3 ? "ELEVATED" : "LOW RISK";
            document.getElementById("resultModel").textContent = "model: " + (result.model_version || "");
            const shap = document.getElementById("shapList"); shap.innerHTML = "";
            (result.explanation || []).slice(0, 4).forEach(d => {
                const row = document.createElement("div"); row.className = "flex items-center justify-between";
                const n = document.createElement("span"); n.style.color = "var(--dim)"; n.textContent = d.feature;
                const v = document.createElement("span"); v.className = "mono font-semibold";
                v.style.color = d.impact >= 0 ? "var(--red)" : "var(--green)";
                v.textContent = (d.impact >= 0 ? "+" : "") + d.impact.toFixed(3);
                row.appendChild(n); row.appendChild(v); shap.appendChild(row);
            });
            if (!result.explanation || !result.explanation.length) {
                const p = document.createElement("p"); p.className = "text-xs"; p.style.color = "var(--faint)";
                p.textContent = "No explanation available."; shap.appendChild(p);
            }
            renderImportanceChart(result.features || [], result.feat_imp || []);
        }
        document.getElementById("resultAnnounce").textContent =
            "Prediction complete. " + document.getElementById("salPeriodLabel").textContent +
            ": " + document.getElementById("salText").textContent + ".";
        // Save a summary locally (browser only — never sent to the server)
        LocalHistory.addPrediction({
            name: payload.Name || "Anonymous",
            salary: result.salary ?? result.salary_annual_inr ?? null,
            risk: result.risk ?? null,
            unit: result.salary_unit || null,
            model: result.model_version || "",
            kind: isInd ? "india_salary" : "standard",
        }).catch(() => {});
    } catch (err) { errEl.textContent = friendlyError(err); errEl.classList.remove("hidden"); }
    finally { btn.disabled = false; document.getElementById("btnPredictLabel").textContent = "Run prediction"; }
});
function renderImportanceChart(labels, data) {
    const ctx = document.getElementById("importanceChart").getContext("2d");
    if (importanceChart) { importanceChart.destroy(); importanceChart = null; }
    if (!labels || !labels.length) return;
    importanceChart = new Chart(ctx, {
        type: "bar",
        data: { labels, datasets: [{ data,
            backgroundColor: data.map(v => v > 0.15 ? "rgba(91,140,255,.85)" : "rgba(91,140,255,.25)"),
            borderRadius: 6, borderSkipped: false }] },
        options: { responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                y: { beginAtZero: true, grid: { color: "rgba(255,255,255,.05)" }, border: { display: false }, ticks: { color: "#8b95a5", font: { size: 10 } } },
                x: { grid: { display: false }, ticks: { color: "#8b95a5", font: { size: 10 } } } } },
    });
}

// ---------- Bulk workflow ----------
const dropzone = document.getElementById("dropzone");
dropzone.addEventListener("click", () => document.getElementById("bulkFile").click());
dropzone.addEventListener("dragover", e => { e.preventDefault(); dropzone.classList.add("drag"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag"));
dropzone.addEventListener("drop", e => {
    e.preventDefault(); dropzone.classList.remove("drag");
    if (e.dataTransfer.files[0]) setBulkFile(e.dataTransfer.files[0]);
});
dropzone.addEventListener("keydown", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); document.getElementById("bulkFile").click(); }
});
document.getElementById("bulkFile").addEventListener("change", e => { if (e.target.files[0]) setBulkFile(e.target.files[0]); });
function setBulkFile(f) {
    bulkError(null);
    if (!/\.(csv|xlsx)$/i.test(f.name)) { bulkError("Only .csv and .xlsx files are supported."); return; }
    if (f.size > 5 * 1024 * 1024) { bulkError("File exceeds the 5 MB limit."); return; }
    bulkFile = f;
    document.getElementById("bulkFileName").textContent = f.name + " · " + (f.size / 1024).toFixed(1) + " KB";
    document.getElementById("bulkFileName").classList.remove("hidden");
    validateBulkFile();
}
async function validateBulkFile() {
    const fd = new FormData(); fd.append("file", bulkFile);
    try {
        const data = await api("/api/bulk/validate", { method: "POST", body: fd });
        bulkValid = data.sample_valid || []; bulkErrors = data.errors || [];
        bulkAllValid = data; // keep counts
        document.getElementById("vTotal").textContent = data.total_rows;
        document.getElementById("vValid").textContent = data.valid_rows;
        document.getElementById("vInvalid").textContent = data.invalid_rows;
        document.getElementById("vFile").textContent = data.filename;
        // errors table
        const eb = document.getElementById("vErrorsBody"); eb.innerHTML = "";
        (data.errors || []).slice(0, 50).forEach(e => {
            const tr = document.createElement("tr");
            [e.row, e.EmpID ?? "—", e.Employee ?? "—", e.error].forEach((v, i) => {
                const td = document.createElement("td"); td.style.color = i === 3 ? "var(--red)" : "var(--dim)"; td.textContent = v; tr.appendChild(td);
            });
            eb.appendChild(tr);
        });
        document.getElementById("vErrorsWrap").classList.toggle("hidden", !(data.errors || []).length);
        const vb = document.getElementById("vValidBody"); vb.innerHTML = "";
        (data.sample_valid || []).forEach(e => {
            const tr = document.createElement("tr");
            [e.EmpID ?? "—", e.Employee ?? "—", e.Department, e.Job_Title].forEach(v => {
                const td = document.createElement("td"); td.textContent = v; tr.appendChild(td);
            });
            vb.appendChild(tr);
        });
        document.getElementById("vValidWrap").classList.toggle("hidden", !(data.sample_valid || []).length);
        document.getElementById("btnProcess").disabled = data.valid_rows === 0;
        setBulkStep(2);
    } catch (err) { bulkError("Validation failed: " + friendlyError(err)); }
}
function setBulkStep(n) {
    for (let i = 1; i <= 5; i++) {
        const el = document.getElementById("bulkStep" + i);
        if (el) el.classList.toggle("hidden", i !== n);
    }
    document.querySelectorAll("#bulkStepper .step").forEach(s => {
        const sn = parseInt(s.dataset.step, 10);
        s.classList.toggle("done", sn < n);
        s.classList.toggle("active", sn === n);
    });
}
document.getElementById("btnBackUpload").addEventListener("click", () => { bulkError(null); setBulkStep(1); });
document.getElementById("btnProcess").addEventListener("click", async () => {
    const btn = document.getElementById("btnProcess"); btn.disabled = true; btn.textContent = "Processing…";
    const fd = new FormData(); fd.append("file", bulkFile);
    try {
        const data = await api("/api/bulk/process", { method: "POST", body: fd });
        currentJobToken = data.job_token;
        // Persist only the job SUMMARY locally — never the uploaded sheet or rows.
        LocalHistory.addBulk({
            filename: bulkFile ? bulkFile.name : "upload",
            model_version: null,
            total_rows: data.summary ? data.summary.total_rows : null,
            valid_rows: data.summary ? data.summary.processed : null,
            invalid_rows: data.summary ? (data.summary.failed + (data.summary.validation_errors || 0)) : null,
            summary: data.summary || null,
        }).then(() => loadDashboard()).catch(() => {});
        loadJobResults(data.job_token).catch(err => bulkError("Could not load job results: " + friendlyError(err)));
        setBulkStep(3);
    } catch (err) {
        bulkError("Processing failed: " + friendlyError(err));
        // Job may or may not exist server-side — do NOT auto-resubmit the file.
        btn.disabled = false; btn.textContent = "Process salary estimates →";
    }
});
async function loadJobResults(jobToken) {
    const d = await api(`/api/bulk/jobs/${jobToken}`);
    currentJobToken = jobToken;
    document.getElementById("jobIdLabel").textContent = "session " + jobToken.slice(0, 6) + "…";
    document.getElementById("jobModel").textContent = d.model_version;
    const ul = salaryUnitLabel(d.salary_unit, d.salary_period);
    document.getElementById("bulkThCurrent").textContent = "Current (" + ul + ")";
    document.getElementById("bulkThBenchmark").textContent = "Benchmark (" + ul + ")";
    document.getElementById("bulkThDelta").textContent = "Δ vs current (" + ul + ")";
    bulkResultsAll = d.results || [];
    bulkErrors = d.errors || [];
    bulkResultsPage = 1;
    // dept filter options
    const df = document.getElementById("bulkDeptFilter");
    df.textContent = "";
    const allOpt = document.createElement("option"); allOpt.value = ""; allOpt.textContent = "All departments"; df.appendChild(allOpt);
    [...new Set(bulkResultsAll.map(r => r.Department))].sort().forEach(dep => {
        const o = document.createElement("option"); o.value = o.textContent = dep; df.appendChild(o);
    });
    // errors card
    const ec = document.getElementById("bulkErrorsCard");
    ec.classList.toggle("hidden", !bulkErrors.length);
    const eb = document.getElementById("bulkErrorsBody"); eb.innerHTML = "";
    bulkErrors.slice(0, 50).forEach(e => {
        const tr = document.createElement("tr");
        [e.row, e.EmpID ?? "—", e.Employee ?? "—", e.error].forEach((v, i) => {
            const td = document.createElement("td"); td.style.color = i === 3 ? "var(--red)" : "var(--dim)"; td.textContent = v; tr.appendChild(td);
        });
        eb.appendChild(tr);
    });
    renderBulkTable();
}
function renderBulkTable() {
    const term = document.getElementById("bulkSearch").value.toLowerCase();
    const dept = document.getElementById("bulkDeptFilter").value;
    let rows = bulkResultsAll.filter(r =>
        (!term || (r.Employee || "").toLowerCase().includes(term) || String(r.EmpID || "").includes(term)) &&
        (!dept || r.Department === dept));
    rows = [...rows].sort((a, b) => {
        const va = a[bulkSort.key], vb = b[bulkSort.key];
        const cmp = (va ?? -Infinity) < (vb ?? -Infinity) ? -1 : (va ?? -Infinity) > (vb ?? -Infinity) ? 1 : 0;
        return cmp * bulkSort.dir;
    });
    const total = rows.length, pages = Math.max(1, Math.ceil(total / BULK_PAGE_SIZE));
    bulkResultsPage = Math.min(bulkResultsPage, pages);
    const slice = rows.slice((bulkResultsPage - 1) * BULK_PAGE_SIZE, bulkResultsPage * BULK_PAGE_SIZE);
    const body = document.getElementById("bulkResultsBody"); body.innerHTML = "";
    slice.forEach(r => {
        const tr = document.createElement("tr");
        const delta = r.Salary_Delta;
        const cells = [r.EmpID ?? "—", r.Employee ?? "—", r.Department, r.Job_Title,
                       fmt(r.Current_Salary), fmt(r.Estimated_Salary),
                       delta == null ? "—" : (delta >= 0 ? "+" : "") + fmt(delta)];
        cells.forEach((v, i) => {
            const td = document.createElement("td");
            if (i === 6 && delta != null) td.style.color = delta >= 0 ? "var(--green)" : "var(--red)";
            td.textContent = v; tr.appendChild(td);
        });
        const tdS = document.createElement("td");
        const b = document.createElement("span");
        b.className = "badge " + (r.Status === "ok" ? "badge-green" : "badge-red");
        b.textContent = r.Status === "ok" ? "ok" : "failed";
        tdS.appendChild(b); tr.appendChild(tdS);
        body.appendChild(tr);
    });
    document.getElementById("bulkPageInfo").textContent = `Page ${bulkResultsPage} of ${pages} · ${total} rows`;
    document.getElementById("btnBulkPrev").disabled = bulkResultsPage <= 1;
    document.getElementById("btnBulkNext").disabled = bulkResultsPage >= pages;
}
function sortBulkBy(th) {
    const k = th.dataset.sort;
    if (bulkSort.key === k) bulkSort.dir *= -1; else { bulkSort = { key: k, dir: -1 }; }
    document.querySelectorAll("#bulkResultsTable th[data-sort]").forEach(h => {
        h.removeAttribute("aria-sort");
        h.setAttribute("tabindex", "0");
    });
    th.setAttribute("aria-sort", bulkSort.dir === 1 ? "ascending" : "descending");
    renderBulkTable();
}
document.querySelectorAll("#bulkResultsTable th[data-sort]").forEach(th => {
    th.addEventListener("click", () => sortBulkBy(th));
    th.addEventListener("keydown", e => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); sortBulkBy(th); }
    });
});
document.getElementById("bulkSearch").addEventListener("input", renderBulkTable);
document.getElementById("bulkDeptFilter").addEventListener("change", renderBulkTable);
document.getElementById("btnBulkPrev").addEventListener("click", () => { if (bulkResultsPage > 1) { bulkResultsPage--; renderBulkTable(); } });
document.getElementById("btnBulkNext").addEventListener("click", () => { bulkResultsPage++; renderBulkTable(); });
function setExportLinks() {
    if (!currentJobToken) return;
    document.getElementById("dlXlsx").href = `/api/bulk/jobs/${currentJobToken}/export?format=xlsx`;
    document.getElementById("dlCsv").href = `/api/bulk/jobs/${currentJobToken}/export?format=csv`;
    document.getElementById("doneJobId").textContent = "session " + currentJobToken.slice(0, 6) + "… (expires soon)";
}
document.getElementById("btnToScenario").addEventListener("click", () => { setExportLinks(); setBulkStep(4); });
document.getElementById("btnExportNow").addEventListener("click", () => {
    setExportLinks(); setBulkStep(5);
});
document.getElementById("btnBackResults").addEventListener("click", () => setBulkStep(3));
// Scenario display state — values always come from the last API response;
// the period toggle only selects WHICH backend-provided equivalents to show.
let lastScenario = null, scenarioView = "native";
const SCEN_VIEW_FIELDS = {
    native:  { cur: "current_payroll",    proj: "projected_payroll",
               deptCur: "current",        deptProj: "projected", rowDiff: "Period_Diff" },
    monthly: { cur: "current_monthly_payroll", proj: "projected_monthly_payroll",
               deptCur: "current_monthly",     deptProj: "projected_monthly", rowDiff: "Monthly_Diff" },
    annual:  { cur: "current_annual_payroll",  proj: "projected_annual_payroll",
               deptCur: "current_annual",      deptProj: "projected_annual", rowDiff: "Annual_Diff" },
};
const SCEN_VIEW_LABEL = { native: "native period", monthly: "monthly", annual: "annual" };
function renderScenario() {
    const sc = lastScenario; if (!sc) return;
    const f = SCEN_VIEW_FIELDS[scenarioView];
    const period = sc.salary_period === "annual" ? "annual" : "monthly";
    const viewLbl = scenarioView === "native" ? ` (${period})` : ` (${scenarioView})`;
    document.getElementById("sCurLabel").textContent = "Current payroll" + viewLbl;
    document.getElementById("sProjLabel").textContent = "Projected payroll" + viewLbl;
    document.getElementById("sCurM").textContent = fmt(sc[f.cur]);
    document.getElementById("sProjM").textContent = fmt(sc[f.proj]);
    document.getElementById("sAnnual").textContent = fmt(sc.total_additional_annual_cost);
    document.getElementById("sAvgInc").textContent = sc.avg_increment_pct + "%";
    document.getElementById("sDeptCurH").textContent = "Current" + viewLbl;
    document.getElementById("sDeptProjH").textContent = "Projected" + viewLbl;
    document.getElementById("sDeptDeltaH").textContent = "Δ" + viewLbl;
    document.getElementById("sRowCurH").textContent = "Current (" + period + ")";
    document.getElementById("sRowRevH").textContent = "Revised (" + period + ")";
    document.getElementById("sRowDeltaH").textContent = "Δ (" + SCEN_VIEW_LABEL[scenarioView] + ")";
    const db = document.getElementById("sDeptBody"); db.innerHTML = "";
    Object.entries(sc.department_impact || {}).forEach(([dep, v]) => {
        const cur = v[f.deptCur], proj = v[f.deptProj];
        const tr = document.createElement("tr");
        [dep, v.employees, fmt(cur), fmt(proj),
         cur == null || proj == null ? "—" : fmt(proj - cur)].forEach((x, i) => {
            const td = document.createElement("td"); if (i === 0) td.className = "font-semibold"; td.textContent = x; tr.appendChild(td);
        });
        db.appendChild(tr);
    });
    const rb = document.getElementById("sRowsBody"); rb.innerHTML = "";
    (sc.rows || []).slice(0, 200).forEach(r => {
        const tr = document.createElement("tr");
        const diff = r[f.rowDiff];
        [r.EmpID ?? "—", r.Employee ?? "—", r.Department, fmt(r.Current_Salary),
         r.Increment_Pct + "%", fmt(r.Revised_Salary),
         diff == null ? "—" : fmt(diff)
        ].forEach((x, i) => { const td = document.createElement("td"); if (i >= 6) td.style.color = "var(--dim)"; td.textContent = x; tr.appendChild(td); });
        rb.appendChild(tr);
    });
}
document.querySelectorAll("[data-scenview]").forEach(b => b.addEventListener("click", () => {
    scenarioView = b.dataset.scenview;
    document.querySelectorAll("[data-scenview]").forEach(x => x.classList.toggle("active", x === b));
    renderScenario();
}));
document.getElementById("btnCalcScenario").addEventListener("click", async () => {
    let deptInc = {};
    const raw = document.getElementById("deptIncrements").value.trim();
    if (raw) { try { deptInc = JSON.parse(raw); } catch { bulkError("Department overrides must be valid JSON, e.g. {\"Sales\": 12}"); return; } }
    const budget = document.getElementById("incBudget").value;
    const cap = document.getElementById("incCap").value;
    const body = {
        increment_pct: parseFloat(document.getElementById("incPct").value) || 0,
        dept_increments: deptInc,
        budget: budget === "" ? null : parseFloat(budget),
        cap: cap === "" ? null : parseFloat(cap),
    };
    const btn = document.getElementById("btnCalcScenario"); btn.disabled = true;
    try {
        const sc = await api(`/api/bulk/jobs/${currentJobToken}/scenario`, { method: "POST", body: JSON.stringify(body) });
        lastScenario = sc;
        scenarioView = "native";
        document.querySelectorAll("[data-scenview]").forEach(x => x.classList.toggle("active", x.dataset.scenview === "native"));
        document.getElementById("scenarioResults").classList.remove("hidden");
        const note = document.getElementById("scenarioPeriodNote");
        note.textContent = "Salary data is in " + salaryDisplayLabel(sc.salary_unit, sc.salary_period) +
            " — 'Native period' shows the job's own unit; Monthly/Annual show backend-computed equivalents. Increment math is HR-configured arithmetic, not an ML prediction.";
        note.classList.remove("hidden");
        renderScenario();
        document.getElementById("budgetWarn").classList.toggle("hidden", !sc.budget_exceeded);
        document.getElementById("btnExportScenario").disabled = false;
    } catch (err) { bulkError("Scenario failed: " + friendlyError(err)); }
    finally { btn.disabled = false; }
});
document.getElementById("btnExportScenario").addEventListener("click", () => { setExportLinks(); setBulkStep(5); });

// ---------- Jobs + history (browser-local IndexedDB only) ----------
async function fetchJobs() {
    // Bulk jobs are ephemeral server-side; only summaries persist locally.
    try {
        const items = await LocalHistory.listBulks();
        const body = document.getElementById("jobsBody"); body.innerHTML = "";
        document.getElementById("jobsEmpty").classList.toggle("hidden", items.length > 0);
        items.sort((a, b) => (b.ts || 0) - (a.ts || 0)).forEach(j => {
            const tr = document.createElement("tr");
            const s = j.summary || {};
            const cells = [j.filename || "upload",
                           new Date(j.ts || 0).toISOString().slice(0, 16).replace("T", " "),
                           j.total_rows ?? s.total_rows ?? "—",
                           j.valid_rows ?? s.succeeded ?? "—",
                           j.invalid_rows ?? "—",
                           j.model_version || s.model_version || "—"];
            cells.forEach(v => { const td = document.createElement("td"); td.textContent = v; tr.appendChild(td); });
            const tdA = document.createElement("td");
            const note = document.createElement("span");
            note.className = "text-[10px]"; note.style.color = "var(--faint)";
            note.textContent = "results expire server-side";
            tdA.appendChild(note);
            const del = document.createElement("button");
            del.className = "btn btn-danger btn-sm"; del.textContent = "Delete";
            del.addEventListener("click", async () => {
                if (!confirm("Delete this bulk summary from this browser?")) return;
                try { await LocalHistory.deleteBulk(j.id); fetchJobs(); loadDashboard(); }
                catch (e) { alert("Delete failed: " + friendlyError(e)); }
            });
            tdA.appendChild(del); tr.appendChild(tdA);
            body.appendChild(tr);
        });
    } catch (err) { console.error("jobs:", err); }
}
async function fetchHistory() {
    try {
        if (!LocalHistory.isPersistent())
            document.getElementById("historyStorageNote").classList.remove("hidden");
        allHistoryItems = await LocalHistory.listPredictions();
        renderHistory();
        const totalPages = Math.max(1, Math.ceil(allHistoryItems.length / HISTORY_PAGE_SIZE));
        historyPage = Math.min(historyPage, totalPages);
        document.getElementById("historyPageInfo").textContent =
            `Page ${historyPage} of ${totalPages} · ${allHistoryItems.length} records (this browser)`;
        document.getElementById("btnPrevPage").disabled = historyPage <= 1;
        document.getElementById("btnNextPage").disabled = historyPage >= totalPages;
    } catch (err) { console.error("history:", err); }
}
function renderHistory() {
    const body = document.getElementById("historyBody");
    const empty = document.getElementById("historyEmpty");
    body.innerHTML = "";
    const term = historySearchTerm.toLowerCase();
    const filtered = allHistoryItems
        .filter(r => !term || (r.name || "").toLowerCase().includes(term))
        .sort((a, b) => (b.ts || 0) - (a.ts || 0));
    const totalPages = Math.max(1, Math.ceil(filtered.length / HISTORY_PAGE_SIZE));
    historyPage = Math.min(Math.max(1, historyPage), totalPages);
    const items = filtered.slice((historyPage - 1) * HISTORY_PAGE_SIZE, historyPage * HISTORY_PAGE_SIZE);
    document.getElementById("historyPageInfo").textContent =
        `Page ${historyPage} of ${totalPages} · ${filtered.length} records (this browser)`;
    document.getElementById("btnPrevPage").disabled = historyPage <= 1;
    document.getElementById("btnNextPage").disabled = historyPage >= totalPages;
    if (!items.length) { empty.classList.remove("hidden"); return; }
    empty.classList.add("hidden");
    const histUnit = modelSchema ? salaryCurrencySymbol(modelSchema.salary_unit) : "";
    items.forEach(r => {
        const tr = document.createElement("tr");
        const riskTxt = r.risk == null ? "—" : (r.risk * 100).toFixed(0) + "%";
        const cells = [r.name, histUnit + fmt(r.salary), riskTxt,
                       r.kind === "simulation" ? "sim" : (r.kind === "india_salary" ? "india" : "prediction"),
                       new Date(r.ts || 0).toISOString().slice(0, 16).replace("T", " ")];
        cells.forEach((v, i) => {
            const td = document.createElement("td");
            if (i === 0) td.className = "font-semibold";
            if (i === 2 && r.risk != null) {
                const b = document.createElement("span"); b.className = "badge " + (r.risk > 0.5 ? "badge-red" : "badge-green");
                b.textContent = v; td.appendChild(b);
            } else if (i === 3) {
                const b = document.createElement("span"); b.className = "badge badge-gray"; b.textContent = v; td.appendChild(b);
            } else { td.style.color = i === 0 ? "var(--text)" : "var(--dim)"; td.textContent = v; }
            tr.appendChild(td);
        });
        const tdA = document.createElement("td");
        const b = document.createElement("button"); b.className = "btn btn-danger btn-sm"; b.textContent = "Delete";
        b.addEventListener("click", () => deleteRecord(r.id, b)); tdA.appendChild(b);
        tr.appendChild(tdA); body.appendChild(tr);
    });
}
async function deleteRecord(id, btn) {
    if (!confirm("Delete this record from this browser?")) return;
    try { btn.disabled = true; await LocalHistory.deletePrediction(id); fetchHistory(); loadDashboard(); }
    catch (e) { alert("Delete failed: " + friendlyError(e)); btn.disabled = false; }
}
document.getElementById("historySearch").addEventListener("input", e => { historySearchTerm = e.target.value; historyPage = 1; renderHistory(); });
document.getElementById("btnPrevPage").addEventListener("click", () => { if (historyPage > 1) { historyPage--; renderHistory(); } });
document.getElementById("btnNextPage").addEventListener("click", () => { historyPage++; renderHistory(); });
document.getElementById("btnClearHistory").addEventListener("click", async () => {
    if (!confirm("Permanently delete ALL locally stored history on this browser?")) return;
    try { await LocalHistory.clearAll(); historyPage = 1; fetchHistory(); fetchJobs(); loadDashboard(); }
    catch (e) { alert("Clear failed: " + friendlyError(e)); }
});

boot();
