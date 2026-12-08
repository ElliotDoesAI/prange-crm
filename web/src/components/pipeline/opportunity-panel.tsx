"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Calendar, MessageSquare, Phone, Send, StickyNote } from "lucide-react";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";

import { apiFetch } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { Button } from "@/components/ui/button";
import { SlideOverPanel, SlideOverField } from "@/components/ui/slide-over-panel";
import { cn } from "@/lib/utils";
import {
  schedulingApi,
  browserTimezone,
  ymd,
  groupSlotsByDay,
  type Calendar as SchedCalendar,
  type EventType,
  type Slot,
} from "@/lib/scheduling";
import { apiMessage as schedulingMessage } from "@/lib/scheduling-errors";
import type { Activity, ActivityListResponse } from "@/lib/types";
import { opportunityDisplayName } from "@/components/pipeline/opportunity-card";
import { errorMessage } from "@/components/pipeline/opportunity-card";
import { SourceField } from "@/components/pipeline/source-field";
import type { Opportunity } from "@/components/pipeline/board-utils";

export type OppPanelTab = "details" | "notes" | "conversation" | "appointments";
import { formatCurrency } from "@/components/pipeline/board-utils";

const ContactPanel = dynamic(
  () => import("@/components/contact-panel").then((m) => m.ContactPanel),
  { ssr: false }
);
const ActivityTimeline = dynamic(
  () => import("@/components/activity-timeline").then((m) => m.ActivityTimeline),
  { ssr: false }
);

export function OpportunityPanel({
  opp,
  initialTab = "details",
  onClose,
  onOpenRecord,
  onCall,
  onSaveValue,
  onSaveSource,
}: {
  opp: Opportunity | null;

  initialTab?: OppPanelTab;
  onClose: () => void;
  onOpenRecord: (contactId: string) => void;
  onCall: (target: { phone: string; contactId?: string; name?: string }) => void;
  onSaveValue: (oppId: string, value: number | null) => void;
  onSaveSource: (oppId: string, contactId: string, source: string) => void;
}) {
  const contactId = opp?.contact?.id ?? null;
  const displayName = opportunityDisplayName(opp?.contact ?? null, opp?.title);
  const phone = opp?.contact?.phone ?? null;

  const [tab, setTab] = useState<OppPanelTab>(initialTab);
  const [valueDraft, setValueDraft] = useState<string>(opp?.value != null ? String(opp.value) : "");

  useEffect(() => {
    if (opp) setTab(initialTab);
    setValueDraft(opp?.value != null ? String(opp.value) : "");
  }, [opp?.id, initialTab]);

  function commitValue() {
    if (!opp) return;
    const trimmed = valueDraft.trim();
    const parsed = trimmed === "" ? null : Number(trimmed);
    if (trimmed !== "" && Number.isNaN(parsed as number)) {
      toast.error("Enter a valid number");
      setValueDraft(opp.value != null ? String(opp.value) : "");
      return;
    }

    if (parsed === null && opp.value != null) {
      toast.error("Deal value can't be cleared - edit it to a new amount instead");
      setValueDraft(String(opp.value));
      return;
    }
    if (parsed === opp.value) return;
    onSaveValue(opp.id, parsed);
  }

  function commitSource(nextSource: string) {
    if (!opp || !contactId) return;
    if ((opp.contact?.source ?? "") === nextSource) return;
    onSaveSource(opp.id, contactId, nextSource);
  }

  return (
    <SlideOverPanel
      open={opp !== null}
      onClose={onClose}
      width="lg"
      title={displayName}
      subtitle={opp?.contact?.company ?? (opp?.title && opp.title !== displayName ? opp.title : undefined)}
      headerActions={
        contactId && (
          <Button variant="outline" size="sm" onClick={() => onOpenRecord(contactId)}>
            Open record
          </Button>
        )
      }
      footer={
        <>
          {phone && (
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                onCall({ phone, contactId: contactId ?? undefined, name: displayName })
              }
            >
              <Phone className="size-3.5" /> Call
            </Button>
          )}
          {opp?.value != null && (
            <span className="mr-auto rounded-md bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-700">
              {formatCurrency(opp.value)}
            </span>
          )}
        </>
      }
    >
      {opp && (
        <div className="space-y-5">

          <div className="flex gap-1 rounded-xl bg-muted p-1 text-xs">
            {(
              [
                ["details", "Details"],
                ["notes", "Notes"],
                ["conversation", "Conversation"],
                ["appointments", "Appointments"],
              ] as [OppPanelTab, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={cn(
                  "min-h-9 flex-1 rounded-lg px-2 py-2 font-medium transition-colors",
                  tab === key
                    ? "bg-white text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {label}
              </button>
            ))}
          </div>

          {tab === "details" && (
            <div className="space-y-5">

              <section className="space-y-3">
                <h3 className="text-sm font-semibold text-foreground">Deal details</h3>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor={`opp-value-${opp.id}`}>Deal value</Label>
                    <Input
                      id={`opp-value-${opp.id}`}
                      type="number"
                      min={0}
                      value={valueDraft}
                      onChange={(e) => setValueDraft(e.target.value)}
                      onBlur={commitValue}
                      placeholder="0"
                      className="h-11 bg-card"
                    />
                  </div>
                  <SlideOverField label="Status">{opp.status}</SlideOverField>
                </div>
              </section>
              <section className="space-y-2 border-t border-border pt-4">
                <h3 className="text-sm font-semibold text-foreground">Source</h3>
                <SourceField
                  value={opp.contact?.source ?? ""}
                  resetKey={opp.id}
                  onCommit={commitSource}
                  disabled={!contactId}
                />
              </section>
              {contactId ? (

                <section className="space-y-2 border-t border-border pt-4">
                  <h3 className="text-sm font-semibold text-foreground">Contact</h3>
                  <div className="-mx-5 border-t border-border">
                    <ContactPanel contactId={contactId} showHeader={false} showTasks />
                  </div>
                </section>
              ) : (
                <p className="text-sm text-muted-foreground">
                  This opportunity has no linked contact.
                </p>
              )}
            </div>
          )}

          {tab === "notes" && contactId && <NotesTab key={contactId} contactId={contactId} />}
          {tab === "notes" && !contactId && (
            <p className="text-sm text-muted-foreground">No contact to attach notes to.</p>
          )}

          {tab === "conversation" && contactId && (
            <ConversationTab
              key={contactId}
              contactId={contactId}
              onOpenRecord={() => onOpenRecord(contactId)}
            />
          )}
          {tab === "conversation" && !contactId && (
            <p className="text-sm text-muted-foreground">No contact to message.</p>
          )}

          {tab === "appointments" && contactId && (
            <AppointmentsTab key={contactId} contactId={contactId} />
          )}
          {tab === "appointments" && !contactId && (
            <p className="text-sm text-muted-foreground">No contact to book for.</p>
          )}
        </div>
      )}
    </SlideOverPanel>
  );
}

function NotesTab({ contactId }: { contactId: string }) {
  const [notes, setNotes] = useState<Activity[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);

  const reqRef = useRef(0);

  const load = useCallback(async () => {
    const req = ++reqRef.current;
    setLoading(true);
    setLoadFailed(false);
    try {
      const data = await apiFetch<ActivityListResponse>(
        `/api/v1/contacts/${contactId}/activities?limit=50`
      );
      if (req !== reqRef.current) return;
      setNotes((data.items ?? []).filter((a) => a.kind === "note"));
    } catch {

      if (req !== reqRef.current) return;
      setLoadFailed(true);
    } finally {
      if (req === reqRef.current) setLoading(false);
    }
  }, [contactId]);

  useEffect(() => {
    void load();
  }, [load]);

  const addNote = async () => {
    const body = draft.trim();
    if (!body) return;
    setSaving(true);
    try {
      const note = await apiFetch<Activity>(`/api/v1/contacts/${contactId}/notes`, {
        method: "POST",
        body: JSON.stringify({ body }),
      });
      setNotes((prev) => [note, ...prev]);
      setDraft("");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      <section className="space-y-2">
        <h3 className="text-sm font-semibold text-foreground">Notes</h3>
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Add a note…"
          aria-label="Add a note"
          rows={4}
          className="min-h-24 w-full resize-y rounded-xl border border-input bg-card px-3 py-2.5 text-sm outline-none focus-visible:border-ring"
        />
        <div className="flex justify-end">
          <Button size="sm" onClick={() => void addNote()} disabled={saving || !draft.trim()}>
            <StickyNote className="size-3.5" /> {saving ? "Saving…" : "Add note"}
          </Button>
        </div>
      </section>
      <div className="border-t border-border pt-3">
        {loadFailed && !loading ? (
          <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm">
            <p className="font-medium text-foreground">Couldn&apos;t load notes.</p>
            <p className="mt-0.5 text-muted-foreground">Check your connection and try again.</p>
            <Button size="sm" variant="outline" className="mt-2" onClick={() => void load()}>
              Retry
            </Button>
          </div>
        ) : (
          <ActivityTimeline activities={notes} loading={loading} />
        )}
      </div>
    </div>
  );
}

function ConversationTab({
  contactId,
  onOpenRecord,
}: {
  contactId: string;
  onOpenRecord: () => void;
}) {
  const [messages, setMessages] = useState<Activity[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);

  const reqRef = useRef(0);

  const reload = useCallback(async () => {
    const req = ++reqRef.current;
    setLoading(true);
    setLoadFailed(false);
    try {
      const data = await apiFetch<ActivityListResponse>(
        `/api/v1/contacts/${contactId}/activities?limit=50`
      );
      if (req !== reqRef.current) return;
      setMessages(
        (data.items ?? []).filter((a) => a.kind === "sms" || a.kind === "email")
      );
    } catch {
      if (req !== reqRef.current) return;
      setLoadFailed(true);
    } finally {
      if (req === reqRef.current) setLoading(false);
    }
  }, [contactId]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return (
    <div className="space-y-4">
      <section className="space-y-2">
        <div>
          <h3 className="text-sm font-semibold text-foreground">Recent messages</h3>
          <p className="mt-0.5 text-sm text-muted-foreground">A preview. The full thread lives on the contact record.</p>
        </div>
        <div className="flex justify-end">
          <Button variant="outline" size="sm" onClick={onOpenRecord}>
            <MessageSquare className="size-3.5" /> Open conversation
          </Button>
        </div>
      </section>
      <div className="border-t border-border pt-3">
        {loadFailed && !loading ? (
          <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm">
            <p className="font-medium text-foreground">Couldn&apos;t load messages.</p>
            <p className="mt-0.5 text-muted-foreground">Check your connection and try again.</p>
            <Button size="sm" variant="outline" className="mt-2" onClick={() => void reload()}>
              Retry
            </Button>
          </div>
        ) : (
          <ActivityTimeline activities={messages} loading={loading} />
        )}
      </div>
    </div>
  );
}

function AppointmentsTab({ contactId }: { contactId: string }) {
  const [appointments, setAppointments] = useState<Activity[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [booking, setBooking] = useState(false);

  const reqRef = useRef(0);

  const load = useCallback(async () => {
    const req = ++reqRef.current;
    setLoading(true);
    setLoadFailed(false);
    try {
      const data = await apiFetch<ActivityListResponse>(
        `/api/v1/contacts/${contactId}/activities?limit=50`
      );
      if (req !== reqRef.current) return;
      setAppointments((data.items ?? []).filter((a) => a.kind === "appointment"));
    } catch {
      if (req !== reqRef.current) return;
      setLoadFailed(true);
    } finally {
      if (req === reqRef.current) setLoading(false);
    }
  }, [contactId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-4">
      <section className="space-y-2">
        <h3 className="text-sm font-semibold text-foreground">Appointments</h3>
        <p className="text-sm text-muted-foreground">Recorded appointments for this contact.</p>
        <div className="flex justify-end">
          <Button size="sm" onClick={() => setBooking((b) => !b)}>
            <Calendar className="size-3.5" /> {booking ? "Close" : "Book appointment"}
          </Button>
        </div>
      </section>

      {booking && (
        <BookForm
          contactId={contactId}
          onBooked={() => {
            setBooking(false);
            void load();
          }}
        />
      )}

      <div className="border-t border-border pt-3">
        {loadFailed && !loading ? (
          <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm">
            <p className="font-medium text-foreground">Couldn&apos;t load appointments.</p>
            <p className="mt-0.5 text-muted-foreground">Check your connection and try again.</p>
            <Button size="sm" variant="outline" className="mt-2" onClick={() => void load()}>
              Retry
            </Button>
          </div>
        ) : (
          <ActivityTimeline activities={appointments} loading={loading} />
        )}
      </div>
    </div>
  );
}

function BookForm({
  contactId,
  onBooked,
}: {
  contactId: string;
  onBooked: () => void;
}) {
  const tz = useRef(browserTimezone());
  const [calendars, setCalendars] = useState<SchedCalendar[]>([]);
  const [calendarId, setCalendarId] = useState<string>("");
  const [eventTypes, setEventTypes] = useState<EventType[]>([]);
  const [eventTypeId, setEventTypeId] = useState<string>("");
  const [day, setDay] = useState<string>(ymd(new Date()));
  const [slots, setSlots] = useState<Slot[]>([]);
  const [slotsLoading, setSlotsLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const [calendarsFailed, setCalendarsFailed] = useState(false);
  const [typesFailed, setTypesFailed] = useState(false);

  const [typesLoading, setTypesLoading] = useState(false);
  const [typesOwner, setTypesOwner] = useState<string | null>(null);
  const [calendarSeq, setCalendarSeq] = useState(0);
  const [typesSeq, setTypesSeq] = useState(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setCalendarsFailed(false);
      try {
        const cals = await schedulingApi.listCalendars();
        if (cancelled) return;
        setCalendars(cals);
        if (cals.length > 0) setCalendarId((prev) => prev || cals[0].id);
      } catch (err) {
        if (!cancelled) {
          setCalendarsFailed(true);
          toast.error(schedulingMessage(err, "Failed to load calendars"));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [calendarSeq]);

  useEffect(() => {
    if (!calendarId) {
      setEventTypes([]);
      setEventTypeId("");
      setTypesOwner(null);
      setSlots([]);
      setSlotsOwner(null);
      setTypesLoading(false);
      return;
    }
    const target = calendarId;
    let cancelled = false;

    setEventTypes([]);
    setEventTypeId("");
    setTypesOwner(null);
    setSlots([]);
    setSlotsOwner(null);
    setSlotsFailed(false);
    setTypesLoading(true);
    setTypesFailed(false);
    (async () => {
      try {
        const ets = await schedulingApi.listEventTypes(target);
        if (cancelled) return;
        setEventTypes(ets);
        setTypesOwner(target);
        setEventTypeId(ets[0]?.id ?? "");
      } catch (err) {
        if (!cancelled) {
          setTypesFailed(true);
          toast.error(schedulingMessage(err, "Failed to load event types"));
        }
      } finally {
        if (!cancelled) setTypesLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [calendarId, typesSeq]);

  const [slotsFailed, setSlotsFailed] = useState(false);
  const [slotsOwner, setSlotsOwner] = useState<{
    calendarId: string;
    eventTypeId: string;
    day: string;
  } | null>(null);
  const [slotsSeq, setSlotsSeq] = useState(0);
  useEffect(() => {
    if (!eventTypeId || !day || (typesOwner !== null && typesOwner !== calendarId)) {

      setSlots([]);
      setSlotsOwner(null);
      setSlotsLoading(false);
      return;
    }
    const target = { calendarId, eventTypeId, day };
    let cancelled = false;

    setSlots([]);
    setSlotsOwner(null);
    (async () => {
      setSlotsLoading(true);
      setSlotsFailed(false);
      try {
        const from = `${day}T00:00:00`;
        const to = `${day}T23:59:59`;
        const found = await schedulingApi.getSlots(target.eventTypeId, from, to);
        if (cancelled) return;
        const byDay = groupSlotsByDay(found);
        setSlots(byDay[target.day] ?? found);
        setSlotsOwner(target);
      } catch (err) {
        if (!cancelled) {
          setSlots([]);
          setSlotsOwner(null);
          setSlotsFailed(true);
          toast.error(schedulingMessage(err, "Failed to load slots"));
        }
      } finally {
        if (!cancelled) setSlotsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [calendarId, eventTypeId, day, slotsSeq, typesOwner]);

  const book = async (slot: Slot) => {

    if (submitting || slotsLoading || typesLoading) return;
    if (
      !slotsOwner ||
      slotsOwner.calendarId !== calendarId ||
      slotsOwner.eventTypeId !== eventTypeId ||
      slotsOwner.day !== day ||
      !slots.some((s) => s.start === slot.start)
    ) {
      toast.error("These times are stale - pick the current calendar, type, and day again");
      return;
    }
    setSubmitting(true);
    try {
      await schedulingApi.book({
        event_type_id: eventTypeId,
        contact_id: contactId,
        start: slot.start,
        timezone: tz.current,
        member_user_id: slot.member_id ?? undefined,
        notify: true,
      });
      toast.success("Appointment booked");
      onBooked();
    } catch (err) {
      toast.error(schedulingMessage(err, "Booking failed"));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-2 rounded-xl border border-border bg-card p-4">
        <div className="h-11 animate-pulse rounded-lg bg-muted" />
        <div className="h-11 animate-pulse rounded-lg bg-muted" />
      </div>
    );
  }

  if (calendarsFailed && calendars.length === 0) {
    return (
      <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm">
        <p className="font-medium text-foreground">Couldn&apos;t load calendars.</p>
        <p className="mt-0.5 text-muted-foreground">Check your connection and try again.</p>
        <Button size="sm" variant="outline" className="mt-2" onClick={() => setCalendarSeq((n) => n + 1)}>
          Retry
        </Button>
      </div>
    );
  }

  if (calendars.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border bg-card p-4 text-center text-sm text-muted-foreground">
        No calendars configured. Set one up in Settings → Calendars to book here.
      </div>
    );
  }

  const slotTime = (iso: string) =>
    new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });

  return (
    <div className="space-y-4 rounded-xl border border-border bg-card p-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={`book-calendar-${contactId}`} className="text-xs">Calendar</Label>
          <Select value={calendarId} onValueChange={setCalendarId}>
            <SelectTrigger id={`book-calendar-${contactId}`} disabled={loading} className="h-11 bg-card">
              <SelectValue placeholder="Calendar" />
            </SelectTrigger>
            <SelectContent>
              {calendars.map((c) => (
                <SelectItem key={c.id} value={c.id}>
                  {c.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`book-type-${contactId}`} className="text-xs">Type</Label>
          <Select value={eventTypeId} onValueChange={setEventTypeId} disabled={loading || typesLoading}>
            <SelectTrigger id={`book-type-${contactId}`} disabled={loading || typesLoading || eventTypes.length === 0} className="h-11 bg-card">
              <SelectValue placeholder={typesLoading ? "Loading event types…" : "Event type"} />
            </SelectTrigger>
            <SelectContent>
              {eventTypes.map((et) => (
                <SelectItem key={et.id} value={et.id}>
                  {et.name} · {et.duration_min}m
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {typesLoading && (
            <p className="text-xs text-muted-foreground">Loading event types…</p>
          )}
          {typesFailed && (
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <span>Couldn&apos;t load event types.</span>
              <Button size="sm" variant="outline" onClick={() => setTypesSeq((n) => n + 1)}>
                Retry
              </Button>
            </div>
          )}
        </div>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor={`book-day-${contactId}`} className="text-xs">Day</Label>
        <Input id={`book-day-${contactId}`} type="date" value={day} onChange={(e) => setDay(e.target.value)} disabled={loading || typesLoading || !eventTypeId} className="h-11 bg-card" />
      </div>

      <div className="space-y-2 border-t border-border pt-4">
        <p className="text-sm font-semibold text-foreground">
          Available times{" "}
          <span className="font-normal text-muted-foreground">({tz.current})</span>
        </p>
        {slotsLoading ? (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {[...Array(6)].map((_, i) => (
              <div key={i} className="h-11 animate-pulse rounded-lg bg-muted" />
            ))}
          </div>
        ) : slotsFailed ? (
          <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm">
            <p className="font-medium text-foreground">Couldn&apos;t load times.</p>
            <p className="mt-0.5 text-muted-foreground">Check your connection and try again.</p>
            <Button size="sm" variant="outline" className="mt-2" onClick={() => setSlotsSeq((n) => n + 1)}>
              Retry
            </Button>
          </div>
        ) : slots.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border px-2 py-5 text-center text-sm text-muted-foreground">
            {typesLoading ? "Loading event types…" : eventTypeId ? "No open times this day." : "Pick an event type."}
          </p>
        ) : (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {slots.map((s) => (
              <button
                key={s.start}
                type="button"
                disabled={submitting || slotsLoading || typesLoading}
                onClick={() => void book(s)}
                className="flex min-h-11 items-center justify-center gap-1.5 rounded-lg border border-input bg-card px-2 py-2 text-xs font-medium text-foreground transition-colors hover:border-primary hover:bg-primary/5 disabled:opacity-50"
              >
                <Send className="size-3" />
                {slotTime(s.start)}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
