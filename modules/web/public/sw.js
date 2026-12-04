/* Offline shell for the Barn PWA.
 *
 * Caches the app itself (HTML shell, hashed assets, icons) so the page opens without a network.
 * It never touches /api/ or /live/: data, the alert stream and video always go to the network,
 * so staff never read stale alerts as if they were current (the page shows an offline banner).
 * Bump VERSION to drop old caches.
 */
const VERSION = "barn-shell-v1";
const SHELL = ["/", "/manifest.webmanifest", "/icons/icon.svg"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(VERSION)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

async function put(request, response) {
  if (response && response.ok) {
    const cache = await caches.open(VERSION);
    await cache.put(request, response.clone());
  }
  return response;
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/live/")) return;

  if (request.mode === "navigate") {
    // One shell serves every route (hash routing). Network first, so a new build is picked up.
    event.respondWith(
      fetch(request)
        .then((res) => put("/", res))
        .catch(() => caches.match("/")),
    );
  } else if (url.pathname.startsWith("/assets/")) {
    // File names carry a content hash: a cached copy never goes stale.
    event.respondWith(
      caches.match(request).then((hit) => hit || fetch(request).then((res) => put(request, res))),
    );
  } else {
    // Manifest, icons: answer from cache and refresh in the background.
    event.respondWith(
      caches.match(request).then((hit) => {
        const fresh = fetch(request).then((res) => put(request, res));
        return hit || fresh;
      }),
    );
  }
});
