/* Viralens service worker — bump VERSION on every release so installed apps update */
const VERSION = '5.9.0';
const SHELL = `viralens-shell-${VERSION}`;
const RUNTIME = 'viralens-runtime';
const ASSETS = [
  './', './index.html', './manifest.webmanifest', './favicon.png',
  './icons/icon-192.png', './icons/icon-512.png', './icons/maskable-512.png', './icons/icon-180.png', './icons/logo.svg', './install.html'
];

self.addEventListener('install', e => {
  // take over straight away so every device (iPad, phone, PC) gets the new version without waiting for a tap
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k.startsWith('viralens-shell-') && k !== SHELL).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener('message', e => {
  if (e.data === 'SKIP_WAITING') self.skipWaiting();
  if (e.data === 'VERSION' && e.source) e.source.postMessage({ version: VERSION });
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // Live data + version: network first, fall back to last copy (works offline)
  if (url.pathname.endsWith('/data.enc.json') || url.pathname.endsWith('/version.json') || url.pathname.endsWith('/hourly.json') || url.pathname.endsWith('/live.json')) {
    e.respondWith((async () => {
      try {
        const res = await fetch(req, { cache: 'no-store' });
        if (res.ok) { const c = await caches.open(RUNTIME); c.put(url.pathname, res.clone()); }
        return res;
      } catch (err) {
        const hit = await caches.match(url.pathname);
        return hit || new Response('{}', { headers: { 'Content-Type': 'application/json' } });
      }
    })());
    return;
  }

  // the PC backend (live numbers): never cache
  if (url.hostname.endsWith('trycloudflare.com')) return;

  // Fonts & thumbnails: stale-while-revalidate
  if (url.origin !== location.origin) {
    e.respondWith((async () => {
      const c = await caches.open(RUNTIME);
      const hit = await c.match(req);
      const net = fetch(req).then(r => { if (r && (r.ok || r.type === 'opaque')) c.put(req, r.clone()); return r; }).catch(() => hit);
      return hit || net;
    })());
    return;
  }

  // The page itself: always try the network first so every device opens the newest version; cached copy when offline
  if (req.mode === 'navigate') {
    e.respondWith((async () => {
      try { const res = await fetch(req, { cache: 'no-store' }); if (res.ok) { const c = await caches.open(SHELL); c.put('./index.html', res.clone()); } return res; }
      catch (err) { return (await caches.match(req, { ignoreSearch: true })) || (await caches.match('./index.html')); }
    })());
    return;
  }
  // Other app files: cache first, then network
  e.respondWith(caches.match(req).then(hit => hit || fetch(req)));
});
