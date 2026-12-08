import { getDisplayTimeZone } from "@/lib/format";
import type { FilterQuery } from "@/lib/smart-list";

let rehydrateSeq = 0;
function nextId(prefix: string): string {
  rehydrateSeq += 1;
  return `${prefix}_${Date.now().toString(36)}_${rehydrateSeq}`;
}

export type ContactsTab = "all" | "tasks" | "companies";

export type TaskBucket =
  | "open"
  | "overdue"
  | "today"
  | "upcoming"
  | "no_date"
  | "completed"
  | "all";

export function parseContactsTab(raw: string | null | undefined): ContactsTab {
  if (raw === "tasks" || raw === "companies") return raw;
  return "all";
}

export function parseTaskBucket(raw: string | null | undefined): TaskBucket {
  if (
    raw === "overdue" ||
    raw === "today" ||
    raw === "upcoming" ||
    raw === "no_date" ||
    raw === "completed" ||
    raw === "all" ||
    raw === "open"
  ) {
    return raw;
  }
  return "open";
}

export function safeContactsReturn(raw: string | null | undefined): string | null {
  if (!raw) return null;
  if (raw.includes("\\") || /[\n\r]/.test(raw)) return null;
  if (raw.startsWith("//")) return null;
  try {
    const origin = "http://contacts.local";
    const url = new URL(raw, origin);
    if (url.origin !== origin) return null;
    if (url.username || url.password) return null;
    if (url.pathname !== "/dashboard/contacts") return null;
    return `${url.pathname}${url.search}`;
  } catch {
    return null;
  }
}

export function rehydrateQuery(query: FilterQuery | null | undefined): FilterQuery {
  const groups = query?.groups ?? [];
  return {
    groups: groups.map((group) => ({
      id: group.id || nextId("g"),
      conditions: (group.conditions || []).map((condition) => ({
        ...condition,
        id: condition.id || nextId("c"),
      })),
    })),
  };
}

export function pad2(n: number): string {
  return n < 10 ? `0${n}` : String(n);
}

export function todayYmd(now = new Date(), timeZone = getDisplayTimeZone()): string {
  try {
    return now.toLocaleDateString("en-CA", { timeZone });
  } catch {
    return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
  }
}

function isLeapYear(year: number): boolean {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

function daysInMonth(year: number, month: number): number {
  if (month === 2) return isLeapYear(year) ? 29 : 28;
  return [0, 31, 0, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month] ?? 0;
}

export function dueYmd(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < 1 || year > 9999) return null;
  if (month < 1 || month > 12) return null;
  if (day < 1 || day > daysInMonth(year, month)) return null;
  return `${match[1]}-${match[2]}-${match[3]}`;
}

export function taskEditPatch(input: {
  title: string;
  dueInput: string;
  dueTouched: boolean;
}): { title: string; due?: string | null } {
  const body: { title: string; due?: string | null } = { title: input.title.trim() };
  if (input.dueTouched) body.due = input.dueInput.trim() ? input.dueInput.trim() : null;
  return body;
}

export type ActionSnapshot = {
  ids: string[];
  orgId: string;
  scopeKey: string;
};

export function liveActionIds(
  snap: ActionSnapshot | null | undefined,
  current: { orgId: string; scopeKey: string }
): string[] | null {
  if (!snap) return null;
  if (snap.orgId !== current.orgId || snap.scopeKey !== current.scopeKey) return null;
  if (snap.ids.length === 0) return null;
  return snap.ids;
}

export function unionSavedViews<T extends { id: string }>(local: T[], server: T[]): T[] {
  const byId = new Map<string, T>();
  for (const view of local) byId.set(view.id, view);
  for (const view of server) byId.set(view.id, view);
  return Array.from(byId.values());
}

export type SavedViewsMeta = {
  unsyncedIds: string[];
};

function savedViewsMetaKey(orgId: string): string {
  return `smartlist_views_meta::contacts::${orgId}`;
}

export function loadSavedViewsMeta(orgId: string): SavedViewsMeta | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(savedViewsMetaKey(orgId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { unsyncedIds?: unknown };
    if (!Array.isArray(parsed?.unsyncedIds)) return null;
    return { unsyncedIds: parsed.unsyncedIds.map((id) => String(id)) };
  } catch {
    return null;
  }
}

export function persistSavedViewsMeta(orgId: string, meta: SavedViewsMeta): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(
      savedViewsMetaKey(orgId),
      JSON.stringify({ unsyncedIds: [...meta.unsyncedIds] })
    );
  } catch {

  }
}

export function reconcileSavedViews<T extends { id: string }>(
  local: T[],
  server: T[],
  unsyncedIds: Iterable<string>
): T[] {
  const unsynced = new Set(unsyncedIds);
  const byId = new Map<string, T>();
  for (const view of server) byId.set(view.id, view);
  for (const view of local) {
    if (unsynced.has(view.id)) byId.set(view.id, view);
  }
  return Array.from(byId.values());
}

export function dropSyncedUnsyncedIds(
  pendingUnsynced: Iterable<string>,
  savedViews: { id: string }[]
): Set<string> {
  const synced = new Set(savedViews.map((item) => item.id));
  return new Set([...pendingUnsynced].filter((id) => !synced.has(id)));
}

export function renameSavedView<T extends { id: string; name: string }>(
  views: T[],
  id: string,
  name: string
): T[] | null {
  const cleaned = name.trim();
  if (!cleaned) return null;
  if (!views.some((view) => view.id === id)) return null;
  return views.map((view) => (view.id === id ? { ...view, name: cleaned } : view));
}

export function snapshotVisibleIds(
  visibleIds: string[],
  selected: Set<string>
): { ids: string[]; hidden: number } {
  const visible = new Set(visibleIds);
  let hidden = 0;
  const ids: string[] = [];
  selected.forEach((id) => {
    if (visible.has(id)) ids.push(id);
    else hidden += 1;
  });
  return { ids, hidden };
}
