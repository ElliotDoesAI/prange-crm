import { apiFetch as authenticatedFetch, getActiveOrgId } from "@/lib/api";

function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const orgId = getActiveOrgId();
  if (!orgId) return Promise.reject(new Error("Select a workspace before using Calendars"));
  return authenticatedFetch<T>(path, {
    ...options,
    headers: { ...options?.headers, "X-Org-Id": orgId },
  });
}

export const CALENDAR_TYPES = [
  "round_robin",
  "collective",
  "class",
  "personal",
  "event",
  "service_menu",
] as const;
export type CalendarType = (typeof CALENDAR_TYPES)[number];

export const CALENDAR_TYPE_LABELS: Record<CalendarType, string> = {
  round_robin: "Round robin",
  collective: "Collective",
  class: "Class / group",
  personal: "Personal",
  event: "Event",
  service_menu: "Service menu",
};

export const RR_STRATEGIES = ["availability", "equal_distribution"] as const;
export type RrStrategy = (typeof RR_STRATEGIES)[number];

export const RR_STRATEGY_LABELS: Record<RrStrategy, string> = {
  availability: "Optimize for availability",
  equal_distribution: "Optimize for equal distribution",
};

export const BOOKING_STATUSES = [
  "confirmed",
  "rescheduled",
  "cancelled",
  "no_show",
  "showed",
] as const;
export type BookingStatus = (typeof BOOKING_STATUSES)[number];

export const PRIORITY_LABELS: Record<string, string> = {
  "0": "Low",
  "0.5": "Medium",
  "1": "High",
};

export const LOCATION_KINDS = [
  "google_meet",
  "zoom",
  "ms_teams",
  "phone",
  "in_person",
  "custom",
  "ask",
] as const;
export type LocationKind = (typeof LOCATION_KINDS)[number];

export const LOCATION_KIND_LABELS: Record<LocationKind, string> = {
  google_meet: "Google Meet",
  zoom: "Zoom",
  ms_teams: "Microsoft Teams",
  phone: "Phone call",
  in_person: "In person",
  custom: "Custom / link",
  ask: "Ask the booker",
};

const LEGACY_LOCATION_KIND_MAP: Record<string, LocationKind> = {
  google_conference: "google_meet",
  zoom_conference: "zoom",
  ms_teams_conference: "ms_teams",
  physical: "in_person",
  inbound_call: "phone",
  outbound_call: "phone",
  booker: "ask",
};

export function normalizeLocationType(
  loc: LocationConfig | null | undefined
): LocationKind {
  const raw =
    (loc?.type as string | undefined) ??
    ((loc as { kind?: string } | null | undefined)?.kind as
      | string
      | undefined);
  if (!raw) return "google_meet";
  if ((LOCATION_KINDS as readonly string[]).includes(raw))
    return raw as LocationKind;
  return LEGACY_LOCATION_KIND_MAP[raw] ?? "custom";
}

export function locationLabel(loc: LocationConfig | null | undefined): string {
  return LOCATION_KIND_LABELS[normalizeLocationType(loc)];
}

export const FORM_FIELD_TYPES = [
  "text",
  "textarea",
  "email",
  "phone",
  "number",
  "select",
] as const;
export type FormFieldType = (typeof FORM_FIELD_TYPES)[number];

export const WEEKDAY_LABELS = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];

export interface Calendar {
  id: string;
  name: string;
  description: string | null;
  slug: string;
  calendar_type: CalendarType;
  rr_strategy: RrStrategy;
  auto_confirm: boolean;
  is_active: boolean;
  widget_config: Record<string, unknown> | null;
  confirmation_config: Record<string, unknown> | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface LocationConfig {

  type: LocationKind;
  location?: string;
}

export interface FormField {
  key: string;
  label: string;
  type: FormFieldType;
  required?: boolean;
  options?: string[];
}

export interface EventType {
  id: string;
  calendar_id: string;
  name: string;
  slug: string;
  description: string | null;
  duration_min: number;
  slot_interval_min: number;
  pre_buffer_min: number;
  post_buffer_min: number;
  min_notice_min: number;
  booking_range_days: number;
  per_slot_cap: number;
  per_day_cap: number | null;
  location_config: LocationConfig | null;
  form_fields: FormField[] | null;
  allow_reschedule: boolean;
  allow_cancel: boolean;
  is_active: boolean;
}

export interface CalendarMember {
  id: string;
  member_user_id: string;
  priority: number;
  is_primary: boolean;
  timezone: string;

  sync_enabled?: boolean;
  google_calendar_id?: string;
}

export interface ChannelMessage {
  text: string;
  sms: boolean;
  email: boolean;
}

export interface ReminderMessage extends ChannelMessage {
  offset_minutes: number;
}

export interface NoShowMessage extends ChannelMessage {
  delay_minutes: number;
}

export interface BookingMessages {
  confirmation: ChannelMessage;
  reminders: ReminderMessage[];
  no_show_followups: NoShowMessage[];
}

export interface GoogleSyncWarning {
  operation: string;
  code: string;
  message: string;
}

export interface CalendarSyncStatus {

  connected: boolean;
  account_email: string | null;

  freebusy_scope_granted: boolean;

  reconsent_required: boolean;

  connect_url: string | null;

  sync_warnings: Record<string, Record<string, { code: string; at: string }>>;
  members: {
    member_user_id: string;
    sync_enabled: boolean;

    connected_email: string | null;
    google_calendar_id: string;

    sync_warnings: Record<string, { code: string; at: string }>;
  }[];
}

export interface MemberIn {
  member_user_id: string;
  priority: number;
  is_primary: boolean;
  timezone: string;
}

export interface CalendarResource {
  id: string;
  calendar_id: string;
  key: string;
  name: string;
  description: string | null;

  quantity: number;
  is_active: boolean;
  meta: Record<string, unknown> | null;
}

export interface EventTypeResourceLink {
  calendar_resource_id: string;
  quantity_required: number;
}

export interface WeeklyWindow {
  weekday: number;
  open_minute: number;
  close_minute: number;
}

export interface DateOverride {
  date: string;
  windows: [number, number][];
}

export interface AvailabilitySchedule {
  id: string;
  member_user_id: string | null;
  timezone: string;
  weekly: WeeklyWindow[];
  overrides: DateOverride[];
}

export interface Slot {
  start: string;
  end: string;
  seats_remaining: number;
  member_id?: string | null;
  member_ids?: string[];
}

export interface CalendarAppointment {
  id: string;
  title: string;
  start: string | null;
  end: string | null;
  status: string | null;
  contact_id: string | null;
  contact_name: string | null;
  booking_id: string | null;
  calendar_id?: string | null;
  calendar_name?: string | null;
  event_type_id?: string | null;
  event_type_name?: string | null;
  assigned_member_user_id?: string | null;
  assigned_host_name?: string | null;
  booked_by?: string | null;
  booked_by_name?: string | null;
  timezone?: string | null;
  location?: string | null;
  join_url?: string | null;
  source?: string | null;
  view_only?: boolean;

  google_sync_warning?: GoogleSyncWarning[] | null;
}

export interface Booking {
  id: string;
  calendar_id: string;
  event_type_id: string;
  contact_id: string | null;
  assigned_member_user_id: string | null;
  title: string;
  start: string;
  end: string;
  timezone: string;
  status: BookingStatus;
  source: string;
  reschedule_token: string | null;
  cancel_token: string | null;

  booked_by?: string | null;
  booked_by_name?: string | null;

  google_sync_warning?: GoogleSyncWarning[] | null;
}

const BASE = "/api/v1/scheduling";

export const schedulingApi = {
  listCalendars: () =>
    apiFetch<{ items: Calendar[] }>(`${BASE}/calendars`).then((r) => r.items),

  createCalendar: (body: Partial<Calendar>) =>
    apiFetch<Calendar>(`${BASE}/calendars`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateCalendar: (id: string, body: Partial<Calendar>) =>
    apiFetch<Calendar>(`${BASE}/calendars/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteCalendar: (id: string) =>
    apiFetch<void>(`${BASE}/calendars/${id}`, { method: "DELETE" }),

  listEventTypes: (calendarId: string) =>
    apiFetch<{ items: EventType[] }>(
      `${BASE}/calendars/${calendarId}/event-types`
    ).then((r) => r.items),

  createEventType: (calendarId: string, body: Partial<EventType>) =>
    apiFetch<EventType>(`${BASE}/calendars/${calendarId}/event-types`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateEventType: (id: string, body: Partial<EventType>) =>
    apiFetch<EventType>(`${BASE}/event-types/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteEventType: (id: string) =>
    apiFetch<void>(`${BASE}/event-types/${id}`, { method: "DELETE" }),

  listMembers: (calendarId: string) =>
    apiFetch<{ items: CalendarMember[] }>(
      `${BASE}/calendars/${calendarId}/members`
    ).then((r) => r.items),

  setMembers: (calendarId: string, members: MemberIn[]) =>
    apiFetch<{ ok: boolean; count: number }>(
      `${BASE}/calendars/${calendarId}/members`,
      { method: "PUT", body: JSON.stringify(members) }
    ),

  getSyncStatus: (calendarId: string) =>
    apiFetch<CalendarSyncStatus>(
      `${BASE}/calendars/${calendarId}/sync-status`
    ),

  setMemberSync: (
    calendarId: string,
    memberUserId: string,
    body: { enabled: boolean; google_calendar_id?: string }
  ) =>
    apiFetch<{
      member_user_id: string;
      sync_enabled: boolean;
      google_calendar_id: string;
      freebusy_scope_granted: boolean;
      reconsent_required: boolean;
    }>(
      `${BASE}/calendars/${calendarId}/members/${memberUserId}/sync`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  getAvailability: (calendarId: string) =>
    apiFetch<{ items: AvailabilitySchedule[] }>(
      `${BASE}/calendars/${calendarId}/availability`
    ).then((r) => r.items),

  setAvailability: (
    calendarId: string,
    body: {
      member_user_id: string | null;
      timezone: string;
      weekly: WeeklyWindow[];
      overrides: DateOverride[];
    }
  ) =>
    apiFetch<{ ok: boolean; id: string }>(
      `${BASE}/calendars/${calendarId}/availability`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  listResources: (calendarId: string) =>
    apiFetch<{ items: CalendarResource[] }>(
      `${BASE}/calendars/${calendarId}/resources`
    ).then((r) => r.items),

  createResource: (
    calendarId: string,
    body: {
      name: string;
      key?: string;
      description?: string | null;
      quantity?: number;
      is_active?: boolean;
    }
  ) =>
    apiFetch<CalendarResource>(`${BASE}/calendars/${calendarId}/resources`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateResource: (
    calendarId: string,
    resourceId: string,
    body: Partial<{
      name: string;
      description: string | null;
      quantity: number;
      is_active: boolean;
    }>
  ) =>
    apiFetch<CalendarResource>(
      `${BASE}/calendars/${calendarId}/resources/${resourceId}`,
      { method: "PATCH", body: JSON.stringify(body) }
    ),

  deleteResource: (calendarId: string, resourceId: string) =>
    apiFetch<void>(`${BASE}/calendars/${calendarId}/resources/${resourceId}`, {
      method: "DELETE",
    }),

  listEventTypeResources: (eventTypeId: string) =>
    apiFetch<{ items: EventTypeResourceLink[] }>(
      `${BASE}/event-types/${eventTypeId}/resources`
    ).then((r) => r.items),

  setEventTypeResources: (
    eventTypeId: string,
    links: EventTypeResourceLink[]
  ) =>
    apiFetch<{ ok: boolean; count: number }>(
      `${BASE}/event-types/${eventTypeId}/resources`,
      { method: "PUT", body: JSON.stringify(links) }
    ),

  getSlots: (
    eventTypeId: string,
    from: string,
    to: string,
    opts?: { excludeBookingId?: string }
  ) => {
    const q = new URLSearchParams({ from, to });
    if (opts?.excludeBookingId) q.set("exclude_booking_id", opts.excludeBookingId);
    return apiFetch<{ slots: Slot[] }>(
      `${BASE}/event-types/${eventTypeId}/slots?${q.toString()}`
    ).then((r) => r.slots);
  },

  book: (body: {
    event_type_id: string;

    contact_id?: string | null;
    contact_name?: string | null;
    contact_email?: string | null;
    contact_phone?: string | null;
    start: string;
    timezone: string;
    member_user_id?: string | null;
    form_data?: Record<string, unknown>;
    notify?: boolean;
  }) =>
    apiFetch<Booking>(`${BASE}/book`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listBookings: (params?: { from?: string; to?: string; status?: string }) => {
    const q = new URLSearchParams();
    if (params?.from) q.set("from", params.from);
    if (params?.to) q.set("to", params.to);
    if (params?.status) q.set("status", params.status);
    const qs = q.toString();
    return apiFetch<{ items: Booking[] }>(
      `${BASE}/bookings${qs ? `?${qs}` : ""}`
    ).then((r) => r.items);
  },

  reschedule: (bookingId: string, newStart: string, notify = true) =>
    apiFetch<Booking>(`${BASE}/bookings/${bookingId}/reschedule`, {
      method: "POST",
      body: JSON.stringify({ new_start: newStart, notify }),
    }),

  cancel: (bookingId: string, notify = true) =>
    apiFetch<Booking>(`${BASE}/bookings/${bookingId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ notify }),
    }),

  getBookingMessages: () =>
    apiFetch<BookingMessages>(`${BASE}/booking-messages`),

  putBookingMessages: (body: Partial<BookingMessages>) =>
    apiFetch<BookingMessages & { managed_rules: number }>(
      `${BASE}/booking-messages`,
      { method: "PUT", body: JSON.stringify(body) }
    ),
};

const PUBLIC_BASE = "/api/v1/public/scheduling";

export function publicApiUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (typeof window === "undefined") {

    const internal = process.env.INTERNAL_API_URL;
    return (internal || configured || "").replace(/\/$/, "");
  }

  return configured ? configured.replace(/\/$/, "") : "";
}

async function publicFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${publicApiUrl()}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options?.headers },
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new PublicSchedulingError(res.status, body);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export class PublicSchedulingError extends Error {
  constructor(
    public status: number,
    public body: string
  ) {
    super(`Public scheduling error ${status}`);
    this.name = "PublicSchedulingError";
  }
}

export interface PublicEventInfo {
  sms_consent_text: string;
  calendar: {
    name: string;
    slug: string;
    description: string | null;
    widget_config: Record<string, unknown> | null;
  };
  event_type: {
    name: string;
    slug: string;
    description: string | null;
    duration_min: number;
    form_fields: FormField[] | null;
    location_config: LocationConfig | null;
    allow_reschedule: boolean;
    allow_cancel: boolean;
  };
}

export interface PublicCalendarInfo {
  calendar: {
    name: string;
    slug: string;
    description: string | null;
    widget_config: Record<string, unknown> | null;
  };
  event_types: {
    name: string;
    slug: string;
    description: string | null;
    duration_min: number;
  }[];
}

export interface PublicManageInfo {
  id: string;
  title: string;
  status: BookingStatus;
  start: string;
  end: string;
  can_reschedule: boolean;
  can_cancel: boolean;
}

export const publicSchedulingApi = {
  calendarInfo: (calendarSlug: string) =>
    publicFetch<PublicCalendarInfo>(
      `${PUBLIC_BASE}/${encodeURIComponent(calendarSlug)}`
    ),

  eventInfo: (calendarSlug: string, eventSlug: string) =>
    publicFetch<PublicEventInfo>(
      `${PUBLIC_BASE}/${encodeURIComponent(calendarSlug)}/${encodeURIComponent(eventSlug)}`
    ),

  slots: (calendarSlug: string, eventSlug: string, from: string, to: string) =>
    publicFetch<{ slots: Slot[] }>(
      `${PUBLIC_BASE}/${encodeURIComponent(calendarSlug)}/${encodeURIComponent(eventSlug)}/slots?from=${from}&to=${to}`
    ).then((r) => r.slots),

  book: (
    calendarSlug: string,
    eventSlug: string,
    body: {
      event_type_slug: string;
      start: string;
      name?: string;
      email?: string;
      phone?: string;
      sms_consent: boolean;
      sms_consent_text?: string;
      timezone: string;
      form_data?: Record<string, unknown>;
    }
  ) =>
    publicFetch<{
      id: string;
      start: string;
      end: string;
      reschedule_token: string | null;
      cancel_token: string | null;
    }>(
      `${PUBLIC_BASE}/${encodeURIComponent(calendarSlug)}/${encodeURIComponent(eventSlug)}/book`,
      { method: "POST", body: JSON.stringify(body) }
    ),

  manageInfo: (token: string) =>
    publicFetch<PublicManageInfo>(
      `${PUBLIC_BASE}/manage/${encodeURIComponent(token)}`
    ),

  rescheduleByToken: (token: string, newStart: string) =>
    publicFetch<{ id: string; start: string; reschedule_token: string | null }>(
      `${PUBLIC_BASE}/reschedule/${encodeURIComponent(token)}`,
      { method: "POST", body: JSON.stringify({ new_start: newStart }) }
    ),

  cancelByToken: (token: string) =>
    publicFetch<{ id: string; status: string }>(
      `${PUBLIC_BASE}/cancel/${encodeURIComponent(token)}`,
      { method: "POST" }
    ),
};

export function minuteToHHMM(min: number): string {
  const h = Math.floor(min / 60);
  const m = min % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export function hhmmToMinute(s: string): number {
  const [h, m] = s.split(":").map((n) => parseInt(n, 10));
  return (h || 0) * 60 + (m || 0);
}

export function ymd(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(
    d.getDate()
  ).padStart(2, "0")}`;
}

export function groupSlotsByDay(slots: Slot[]): Record<string, Slot[]> {
  const out: Record<string, Slot[]> = {};
  for (const s of slots) {
    const day = ymd(new Date(s.start));
    (out[day] ??= []).push(s);
  }
  return out;
}

export const COMMON_TIMEZONES = [
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Phoenix",
  "America/Los_Angeles",
  "America/Anchorage",
  "Pacific/Honolulu",
  "America/Adak",
  "America/Boise",
  "America/Detroit",
  "America/Indiana/Indianapolis",
  "America/Indiana/Knox",
  "America/Indiana/Marengo",
  "America/Indiana/Petersburg",
  "America/Indiana/Tell_City",
  "America/Indiana/Vevay",
  "America/Indiana/Vincennes",
  "America/Indiana/Winamac",
  "America/Juneau",
  "America/Kentucky/Louisville",
  "America/Kentucky/Monticello",
  "America/Menominee",
  "America/Metlakatla",
  "America/Nome",
  "America/North_Dakota/Beulah",
  "America/North_Dakota/Center",
  "America/North_Dakota/New_Salem",
  "America/Puerto_Rico",
  "America/Sitka",
  "America/St_Thomas",
  "America/Yakutat",
  "Pacific/Guam",
  "Pacific/Midway",
  "Pacific/Pago_Pago",
  "Pacific/Saipan",
  "Pacific/Wake",
  "UTC",
  "Europe/London",
];

export function browserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export const SYNC_OPERATION_LABELS: Record<string, string> = {
  busy: "Busy-time check",
  create: "Booking sync to Google",
  reschedule: "Reschedule sync to Google",
  cancel: "Cancel sync to Google",
};

const SYNC_CODE_COPY: Record<string, string> = {
  busy_unverified:
    "Google busy times could not be verified - slots may show time that is actually busy.",
  token_unavailable:
    "No usable Google connection for this member - reconnect the calendar.",
  provider_error:
    "Google calendar sync failed - the CRM booking was still saved.",
  calendar_unavailable:
    "The target Google calendar could not be written - check the selection.",
};

export function syncWarningText(operation: string, code: string): string {
  const action = SYNC_OPERATION_LABELS[operation] ?? "Calendar sync";
  const detail = SYNC_CODE_COPY[code] ?? SYNC_CODE_COPY.provider_error;
  return `${action}: ${detail}`;
}

export function hasSyncWarnings(
  warnings: Record<string, { code: string; at: string }> | null | undefined
): boolean {
  return !!warnings && Object.keys(warnings).length > 0;
}
