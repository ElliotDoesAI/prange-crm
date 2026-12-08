"use client";

import * as React from "react";
import { Loader2 } from "lucide-react";
import {
  publicScheduling,
  type PublicSlot,
  type PublicEventType,
} from "@/lib/funnels-public";

interface Contact {
  first_name?: string;
  last_name?: string;
  email?: string;
  phone?: string;
}

export function CalendarBooking({
  calendarSlug,
  contact,
  sessionId,
  onBooked,
}: {
  calendarSlug: string;
  contact: Contact;
  sessionId?: string;
  onBooked: () => void;
}) {
  const [event, setEvent] = React.useState<PublicEventType | null>(null);
  const [slots, setSlots] = React.useState<PublicSlot[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [booking, setBooking] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!calendarSlug) {
      setLoading(false);
      setError("No calendar configured");
      return;
    }
    let alive = true;
    void (async () => {
      try {
        const info = await publicScheduling.calendarInfo(calendarSlug);
        const et = info.event_types?.[0];
        if (!et) throw new Error("no event type");
        if (!alive) return;
        setEvent(et);
        const from = new Date();
        const to = new Date();
        to.setDate(to.getDate() + 14);
        const s = await publicScheduling.slots(
          calendarSlug,
          et.slug,
          from.toISOString(),
          to.toISOString()
        );
        if (alive) setSlots(s ?? []);
      } catch {
        if (alive) setError("Booking is temporarily unavailable");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [calendarSlug]);

  const book = async (slot: PublicSlot) => {
    if (!event) return;
    setBooking(slot.start);
    try {
      await publicScheduling.book(calendarSlug, event.slug, {
        event_type_slug: event.slug,
        start: slot.start,
        name: [contact.first_name, contact.last_name].filter(Boolean).join(" "),
        email: contact.email,
        phone: contact.phone,
        timezone:
          typeof Intl !== "undefined"
            ? Intl.DateTimeFormat().resolvedOptions().timeZone
            : "UTC",

        form_data: sessionId ? { funnel_session_id: sessionId } : undefined,
      });
      onBooked();
    } catch {
      setError("That time is no longer available - pick another");
      setBooking(null);
    }
  };

  if (loading)
    return (
      <div className="flex items-center justify-center gap-2 py-8 text-sm opacity-70">
        <Loader2 className="size-4 animate-spin" /> Loading times...
      </div>
    );
  if (error)
    return (
      <div className="rounded-[var(--funnel-radius)] border border-current/15 p-4 text-center text-sm opacity-80">
        {error}
      </div>
    );

  const byDay = new Map<string, PublicSlot[]>();
  for (const s of slots) {
    const d = new Date(s.start);
    const key = d.toISOString().slice(0, 10);
    if (!byDay.has(key)) byDay.set(key, []);
    byDay.get(key)!.push(s);
  }

  return (
    <div className="space-y-4">
      {byDay.size === 0 && (
        <p className="text-center text-sm opacity-70">No times available.</p>
      )}
      {[...byDay.entries()].slice(0, 5).map(([day, daySlots]) => (
        <div key={day}>
          <p className="mb-1.5 text-sm font-semibold">
            {new Date(day + "T00:00:00").toLocaleDateString(undefined, {
              weekday: "long",
              month: "short",
              day: "numeric",
            })}
          </p>
          <div className="grid grid-cols-3 gap-1.5">
            {daySlots.slice(0, 9).map((s) => (
              <button
                key={s.start}
                type="button"
                disabled={!!booking}
                onClick={() => void book(s)}
                style={{ borderRadius: "var(--funnel-radius)" }}
                className="border border-current/20 px-2 py-2 text-sm transition hover:border-[var(--funnel-primary)] disabled:opacity-50"
              >
                {booking === s.start ? (
                  <Loader2 className="mx-auto size-3.5 animate-spin" />
                ) : (
                  new Date(s.start).toLocaleTimeString([], {
                    hour: "numeric",
                    minute: "2-digit",
                  })
                )}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
