"use client";
import { apiFetch } from "@/lib/api";
const STORAGE_PREFIX = "sidebar_hidden_hrefs";
const COLLAPSED_KEY = "sidebar_collapsed";
export const SIDEBAR_PREFS_EVENT = "crm:sidebar-prefs-changed";
export interface SidebarPrefsBlob {
  sidebar_collapsed?: boolean;
  hidden_hrefs?: {
    [orgId: string]: string[];
  };
}
export const PINNED_HREFS: readonly string[] = ["/dashboard/settings"];
function storageKey(userId: string | null, orgId: string | null): string {
  return `${STORAGE_PREFIX}:${userId ?? "anon"}:${orgId ?? "none"}`;
}
function isPinned(href: string): boolean {
  return PINNED_HREFS.includes(href);
}
export function getHiddenHrefs(
  userId: string | null,
  orgId: string | null,
): Set<string> {
  if (typeof window === "undefined") return new Set();
  try {
    const raw = window.localStorage.getItem(storageKey(userId, orgId));
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return new Set();
    return new Set(
      parsed.filter((h): h is string => typeof h === "string" && !isPinned(h)),
    );
  } catch {
    return new Set();
  }
}
export function setHiddenHrefs(
  userId: string | null,
  orgId: string | null,
  hrefs: Iterable<string>,
): void {
  if (typeof window === "undefined") return;
  if (!userId || !orgId) return;
  try {
    const clean = Array.from(new Set(hrefs)).filter((h) => !isPinned(h));
    window.localStorage.setItem(
      storageKey(userId, orgId),
      JSON.stringify(clean),
    );
    window.dispatchEvent(new Event(SIDEBAR_PREFS_EVENT));
    persistPrefsToServer(userId);
  } catch {}
}
export function isHidden(
  userId: string | null,
  orgId: string | null,
  href: string,
): boolean {
  if (isPinned(href)) return false;
  return getHiddenHrefs(userId, orgId).has(href);
}
export function toggleHidden(
  userId: string | null,
  orgId: string | null,
  href: string,
): Set<string> {
  const current = getHiddenHrefs(userId, orgId);
  if (isPinned(href)) return current;
  if (current.has(href)) {
    current.delete(href);
  } else {
    current.add(href);
  }
  setHiddenHrefs(userId, orgId, current);
  return current;
}
export function showAll(userId: string | null, orgId: string | null): void {
  setHiddenHrefs(userId, orgId, []);
}
export function subscribeSidebarPrefs(onChange: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handleStorage = (e: StorageEvent) => {
    if (
      e.key === null ||
      e.key.startsWith(STORAGE_PREFIX) ||
      e.key.startsWith(COLLAPSED_KEY + ":")
    )
      onChange();
  };
  window.addEventListener(SIDEBAR_PREFS_EVENT, onChange);
  window.addEventListener("storage", handleStorage);
  return () => {
    window.removeEventListener(SIDEBAR_PREFS_EVENT, onChange);
    window.removeEventListener("storage", handleStorage);
  };
}
export function getSidebarCollapsed(userId: string): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(COLLAPSED_KEY + ":" + userId) === "true";
  } catch {
    return false;
  }
}
export function setSidebarCollapsed(userId: string, collapsed: boolean): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(
      COLLAPSED_KEY + ":" + userId,
      collapsed ? "true" : "false",
    );
    window.dispatchEvent(new Event(SIDEBAR_PREFS_EVENT));
    persistPrefsToServer(userId);
  } catch {}
}
function collectHiddenHrefsMap(userId: string): {
  [orgId: string]: string[];
} {
  const map: {
    [orgId: string]: string[];
  } = {};
  if (typeof window === "undefined") return map;
  try {
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const key = window.localStorage.key(i);
      if (!key || !key.startsWith(`${STORAGE_PREFIX}:`)) continue;
      const rest = key.slice(STORAGE_PREFIX.length + 1);
      const sep = rest.indexOf(":");
      const userSeg = sep === -1 ? "" : rest.slice(0, sep);
      const orgId = sep === -1 ? "" : rest.slice(sep + 1);
      if (userSeg !== userId || !orgId || orgId === "none") continue;
      const raw = window.localStorage.getItem(key);
      if (!raw) continue;
      const parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) continue;
      const clean = parsed.filter(
        (h): h is string => typeof h === "string" && !isPinned(h),
      );
      if (clean.length > 0) map[orgId] = clean;
    }
  } catch {}
  return map;
}
export function persistPrefsToServer(userId: string): void {
  if (typeof window === "undefined") return;
  const prefs: SidebarPrefsBlob = {
    sidebar_collapsed: getSidebarCollapsed(userId),
    hidden_hrefs: collectHiddenHrefsMap(userId),
  };
  void apiFetch<{
    prefs: SidebarPrefsBlob;
  }>("/api/v1/me/prefs", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prefs }),
  }).catch(() => {});
}
export async function loadPrefsFromServer(userId: string): Promise<void> {
  if (typeof window === "undefined") return;
  let server: SidebarPrefsBlob;
  try {
    const res = await apiFetch<{
      prefs: SidebarPrefsBlob | null;
    }>("/api/v1/me/prefs");
    server = res?.prefs ?? {};
  } catch {
    return;
  }
  try {
    if (typeof server.sidebar_collapsed === "boolean") {
      window.localStorage.setItem(
        COLLAPSED_KEY + ":" + userId,
        server.sidebar_collapsed ? "true" : "false",
      );
    }
    if (userId) {
      const map = server.hidden_hrefs ?? {};
      for (const [orgId, hrefs] of Object.entries(map)) {
        if (!Array.isArray(hrefs)) continue;
        const clean = hrefs.filter(
          (h): h is string => typeof h === "string" && !isPinned(h),
        );
        window.localStorage.setItem(
          `${STORAGE_PREFIX}:${userId}:${orgId}`,
          JSON.stringify(clean),
        );
      }
    }
    window.dispatchEvent(new Event(SIDEBAR_PREFS_EVENT));
  } catch {}
}
