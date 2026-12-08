"use client";

import * as React from "react";
import { Copy, ExternalLink, Link2, Pencil, Plus, Share2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import {
  schedulingApi,
  type Calendar,
  type EventType,
} from "@/lib/scheduling";
import {
  RowAction,
} from "@/components/calendars/booking-controls";

export function BookingLinksTab({
  calendars,
  onOpenCalendar,
  onNewCalendar,
}: {
  calendars: Calendar[] | null;
  onOpenCalendar: (id: string) => void;
  onNewCalendar: () => void;
}) {
  const [eventTypesByCal, setEventTypesByCal] = React.useState<Record<string, EventType[]>>({});

  const [failedCalIds, setFailedCalIds] = React.useState<Record<string, true>>({});
  const [loaded, setLoaded] = React.useState(false);

  const requestRef = React.useRef(0);

  const retryGenRef = React.useRef(0);
  const inflightRetryRef = React.useRef<Record<string, number>>({});
  const [retryingIds, setRetryingIds] = React.useState<Record<string, true>>({});

  React.useEffect(() => {
    if (!calendars) return;
    const gen = ++requestRef.current;

    inflightRetryRef.current = {};
    setRetryingIds({});
    setLoaded(false);
    void Promise.all(
      calendars.map(async (c) => {
        try {
          const ets = await schedulingApi.listEventTypes(c.id);
          return { id: c.id, ets, ok: true as const };
        } catch {
          return { id: c.id, ets: [] as EventType[], ok: false as const };
        }
      })
    ).then((results) => {
      if (gen !== requestRef.current) return;
      setEventTypesByCal(Object.fromEntries(results.map((r) => [r.id, r.ets])));
      setFailedCalIds(Object.fromEntries(results.filter((r) => !r.ok).map((r) => [r.id, true])));
      setLoaded(true);
    });
    return () => {
      requestRef.current++;
    };
  }, [calendars]);

  const retryCalendar = React.useCallback(async (calendarId: string) => {
    if (inflightRetryRef.current[calendarId]) return;
    const batchGen = requestRef.current;
    const gen = ++retryGenRef.current;
    inflightRetryRef.current[calendarId] = gen;
    setRetryingIds((prev) => ({ ...prev, [calendarId]: true }));
    try {
      const ets = await schedulingApi.listEventTypes(calendarId);
      if (batchGen !== requestRef.current) return;
      if (inflightRetryRef.current[calendarId] !== gen) return;
      setEventTypesByCal((prev) => ({ ...prev, [calendarId]: ets }));
      setFailedCalIds((prev) => {
        if (!prev[calendarId]) return prev;
        const next = { ...prev };
        delete next[calendarId];
        return next;
      });
    } catch {
      if (batchGen !== requestRef.current) return;
      if (inflightRetryRef.current[calendarId] !== gen) return;
      setFailedCalIds((prev) => ({ ...prev, [calendarId]: true }));
    } finally {
      if (batchGen === requestRef.current && inflightRetryRef.current[calendarId] === gen) {
        delete inflightRetryRef.current[calendarId];
        setRetryingIds((prev) => {
          if (!prev[calendarId]) return prev;
          const next = { ...prev };
          delete next[calendarId];
          return next;
        });
      }
    }
  }, []);

  const copyUrl = (url: string) => {
    void navigator.clipboard.writeText(url);
    toast.success("Booking link copied");
  };

  if (calendars === null || !loaded) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-14 w-full" />
        <Skeleton className="h-14 w-full" />
      </div>
    );
  }

  if (calendars.length === 0) {
    return (
      <div className="space-y-3">
        <div className="rounded-xl border border-border bg-card">
          <EmptyState
            icon={<Link2 className="size-5" />}
            title="No booking links yet"
            description="Create a calendar to get a public booking page."
            action={
              <Button size="sm" onClick={onNewCalendar}>
                <Plus className="size-4" /> New calendar
              </Button>
            }
          />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-end">
        <Button size="sm" onClick={onNewCalendar}>
          <Plus className="size-4" /> New calendar
        </Button>
      </div>

      <div className="space-y-3">
        {calendars.map((c) => {
          const failed = !!failedCalIds[c.id];
          const ets = eventTypesByCal[c.id] ?? [];
          const calUrl = `${window.location.origin}/book/${c.slug}`;
          return (
            <div
              key={c.id}
              className="overflow-hidden rounded-xl border border-border bg-card"
            >
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
                <div className="min-w-0 flex-1 basis-40">
                  <p className="truncate text-sm font-semibold text-foreground">
                    {c.name}
                  </p>
                  <p className="truncate text-xs text-muted-foreground">
                    /book/{c.slug}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-0.5">
                  <RowAction label="Copy link" onClick={() => copyUrl(calUrl)}>
                    <Copy className="size-4" />
                  </RowAction>
                  <a
                    href={`/book/${c.slug}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                    aria-label="Open booking page"
                    title="Open public booking page"
                  >
                    <ExternalLink className="size-4" />
                  </a>
                  <RowAction label="Edit" onClick={() => onOpenCalendar(c.id)}>
                    <Pencil className="size-4" />
                  </RowAction>
                </div>
              </div>

              {failed ? (
                <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                  <p className="min-w-0 flex-1 basis-40 text-xs text-muted-foreground">
                    Couldn&apos;t load event types for this calendar. Retry to load.
                  </p>
                  <Button size="sm" variant="outline" disabled={!!retryingIds[c.id]} onClick={() => void retryCalendar(c.id)}>
                    {retryingIds[c.id] ? "Retrying\u2026" : "Retry"}
                  </Button>
                </div>
              ) : ets.length === 0 ? (
                <p className="px-4 py-3 text-xs text-muted-foreground">
                  No event types yet -{" "}
                  <button
                    type="button"
                    className="underline"
                    onClick={() => onOpenCalendar(c.id)}
                  >
                    add one
                  </button>
                  .
                </p>
              ) : (
                <div className="divide-y divide-border">
                  {ets.map((et) => {
                    const etUrl = `${window.location.origin}/book/${c.slug}/${et.slug}`;
                    return (
                      <div
                        key={et.id}
                        className="flex items-center justify-between gap-3 px-4 py-2.5"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium text-foreground">
                            {et.name}
                          </p>
                          <p className="truncate text-xs text-muted-foreground">
                            /book/{c.slug}/{et.slug}
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-0.5">
                          <RowAction label="Copy link" onClick={() => copyUrl(etUrl)}>
                            <Copy className="size-4" />
                          </RowAction>
                          <a
                            href={`/book/${c.slug}/${et.slug}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                            aria-label="Open booking page"
                            title="Open public booking page"
                          >
                            <ExternalLink className="size-4" />
                          </a>
                          <RowAction label="Edit" onClick={() => onOpenCalendar(c.id)}>
                            <Pencil className="size-4" />
                          </RowAction>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
