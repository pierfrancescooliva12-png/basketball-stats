// ASSIST offline: la pagina del tagging e i suoi file restano nel dispositivo e si aprono anche senza rete.
// Pagina e manifest: prima la rete (per avere l'ultima versione), poi la copia salvata. Caratteri e icone: la copia
// salvata, aggiornata in background.
const CACHE = "assist-tagging-v4";
const FILE = ["./", "./index.html", "./manifest.webmanifest", "../icona-512.png", "../favicon-32.png", "../fonts/fonts.css"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILE)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const r = e.request;
  if (r.method !== "GET") return;
  const url = new URL(r.url);
  const pagina = r.mode === "navigate" || url.pathname.endsWith(".webmanifest");
  if (pagina) {
    e.respondWith(fetch(r).then((res) => { const c = res.clone(); caches.open(CACHE).then((k) => k.put(r, c)); return res; })
      .catch(() => caches.match(r).then((x) => x || caches.match("./index.html"))));
    return;
  }
  if (url.origin === location.origin) {
    e.respondWith(caches.match(r).then((x) => {
      const rete = fetch(r).then((res) => { if (res && res.ok) { const c = res.clone(); caches.open(CACHE).then((k) => k.put(r, c)); } return res; })
        .catch(() => x);
      return x || rete;
    }));
  }
});
