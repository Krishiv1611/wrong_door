// The live demo's service worker: the real Wrong Door, running in this browser through Pyodide.
// Every request inside this folder that is not one of the demo's own files goes to the Python
// App.dispatch (server.py), exactly as the desk computer's HTTP server would answer it.
import { loadPyodide } from "./pyodide/pyodide.mjs";
import createPyodideModule from "./pyodide/pyodide.asm.mjs"; // static: service workers may not import()

const SCOPE = new URL(self.registration.scope);
const BASE = SCOPE.pathname.replace(/\/$/, ""); // e.g. /wrong_door/live
const OWN = new Set(["", "index.html", "sw.js", "boot.js", "live.css", "server.py", "wrongdoor.zip", "instant.json"]);
const MOMENTS = ["start", "after-publish", "old-sheet-up", "closed"];
const MOMENT_FILES = MOMENTS.map((name) => `moments/${name}.db`);
const PYODIDE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"];
const CACHE = "wrongdoor-live-$build"; // tools/build_pages.py puts a hash of the packed code here
const DB_NAME = "wrongdoor-live";
const STORE = "db";
const KEY = "snapshot";

let ready = null; // Promise<{ py, server, key, storageWarning? }>
let runtime = null; // Promise<{ py, server }>
let gen = 0; // bumped on reset/moment so stale writes never overwrite the new snapshot
let storageBlocked = false; // set if a write failed and storage could not be read back either
let memoryOnly = false; // set when browser storage is unavailable so the session stays usable in memory
let memSnap = null; // keeps in-memory bytes across __live/restart when storage is unavailable
let txQueue = Promise.resolve();
let mutQueue = Promise.resolve();
const UNAVAILABLE_MSG = "Browser storage is unavailable; event data is not saved in this browser.";

function serialize(fn) {
  const run = txQueue.then(fn, fn);
  txQueue = run.then(() => undefined, () => undefined);
  return run;
}

function serializeMut(fn) {
  const run = mutQueue.then(fn, fn);
  mutQueue = run.then(() => undefined, () => undefined);
  return run;
}

// After the first visit everything comes from this cache, so the demo also starts offline. Pyodide's own
// downloads use fetch() inside this worker, which never reaches the fetch handler: route them here too.
const netFetch = self.fetch.bind(self);
self.fetch = async (input, init) => {
  const hit = await caches.match(input, { cacheName: CACHE });
  return hit || netFetch(input, init);
};

async function cached(request) {
  const hit = await caches.match(request, { cacheName: CACHE, ignoreSearch: true });
  if (hit) { return hit; }
  const res = await netFetch(request);
  if (res.ok && request.method === "GET") { (await caches.open(CACHE)).put(request, res.clone()); }
  return res;
}

function idb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function idbDo(mode, fn) {
  const db = await idb();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      let req;
      try {
        req = fn(tx.objectStore(STORE), tx);
      } catch (err) {
        try { tx.abort(); } catch (_) { /* ignore */ }
        reject(err);
        return;
      }
      tx.oncomplete = () => resolve(req && req.result);
      tx.onerror = () => reject(tx.error || new Error("IndexedDB transaction failed"));
      tx.onabort = () => reject(tx.error || new Error("IndexedDB transaction aborted"));
    });
  } finally {
    db.close();
  }
}

async function loadRuntime() {
  if (!runtime) {
    runtime = (async () => {
      const py = await loadPyodide({ indexURL: new URL("pyodide/", SCOPE).href, createPyodideModule });
      const zip = await (await fetch(new URL("wrongdoor.zip", SCOPE), { cache: "no-cache" })).arrayBuffer();
      py.unpackArchive(zip, "zip", { extractDir: "/home/pyodide/" });
      const glue = await (await fetch(new URL("server.py", SCOPE), { cache: "no-cache" })).text();
      py.FS.writeFile("/home/pyodide/wd_live_server.py", glue);
      await py.runPythonAsync('import sys; sys.path.insert(0, "/home/pyodide")');
      const server = py.pyimport("wd_live_server");
      return { py, server };
    })().catch((err) => { runtime = null; throw err; });
  }
  return runtime;
}

function copyBytes(proxy) {
  const view = proxy.toJs();
  const out = view.buffer.slice(view.byteOffset, view.byteOffset + view.byteLength);
  proxy.destroy();
  return out;
}

async function idbPutChecked(buf, expectedGen) {
  await idbDo("readwrite", (s, tx) => {
    if (expectedGen !== gen) {
      tx.abort();
      throw new Error("stale-gen");
    }
    return s.put(buf, KEY);
  });
}

async function rollbackToCommitted(expectedGen = gen) {
  const { py, server } = await loadRuntime();
  const saved = await idbDo("readonly", (s) => s.get(KEY));
  if (saved === undefined) {
    throw new Error("No committed snapshot found in browser storage.");
  }
  const bytes = saved instanceof Uint8Array ? saved : new Uint8Array(saved);
  const key = server.restore(bytes);
  if (expectedGen === gen) {
    memoryOnly = false;
    storageBlocked = false;
    ready = Promise.resolve({ py, server, key, storageWarning: "" });
  }
  return { key };
}

async function boot(fresh, preset = null, myGen = gen) {
  const { py, server } = await loadRuntime();
  // Distinguish absent bytes (undefined) from a failed storage read; never overwrite on read failure.
  let saved = preset;
  let storageWarning = "";
  let readFailed = false;
  if (saved === null && !fresh) {
    try {
      saved = await idbDo("readonly", (s) => s.get(KEY));
    } catch (_) {
      readFailed = true;
      saved = null;
      storageWarning = UNAVAILABLE_MSG;
    }
  }
  const bytes = saved ? (saved instanceof Uint8Array ? saved : new Uint8Array(saved)) : null;
  server.stage_start(bytes, BASE);
  if (!saved && !readFailed && myGen === gen) {
    try {
      const buf = copyBytes(server.staged_snapshot());
      await idbPutChecked(buf, myGen);
    } catch (err) {
      if (err && err.message === "stale-gen") {
        server.discard_staged();
        throw err;
      }
      readFailed = true;
      storageWarning = UNAVAILABLE_MSG;
    }
  }
  const key = server.commit_staged();
  if (myGen === gen) {
    memoryOnly = readFailed;
    storageBlocked = false;
  }
  return { py, server, key, storageWarning };
}

async function save(py, server, expectedGen) {
  const buf = copyBytes(server.snapshot());
  await idbPutChecked(buf, expectedGen);
}

function live() {
  if (!ready) {
    const myGen = gen;
    ready = serialize(async () => {
      if (myGen !== gen) { throw new Error("stale-gen"); }
      return boot(false, null, myGen);
    }).catch((err) => { if (myGen === gen) { ready = null; } throw err; });
  }
  return ready;
}

async function answer(request, rel) {
  const myGen = gen;
  const isWrite = request.method !== "GET" && request.method !== "HEAD";
  const body = isWrite ? new Uint8Array(await request.arrayBuffer()) : new Uint8Array();
  const { py, server } = await live();
  if (myGen !== gen) {
    return new Response("This tab is from an earlier exercise that was replaced or reset. Reload to continue.",
                        { status: 409, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  }
  if (isWrite && storageBlocked) {
    return Response.json(
      { error: "Not saved in browser storage. Reload to restore the last saved state." },
      { status: 503 },
    );
  }
  const run = async () => {
    if (myGen !== gen) {
      return new Response("This tab is from an earlier exercise that was replaced or reset. Reload to continue.",
                          { status: 409, headers: { "Content-Type": "text/plain; charset=utf-8" } });
    }
    if (isWrite && storageBlocked) {
      return Response.json(
        { error: "Not saved in browser storage. Reload to restore the last saved state." },
        { status: 503 },
      );
    }
    const headers = {};
    for (const [k, v] of request.headers) { headers[k] = v; }
    if (headers.origin === SCOPE.origin) { headers.origin = "wrongdoor-live-same-origin"; }
    const url = new URL(request.url);
    const target = BASE + "/" + rel + url.search;
    const result = server.handle(request.method, target, JSON.stringify(headers), body);
    const [status, headersJson, raw] = result.toJs();
    result.destroy();
    const out = new Headers(JSON.parse(headersJson));
    let bytes = raw instanceof Uint8Array ? raw : new Uint8Array(raw);
    const framed = request.destination === "iframe"; // the wall and its signs sit inside the bannered desk
    if (!framed && (out.get("Content-Type") || "").startsWith("text/html")) { bytes = withBanner(bytes); }
    if (isWrite && !memoryOnly) {
      try {
        await save(py, server, myGen);
      } catch (err) {
        if (err && err.message === "stale-gen") {
          return new Response("Exercise changed in another tab; this change was not saved. Reload to continue.",
                              { status: 409, headers: { "Content-Type": "text/plain; charset=utf-8" } });
        }
        try {
          await rollbackToCommitted(myGen);
          return Response.json(
            { error: "Not saved in browser storage. Nothing was changed. Try again." },
            { status: 503 },
          );
        } catch (_) {
          storageBlocked = true;
          return Response.json(
            { error: "Not saved in browser storage. Reload to restore the last saved state." },
            { status: 503 },
          );
        }
      }
    }
    const nullBody = status === 204 || status === 304 || request.method === "HEAD";
    return new Response(nullBody ? null : bytes, { status, headers: out });
  };
  if (isWrite) { return serializeMut(run); }
  await mutQueue; // a read never sees a write that is still being saved (or rolled back)
  return run();
}

function bannerHtml() {
  const note = memoryOnly ? " · not saved in this browser" : "";
  return '<div role="note" style="background:#1d2939;color:#fff;padding:.4rem 1rem;font:14px system-ui,sans-serif">'
    + "Live demo · your browser runs the real Wrong Door code · data stays in this browser"
    + note + " · "
    + `<a style="color:#fff;font-weight:700" href="${BASE}/?reset=1" target="_top">Reset</a></div>`;
}

function withBanner(bytes) {
  const html = new TextDecoder().decode(bytes);
  const at = html.search(/<body[^>]*>/i);
  if (at < 0) { return bytes; }
  const end = html.indexOf(">", at) + 1;
  return new TextEncoder().encode(html.slice(0, end) + bannerHtml() + html.slice(end));
}

async function commitPreset(buf) {
  return serialize(async () => {
    const { py, server } = await loadRuntime();
    try {
      server.stage_start(new Uint8Array(buf), BASE);
    } catch (err) {
      server.discard_staged();
      throw err;
    }
    const snap = copyBytes(server.staged_snapshot());
    try {
      await idbDo("readwrite", (s) => s.put(snap, KEY));
    } catch (err) {
      server.discard_staged();
      throw new Error(`Could not save the new example; previous exercise kept (${err && err.message ? err.message : err}).`);
    }
    const key = server.commit_staged();
    const myGen = ++gen;
    memoryOnly = false;
    storageBlocked = false;
    const state = { py, server, key, storageWarning: "" };
    if (myGen === gen) { ready = Promise.resolve(state); }
    return state;
  });
}

async function restartRuntime() {
  return serialize(() => serializeMut(async () => {
    let preset = null;
    if (memoryOnly && runtime) {
      const { server } = await runtime;
      preset = copyBytes(server.snapshot());
      memSnap = preset;
    } else if (memoryOnly) {
      preset = memSnap;
    }
    const myGen = ++gen;
    runtime = null;
    ready = null;
    storageBlocked = false;
    const state = await boot(false, preset, myGen);
    if (myGen === gen) { ready = Promise.resolve(state); }
    return state;
  }));
}

async function control(rel, url) {
  if (rel === "__live/compare-rule") {
    const slug = url.searchParams.get("rule");
    if (!["old-sheet-current", "double-receipt", "restart-ignored", "sheet-code"].includes(slug)) {
      return Response.json({ error: "Unknown demo rule." }, { status: 400 });
    }
    const { server } = await live();
    return Response.json(JSON.parse(server.compare_rule(slug)));
  }
  if (rel === "__live/restart") {
    const { key, storageWarning } = await restartRuntime();
    return Response.json({ key, base: BASE, restarted: true, storageWarning: storageWarning || "" });
  }
  if (rel === "__live/key") {
    const { key, storageWarning } = await live();
    return Response.json({ key, base: BASE, storageWarning: storageWarning || "" });
  }
  if (rel === "__live/recover") {
    const { key } = await serializeMut(() => rollbackToCommitted(gen));
    return Response.json({ key, recovered: true });
  }
  if (rel === "__live/reset") {
    const { key, storageWarning } = await serialize(async () => {
      const { py, server } = await loadRuntime();
      try {
        server.stage_start(null, BASE);
      } catch (err) {
        server.discard_staged();
        throw err;
      }
      const snap = copyBytes(server.staged_snapshot());
      let warn = "";
      let unavailable = false;
      try {
        await idbDo("readwrite", (s) => s.put(snap, KEY));
      } catch (_) {
        unavailable = true;
        warn = UNAVAILABLE_MSG;
      }
      const nextKey = server.commit_staged();
      const myGen = ++gen;
      memoryOnly = unavailable;
      storageBlocked = false;
      const state = { py, server, key: nextKey, storageWarning: warn };
      if (myGen === gen) { ready = Promise.resolve(state); }
      return state;
    });
    return Response.json({ key, base: BASE, storageWarning: storageWarning || "" });
  }
  if (rel === "__live/moment") {
    const name = url.searchParams.get("name") || "";
    if (!MOMENTS.includes(name)) {
      const existing = await idbDo("readonly", (s) => s.get(KEY));
      const { key, storageWarning } = await live();
      return Response.json({ key, base: BASE, moment: null, unknown: name, preserved: true,
                             hadSaved: existing !== undefined, storageWarning: storageWarning || "" });
    }
    const existing = await idbDo("readonly", (s) => s.get(KEY));
    if (existing !== undefined && url.searchParams.get("replace") !== "1") {
      const { key, storageWarning } = await live();
      return Response.json({ key, base: BASE, moment: name, needsChoice: true, preserved: true,
                             storageWarning: storageWarning || "" });
    }
    const res = await cached(new Request(new URL(`moments/${name}.db`, SCOPE)));
    if (!res.ok) { throw new Error(`Could not load moment "${name}" (${res.status}).`); }
    const buf = await res.arrayBuffer();
    const { key, storageWarning } = await commitPreset(buf);
    return Response.json({ key, base: BASE, moment: name, unknown: null, storageWarning: storageWarning || "" });
  }
  return Response.json({ error: "Not found." }, { status: 404 });
}

self.addEventListener("install", (event) => {
  const required = [...OWN].filter((f) => f !== "sw.js" && f !== "instant.json")
    .concat(PYODIDE.map((f) => `pyodide/${f}`))
    .map((f) => new URL(f, SCOPE).href);
  const optional = [...MOMENT_FILES, "instant.json"].map((f) => new URL(f, SCOPE).href);
  // Mandatory runtime files must cache completely or install fails (keeping the prior release cache).
  // Optional preset snapshots settle individually so one missing example never blocks startup.
  event.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(required);
    await Promise.allSettled(optional.map((f) => c.add(f)));
    await self.skipWaiting();
  })());
});
self.addEventListener("activate", (event) => event.waitUntil((async () => {
  for (const name of await caches.keys()) {
    if (name.startsWith("wrongdoor-live-") && name !== CACHE) { await caches.delete(name); }
  }
  await self.clients.claim();
})()));

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.origin !== SCOPE.origin || !url.pathname.startsWith(SCOPE.pathname)) { return; }
  const rel = url.pathname.slice(SCOPE.pathname.length);
  if (rel === "sw.js") { return; }
  if (OWN.has(rel) || rel.startsWith("pyodide/") || rel.startsWith("moments/")) {
    event.respondWith(cached(event.request));
    return;
  }
  if (rel === "api/restart" && event.request.method === "POST") {
    event.respondWith((async () => {
      const { server } = await live();
      const headers = {};
      for (const [k, v] of event.request.headers) { headers[k] = v; }
      if (headers.origin === SCOPE.origin) { headers.origin = "wrongdoor-live-same-origin"; }
      const auth = server.handle("GET", BASE + "/api/events", JSON.stringify(headers), new Uint8Array());
      const [status, headersJson, raw] = auth.toJs();
      auth.destroy();
      if (status !== 200) {
        return new Response(raw, { status, headers: new Headers(JSON.parse(headersJson)) });
      }
      await restartRuntime();
      return Response.json({ restarting: true }, { status: 202 });
    })().catch((err) => new Response(
      `Wrong Door's in-browser server failed: ${err && err.message ? err.message : err}`,
      { status: 500, headers: { "Content-Type": "text/plain; charset=utf-8" } })));
    return;
  }
  const work = rel.startsWith("__live/") ? control(rel, url) : answer(event.request, rel);
  event.respondWith(work.catch((err) => new Response(
    `Wrong Door's in-browser server failed: ${err && err.message ? err.message : err}`,
    { status: 500, headers: { "Content-Type": "text/plain; charset=utf-8" } })));
});
