// Red primero: si hay conexión se usa lo último publicado; sin conexión, la copia guardada.
const VERSION = 'desc-v6';
const ARCHIVOS = ['./', 'index.html', 'style.css', 'fonts.css', 'app.js', 'mapa.js', 'super.js', 'data.json', 'manifest.json', 'icon-192.png', 'fonts/InstrumentSans.woff2', 'fonts/InstrumentSerif-italic.woff2'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(ARCHIVOS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  e.respondWith(
    fetch(e.request).then(r => {
      const copia = r.clone();
      caches.open(VERSION).then(c => c.put(e.request, copia));
      return r;
    }).catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
