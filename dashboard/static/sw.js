// Shows a helpful page when the computer running ROSE can't be reached. Caches no personal data.
const OFFLINE = `<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>ROSE</title>
<body style="margin:0;min-height:100vh;display:grid;place-content:center;text-align:center;background:#0f2a23;color:#e4efe8;font:17px/1.5 system-ui">
<h1 style="font-size:26px;margin:0 0 8px">Can't reach ROSE</h1><p style="margin:0">Check that it is running and that you are on the same network.</p>`;
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;
  e.respondWith(fetch(e.request).catch(() => new Response(OFFLINE, { headers: { "Content-Type": "text/html" } })));
});
