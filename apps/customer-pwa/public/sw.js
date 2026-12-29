const OFFLINE = new Response(
  '<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Sin internet</title><style>body{margin:0;min-height:100vh;display:grid;align-content:center;padding:24px;box-sizing:border-box;background:#14253f;color:#f0f4fa;font:18px/1.5 Segoe UI,sans-serif}h1{font:600 34px Georgia,serif;line-height:1.1;margin:0 0 12px}p{margin:0}</style><h1>Sin internet</h1><p>Tus sellos están a salvo. Vuelve a abrir cuando tengas conexión.</p></html>',
  { headers: { "Content-Type": "text/html; charset=utf-8" } },
);

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(fetch(event.request).catch(() => OFFLINE.clone()));
});

self.addEventListener("push", (event) => {
  const message = event.data?.json() ?? {};
  event.waitUntil(
    self.registration.showNotification(message.title ?? "Tienes un aviso", {
      body: message.body ?? "",
      icon: "/icon-192.png",
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(self.clients.openWindow("/avisos"));
});
