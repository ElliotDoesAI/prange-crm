export type CalendarMainView = "calendar" | "appointments";
export type AppointmentsRange = "week" | "upcoming" | "past";
export type SettingsSubTab = "calendars" | "links" | "messages" | "connect";

const VIEW_KEYS: CalendarMainView[] = ["calendar", "appointments"];
const RANGE_KEYS: AppointmentsRange[] = ["week", "upcoming", "past"];
const SETTINGS_TAB_KEYS: SettingsSubTab[] = [
  "calendars",
  "links",
  "messages",
  "connect",
];
export const APPOINTMENT_STATUS_FILTERS = [
  "all",
  "confirmed",
  "rescheduled",
  "cancelled",
  "no_show",
  "showed",
] as const;
export type AppointmentStatusFilter =
  (typeof APPOINTMENT_STATUS_FILTERS)[number];

const WEEK_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function startOfWeek(d: Date): Date {
  const out = new Date(d);
  if (Number.isNaN(out.getTime())) {
    const now = new Date();
    now.setHours(0, 0, 0, 0);
    now.setDate(now.getDate() - now.getDay());
    return now;
  }
  out.setHours(0, 0, 0, 0);
  out.setDate(out.getDate() - out.getDay());
  return out;
}

export function addDays(d: Date, n: number): Date {
  const out = new Date(d);
  if (Number.isNaN(out.getTime())) return startOfWeek(new Date());
  out.setDate(out.getDate() + n);
  return out;
}

export function sameDay(a: Date, b: Date): boolean {
  if (Number.isNaN(a.getTime()) || Number.isNaN(b.getTime())) return false;
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

export function ymd(d: Date): string {
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function parseView(raw: string | null): CalendarMainView {
  return VIEW_KEYS.includes(raw as CalendarMainView)
    ? (raw as CalendarMainView)
    : "calendar";
}

export function parseAppointmentsRange(raw: string | null): AppointmentsRange {
  return RANGE_KEYS.includes(raw as AppointmentsRange)
    ? (raw as AppointmentsRange)
    : "week";
}

export function parseStatus(raw: string | null): AppointmentStatusFilter {
  return APPOINTMENT_STATUS_FILTERS.includes(raw as AppointmentStatusFilter)
    ? (raw as AppointmentStatusFilter)
    : "all";
}

export function parseSettingsTab(raw: string | null): SettingsSubTab {
  return SETTINGS_TAB_KEYS.includes(raw as SettingsSubTab)
    ? (raw as SettingsSubTab)
    : "calendars";
}

export function parseWeekParam(raw: string | null, fallback: Date): Date {
  const safeFallback = startOfWeek(
    Number.isNaN(fallback.getTime()) ? new Date() : fallback
  );
  if (!raw || !WEEK_RE.test(raw)) return safeFallback;
  const [year, month, day] = raw.split("-").map(Number);
  if (year < 1 || year > 9999 || month < 1 || month > 12 || day < 1 || day > 31) {
    return safeFallback;
  }
  const parsed = new Date(year, month - 1, day);
  if (
    Number.isNaN(parsed.getTime()) ||
    parsed.getFullYear() !== year ||
    parsed.getMonth() !== month - 1 ||
    parsed.getDate() !== day
  ) {
    return safeFallback;
  }
  return startOfWeek(parsed);
}

export function parseCalendarFilter(raw: string | null): string {
  if (!raw || raw === "all") return "";
  return UUID_RE.test(raw) ? raw : "";
}

export function parseSearch(raw: string | null): string {
  return (raw ?? "").trim().slice(0, 200);
}

export function safeCalendarsReturn(raw: string | null | undefined): string | null {
  if (!raw) return null;
  if (raw.includes("\\") || /[\n\r]/.test(raw)) return null;
  if (raw.startsWith("//")) return null;
  try {
    const origin = "http://calendars.local";
    const url = new URL(raw, origin);
    if (url.origin !== origin) return null;
    if (url.username || url.password) return null;
    if (url.pathname !== "/dashboard/calendars") return null;
    return `${url.pathname}${url.search}`;
  } catch {
    return null;
  }
}

export function operatorZone(at: Date = new Date()): {
  iana: string;
  offsetLabel: string;
} {
  const when = Number.isNaN(at.getTime()) ? new Date() : at;
  let iana = "UTC";
  try {
    iana = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    iana = "UTC";
  }
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: iana,
      timeZoneName: "shortOffset",
    }).formatToParts(when);
    const offset =
      parts.find((part) => part.type === "timeZoneName")?.value || iana;
    return { iana, offsetLabel: offset };
  } catch {
    return { iana, offsetLabel: iana };
  }
}

export function zoneToolbarLabel(at: Date = new Date()): string {
  const { iana, offsetLabel } = operatorZone(at);
  return `${iana} (${offsetLabel})`;
}

export function rangeLabel(weekStart: Date): string {
  const start = Number.isNaN(weekStart.getTime())
    ? startOfWeek(new Date())
    : weekStart;
  const end = addDays(start, 6);
  const month = (d: Date) => d.toLocaleDateString("en-US", { month: "short" });
  const sameMonth = start.getMonth() === end.getMonth();
  return sameMonth
    ? `${month(start)} ${start.getDate()} - ${end.getDate()}, ${end.getFullYear()}`
    : `${month(start)} ${start.getDate()} - ${month(end)} ${end.getDate()}, ${end.getFullYear()}`;
}

export function hourLabel(h: number): string {
  const hour = ((h % 24) + 24) % 24;
  const ampm = hour < 12 ? "AM" : "PM";
  const hr = hour % 12 === 0 ? 12 : hour % 12;
  return `${hr}${ampm}`;
}

export function timeRange(start: string | null, end: string | null): string {
  if (!start) return "";
  const s = new Date(start);
  if (Number.isNaN(s.getTime())) return "";
  const fmt = (d: Date) =>
    d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  if (!end) return fmt(s);
  const e = new Date(end);
  if (Number.isNaN(e.getTime())) return fmt(s);
  return `${fmt(s)} - ${fmt(e)}`;
}

export function formatWhen(
  start: string | null,
  end: string | null,
  at?: Date
): string {
  if (!start) return "Not set";
  const s = new Date(start);
  if (Number.isNaN(s.getTime())) return "Not set";
  const zoneAt = at && !Number.isNaN(at.getTime()) ? at : s;
  const zone = operatorZone(zoneAt);
  const dateStr = s.toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
  const times = timeRange(start, end);
  return times
    ? `${dateStr}, ${times} (${zone.iana}, ${zone.offsetLabel})`
    : `${dateStr} (${zone.iana}, ${zone.offsetLabel})`;
}

export function gridHourBounds(
  items: { start: string | null; end: string | null }[]
): { startHour: number; endHour: number } {
  let startHour = 7;
  let endHour = 21;
  for (const item of items) {
    if (!item.start) continue;
    const start = new Date(item.start);
    if (Number.isNaN(start.getTime())) continue;
    startHour = Math.min(startHour, start.getHours());
    const end = item.end ? new Date(item.end) : start;
    if (Number.isNaN(end.getTime())) {
      endHour = Math.max(endHour, start.getHours() + 1);
      continue;
    }
    if (!sameDay(start, end)) {
      endHour = Math.max(endHour, 24);
      continue;
    }
    const extra =
      end.getMinutes() > 0 || end.getSeconds() > 0 || end.getMilliseconds() > 0
        ? 1
        : 0;
    const endH = end.getHours() + extra;
    endHour = Math.max(endHour, endH === 0 ? start.getHours() + 1 : endH);
  }
  startHour = Math.max(0, Math.min(23, startHour));
  endHour = Math.max(startHour + 1, Math.min(24, endHour));
  return { startHour, endHour };
}

export function isSafeHttpUrl(raw: string | null | undefined): string | null {
  if (!raw || typeof raw !== "string") return null;
  const text = raw.trim();
  if (!text || text.length > 2000) return null;
  if ([...text].some((ch) => ch.charCodeAt(0) < 32 || ch.charCodeAt(0) === 127)) {
    return null;
  }
  try {
    const parsed = new URL(text);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (parsed.username || parsed.password) return null;
    return text;
  } catch {
    return null;
  }
}

export interface AppointmentFilterItem {
  title?: string | null;
  status?: string | null;
  contact_name?: string | null;
  calendar_id?: string | null;
  calendar_name?: string | null;
  event_type_name?: string | null;
  assigned_host_name?: string | null;
  booked_by_name?: string | null;
  booked_by?: string | null;
}

export function matchesAppointmentSearch(
  item: AppointmentFilterItem,
  q: string
): boolean {
  const needle = q.trim().toLowerCase();
  if (!needle) return true;
  const hay = [
    item.title,
    item.status,
    item.contact_name,
    item.calendar_name,
    item.event_type_name,
    item.assigned_host_name,
    item.booked_by_name,
    item.booked_by,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
  return hay.includes(needle);
}

export function matchesAppointmentFilters(
  item: AppointmentFilterItem,
  opts: { status: AppointmentStatusFilter; calendarId: string; search: string }
): boolean {
  if (opts.status !== "all" && (item.status || "") !== opts.status) return false;
  if (opts.calendarId && (item.calendar_id || "") !== opts.calendarId) {
    return false;
  }
  return matchesAppointmentSearch(item, opts.search);
}

export function visibleOnGrid(status: string | null | undefined): boolean {
  return status !== "cancelled";
}

export function appointmentQueryWindow(
  view: CalendarMainView,
  range: AppointmentsRange,
  weekStart: Date,
  now: Date = new Date()
): { from: Date | null; to: Date | null } {
  const start = startOfWeek(weekStart);
  const clock = Number.isNaN(now.getTime()) ? new Date() : now;
  if (view === "calendar" || range === "week") {
    return { from: start, to: addDays(start, 7) };
  }
  if (range === "upcoming") {
    return { from: clock, to: null };
  }
  return { from: null, to: clock };
}

export function calendarsPageHref(opts: {
  view?: CalendarMainView;
  week?: Date | string;
  range?: AppointmentsRange;
  status?: AppointmentStatusFilter;
  calendar?: string;
  search?: string;
}): string {
  const q = new URLSearchParams();
  const view = parseView(opts.view ?? null);
  if (view !== "calendar") q.set("view", view);
  if (opts.week) {
    const week =
      typeof opts.week === "string"
        ? parseWeekParam(opts.week, new Date())
        : startOfWeek(opts.week);
    q.set("week", ymd(week));
  }
  const range = parseAppointmentsRange(opts.range ?? null);
  if (range !== "week") q.set("range", range);
  const status = parseStatus(opts.status ?? null);
  if (status !== "all") q.set("status", status);
  const calendar = parseCalendarFilter(opts.calendar ?? null);
  if (calendar) q.set("calendar", calendar);
  const search = parseSearch(opts.search ?? null);
  if (search) q.set("search", search);
  const qs = q.toString();
  return `/dashboard/calendars${qs ? `?${qs}` : ""}`;
}

export function calendarsSettingsHref(opts: {
  tab?: string;
  calendarId?: string;
  from?: string;
}): string {
  const q = new URLSearchParams();
  const tab = parseSettingsTab(opts.tab ?? null);
  if (tab !== "calendars") q.set("tab", tab);
  const calendarId = parseCalendarFilter(opts.calendarId ?? null);
  if (calendarId) q.set("calendar", calendarId);
  const from = safeCalendarsReturn(opts.from ?? null);
  if (from) q.set("from", from);
  const qs = q.toString();
  return `/dashboard/settings/calendars${qs ? `?${qs}` : ""}`;
}
