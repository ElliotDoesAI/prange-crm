"use client";

import * as React from "react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { PillBadge } from "@/components/ui/pill-badge";
import {
  SlideOverPanel,
  SlideOverField,
} from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { SlotPicker } from "@/components/scheduling/slot-picker";
import {
  schedulingApi,
  syncWarningText,
  type CalendarAppointment,
  type Slot,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";
import { formatWhen, isSafeHttpUrl, operatorZone } from "@/lib/scheduling-view";
import { getActiveOrgId } from "@/lib/api";

const STATUS_TONE: Record<string, Parameters<typeof PillBadge>[0]["tone"]> = {
  confirmed: "success",
  rescheduled: "primary",
  showed: "success",
  no_show: "warning",
  cancelled: "danger",
};

const SLOT_WINDOW_DAYS = 14;

function missing(value: string | null | undefined): string {
  const text = (value ?? "").trim();
  return text || "Not on file";
}

export function AppointmentDetailSlideOver({
  appointment,
  onClose,
  onChanged,
}: {
  appointment: CalendarAppointment | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  const orgId = getActiveOrgId();
  const [mode, setMode] = React.useState<"view" | "reschedule" | "cancel">("view");
  const [slots, setSlots] = React.useState<Slot[] | null>(null);
  const [slotsError, setSlotsError] = React.useState<string | null>(null);
  const [selected, setSelected] = React.useState("");
  const [notify, setNotify] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const loadGen = React.useRef(0);

  const appt = appointment;
  const native = !!appt?.booking_id && appt?.view_only !== true;
  const canManage = native && appt?.status !== "cancelled";
  const hasContact = !!appt?.contact_id || !!appt?.contact_name;

  const loadSlots = React.useCallback(() => {
    if (!appt?.booking_id || !appt.event_type_id) {
      setSlots([]);
      setSlotsError(
        appt?.event_type_id
          ? null
          : "This appointment is missing an event type, so available times cannot be loaded."
      );
      return;
    }
    const gen = ++loadGen.current;
    setSlots(null);
    setSlotsError(null);
    setSelected("");
    const from = new Date().toISOString();
    const to = new Date(Date.now() + SLOT_WINDOW_DAYS * 86_400_000).toISOString();
    schedulingApi
      .getSlots(appt.event_type_id, from, to, { excludeBookingId: appt.booking_id })
      .then((result) => {
        if (gen !== loadGen.current) return;
        setSlots(result);
      })
      .catch((err) => {
        if (gen !== loadGen.current) return;
        setSlots([]);
        setSlotsError(apiMessage(err, "Couldn't load available times"));
      });
  }, [appt?.booking_id, appt?.event_type_id]);

  React.useEffect(() => {
    setMode("view");
    setNotify(true);
    setSelected("");
    setSlots(null);
    setSlotsError(null);
    loadGen.current += 1;
  }, [appt?.id, orgId]);

  React.useEffect(() => {
    if (mode === "reschedule") loadSlots();
  }, [mode, loadSlots]);

  const openedOrg = React.useRef(orgId);
  React.useEffect(() => {
    openedOrg.current = orgId;
  }, [orgId, appt?.id]);

  const sameOwnership = (bookingId: string | null | undefined) =>
    !!bookingId &&
    bookingId === appt?.booking_id &&
    getActiveOrgId() === openedOrg.current;

  const cancel = async () => {
    if (!appt?.booking_id) return;
    const bookingId = appt.booking_id;
    if (!sameOwnership(bookingId)) return;
    setBusy(true);
    try {
      if (!sameOwnership(bookingId)) return;
      const updated = await schedulingApi.cancel(bookingId, notify);
      const syncWarning = updated.google_sync_warning?.[0]?.message;
      if (syncWarning) {
        toast.success("Appointment cancelled", { description: syncWarning });
      } else {
        toast.success("Appointment cancelled");
      }
      onChanged();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to cancel"));
    } finally {
      setBusy(false);
    }
  };

  const reschedule = async () => {
    if (!appt?.booking_id || !selected) return;
    const start = selected;
    const bookingId = appt.booking_id;
    if (!sameOwnership(bookingId)) return;
    setBusy(true);
    try {
      if (!sameOwnership(bookingId)) return;
      const updated = await schedulingApi.reschedule(bookingId, start, notify);
      const syncWarning = updated.google_sync_warning?.[0]?.message;
      if (syncWarning) {
        toast.success("Appointment rescheduled", { description: syncWarning });
      } else {
        toast.success("Appointment rescheduled");
      }
      onChanged();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to reschedule"));
    } finally {
      setBusy(false);
    }
  };

  const joinUrl = isSafeHttpUrl(appt?.join_url);
  const zoneAt = selected ? new Date(selected) : appt?.start ? new Date(appt.start) : new Date();
  const zone = operatorZone(Number.isNaN(zoneAt.getTime()) ? new Date() : zoneAt);
  const notifyCopy =
    "Delivery is not guaranteed. Turning this off skips direct confirmation and change messages only. Reminders, automations, and calendar invites may still run.";
  const noCustomerCopy =
    "This block has no contact, so no customer message will be sent. Host emails and automations can still run.";

  const appointmentSummary = (
    <div className="space-y-3 rounded-xl border border-border bg-muted/20 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h3 className="min-w-0 break-words text-base font-semibold">{appt?.title}</h3>
        <PillBadge tone={STATUS_TONE[appt?.status ?? ""] ?? "neutral"} size="sm">
          {appt?.status?.replaceAll("_", " ") || "booked"}
        </PillBadge>
      </div>
      <p className="text-sm leading-relaxed">{formatWhen(appt?.start ?? null, appt?.end ?? null)}</p>
    </div>
  );

  const notificationOptions = (
    <section aria-label="Confirmation messages" className="space-y-3 border-t border-border pt-5">
      <label className="flex items-start gap-3 text-sm font-medium">
        <input
          type="checkbox"
          checked={notify}
          onChange={(e) => setNotify(e.target.checked)}
          data-testid="appt-detail-notify"
          className="mt-0.5 size-4 shrink-0 accent-primary"
        />
        Send a direct confirmation or change message
      </label>
      <p className="text-xs leading-relaxed text-muted-foreground">{notifyCopy}</p>
      {!hasContact && (
        <p className="text-xs leading-relaxed text-muted-foreground">{noCustomerCopy}</p>
      )}
    </section>
  );

  const footer =
    mode === "reschedule" ? (
      <>
        <Button variant="outline" onClick={() => setMode("view")} disabled={busy}>
          Back
        </Button>
        <Button
          onClick={() => void reschedule()}
          disabled={busy || !selected || !!slotsError}
          data-testid="appt-detail-reschedule-submit"
        >
          {busy ? "Saving…" : "Reschedule"}
        </Button>
      </>
    ) : mode === "cancel" ? (
      <>
        <Button variant="outline" onClick={() => setMode("view")} disabled={busy}>
          Back
        </Button>
        <Button
          variant="destructive"
          onClick={() => void cancel()}
          disabled={busy}
          data-testid="appt-detail-cancel-confirm"
        >
          {busy ? "Cancelling…" : "Confirm cancel"}
        </Button>
      </>
    ) : canManage ? (
      <>
        <Button
          variant="outline"
          onClick={() => setMode("cancel")}
          disabled={busy}
          data-testid="appt-detail-cancel"
        >
          Cancel appointment
        </Button>
        <Button
          onClick={() => setMode("reschedule")}
          disabled={busy}
          data-testid="appt-detail-reschedule"
        >
          Reschedule
        </Button>
      </>
    ) : (
      <Button variant="outline" onClick={onClose}>
        Close
      </Button>
    );

  return (
    <SlideOverPanel
      open={appt !== null}
      onClose={onClose}
      width="lg"
      title={
        mode === "reschedule"
          ? "Reschedule appointment"
          : mode === "cancel"
            ? "Cancel appointment"
            : "Appointment"
      }
      subtitle={appt?.title}
      footer={footer}
    >
      {mode === "reschedule" ? (
        <div className="space-y-6" data-testid="appt-detail-reschedule-form">
          {appointmentSummary}
          <div>
            <h3 className="text-sm font-semibold">Choose a new time</h3>
            <p className="mt-1 text-sm text-muted-foreground">The assigned host stays the same.</p>
            <p className="mt-1 text-xs text-muted-foreground">{zone.iana} ({zone.offsetLabel})</p>
          </div>
          {slotsError ? (
            <div role="alert" className="space-y-3 rounded-xl border border-border bg-muted/30 p-4" data-testid="appt-detail-slots-error">
              <p className="text-sm text-muted-foreground">{slotsError}</p>
              <Button variant="outline" size="sm" onClick={loadSlots}>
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
              New time: {formatWhen(selected, slots?.find((slot) => slot.start === selected)?.end ?? null)}
            </p>
          )}
          {notificationOptions}
        </div>
      ) : mode === "cancel" ? (
        <div className="space-y-6" data-testid="appt-detail-cancel-form">
          {appointmentSummary}
          <p className="text-sm text-muted-foreground">Confirm cancellation of this appointment.</p>
          {notificationOptions}
        </div>
      ) : (
        <div className="space-y-6" data-testid="appt-detail-view">
          {appointmentSummary}
          {appt?.google_sync_warning && appt.google_sync_warning.length > 0 && (
            <div
              data-testid="appt-detail-sync-warning"
              role="alert"
              className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm leading-relaxed text-amber-700"
            >
              <p className="font-medium">Google calendar sync needs attention</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {appt.google_sync_warning.map((w) => (
                  <li key={w.operation}>
                    {w.message || syncWarningText(w.operation, w.code)}
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-amber-700">
                The CRM booking was still saved. This warning stays on this
                appointment until its own sync recovers.
              </p>
            </div>
          )}
          <section aria-label="Appointment details" className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
          <SlideOverField label="Contact" className="min-w-0 break-words">
            {appt?.contact_id ? (
              <Link
                href={`/dashboard/contacts/${appt.contact_id}`}
                className="text-accent-text hover:underline"
              >
                {appt.contact_name || "View contact"}
              </Link>
            ) : (
              missing(appt?.contact_name) === "Not on file"
                ? "No contact"
                : missing(appt?.contact_name)
            )}
          </SlideOverField>
          <SlideOverField label="Calendar" className="min-w-0 break-words">
            <span data-testid="appt-detail-calendar">
              {missing(appt?.calendar_name)}
            </span>
          </SlideOverField>
          <SlideOverField label="Event type" className="min-w-0 break-words">
            <span data-testid="appt-detail-event-type">
              {missing(appt?.event_type_name)}
            </span>
          </SlideOverField>
          <SlideOverField label="Host" className="min-w-0 break-words">
            <span data-testid="appt-detail-host">
              {missing(appt?.assigned_host_name)}
            </span>
          </SlideOverField>
          <SlideOverField label="Booked by" className="min-w-0 break-words">
            <span data-testid="appt-detail-booked-by">
              {missing(appt?.booked_by_name || appt?.booked_by)}
            </span>
          </SlideOverField>
          <SlideOverField label="Location" className="min-w-0 break-words">
            {missing(appt?.location)}
          </SlideOverField>
          <SlideOverField label="Join link">
            {joinUrl ? (
              <a
                href={joinUrl}
                target="_blank"
                rel="noopener noreferrer"
                data-testid="appt-detail-join-url"
                className="text-accent-text hover:underline"
              >
                Join meeting
              </a>
            ) : (
              "Not on file"
            )}
          </SlideOverField>
          </section>
          {!canManage && appt?.status !== "cancelled" && (
            <p
              className="rounded-xl border border-border bg-muted/20 p-4 text-sm text-muted-foreground"
              data-testid="appt-detail-view-only"
            >
              This appointment is imported or otherwise not a CRM-native booking,
              so it can only be viewed here.
            </p>
          )}
        </div>
      )}
    </SlideOverPanel>
  );
}
