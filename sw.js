// Минимальный service worker: нужен, чтобы приложение можно было установить.
// Запросы к /api никогда не кэшируются.
const CACHE = "jarvis-shell-v1";
const SHELL = ["/", "/static/style.css", "/static/app.js", "/static/manifest.json"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api")) return;
  // Сначала сеть, при её отсутствии — сохранённая оболочка.
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
