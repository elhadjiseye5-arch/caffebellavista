/* Café Bella Vista — service worker : installation sur le téléphone et ouverture rapide, même en 3G faible.
   Changez VERSION à chaque grosse mise à jour pour vider l'ancien cache. */
const VERSION = "bv-2026-12-06b";
const SHELL = [
  "/", "/index.html", "/style.css", "/app.js", "/gerant.html", "/livreur.html",
  "/img/logo.webp", "/img/logo.png", "/img/favicon.png", "/img/icon-192.png",
  "/img/hero-tall.webp", "/manifest.webmanifest"
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// réseau d'abord (pour avoir toujours les dernières commandes et le dernier menu), cache si pas de réseau
function networkFirst(req) {
  return fetch(req).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(req, copy)); }
    return res;
  }).catch(() => caches.match(req, { ignoreSearch: req.mode === "navigate" }).then((r) => r || caches.match("/")));
}

// cache d'abord (images, polices) puis mise à jour en arrière-plan
function cacheFirst(req) {
  return caches.match(req).then((hit) => {
    const net = fetch(req).then((res) => {
      if (res.ok || res.type === "opaque") { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(req, copy)); }
      return res;
    }).catch(() => hit);
    return hit || net;
  });
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;                       // commandes, paiements : toujours en direct
  const url = new URL(req.url);
  if (url.origin === location.origin) {
    if (url.pathname === "/api/public") return e.respondWith(networkFirst(req));  // menu visible hors connexion
    if (url.pathname.startsWith("/api/media/")) return e.respondWith(cacheFirst(req));
    if (url.pathname.startsWith("/api/")) return;         // suivi, gérant, livreur : jamais de cache
    if (url.pathname.startsWith("/img/")) return e.respondWith(cacheFirst(req));
    return e.respondWith(networkFirst(req));              // pages, CSS, JS
  }
  if (url.hostname.endsWith("fonts.googleapis.com") || url.hostname.endsWith("fonts.gstatic.com")) {
    e.respondWith(cacheFirst(req));
  }
});
