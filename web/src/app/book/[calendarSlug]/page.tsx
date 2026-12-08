"use client";

import * as React from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { Clock, ChevronRight, Loader2 } from "lucide-react";

import {
  publicSchedulingApi,
  type PublicCalendarInfo,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

type State =
  | { status: "loading" }
  | { status: "choose"; info: PublicCalendarInfo }
  | { status: "error"; msg: string };

export default function CalendarRootPage() {
  const params = useParams<{ calendarSlug: string }>();
  const router = useRouter();
  const calendarSlug = params.calendarSlug;
  const [state, setState] = React.useState<State>({ status: "loading" });

  const [retryNonce, setRetryNonce] = React.useState(0);

  React.useEffect(() => {
    let active = true;
    setState({ status: "loading" });
    publicSchedulingApi
      .calendarInfo(calendarSlug)
      .then((info) => {
        if (!active) return;
        const ets = info.event_types ?? [];
        if (ets.length === 1) {
          router.replace(`/book/${calendarSlug}/${ets[0].slug}`);
          return;
        }
        if (ets.length === 0) {
          setState({
            status: "error",
            msg: "This calendar has no bookable meeting types yet.",
          });
          return;
        }
        setState({ status: "choose", info });
      })
      .catch((err) => {
        if (!active) return;
        setState({
          status: "error",
          msg: apiMessage(err, "This booking link is unavailable."),
        });
      });
    return () => {
      active = false;
    };
  }, [calendarSlug, router, retryNonce]);

  if (state.status === "loading") {
    return (
      <div className="flex flex-1 items-center justify-center py-10">
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-6 animate-spin" aria-hidden="true" />
          Loading booking options…
        </p>
      </div>
    );
  }

  if (state.status === "error") {
    return (
      <div className="flex flex-1 items-center justify-center py-10">
        <div role="alert" className="w-full max-w-md rounded-2xl bg-card px-6 py-8 text-center shadow-sm ring-1 ring-border">
          <p className="text-lg font-semibold text-foreground">Unavailable</p>
          <p className="mt-1 text-sm text-muted-foreground">{state.msg}</p>
          <button
            type="button"
            onClick={() => setRetryNonce((n) => n + 1)}
            className="mt-4 inline-flex min-h-[44px] items-center rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  const { calendar, event_types } = state.info;
  const initial = (calendar.name || "?").trim().charAt(0).toUpperCase();

  return (
    <>

      <div data-owner-brand-slot="pending" aria-hidden="true" />
    <div className="overflow-hidden rounded-2xl bg-card shadow-sm ring-1 ring-border">

      <div data-ui-surface="dark" className="flex items-center gap-4 border-b border-border bg-background p-6 text-foreground">
        <div aria-hidden="true" className="flex size-14 shrink-0 items-center justify-center rounded-full bg-primary text-xl font-bold text-primary-foreground">
          {initial}
        </div>
        <div className="min-w-0">
          <h1 className="text-xl font-bold text-foreground">{calendar.name}</h1>
          {calendar.description ? (
            <p className="mt-1 text-sm text-muted-foreground">{calendar.description}</p>
          ) : (
            <p className="mt-1 text-sm text-muted-foreground">
              Choose a meeting type to book.
            </p>
          )}
        </div>
      </div>
      <div className="divide-y divide-border">
        {event_types.map((et) => (
          <Link
            key={et.slug}
            href={`/book/${calendarSlug}/${et.slug}`}
            className="flex items-center justify-between gap-3 px-6 py-4 transition-colors hover:bg-muted"
          >
            <div className="min-w-0">
              <p className="text-sm font-semibold text-foreground">{et.name}</p>
              <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted-foreground">
                <Clock className="size-3.5" /> {et.duration_min} min
              </p>
              {et.description && (
                <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">
                  {et.description}
                </p>
              )}
            </div>
            <ChevronRight className="size-5 shrink-0 text-muted-foreground" />
          </Link>
        ))}
      </div>
    </div>
    </>
  );
}
