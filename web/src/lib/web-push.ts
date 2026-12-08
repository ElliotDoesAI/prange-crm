import { apiFetch } from "@/lib/api";
export function urlBase64ToUint8Array(
  base64String: string,
): Uint8Array<ArrayBuffer> {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  const arr = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) arr[i] = raw.charCodeAt(i);
  return arr;
}
function supported(): boolean {
  return (
    typeof window !== "undefined" &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}
async function subscribeAndPost(reg: ServiceWorkerRegistration): Promise<void> {
  const { public_key } = await apiFetch<{
    public_key: string | null;
  }>("/api/v1/push/vapid-public-key");
  if (!public_key) throw new Error("VAPID public key not configured");
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(public_key),
    });
  }
  const json = sub.toJSON() as {
    endpoint?: string;
    keys?: {
      p256dh?: string;
      auth?: string;
    };
  };
  await apiFetch("/api/v1/push/subscribe", {
    method: "POST",
    body: JSON.stringify({
      endpoint: json.endpoint,
      keys: { p256dh: json.keys?.p256dh, auth: json.keys?.auth },
    }),
  });
}
export async function enableWebPush(): Promise<{
  ok: boolean;
  reason?: string;
}> {
  try {
    if (!supported()) return { ok: false, reason: "unsupported" };
    const reg = await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
    const perm = await Notification.requestPermission();
    if (perm !== "granted") return { ok: false, reason: `permission-${perm}` };
    await subscribeAndPost(reg);
    return { ok: true };
  } catch (e) {
    return { ok: false, reason: e instanceof Error ? e.message : String(e) };
  }
}
export async function registerServiceWorkerIfPermitted(): Promise<void> {
  try {
    if (!supported()) return;
    if (Notification.permission !== "granted") return;
    const reg = await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
    await subscribeAndPost(reg);
  } catch {}
}
export async function disableWebPush(): Promise<void> {
  try {
    if (typeof window === "undefined" || !("serviceWorker" in navigator))
      return;
    const reg = await navigator.serviceWorker.getRegistration();
    if (!reg) return;
    const sub = await reg.pushManager.getSubscription();
    if (!sub) return;
    const json = sub.toJSON() as {
      endpoint?: string;
    };
    if (json.endpoint) {
      await apiFetch("/api/v1/push/unsubscribe", {
        method: "POST",
        body: JSON.stringify({ endpoint: json.endpoint }),
      });
    }
    await sub.unsubscribe();
  } catch {}
}
