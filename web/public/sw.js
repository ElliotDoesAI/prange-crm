self.addEventListener("push", (event) => {
  const payload = (() => {
    try {
      return event.data.json();
    } catch {
      return {
        title: "Workspace notification",
        body: event.data ? event.data.text() : "",
      };
    }
  })();
  event.waitUntil(
    (async () => {
      await self.registration.showNotification(
        payload.title || "Workspace notification",
        {
          body: payload.body || "",
          tag: (payload.data && payload.data.tag) || "crm-team",
          data: payload.data || {},
        },
      );
      try {
        const bc = new BroadcastChannel("crm-push");
        bc.postMessage({ type: "push", payload });
        bc.close();
      } catch {}
    })(),
  );
});
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = "/dashboard/team";
  event.waitUntil(
    (async () => {
      const all = await self.clients.matchAll({
        type: "window",
        includeUncontrolled: true,
      });
      for (const client of all) {
        if ("focus" in client) {
          try {
            await client.focus();
            if ("navigate" in client && url) {
              try {
                await client.navigate(url);
              } catch {}
            }
            return;
          } catch {}
        }
      }
      if (self.clients.openWindow) {
        await self.clients.openWindow(url);
      }
    })(),
  );
});
self.addEventListener("install", () => {
  self.skipWaiting();
});
self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});
