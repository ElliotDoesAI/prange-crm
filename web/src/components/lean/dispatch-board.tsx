"use client";

import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  CalendarDays,
  User,
  Route,
  Loader2,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PillBadge } from "@/components/ui/pill-badge";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { createSubmitGuard, useSalesCacheScope, useSalesTransport } from "@/lib/sales-state";
import type { StaffMember } from "@/lib/inbox-views";
import {
  VISIT_TONE,
  humanizeStatus,
  type DispatchFeed,
  type DispatchMember,
} from "@/lib/lean-fsm";

function isoDay(offsetDays = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

function shortMember(id: string | null): string {
  if (!id) return "Unassigned";
  return `Member ${id.slice(0, 8)}`;
}

function memberLabel(
  id: string | null,
  names?: Record<string, string>,
): string {
  if (!id) return "Unassigned";
  return names?.[id] ?? shortMember(id);
}

function timeOf(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });
}

function km2mi(km: number): number {
  return km * 0.621371;
}

function RouteSummary({ m }: { m: DispatchMember }) {
  if (!m.optimized || m.route_distance_km == null) {
    return (
      <span className="text-xs text-muted-foreground">
        Time order - Optimize for a route
      </span>
    );
  }
  const drive = km2mi(m.route_distance_km);
  const saved =
    m.naive_distance_km != null
      ? km2mi(m.naive_distance_km - m.route_distance_km)
      : 0;
  return (
    <span className="flex flex-wrap items-center gap-1.5 text-xs">
      <PillBadge tone="success" size="sm">
        <Route className="size-3" /> {drive.toFixed(1)} mi
      </PillBadge>
      {saved > 0.05 && (
        <span className="text-success">saves {saved.toFixed(1)} mi</span>
      )}
    </span>
  );
}

export function DispatchBoard({ canEdit = false }: { canEdit?: boolean }) {
  const [date, setDate] = useState(isoDay(0));
  const [refreshKey, setRefreshKey] = useState(0);
  const [optimizing, setOptimizing] = useState(false);
  const [optNote, setOptNote] = useState<string | null>(null);

  const [memberNames, setMemberNames] = useState<Record<string, string>>({});

  const transport = useSalesTransport(`dispatch:${date}`);
  const { lifetime } = transport;
  const generation = lifetime.current();
  const salesScope = useSalesCacheScope();
  const optimizeGuardRef = useRef(createSubmitGuard());

  useEffect(() => {
    let cancelled = false;
    const myGen = generation;

    void transport.read<StaffMember[]>("/api/v1/staff")
      .then((staff) => {
        if (cancelled || !lifetime.isCurrent(myGen)) return;
        setMemberNames(
          Object.fromEntries(
            (Array.isArray(staff) ? staff : [])
              .filter((s) => s.email)
              .map((s) => [s.user_id, s.email as string] as [string, string]),
          ),
        );
      })
      .catch(() => {
        if (!cancelled && lifetime.isCurrent(myGen)) setMemberNames({});
      });
    return () => {
      cancelled = true;
    };
  }, [transport, lifetime, generation, salesScope]);

  const state = usePageData<DispatchFeed>({ cacheKey: "components/lean/dispatch-board.tsx#1",
    deps: [date, refreshKey, salesScope],
    isEmpty: (d) => d.members.length === 0,

    fetcher: (signal) =>
      transport.read<DispatchFeed>(
        `/api/v1/jobs/dispatch?date=${encodeURIComponent(date)}`,
        { signal },
      ),
  });

  const shift = (days: number) => {
    const d = new Date(date + "T00:00:00");
    d.setDate(d.getDate() + days);
    setDate(d.toISOString().slice(0, 10));
    setOptNote(null);
  };

  const optimize = async () => {
    if (!canEdit) return;

    if (!optimizeGuardRef.current.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      optimizeGuardRef.current.end();
      return;
    }
    const myGen = generation;
    setOptimizing(true);
    setOptNote(null);
    try {
      const feed = await transport.request<DispatchFeed>(
        `/api/v1/jobs/dispatch/optimize?date=${encodeURIComponent(date)}`,
        { method: "POST" },
      );
      if (!lifetime.isCurrent(myGen)) return;
      const missing = feed.stops_missing_coords ?? 0;
      const geocoded = feed.geocoded ?? 0;
      const parts: string[] = [];
      if (geocoded) parts.push(`geocoded ${geocoded} stop${geocoded === 1 ? "" : "s"}`);
      if (missing) parts.push(`${missing} stop${missing === 1 ? "" : "s"} missing an address`);
      setOptNote(
        parts.length ? `Route optimized - ${parts.join(", ")}.` : "Route optimized.",
      );
      setRefreshKey((k) => k + 1);
    } catch {
      if (!lifetime.isCurrent(myGen)) return;
      setOptNote("Could not optimize the route. Try again.");
    } finally {
      optimizeGuardRef.current.end();
      if (lifetime.isCurrent(myGen)) setOptimizing(false);
    }
  };

  const prettyDate = new Date(date + "T00:00:00").toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  });

  return (
    <div className="w-full space-y-5">
      <div className="space-y-1">
        <h2 className="text-lg font-semibold tracking-tight text-foreground">Dispatch</h2>
        <p className="text-sm text-muted-foreground">{prettyDate} · Times shown in your browser&apos;s time zone.</p>
      </div>
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-card p-3 sm:p-4">
        <div className="flex w-full items-center gap-2 sm:w-auto">
        <Button variant="outline" size="icon" className="h-11 w-11 shrink-0" onClick={() => shift(-1)} aria-label="Previous day">
          <ChevronLeft className="size-4" />
        </Button>
        <div className="relative min-w-0 flex-1 sm:flex-none">
          <CalendarDays className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="date"
            aria-label="Dispatch date"
            value={date}
            onChange={(e) => {
              setDate(e.target.value);
              setOptNote(null);
            }}
            className="w-full pl-8 sm:w-44"
          />
        </div>
        <Button variant="outline" size="icon" className="h-11 w-11 shrink-0" onClick={() => shift(1)} aria-label="Next day">
          <ChevronRight className="size-4" />
        </Button>
        </div>
        <Button variant="ghost" className="h-11" onClick={() => { setDate(isoDay(0)); setOptNote(null); }}>
          Today
        </Button>
        {canEdit && (
        <Button
          variant="default"
          className="ml-auto"
          onClick={optimize}
          disabled={optimizing || state.status !== "success"}
          data-testid="dispatch-optimize"
        >
          {optimizing ? (
            <Loader2 className="size-4 animate-spin" />
          ) : (
            <Route className="size-4" />
          )}
          Optimize route
        </Button>
        )}
      </div>

      {canEdit && <p className="text-sm text-muted-foreground">Route optimization sends job addresses to the geocoder if your workspace has one configured.</p>}

      {optNote && (
        <p role="status" className="rounded-xl border border-border bg-card px-4 py-3 text-sm text-muted-foreground" data-testid="dispatch-opt-note">
          {optNote}
        </p>
      )}

      <ContentState
        state={state}
        variant="card"
        empty={{
          icon: <CalendarDays className="size-5" />,
          title: "No visits scheduled",
          description: "Nothing on the board for this day.",
        }}
      >
        {(feed) => <DispatchColumns feed={feed} memberNames={memberNames} />}
      </ContentState>
    </div>
  );
}

export function DispatchColumns({
  feed,
  memberNames,
}: {
  feed: DispatchFeed;

  memberNames?: Record<string, string>;
}) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:overflow-x-auto sm:pb-2">
      {feed.members.map((m) => (
        <div
          key={m.member_user_id ?? "unassigned"}
          className="flex w-full shrink-0 flex-col overflow-hidden rounded-xl border border-border bg-card sm:w-80"
          data-testid="dispatch-member-column"
        >
          <div className="flex flex-col gap-1.5 border-b border-border px-4 py-3">
            <div className="flex items-center justify-between gap-2">
              <span className="flex min-w-0 items-center gap-2 break-words text-sm font-semibold text-foreground">
                <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground">
                  <User className="size-3.5" />
                </span>
                <span className="min-w-0 break-words">{memberLabel(m.member_user_id, memberNames)}</span>
              </span>
              <PillBadge tone="neutral" size="sm">
                {m.visits.length}
              </PillBadge>
            </div>
            <RouteSummary m={m} />
          </div>
          <div className="space-y-2.5 p-3">
            {m.visits.map((v) => (
              <div
                key={v.id}
                className="flex gap-2.5 rounded-xl border border-border bg-background p-3"
                data-testid="dispatch-visit"
              >
                <span
                  className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-bold tabular-nums text-primary-foreground"
                  data-testid="dispatch-visit-seq"
                  aria-label={`Stop ${v.seq}`}
                >
                  {v.seq}
                </span>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
                    <span className="text-xs font-semibold tabular-nums text-foreground">
                      {timeOf(v.start)} to {timeOf(v.end)}
                    </span>
                    <PillBadge tone={VISIT_TONE[v.status]} size="sm" dot>
                      {humanizeStatus(v.status)}
                    </PillBadge>
                  </div>
                  <p className="break-words text-sm font-medium leading-relaxed text-foreground">
                    {v.title || "Visit"}
                  </p>
                  {m.optimized && v.leg_km != null && v.seq > 1 && (
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      <Route className="mr-1 inline size-3" />
                      {km2mi(v.leg_km).toFixed(1)} mi drive
                    </p>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
