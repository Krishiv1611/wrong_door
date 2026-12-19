// The live demo's service worker: the real Wrong Door, running in this browser through Pyodide.
// Every request inside this folder that is not one of the demo's own files goes to the Python
// App.dispatch (server.py), exactly as the desk computer's HTTP server would answer it.
import { loadPyodide } from "./pyodide/pyodide.mjs";
import createPyodideModule from "./pyodide/pyodide.asm.mjs"; // static: service workers may not import()

const SCOPE = new URL(self.registration.scope);
const BASE = SCOPE.pathname.replace(/\/$/, ""); // e.g. /wrong_door/live
const OWN = new Set(["", "index.html", "sw.js", "boot.js", "live.css", "server.py", "wrongdoor.zip"]);
const MOMENTS = ["start", "after-publish", "old-sheet-up", "closed"];
const MOMENT_FILES = MOMENTS.map((name) => `moments/${name}.db`);
const PYODIDE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"];
const CACHE = "wrongdoor-live-$build"; // tools/build_pages.py puts a hash of the packed code here
const DB_NAME = "wrongdoor-live";
const STORE = "db";
const KEY = "snapshot";

let ready = null; // Promise<{ py, server, key }>
let gen = 0; // bumped on reset/moment so stale writes never overwrite the new snapshot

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
      const req = fn(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(req && req.result);
      tx.onerror = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

async function boot(fresh, preset = null, myGen = gen) {
  const py = await loadPyodide({ indexURL: new URL("pyodide/", SCOPE).href, createPyodideModule });
  const zip = await (await fetch(new URL("wrongdoor.zip", SCOPE), { cache: "no-cache" })).arrayBuffer();
  py.unpackArchive(zip, "zip", { extractDir: "/home/pyodide/" });
  const glue = await (await fetch(new URL("server.py", SCOPE), { cache: "no-cache" })).text();
  py.FS.writeFile("/home/pyodide/wd_live_server.py", glue);
  await py.runPythonAsync('import sys; sys.path.insert(0, "/home/pyodide")');
  const server = py.pyimport("wd_live_server");
  const saved = preset ? preset : (fresh ? null : await idbDo("readonly", (s) => s.get(KEY)).catch(() => null));
  const bytes = saved ? (saved instanceof Uint8Array ? saved : new Uint8Array(saved)) : null;
  const key = server.start(bytes, BASE);
  if (!saved && myGen === gen) { await save(py, server); }
  return { py, server, key };
}

async function save(py, server) {
  const proxy = server.snapshot();
  const bytes = proxy.toJs();
  proxy.destroy();
  await idbDo("readwrite", (s) => s.put(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength), KEY));
}

function live() {
  if (!ready) {
    const myGen = gen;
    ready = boot(false, null, myGen).catch((err) => { if (myGen === gen) { ready = null; } throw err; });
  }
  return ready;
}

async function answer(request, rel) {
  const myGen = gen;
  const { py, server } = await live();
  const headers = {};
  for (const [k, v] of request.headers) { headers[k] = v; }
  if (headers.origin === SCOPE.origin) { headers.origin = "wrongdoor-live-same-origin"; }
  const body = request.method === "GET" || request.method === "HEAD"
    ? new Uint8Array() : new Uint8Array(await request.arrayBuffer());
  const url = new URL(request.url);
  const target = BASE + "/" + rel + url.search;
  const result = server.handle(request.method, target, JSON.stringify(headers), body);
  const [status, headersJson, raw] = result.toJs();
  result.destroy();
  const out = new Headers(JSON.parse(headersJson));
  let bytes = raw instanceof Uint8Array ? raw : new Uint8Array(raw);
  const framed = request.destination === "iframe"; // the wall and its signs sit inside the bannered desk
  if (!framed && (out.get("Content-Type") || "").startsWith("text/html")) { bytes = withBanner(bytes); }
  if (request.method !== "GET" && request.method !== "HEAD" && myGen === gen) { await save(py, server); }
  const nullBody = status === 204 || status === 304 || request.method === "HEAD";
  return new Response(nullBody ? null : bytes, { status, headers: out });
}

const BANNER = '<div role="note" style="background:#1d2939;color:#fff;padding:.4rem 1rem;font:14px system-ui,sans-serif">'
  + "Live demo · your browser runs the real Wrong Door code · data stays in this browser · "
  + `<a style="color:#fff;font-weight:700" href="${BASE}/?reset=1" target="_top">Reset</a></div>`;

function withBanner(bytes) {
  const html = new TextDecoder().decode(bytes);
  const at = html.search(/<body[^>]*>/i);
  if (at < 0) { return bytes; }
  const end = html.indexOf(">", at) + 1;
  return new TextEncoder().encode(html.slice(0, end) + BANNER + html.slice(end));
}

async function control(rel, url) {
  if (rel === "__live/key") {
    const { key } = await live();
    return Response.json({ key, base: BASE });
  }
  if (rel === "__live/reset") {
    const myGen = ++gen;
    await idbDo("readwrite", (s) => s.delete(KEY));
    const next = boot(true, null, myGen).catch((err) => { if (myGen === gen) { ready = null; } throw err; });
    if (myGen === gen) { ready = next; }
    const { key } = await next;
    return Response.json({ key, base: BASE });
  }
  if (rel === "__live/moment") {
    const name = url.searchParams.get("name") || "";
    const myGen = ++gen;
    if (!MOMENTS.includes(name)) {
      await idbDo("readwrite", (s) => s.delete(KEY));
      const next = boot(true, null, myGen).catch((err) => { if (myGen === gen) { ready = null; } throw err; });
      if (myGen === gen) { ready = next; }
      const { key } = await next;
      return Response.json({ key, base: BASE, moment: null, unknown: name });
    }
    const res = await cached(new Request(new URL(`moments/${name}.db`, SCOPE)));
    if (!res.ok) { throw new Error(`Could not load moment "${name}" (${res.status}).`); }
    const buf = await res.arrayBuffer();
    if (myGen === gen) { await idbDo("readwrite", (s) => s.put(buf, KEY)); }
    const next = boot(false, new Uint8Array(buf), myGen)
      .catch((err) => { if (myGen === gen) { ready = null; } throw err; });
    if (myGen === gen) { ready = next; }
    const { key } = await next;
    return Response.json({ key, base: BASE, moment: name, unknown: null });
  }
  return Response.json({ error: "Not found." }, { status: 404 });
}

self.addEventListener("install", (event) => {
  const files = [...OWN].filter((f) => f !== "sw.js").map((f) => new URL(f, SCOPE).href)
    .concat(MOMENT_FILES.map((f) => new URL(f, SCOPE).href))
    .concat(PYODIDE.map((f) => new URL(`pyodide/${f}`, SCOPE).href));
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(files)).then(() => self.skipWaiting()));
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
  const work = rel.startsWith("__live/") ? control(rel, url) : answer(event.request, rel);
  event.respondWith(work.catch((err) => new Response(
    `Wrong Door's in-browser server failed: ${err && err.message ? err.message : err}`,
    { status: 500, headers: { "Content-Type": "text/plain; charset=utf-8" } })));
});
