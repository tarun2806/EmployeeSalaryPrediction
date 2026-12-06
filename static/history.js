// Browser-local history (IndexedDB). Nothing here is sent to the server.
// Stores: "predictions" (individual prediction summaries) and "bulks"
// (bulk-job summaries only — never uploaded spreadsheet contents or
// per-employee rows). Falls back to in-memory storage when IndexedDB is
// unavailable (e.g. private mode); data then lasts only for the page session.
const LocalHistory = (() => {
    const DB_NAME = "esps-local", DB_VER = 1;
    const mem = { predictions: [], bulks: [] };
    let dbPromise = null, persistent = true;

    function open() {
        if (dbPromise) return dbPromise;
        dbPromise = new Promise((resolve, reject) => {
            if (typeof indexedDB === "undefined") { persistent = false; return reject(new Error("IndexedDB unavailable")); }
            const req = indexedDB.open(DB_NAME, DB_VER);
            req.onupgradeneeded = () => {
                const d = req.result;
                if (!d.objectStoreNames.contains("predictions"))
                    d.createObjectStore("predictions", { keyPath: "id", autoIncrement: true });
                if (!d.objectStoreNames.contains("bulks"))
                    d.createObjectStore("bulks", { keyPath: "id", autoIncrement: true });
            };
            req.onsuccess = () => resolve(req.result);
            req.onerror = () => { persistent = false; reject(req.error); };
            req.onblocked = () => { persistent = false; reject(new Error("blocked")); };
        });
        dbPromise.catch(() => { dbPromise = null; });
        return dbPromise;
    }

    function store(name, mode) {
        return open().then(d => d.transaction(name, mode).objectStore(name));
    }
    function req(p) {
        return new Promise((res, rej) => { p.onsuccess = () => res(p.result); p.onerror = () => rej(p.error); });
    }

    async function all(name) {
        try { return await req((await store(name, "readonly")).getAll()); }
        catch (_) { return mem[name].slice(); }
    }
    async function add(name, rec) {
        rec.ts = rec.ts || Date.now();
        try {
            const id = await req((await store(name, "readwrite")).add(rec));
            rec.id = id; return rec;
        } catch (_) {
            rec.id = "mem-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8);
            mem[name].push(rec); return rec;
        }
    }
    async function remove(name, id) {
        try { await req((await store(name, "readwrite")).delete(id)); }
        catch (_) { const i = mem[name].findIndex(r => String(r.id) === String(id)); if (i >= 0) mem[name].splice(i, 1); }
    }
    async function clear(name) {
        try { await req((await store(name, "readwrite")).clear()); }
        catch (_) { mem[name] = []; }
        mem[name] = [];
    }

    return {
        isPersistent: () => persistent,
        addPrediction: rec => add("predictions", rec),
        addBulk: rec => add("bulks", rec),
        listPredictions: () => all("predictions"),
        listBulks: () => all("bulks"),
        deletePrediction: id => remove("predictions", id),
        deleteBulk: id => remove("bulks", id),
        clearPredictions: () => clear("predictions"),
        clearAll: async () => { await clear("predictions"); await clear("bulks"); },
    };
})();
