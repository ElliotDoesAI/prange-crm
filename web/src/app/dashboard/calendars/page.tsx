"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, ChevronLeft, ChevronRight, Plus, Search, Settings as SettingsIcon } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from "@/components/ui/select";
import { ContentState } from "@/components/ui/content-state";
import { PillBadge } from "@/components/ui/pill-badge";
import { apiFetch, getActiveOrgId } from "@/lib/api";
import { cn } from "@/lib/utils";
import { usePageData } from "@/lib/use-page-data";
import { AppointmentDetailSlideOver } from "@/components/scheduling/appointment-detail-slide-over";
import { SchedulingOrgBoundary } from "@/components/scheduling/org-boundary";
import {
  schedulingApi,
  syncWarningText,
  type Calendar,
  type CalendarAppointment,
} from "@/lib/scheduling";
import {
  addDays,
  appointmentQueryWindow,
  calendarsPageHref,
  calendarsSettingsHref,
  gridHourBounds,
  hourLabel,
  matchesAppointmentFilters,
  operatorZone,
  parseAppointmentsRange,
  parseCalendarFilter,
  parseSearch,
  parseStatus,
  parseView,
  parseWeekParam,
  rangeLabel,
  sameDay,
  startOfWeek,
  timeRange,
  visibleOnGrid,
  ymd,
  zoneToolbarLabel,
  type AppointmentStatusFilter,
  type AppointmentsRange,
  type CalendarMainView,
  APPOINTMENT_STATUS_FILTERS,
} from "@/lib/scheduling-view";

const QuickBookSlideOver = dynamic(
  () =>
    import("@/components/scheduling/quick-book-slide-over").then(
      (m) => m.QuickBookSlideOver
    ),
  { ssr: false }
);

interface AppointmentList {
  items: CalendarAppointment[];
}

const HOUR_PX = 56;
let calendarMount = 0;

function CalendarsInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const orgId = getActiveOrgId() ?? "none";

  const [now, setNow] = useState<Date>(() => new Date());
  const [mounted, setMounted] = useState(false);
  const [bookOpen, setBookOpen] = useState(false);
  const [mountKey] = useState(() => ++calendarMount);
  const [revision, setRevision] = useState(0);
  const [selectedAppt, setSelectedAppt] = useState<CalendarAppointment | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const scrollerRef = useRef<HTMLDivElement | null>(null);

  const view = parseView(searchParams.get("view"));
  const weekStart = parseWeekParam(searchParams.get("week"), new Date());
  const range = parseAppointmentsRange(searchParams.get("range"));
  const status = parseStatus(searchParams.get("status"));
  const calendarId = parseCalendarFilter(searchParams.get("calendar"));
  const search = parseSearch(searchParams.get("search"));

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    setSearchInput(search);
  }, [search]);

  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 60000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    setSelectedAppt(null);
    setBookOpen(false);
  }, [orgId]);

  useEffect(() => {
    if (!mounted) return;
    if (searchParams.get("view")) return;
    const isMobile = window.matchMedia("(max-width: 767px)").matches;
    if (isMobile) {
      router.replace(
        calendarsPageHref({
          view: "appointments",
          week: weekStart,
          range,
          status,
          calendar: calendarId,
          search,
        })
      );
    }

  }, [mounted]);

  const setParams = useCallback(
    (patch: {
      view?: CalendarMainView;
      week?: Date;
      range?: AppointmentsRange;
      status?: AppointmentStatusFilter;
      calendar?: string;
      search?: string;
    }) => {
      router.replace(
        calendarsPageHref({
          view: patch.view ?? view,
          week: patch.week ?? weekStart,
          range: patch.range ?? range,
          status: patch.status ?? status,
          calendar: patch.calendar ?? calendarId,
          search: patch.search ?? search,
        })
      );
    },
    [router, view, weekStart, range, status, calendarId, search]
  );

  useEffect(() => {
    const t = setTimeout(() => {
      if (searchInput.trim() === search) return;
      setParams({ search: parseSearch(searchInput) });
    }, 300);
    return () => clearTimeout(t);
  }, [searchInput, search, setParams]);

  const days = useMemo(
    () => [...Array(7)].map((_, i) => addDays(weekStart, i)),
    [weekStart]
  );

  const weekKey = ymd(weekStart);
  const win = appointmentQueryWindow(view, range, weekStart, now);
  const windowKey = `${win.from?.toISOString() ?? ""}|${win.to?.toISOString() ?? ""}`;
  const apptState = usePageData<CalendarAppointment[]>({
    cacheKey: `app/dashboard/calendars/page.tsx#appointments:${mountKey}`,
    deps: [windowKey, revision],
    fetcher: async (signal) => {
      const q = new URLSearchParams();
      if (win.from) q.set("from", win.from.toISOString());
      if (win.to) q.set("to", win.to.toISOString());
      const qs = q.toString();
      const data = await apiFetch<AppointmentList>(
        `/api/v1/calendar/appointments${qs ? `?${qs}` : ""}`,
        { signal }
      );
      return data.items ?? [];
    },
    isEmpty: (items) => items.length === 0,
  });

  const calendarsState = usePageData<Calendar[]>({
    cacheKey: "app/dashboard/calendars/page.tsx#calendars",
    fetcher: () => schedulingApi.listCalendars(),
    isEmpty: (items) => items.length === 0,
  });

  const rawAppts = apptState.status === "success" ? apptState.data : [];
  const calendars = calendarsState.status === "success" ? calendarsState.data : [];

  const filteredAppts = useMemo(
    () =>
      rawAppts.filter((a) =>
        matchesAppointmentFilters(a, { status, calendarId, search })
      ),
    [rawAppts, status, calendarId, search]
  );

  const gridAppts = useMemo(
    () => filteredAppts.filter((a) => visibleOnGrid(a.status)),
    [filteredAppts]
  );

  const bounds = gridHourBounds(
    gridAppts.map((a) => ({ start: a.start, end: a.end }))
  );
  const hours = useMemo(() => {
    const out: number[] = [];
    for (let h = bounds.startHour; h < bounds.endHour; h++) out.push(h);
    return out;
  }, [bounds.startHour, bounds.endHour]);

  useEffect(() => {
    if (!scrollerRef.current) return;
    if (bounds.startHour < 7) {
      scrollerRef.current.scrollTop = (7 - bounds.startHour) * HOUR_PX;
    } else {
      scrollerRef.current.scrollTop = 0;
    }
  }, [bounds.startHour, weekKey]);

  useEffect(() => {
    if (!selectedAppt || apptState.status !== "success") return;
    const next = rawAppts.find((a) => a.id === selectedAppt.id) ?? null;
    if (!next) setSelectedAppt(null);
    else if (next !== selectedAppt) setSelectedAppt(next);
  }, [rawAppts, apptState.status, selectedAppt]);

  const refetchAppts = () => setRevision((current) => current + 1);

  const nowInWeek = days.some((d) => sameDay(d, now));
  const nowOffset =
    (now.getHours() - bounds.startHour + now.getMinutes() / 60) * HOUR_PX;
  const showNowLine =
    mounted &&
    nowInWeek &&
    now.getHours() >= bounds.startHour &&
    now.getHours() < bounds.endHour;

  const midWeek = addDays(weekStart, 3);
  midWeek.setHours(12, 0, 0, 0);
  const zone = operatorZone(midWeek);
  const settingsHref = calendarsSettingsHref({
    from: calendarsPageHref({
      view,
      week: weekStart,
      range,
      status,
      calendar: calendarId,
      search,
    }),
  });

  const emptyCopy =
    range === "upcoming"
      ? "No upcoming appointments."
      : range === "past"
        ? "No past appointments."
        : "No appointments this week.";

  return (
    <>
      <PageHeader title="Calendars" />

      <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-3 sm:p-5">
        <nav aria-label="Calendar views" className="flex shrink-0 gap-1 border-b border-border pb-2">
          {(["calendar", "appointments"] as const).map(item => (
            <button key={item} type="button" aria-current={view === item ? "page" : undefined} onClick={() => setParams({ view: item })} className={cn("min-h-11 rounded-lg border px-3 text-sm", view === item ? "border-border bg-secondary font-medium" : "border-transparent text-muted-foreground hover:bg-muted")}>{item === "calendar" ? "Calendar" : "Appointments"}</button>
          ))}
        </nav>
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-4">
          <div>
            <h2 data-testid="calendar-range-label" className="text-lg font-semibold tracking-tight">{mounted ? view === "appointments" && range !== "week" ? range === "upcoming" ? "Upcoming appointments" : "Past appointments" : rangeLabel(weekStart) : "Calendars"}</h2>
            <p data-testid="calendar-zone" className="mt-1 text-sm text-muted-foreground">{view === "appointments" ? "Appointments" : "Weekly calendar"}{mounted ? ` · Times in ${zoneToolbarLabel(midWeek)}` : ""}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href={settingsHref} data-testid="calendar-settings-link" className="inline-flex min-h-11 items-center gap-2 rounded-xl border border-border bg-card px-4 text-sm font-medium hover:bg-muted"><SettingsIcon className="size-4" /> Calendar settings</Link>
            <Button data-testid="calendar-new-appointment" onClick={() => setBookOpen(true)}><Plus className="size-4" /> New appointment</Button>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Button
            variant="outline"
            className="h-11 min-h-[44px] rounded-lg"
            onClick={() => setParams({ week: startOfWeek(new Date()) })}
          >
            Today
          </Button>
          <div className="flex items-center gap-1">
            <button
              type="button"
              aria-label="Previous week"
              onClick={() => setParams({ week: addDays(weekStart, -7) })}
              className="flex size-11 items-center justify-center rounded-lg border border-border bg-card text-muted-foreground hover:bg-muted"
            >
              <ChevronLeft className="size-4" />
            </button>
            <button
              type="button"
              aria-label="Next week"
              onClick={() => setParams({ week: addDays(weekStart, 7) })}
              className="flex size-11 items-center justify-center rounded-lg border border-border bg-card text-muted-foreground hover:bg-muted"
            >
              <ChevronRight className="size-4" />
            </button>
          </div>
          {apptState.status === "loading" && (
            <span data-testid="calendar-loading" className="text-xs text-muted-foreground">
              Loading…
            </span>
          )}
          {view === "appointments" && (
            <Select value={range} onValueChange={value => setParams({ range: parseAppointmentsRange(value) })}>
              <SelectTrigger data-testid="appointments-range" aria-label="Appointment date range" className="min-w-[132px] bg-card"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="week">This week</SelectItem>
                <SelectItem value="upcoming">Upcoming</SelectItem>
                <SelectItem value="past">Past</SelectItem>
              </SelectContent>
            </Select>
          )}
          <Select value={status} onValueChange={value => setParams({ status: parseStatus(value) })}>
            <SelectTrigger data-testid="appointments-status" aria-label="Appointment status" className="min-w-[140px] bg-card"><SelectValue /></SelectTrigger>
            <SelectContent>
              {APPOINTMENT_STATUS_FILTERS.map(s => <SelectItem key={s} value={s}>{s === "all" ? "All statuses" : s.replace("_", " ").replace(/^./, c => c.toUpperCase())}</SelectItem>)}
            </SelectContent>
          </Select>
          {calendarsState.status === "error" ? (
            <span className="flex items-center gap-1 text-xs text-muted-foreground" data-testid="calendars-filter-error">
              Calendars unavailable
              <button type="button" className="underline" onClick={() => calendarsState.retry()}>
                Retry
              </button>
            </span>
          ) : (
            <Select value={calendarId || "all"} onValueChange={value => setParams({ calendar: parseCalendarFilter(value) })}>
              <SelectTrigger data-testid="appointments-calendar" aria-label="Calendar filter" className="w-[200px] max-w-full bg-card"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All calendars</SelectItem>
                {calendars.map(c => <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>)}
              </SelectContent>
            </Select>
          )}
          <div className="relative w-full sm:ml-auto sm:w-[300px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <input data-testid="appointments-search" aria-label="Search appointments" value={searchInput} onChange={(e) => setSearchInput(e.target.value)} placeholder="Search appointments" className="h-11 w-full rounded-lg border border-input bg-card pl-9 pr-3 text-sm" />
          </div>
        </div>

        {view === "calendar" ? (
          apptState.status === "error" ? (
            <ContentState
              state={apptState}
              empty={{ title: emptyCopy }}
              className="flex-1"
            >
              {() => null}
            </ContentState>
          ) : (
            <>
              <div
                ref={scrollerRef}
                className="relative hidden min-h-[320px] flex-1 overflow-auto rounded-xl border border-border bg-card md:block"
              >
                {apptState.status === "loading" && (
                  <div className="absolute inset-0 z-30 flex items-start justify-center bg-card/90 pt-16 text-sm text-muted-foreground">
                    Loading appointments…
                  </div>
                )}
                <div className="sticky top-0 z-10 flex border-b border-border bg-card">
                  <div
                    data-testid="calendar-zone-gutter"
                    className="flex w-14 shrink-0 items-end justify-center pb-1 text-xs text-muted-foreground"
                  >
                    {mounted ? zone.offsetLabel : ""}
                  </div>
                  {days.map((d) => {
                    const today = mounted && sameDay(d, now);
                    return (
                      <div
                        key={d.toISOString()}
                        data-testid="calendar-day-header"
                        data-today={today ? "true" : undefined}
                        className="flex flex-1 items-center justify-center gap-1.5 border-l border-border py-4 text-sm font-semibold"
                      >
                        <span
                          data-testid="calendar-day-date"
                          className={today ? "text-primary" : "text-foreground"}
                        >
                          {mounted ? String(d.getDate()).padStart(2, "0") : ""}
                        </span>
                        <span className={today ? "text-primary" : "text-muted-foreground"}>
                          {d.toLocaleDateString("en-US", { weekday: "short" })}
                        </span>
                      </div>
                    );
                  })}
                </div>

                <div className="relative flex">
                  <div className="w-14 shrink-0">
                    {hours.map((h, hi) => (
                      <div
                        key={h}
                        style={{ height: HOUR_PX }}
                        className="relative border-b border-border/60 pr-1 text-right text-xs text-muted-foreground"
                      >

                        <span
                          data-testid="calendar-hour-label"
                          data-hour={h}
                          className={hi === 0 ? "absolute right-1 top-0" : "absolute right-1 -top-1.5"}
                        >{hourLabel(h)}</span>
                      </div>
                    ))}
                  </div>

                  {days.map((d) => {
                    const dayAppts = gridAppts.filter(
                      (a) => a.start && sameDay(new Date(a.start), d)
                    );
                    return (
                      <div
                        key={d.toISOString()}
                        className="relative flex-1 border-l border-border"
                        style={{ height: hours.length * HOUR_PX }}
                      >
                        {hours.map((h) => (
                          <div
                            key={h}
                            style={{ height: HOUR_PX }}
                            className="border-b border-border/60"
                          />
                        ))}

                        {dayAppts.map((a) => {
                          const s = new Date(a.start!);
                          if (Number.isNaN(s.getTime())) return null;
                          const e = a.end ? new Date(a.end) : new Date(s.getTime() + 3600000);
                          const endTime = Number.isNaN(e.getTime())
                            ? s.getTime() + 3600000
                            : e.getTime();
                          const top =
                            (s.getHours() - bounds.startHour + s.getMinutes() / 60) *
                            HOUR_PX;
                          const height = Math.max(
                            22,
                            ((endTime - s.getTime()) / 3600000) * HOUR_PX
                          );

                          const range = timeRange(a.start, a.end);
                          const startOnly = timeRange(a.start, null);
                          const compact = height < 40;
                          const durationMin = Math.max(1, Math.round((endTime - s.getTime()) / 60000));
                          const label = range ? `${a.title}, ${range}` : a.title;
                          return (
                            <button
                              key={a.id}
                              type="button"
                              data-testid="calendar-event-block"
                              data-compact={compact ? "true" : "false"}
                              data-duration-min={String(durationMin)}
                              aria-label={label}
                              title={label}
                              onClick={() => setSelectedAppt(a)}
                              className={
                                compact
                                  ? "absolute left-1 right-1 overflow-hidden rounded border-l-2 border-primary bg-card px-1.5 py-0.5 text-left text-xs leading-tight transition-colors hover:bg-accent focus:outline-none focus:ring-2 focus:ring-primary"
                                  : "absolute left-1 right-1 overflow-hidden rounded border-l-2 border-primary bg-card px-1.5 py-1 text-left text-xs transition-colors hover:bg-accent focus:outline-none focus:ring-2 focus:ring-primary"
                              }
                              style={{ top, height }}
                            >
                              {compact ? (
                                <div className="flex min-w-0 items-baseline gap-1">
                                  <p className="min-w-0 flex-1 truncate font-medium leading-tight text-foreground">
                                    {a.title}
                                  </p>
                                  {startOnly ? (
                                    <span
                                      data-testid="calendar-event-start"
                                      className="shrink-0 text-xs font-normal leading-tight text-muted-foreground"
                                    >
                                      {startOnly}
                                    </span>
                                  ) : null}
                                </div>
                              ) : (
                                <>
                                  <p className="truncate font-medium text-foreground">{a.title}</p>
                              <p className="truncate text-muted-foreground">
                                {timeRange(a.start, a.end)}
                              </p>
                                </>
                              )}
                            </button>
                          );
                        })}
                      </div>
                    );
                  })}

                  {showNowLine && (
                    <div
                      data-testid="calendar-now-line"
                      className="pointer-events-none absolute left-14 right-0 z-20 border-t border-amber-500"
                      style={{ top: nowOffset }}
                    >
                      <span className="absolute -left-1 -top-1 size-2 rounded-full bg-amber-500" />
                    </div>
                  )}
                </div>
              </div>

              <div className="min-h-0 flex-1 overflow-auto p-4 md:hidden">
                {apptState.status === "loading" ? (
                  <p className="py-10 text-center text-sm text-muted-foreground">Loading…</p>
                ) : gridAppts.length === 0 ? (
                  <p className="py-10 text-center text-sm text-muted-foreground">{emptyCopy}</p>
                ) : (
                  days.map((d) => {
                    const dayAppts = gridAppts.filter(
                      (a) => a.start && sameDay(new Date(a.start), d)
                    );
                    if (dayAppts.length === 0) return null;
                    return (
                      <section key={d.toISOString()} className="mb-4">
                        <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                          {mounted
                            ? d.toLocaleDateString("en-US", {
                                weekday: "short",
                                month: "short",
                                day: "numeric",
                              })
                            : ""}
                        </h2>
                        <ul className="space-y-2">
                          {dayAppts.map((a) => (
                            <AppointmentCard
                              key={a.id}
                              appointment={a}
                              onOpen={() => setSelectedAppt(a)}
                            />
                          ))}
                        </ul>
                      </section>
                    );
                  })
                )}
              </div>
            </>
          )
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <div className="overflow-hidden rounded-xl border border-border bg-card">
              <ContentState
                state={
                  apptState.status === "success" && filteredAppts.length === 0
                    ? { status: "empty", retry: apptState.retry }
                    : apptState.status === "success"
                      ? { ...apptState, data: filteredAppts }
                      : apptState
                }
                variant="table"
                empty={{ title: emptyCopy }}
              >
                {(rows) => (
                  <ul className="divide-y divide-border">
                    {rows.map(a => <AppointmentCard key={a.id} appointment={a} onOpen={() => setSelectedAppt(a)} />)}
                  </ul>
                )}
              </ContentState>
            </div>
          </div>
        )}
      </div>

      {bookOpen && (
        <QuickBookSlideOver
          onClose={() => setBookOpen(false)}
          onSuccess={() => {
            setBookOpen(false);
            refetchAppts();
          }}
        />
      )}

      <AppointmentDetailSlideOver
        appointment={selectedAppt}
        onClose={() => setSelectedAppt(null)}
        onChanged={() => {
          setSelectedAppt(null);
          refetchAppts();
        }}
      />
    </>
  );
}

function formatStatusLabel(status: string | null | undefined): string {

  const raw = (status ?? "booked").replaceAll("_", " ");
  return raw.replace(/^./, (c) => c.toUpperCase());
}

function AppointmentCard({
  appointment: a,
  onOpen,
}: {
  appointment: CalendarAppointment;
  onOpen: () => void;
}) {
  const start = a.start ? new Date(a.start) : null;
  const end = a.end ? new Date(a.end) : null;
  const duration = start && end ? Math.round((end.getTime() - start.getTime()) / 60000) : null;
  const tone = a.status === "cancelled" || a.status === "no_show" ? "warning" : a.status === "confirmed" || a.status === "showed" ? "success" : a.status === "rescheduled" ? "primary" : "neutral";
  return (
    <li data-testid="appt-card" className="flex flex-wrap items-start gap-4 bg-card p-4 transition-colors hover:bg-muted/30 sm:flex-nowrap sm:items-center sm:gap-6 sm:p-5">
      <button type="button" onClick={onOpen} className="w-full shrink-0 text-left sm:w-[92px]">
        <span className="mt-1 block text-sm font-bold text-foreground">{timeRange(a.start, null) || "Time not set"}</span>
        {duration !== null && duration > 0 && <span className="mt-1 block text-xs text-muted-foreground">{duration} min</span>}
      </button>
      <div className="min-w-0 flex-1">
        <button type="button" onClick={onOpen} className="text-left text-sm font-semibold hover:text-accent-text">{a.title}</button>
        <div className="mt-2 flex flex-wrap gap-x-1 text-sm text-muted-foreground">
          {a.contact_id ? <Link href={`/dashboard/contacts/${a.contact_id}`} className="hover:text-accent-text hover:underline">{a.contact_name || "View contact"}</Link> : <span>{a.contact_name || "No contact"}</span>}
          <span>· Host: {a.assigned_host_name || "Not on file"}</span>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">{a.calendar_name || "Calendar not on file"} · Booked by: {a.booked_by_name || a.booked_by || "Not on file"}</p>
        {a.google_sync_warning?.map(w => <p key={w.operation} className="mt-2 text-xs text-destructive">{w.message || syncWarningText(w.operation, w.code)}</p>)}
      </div>
      <div className="flex items-center gap-3">
        <PillBadge tone={tone}>{formatStatusLabel(a.status)}</PillBadge>
        <button type="button" data-testid="appt-card-details" onClick={onOpen} aria-label={`Details for ${a.title}`} className="flex size-11 shrink-0 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted"><ArrowRight className="size-4" /></button>
      </div>
    </li>
  );
}

export default function CalendarsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex flex-1 items-center justify-center">
          <div className="h-full w-full animate-pulse bg-muted" />
        </div>
      }
    >
      <SchedulingOrgBoundary><CalendarsInner /></SchedulingOrgBoundary>
    </Suspense>
  );
}
