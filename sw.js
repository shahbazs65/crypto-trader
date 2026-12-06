// Minimal service worker: lets the page be added to the home screen. Always uses live data.
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => self.clients.claim());
self.addEventListener("fetch", e => {});
