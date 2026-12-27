"use strict";
// Network only. Never cache room data, audio, pairing responses or private views.
self.addEventListener("install",event=>event.waitUntil(self.skipWaiting()));
self.addEventListener("activate",event=>event.waitUntil(self.clients.claim()));
self.addEventListener("fetch",event=>{
  if(event.request.mode!=="navigate"||new URL(event.request.url).pathname!=="/")return;
  event.respondWith(fetch(event.request).catch(()=>new Response(
    '<!doctype html><html lang="de"><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta http-equiv="refresh" content="8"><title>JARVIS</title><h1>JARVIS</h1><p>B1 ist offline. Neuer Versuch in acht Sekunden.</p></html>',
    {headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store","Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'"}})));
});
