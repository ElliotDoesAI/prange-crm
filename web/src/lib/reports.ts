"use client";

import { apiFetch } from "@/lib/api";

export interface StageDistRow {
  stage_id: string;
  stage: string;
  position: number;
  count: number;
  value: number;
}

export interface ConversionStat {
  total: number;
  won: number;
  lost: number;
  open: number;

  rate: number;
}

export interface FunnelRow {
  stage_id: string;
  stage: string;

  reach: number;
  drop: number;

  drop_pct: number;
}

export interface SeriesPoint {
  day: string;
  count: number;
}

export interface KindCount {
  kind: string;
  count: number;
}

export interface DashboardReport {
  days: number;
  stage_distribution: StageDistRow[];
  conversion: ConversionStat;
  funnel: FunnelRow[];
  new_contacts: SeriesPoint[];
  new_leads: SeriesPoint[];
  activity_volume: KindCount[];
  totals: {
    open_value: number;
    opportunities: number;
    new_contacts: number;
  };
}

export interface NamedCount {
  id: string | null;
  name: string;
  count: number;
}

export interface AppointmentsReport {
  days: number;
  status_counts: {
    confirmed: number;
    rescheduled: number;
    cancelled: number;
    no_show: number;
    showed: number;
    total: number;
  };
  series: SeriesPoint[];
  by_calendar: NamedCount[];
  by_member: NamedCount[];
}

export interface DateRange {
  from: string;
  to: string;
}
export const reportsApi = {
  appointments: (
    days: number,
    signal?: AbortSignal,
    range?: DateRange | null,
  ) => {
    const query = new URLSearchParams(
      range ? { from_date: range.from, to_date: range.to } : { days: String(days) },
    );
    return apiFetch<AppointmentsReport>(
      "/api/v1/reports/appointments?" + query,
      { signal },
    );
  },
};
export function shortDay(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  if (!y || !m || !d) return iso;
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}
