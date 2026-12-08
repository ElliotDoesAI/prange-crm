import { apiFetch } from "@/lib/api";

export interface CalendarOption {
  id: string;
  summary: string;
  primary: boolean;
  writable: boolean;
}

export interface CalendarConnectStatus {
  connected: boolean;
  email: string | null;
  status: string | null;
  needs_reconnect: boolean;
  freebusy_scope_granted: boolean;
  connected_at: string | null;

  conflict_calendar_ids: string[] | null;
  write_calendar_id: string | null;
  calendars: CalendarOption[];
  oauth_configured: boolean;

  sync_warnings: Record<string, { code: string; at: string }>;
}

export interface CalendarConnectConfig {

  conflict_calendar_ids: string[] | null;
  write_calendar_id: string | null;
}

export const calendarConnectApi = {
  getStatus: () => apiFetch<CalendarConnectStatus>("/api/v1/calendar-connect/status"),

  getConnectUrl: () =>
    apiFetch<{ url: string }>("/api/v1/calendar-connect/url"),

  saveConfig: (body: CalendarConnectConfig) =>
    apiFetch<CalendarConnectStatus>("/api/v1/calendar-connect/config", {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  disconnect: () =>
    apiFetch<{ ok: boolean; disconnected: boolean; account_deleted: boolean }>(
      "/api/v1/calendar-connect",
      { method: "DELETE" }
    ),
};
