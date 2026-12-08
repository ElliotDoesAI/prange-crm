"use client";

import * as React from "react";
import { Loader2 } from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from "@/components/ui/select";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { ContactPicker } from "@/components/lean/contact-picker";
import { SlotPicker } from "@/components/scheduling/slot-picker";
import { type ContactLite } from "@/lib/lean-fsm";
import { getActiveOrgId } from "@/lib/api";
import {
  schedulingApi,
  type Calendar,
  type EventType,
  type Slot,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";
import { formatWhen, operatorZone } from "@/lib/scheduling-view";

const SLOT_WINDOW_DAYS = 14;

type ContactMode = "existing" | "new" | "block";

export function QuickBookSlideOver({
  contactId,
  contactName,
  onClose,
  onSuccess,
}: {
  contactId?: string;
  contactName?: string | null;
  onClose: () => void;
  onSuccess: () => void;
}) {
  const contactFixed = !!contactId;
  const orgId = getActiveOrgId();

  const [calendars, setCalendars] = React.useState<Calendar[] | null>(null);
  const [calendarsError, setCalendarsError] = React.useState<string | null>(null);
  const [calendarId, setCalendarId] = React.useState("");
  const [eventTypes, setEventTypes] = React.useState<EventType[] | null>(null);
  const [eventTypesError, setEventTypesError] = React.useState<string | null>(null);
  const [eventTypeId, setEventTypeId] = React.useState("");
  const [slots, setSlots] = React.useState<Slot[] | null>(null);
  const [slotsError, setSlotsError] = React.useState<string | null>(null);
  const [selected, setSelected] = React.useState("");
  const [notify, setNotify] = React.useState(true);
  const [booking, setBooking] = React.useState(false);

  const [etNonce, setEtNonce] = React.useState(0);
  const [slotNonce, setSlotNonce] = React.useState(0);
  const [mode, setMode] = React.useState<ContactMode>("existing");
  const [pickedContact, setPickedContact] = React.useState<ContactLite | null>(null);
  const [newName, setNewName] = React.useState("");
  const [newEmail, setNewEmail] = React.useState("");
  const [newPhone, setNewPhone] = React.useState("");

  const calGen = React.useRef(0);
  const etGen = React.useRef(0);
  const slotGen = React.useRef(0);
  const loadedOrgRef = React.useRef(orgId);
  const loadedEtRef = React.useRef("");
  const slotsRef = React.useRef<Slot[] | null>(null);

  const invalidateSlots = React.useCallback(() => {
    slotGen.current += 1;
    loadedEtRef.current = "";
    slotsRef.current = null;
    setSlots(null);
    setSlotsError(null);
    setSelected("");
  }, []);

  const invalidateEventTypes = React.useCallback(() => {
    etGen.current += 1;
    setEventTypes(null);
    setEventTypesError(null);
    setEventTypeId("");
    invalidateSlots();
  }, [invalidateSlots]);

  const loadCalendars = React.useCallback(() => {
    const gen = ++calGen.current;
    etGen.current += 1;
    slotGen.current += 1;
    loadedOrgRef.current = getActiveOrgId();
    loadedEtRef.current = "";
    slotsRef.current = null;
    setCalendars(null);
    setCalendarsError(null);
    setCalendarId("");
    setEventTypes(null);
    setEventTypeId("");
    setSlots(null);
    setSelected("");
    schedulingApi
      .listCalendars()
      .then((cs) => {
        if (gen !== calGen.current) return;
        if (getActiveOrgId() !== loadedOrgRef.current) return;
        const active = cs.filter((c) => c.is_active);
        setCalendars(active);
        if (active[0]) setCalendarId(active[0].id);
      })
      .catch((err) => {
        if (gen !== calGen.current) return;
        setCalendars([]);
        setCalendarsError(apiMessage(err, "Couldn't load calendars"));
      });
  }, []);

  React.useEffect(() => {
    setNotify(true);
    setMode("existing");
    setPickedContact(null);
    setNewName("");
    setNewEmail("");
    setNewPhone("");
    setSelected("");
    loadCalendars();
    return () => {
      calGen.current += 1;
      etGen.current += 1;
      slotGen.current += 1;
    };
  }, [orgId, loadCalendars]);

  React.useEffect(() => {
    if (!calendarId) return;
    const gen = ++etGen.current;
    invalidateSlots();
    setEventTypes(null);
    setEventTypesError(null);
    setEventTypeId("");
    schedulingApi
      .listEventTypes(calendarId)
      .then((ets) => {
        if (gen !== etGen.current) return;
        if (getActiveOrgId() !== loadedOrgRef.current) return;
        const active = ets.filter((e) => e.is_active);
        setEventTypes(active);
        if (active[0]) setEventTypeId(active[0].id);
      })
      .catch((err) => {
        if (gen !== etGen.current) return;
        setEventTypes([]);
        setEventTypesError(apiMessage(err, "Couldn't load event types"));
      });
  }, [calendarId, orgId, etNonce, invalidateSlots]);

  React.useEffect(() => {
    if (!eventTypeId) return;
    const gen = ++slotGen.current;
    const et = eventTypeId;
    const org = getActiveOrgId();
    setSlots(null);
    setSlotsError(null);
    setSelected("");
    loadedEtRef.current = "";
    slotsRef.current = null;
    const from = new Date().toISOString();
    const to = new Date(Date.now() + SLOT_WINDOW_DAYS * 86_400_000).toISOString();
    schedulingApi
      .getSlots(et, from, to)
      .then((result) => {
        if (gen !== slotGen.current) return;
        if (getActiveOrgId() !== org) return;
        setSlots(result);
        slotsRef.current = result;
        loadedEtRef.current = et;
      })
      .catch((err) => {
        if (gen !== slotGen.current) return;
        setSlots([]);
        slotsRef.current = [];
        loadedEtRef.current = "";
        setSlotsError(apiMessage(err, "Couldn't load available times"));
      });
  }, [eventTypeId, orgId, slotNonce]);

  const contactReady =
    contactFixed ||
    mode === "block" ||
    (mode === "existing" && !!pickedContact) ||
    (mode === "new" && (!!newEmail.trim() || !!newPhone.trim()));

  const zoneAt = selected ? new Date(selected) : new Date();
  const zone = operatorZone(Number.isNaN(zoneAt.getTime()) ? new Date() : zoneAt);
  const noCustomer = !contactFixed && mode === "block";

  const book = async () => {
    if (!eventTypeId || !selected || !contactReady) return;
    const et = eventTypeId;
    const start = selected;
    const org = getActiveOrgId();
    if (org !== loadedOrgRef.current) return;
    if (loadedEtRef.current !== et) return;
    if (!(slotsRef.current || []).some((s) => s.start === start)) return;
    setBooking(true);
    try {
      if (getActiveOrgId() !== org) return;
      if (loadedEtRef.current !== et) return;
      const payload: Parameters<typeof schedulingApi.book>[0] = {
        event_type_id: et,
        start,
        timezone: zone.iana,
        notify,
      };
      if (contactFixed) {
        payload.contact_id = contactId;
      } else if (mode === "existing" && pickedContact) {
        payload.contact_id = pickedContact.id;
      } else if (mode === "new") {
        payload.contact_name = newName.trim() || null;
        payload.contact_email = newEmail.trim() || null;
        payload.contact_phone = newPhone.trim() || null;
      }
      const created = await schedulingApi.book(payload);
      const syncWarning = created.google_sync_warning?.[0]?.message;
      if (syncWarning) {

        toast.success("Appointment booked", { description: syncWarning });
      } else {
        toast.success("Appointment booked");
      }
      onSuccess();
    } catch (e) {
      toast.error(apiMessage(e, "Couldn't book the appointment"));
    } finally {
      setBooking(false);
    }
  };

  return (
    <SlideOverPanel
      open
      onClose={onClose}
      title={contactFixed ? "Book appointment" : "New appointment"}
      subtitle={contactFixed ? contactName || undefined : undefined}
      width="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={booking}>Cancel</Button>
          <Button
            type="button"
            data-testid="book-submit"
            onClick={() => void book()}
            disabled={!selected || !contactReady || booking || !!slotsError || !!calendarsError}
          >
            {booking && <Loader2 className="size-4 animate-spin" />}
            {booking ? "Booking…" : "Book appointment"}
          </Button>
        </>
      }
    >
      <div className="space-y-7 text-sm">
        {!contactFixed && (
          <section aria-label="Contact" className="space-y-4">
            <h3 className="font-semibold">Who is this for?</h3>
            <div className="grid grid-cols-3 gap-1 rounded-xl border border-border bg-secondary p-1">
              {(
                [
                  ["existing", "Existing contact"],
                  ["new", "New contact"],
                  ["block", "No contact"],
                ] as [ContactMode, string][]
              ).map(([m, label]) => (
                <button
                  key={m}
                  type="button"
                  data-testid={`book-mode-${m}`}
                  onClick={() => setMode(m)}
                  aria-pressed={mode === m}
                  className={cn(
                    "min-h-11 rounded-lg px-2 py-2 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    mode === m
                      ? "bg-card text-foreground shadow-sm"
                      : "text-muted-foreground hover:bg-muted"
                  )}
                >
                  {label}
                </button>
              ))}
            </div>

            {mode === "existing" && (
              <ContactPicker value={pickedContact} onChange={setPickedContact} />
            )}
            {mode === "new" && (
              <div className="space-y-4">
                <div className="space-y-2">
                  <Label htmlFor="book-new-name">Name</Label>
                  <Input
                    id="book-new-name"
                    data-testid="book-new-name"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    autoComplete="name"
                    placeholder="Contact name"
                  />
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="book-new-email">Email</Label>
                    <Input
                      id="book-new-email"
                      data-testid="book-new-email"
                      type="email"
                      autoComplete="email"
                      value={newEmail}
                      onChange={(e) => setNewEmail(e.target.value)}
                      placeholder="name@example.com"
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="book-new-phone">Phone</Label>
                    <Input
                      id="book-new-phone"
                      data-testid="book-new-phone"
                      type="tel"
                      autoComplete="tel"
                      value={newPhone}
                      onChange={(e) => setNewPhone(e.target.value)}
                      placeholder="Phone number"
                    />
                  </div>
                </div>
                <p className="text-xs text-muted-foreground">
                  Add an email or phone so we can create the contact.
                </p>
              </div>
            )}
            {mode === "block" && (
              <p className="text-muted-foreground">
                A plain time-block with no contact attached.
              </p>
            )}
          </section>
        )}

        {calendars === null ? (
          <div className="flex items-center gap-2 text-muted-foreground">
            <Loader2 className="size-4 animate-spin" /> Loading calendars…
          </div>
        ) : calendarsError ? (
          <div role="alert" className="space-y-3 rounded-xl border border-border bg-muted/30 p-4" data-testid="book-calendars-error">
            <p className="text-muted-foreground">{calendarsError}</p>
            <Button variant="outline" size="sm" onClick={loadCalendars} data-testid="book-retry">
              Retry
            </Button>
          </div>
        ) : calendars.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border bg-muted/20 p-5 text-muted-foreground">
            No calendars set up yet. Create one in Calendar settings.
          </p>
        ) : (
          <>
            <section aria-label="Appointment type" className="space-y-5 border-t border-border pt-6">
            <div className="space-y-2">
              <Label>Calendar</Label>
              <Select
                value={calendarId}
                onValueChange={(value) => {
                  invalidateEventTypes();
                  setCalendarId(value);
                }}
              >
                <SelectTrigger aria-label="Calendar" data-testid="book-calendar"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {calendars.map((c) => (
                    <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label>Service / event type</Label>
              {eventTypes === null ? (
                <p className="text-muted-foreground">Loading…</p>
              ) : eventTypesError ? (
                <div role="alert" className="space-y-3 rounded-xl border border-border bg-muted/30 p-4" data-testid="book-event-types-error">
                  <p className="text-muted-foreground">{eventTypesError}</p>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setEtNonce((n) => n + 1)}
                  >
                    Retry
                  </Button>
                </div>
              ) : eventTypes.length === 0 ? (
                <p className="text-muted-foreground">This calendar has no event types yet.</p>
              ) : (
                <Select
                  value={eventTypeId}
                  onValueChange={(value) => {
                    invalidateSlots();
                    setEventTypeId(value);
                  }}
                >
                  <SelectTrigger aria-label="Service / event type" data-testid="book-event-type"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {eventTypes.map((et) => (
                      <SelectItem key={et.id} value={et.id}>
                        {et.name} ({et.duration_min} min)
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </div>
            </section>

            {eventTypeId && (
              <section aria-label="Available times" className="space-y-4 border-t border-border pt-6">
                <div>
                  <h3 className="font-semibold">Pick a time</h3>
                  <p className="mt-1 text-xs text-muted-foreground">{zone.iana} ({zone.offsetLabel})</p>
                </div>
                {slotsError ? (
                  <div role="alert" className="space-y-3 rounded-xl border border-border bg-muted/30 p-4" data-testid="book-slots-error">
                    <p className="text-muted-foreground">{slotsError}</p>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setSlotNonce((n) => n + 1)}
                      data-testid="book-slots-retry"
                    >
                      Retry
                    </Button>
                  </div>
                ) : (
                  <SlotPicker
                    variant="operator"
                    slots={slots}
                    selected={selected}
                    onSelect={(s) => setSelected(s.start)}
                    emptyMessage={`No open slots in the next ${SLOT_WINDOW_DAYS} days.`}
                  />
                )}
                {selected && (
                  <p role="status" className="rounded-lg border border-border bg-muted/30 p-3 text-sm font-medium">
                    {formatWhen(selected, slots?.find((slot) => slot.start === selected)?.end ?? null)}
                  </p>
                )}
              </section>
            )}
          </>
        )}

        <section aria-label="Confirmation messages" className="space-y-3 border-t border-border pt-6">
          <label className="flex items-start gap-3 text-sm font-medium">
            <input
              type="checkbox"
              checked={notify}
              onChange={(e) => setNotify(e.target.checked)}
              data-testid="book-notify"
              className="mt-0.5 size-4 shrink-0 accent-primary"
            />
            Send a direct confirmation or change message
          </label>
          <p className="text-xs leading-relaxed text-muted-foreground">
            Delivery is not guaranteed. Turning this off skips direct confirmation
            and change messages only. Reminders, automations, and calendar invites
            may still run.
          </p>
          {noCustomer && (
            <p className="text-xs leading-relaxed text-muted-foreground" data-testid="book-no-contact-note">
              This block has no contact, so no customer message will be sent. Host
              emails and automations can still run.
            </p>
          )}
        </section>
      </div>
    </SlideOverPanel>
  );
}
