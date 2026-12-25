const CACHE = 'sentinel-stl-viewer-v2';
const APP = [
  './', './index.html', './manifest.webmanifest', './robots.txt', './sitemap.xml',
  './lib/three.module.min.js', './lib/OrbitControls.js', './lib/STLLoader.js',
  './lib/stl-worker.js', './lib/wasm/sentinel_stl.js', './lib/wasm/sentinel_stl.wasm',
  './assets/favicon-32.png', './assets/favicon-192.png', './assets/apple-touch-icon.png',
  './assets/sentinel-shield.png', './assets/sentinel-shield-512.png', './assets/og-image.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    // Reload bypasses an old immutable HTTP response when the worker changes.
    await Promise.all(APP.map(async (path) => {
      const response = await fetch(path, { cache: 'reload' });
      if (!response.ok) throw new Error('Could not cache ' + path);
      await cache.put(path, response);
    }));
  })());
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(Promise.all([
    caches.keys().then((keys) => Promise.all(
      keys.filter((key) => key.startsWith('sentinel-stl-viewer-') && key !== CACHE)
        .map((key) => caches.delete(key)),
    )),
    self.clients.claim(),
  ]));
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Local fixtures and user-selected files never enter the persistent app cache.
  if (url.pathname.startsWith('/dev/')) return;

  if (request.mode === 'navigate') {
    event.respondWith(fetch(request).then((response) => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(CACHE).then((cache) => cache.put('./index.html', copy));
      }
      return response;
    }).catch(() => caches.match('./index.html')));
    return;
  }

  event.respondWith(caches.match(request, { ignoreSearch: true }).then((cached) => {
    if (cached) return cached;
    return fetch(request).then((response) => {
      // Cache only the known application shell, not arbitrary test models.
      if (response.ok && APP.some((path) => new URL(path, self.location.href).pathname === url.pathname)) {
        const copy = response.clone();
        caches.open(CACHE).then((cache) => cache.put(request, copy));
      }
      return response;
    });
  }));
});
