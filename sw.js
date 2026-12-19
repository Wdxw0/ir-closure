// Service worker: repeat visits show the map at once, even on a slow or throttled connection.
//  - map, search index, fonts, county shapes: saved once, served from the saved copy (cache-first).
//    They are versioned in the page (?v=...); when one changes, bump its ?v in index.html (and CACHE below if you want a clean slate).
//  - today's status (statuses.js): the saved copy is shown immediately, the page then fetches the fresh one and updates itself.
//  - index.html: stale-while-revalidate (the newest version is picked up on the next visit).
const CACHE = "tatiliha-v1";
const PRECACHE = ["map_data.js?v=2", "search_data.js?v=2"];      // keep in step with index.html
const SCOPE = self.registration.scope;

self.addEventListener("install", e => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then(c => Promise.all(PRECACHE.map(u => net(SCOPE + u).then(r => r.ok && c.put(SCOPE + u, r)).catch(() => {})))));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

// network fetch with its own timeout; identical requests made within 20 s share one download
const inflight = new Map();
function net(url) {
  const cur = inflight.get(url);
  if (cur && Date.now() - cur.t < 20000) return cur.p.then(r => r.clone());
  const ac = new AbortController(), to = setTimeout(() => ac.abort(), 30000);
  const p = fetch(url, { signal: ac.signal }).finally(() => clearTimeout(to));
  const rec = { t: Date.now(), p }; inflight.set(url, rec);
  p.then(() => setTimeout(() => inflight.get(url) === rec && inflight.delete(url), 25000), () => inflight.get(url) === rec && inflight.delete(url));
  return p.then(r => r.clone());
}

self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const u = new URL(req.url);
  if (u.origin !== location.origin) return;
  if (/\/statuses\.js$/.test(u.pathname)) e.respondWith(statuses(req, u));
  else if (/\/(fonts|c)\/[^/]+$/.test(u.pathname) || /\/(map_data|search_data)\.js$/.test(u.pathname)) e.respondWith(cacheFirst(req));
  else if (req.mode === "navigate") e.respondWith(page(e, req, u));
});

async function cacheFirst(req) {
  const c = await caches.open(CACHE), hit = await c.match(req);
  if (hit) return hit;
  const r = await net(req.url);
  if (r.ok) await c.put(req, r.clone());
  return r;
}

async function statuses(req, u) {
  const c = await caches.open(CACHE), key = SCOPE + "statuses.js", hit = await c.match(key);
  const stale = async () => new Response((await hit.clone().text()) + "\nwindow.__STALE=true;", { headers: { "content-type": "text/javascript; charset=utf-8" } });
  if (hit && !u.searchParams.has("r")) return stale();           // instant: the page asks for the fresh copy right after (?r=1)
  try {
    const r = await net(req.url);
    if (r.ok) await c.put(key, r.clone());
    return r;
  } catch (err) { if (hit) return stale(); throw err; }
}

async function page(e, req, u) {
  const c = await caches.open(CACHE), key = u.origin + u.pathname, hit = await c.match(key);
  const upd = net(req.url).then(async r => { if (r.ok) await c.put(key, r.clone()); return r; });
  if (hit) { e.waitUntil(upd.catch(() => {})); return hit; }
  return upd;
}
