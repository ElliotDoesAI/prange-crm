"use client";

import * as React from "react";
import { AlertTriangle, Loader2, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { getActiveOrgId } from "@/lib/api";
import {
  schedulingApi,
  type BookingMessages,
  type ChannelMessage,
  type NoShowMessage,
  type ReminderMessage,
} from "@/lib/scheduling";
import {
  BOOKING_MESSAGE_TOKENS,
  ChannelToggles,
  TimingInput,
  MessageTextarea,
  minutesToVU,
  vuToMinutes,
  type EditNoShow,
  type EditReminder,
} from "@/components/calendars/booking-controls";
import { apiMessage } from "@/lib/scheduling-errors";

export function BookingMessagesCard() {
  const orgId = getActiveOrgId();
  const loadedOrg = React.useRef<string | null>(null);
  const loadGeneration = React.useRef(0);
  const [loadState, setLoadState] = React.useState<"loading" | "error" | "ready">("loading");
  const [loadError, setLoadError] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [confirmation, setConfirmation] = React.useState<ChannelMessage>({
    text: "",
    sms: true,
    email: true,
  });
  const [reminders, setReminders] = React.useState<EditReminder[]>([]);
  const [noShows, setNoShows] = React.useState<EditNoShow[]>([]);

  const hydrate = React.useCallback((m: BookingMessages) => {
    setConfirmation(m.confirmation);
    setReminders(
      (m.reminders ?? []).map((r) => ({
        text: r.text,
        sms: r.sms,
        email: r.email,
        ...minutesToVU(r.offset_minutes),
      }))
    );
    setNoShows(
      (m.no_show_followups ?? []).map((n) => ({
        text: n.text,
        sms: n.sms,
        email: n.email,
        ...minutesToVU(n.delay_minutes),
      }))
    );
    setLoadState("ready");
    setLoadError("");
  }, []);

  const loadMessages = React.useCallback(() => {
    const generation = ++loadGeneration.current;
    const requestOrg = getActiveOrgId();
    loadedOrg.current = null;
    setLoadState("loading");
    setLoadError("");
    void schedulingApi.getBookingMessages().then((m) => {
      if (generation !== loadGeneration.current || requestOrg !== getActiveOrgId()) return;
      loadedOrg.current = requestOrg;
      hydrate(m);
    }).catch((err) => {
      if (generation !== loadGeneration.current || requestOrg !== getActiveOrgId()) return;
      setLoadState("error");
      setLoadError(apiMessage(err, "Couldn't load booking messages"));
    });
  }, [hydrate]);

  React.useEffect(() => {
    loadMessages();
    return () => { loadGeneration.current += 1; loadedOrg.current = null; };
  }, [loadMessages, orgId]);

  const patchReminder = (i: number, patch: Partial<EditReminder>) =>
    setReminders((rs) => rs.map((r, idx) => (idx === i ? { ...r, ...patch } : r)));
  const patchNoShow = (i: number, patch: Partial<EditNoShow>) =>
    setNoShows((ns) => ns.map((n, idx) => (idx === i ? { ...n, ...patch } : n)));

  const save = async () => {
    if (loadState !== "ready" || saving || !loadedOrg.current || loadedOrg.current !== getActiveOrgId()) return;
    const savingOrg = loadedOrg.current;
    setSaving(true);
    try {
      const body: BookingMessages = {
        confirmation,
        reminders: reminders.map<ReminderMessage>((r) => ({
          text: r.text,
          sms: r.sms,
          email: r.email,
          offset_minutes: vuToMinutes(r.value, r.unit),
        })),
        no_show_followups: noShows.map<NoShowMessage>((n) => ({
          text: n.text,
          sms: n.sms,
          email: n.email,
          delay_minutes: vuToMinutes(n.value, n.unit),
        })),
      };
      const saved = await schedulingApi.putBookingMessages(body);
      if (savingOrg !== getActiveOrgId()) return;
      hydrate(saved);
      toast.success("Booking messages saved");
    } catch {
      toast.error("Couldn't save booking messages");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6" data-testid="booking-messages-card">
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground" data-testid="booking-messages-scope-note">
          Applies to all calendars in this workspace. Choose SMS, email or both for each message.
        </p>
        <details className="rounded-xl border border-border bg-card px-4 py-3 text-sm">
          <summary className="cursor-pointer font-medium focus-visible:outline-ring">Personalization fields</summary>
          <p className="mt-3 text-muted-foreground">Use these in any message. Booking details replace them when sent.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {BOOKING_MESSAGE_TOKENS.split(", ").map((token) => (
              <code key={token} className="rounded-md bg-secondary px-2 py-1 text-xs">{token}</code>
            ))}
          </div>
        </details>
      </div>

      {loadState === "loading" ? (
        <div role="status" aria-label="Loading booking messages" className="space-y-4">
          <Skeleton className="h-48 w-full rounded-xl" />
          <Skeleton className="h-48 w-full rounded-xl" />
        </div>
      ) : loadState === "error" ? (
        <div role="alert" className="space-y-4 rounded-xl border border-border bg-card p-5 sm:p-6" data-testid="booking-messages-error">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 size-5 shrink-0 text-amber-700" />
            <div className="space-y-1">
              <h3 className="font-semibold">Booking messages unavailable</h3>
              <p className="text-sm text-muted-foreground">{loadError}</p>
              <p className="text-sm text-muted-foreground">Load the saved settings before making changes.</p>
            </div>
          </div>
          <Button
            variant="outline"
            onClick={loadMessages}
            data-testid="booking-messages-retry"
          >
            Retry
          </Button>
          <div className="flex items-center justify-end">
            <Button disabled data-testid="booking-messages-save">
              Save messages
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-6">

          <section aria-label="Confirmation" className="space-y-4 rounded-xl border border-border bg-card p-4 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
              <div>
                <h3 className="text-[15px] font-semibold text-foreground">Confirmation</h3>
                <p className="mt-1 text-sm text-muted-foreground">When an appointment is booked.</p>
              </div>
              <ChannelToggles
                sms={confirmation.sms}
                email={confirmation.email}
                onSms={(v) => setConfirmation((c) => ({ ...c, sms: v }))}
                onEmail={(v) => setConfirmation((c) => ({ ...c, email: v }))}
                idPrefix="confirmation"
              />
            </div>
            <MessageTextarea
              value={confirmation.text}
              onChange={(t) => setConfirmation((c) => ({ ...c, text: t }))}
              placeholder="Booking confirmed. Looking forward to speaking with you {{when}}."
              testid="confirmation-text"
              label="Confirmation message"
            />
            {!confirmation.sms && !confirmation.email && (
              <p className="text-sm text-muted-foreground">SMS and email are off for this message.</p>
            )}
          </section>

          <section aria-label="Reminders" className="space-y-4 rounded-xl border border-border bg-card p-4 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 className="text-[15px] font-semibold text-foreground">Reminders</h3>
                <p className="mt-1 text-sm text-muted-foreground">Before the appointment starts.</p>
              </div>
              <Button
                variant="outline"
                onClick={() =>
                  setReminders((rs) => [
                    ...rs,
                    { text: "", sms: true, email: false, value: 30, unit: "min" },
                  ])
                }
                data-testid="reminder-add"
              >
                <Plus className="size-4" /> Add reminder
              </Button>
            </div>
            {reminders.length === 0 ? (
              <p className="rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
                No reminders. Add one to send a message before the appointment.
              </p>
            ) : (
              <div className="space-y-3">
                {reminders.map((r, i) => (
                  <div
                    key={i}
                    className="space-y-4 border-t border-border pt-4"
                    data-testid={`reminder-row-${i}`}
                  >
                    <div className="flex items-center justify-between gap-3">
                      <h4 className="text-sm font-semibold">Reminder {i + 1}</h4>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="size-11"
                        onClick={() => setReminders((rs) => rs.filter((_, idx) => idx !== i))}
                        data-testid={`reminder-remove-${i}`}
                        aria-label={`Remove reminder ${i + 1}`}
                      >
                        <Trash2 className="size-4" />
                      </Button>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
                      <TimingInput
                        value={r.value}
                        unit={r.unit}
                        onValue={(v) => patchReminder(i, { value: v })}
                        onUnit={(u) => patchReminder(i, { unit: u })}
                        suffixLabel="before the appointment"
                        idPrefix={`reminder-${i}`}
                      />
                      <div className="flex items-center gap-3">
                        <ChannelToggles
                          sms={r.sms}
                          email={r.email}
                          onSms={(v) => patchReminder(i, { sms: v })}
                          onEmail={(v) => patchReminder(i, { email: v })}
                          idPrefix={`reminder-${i}`}
                        />
                      </div>
                    </div>
                    <MessageTextarea
                      value={r.text}
                      onChange={(t) => patchReminder(i, { text: t })}
                      placeholder="Reminder: your appointment for {{title}} starts soon. Join here: {{meet_link}}"
                      testid={`reminder-text-${i}`}
                      label={`Reminder ${i + 1} message`}
                    />
                    {!r.sms && !r.email && (
                      <p className="text-sm text-muted-foreground">SMS and email are off for this reminder.</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section aria-label="No-show follow-ups" className="space-y-4 rounded-xl border border-border bg-card p-4 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 className="text-[15px] font-semibold text-foreground">No-show follow-ups</h3>
                <p className="mt-1 text-sm text-muted-foreground">After an appointment is marked as a no-show.</p>
              </div>
              <Button
                variant="outline"
                onClick={() =>
                  setNoShows((ns) => [
                    ...ns,
                    { text: "", sms: true, email: false, value: 60, unit: "min" },
                  ])
                }
                data-testid="noshow-add"
              >
                <Plus className="size-4" /> Add follow-up
              </Button>
            </div>
            {noShows.length === 0 ? (
              <p className="rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
                No follow-ups. Add one to help a contact rebook after a no-show.
              </p>
            ) : (
              <div className="space-y-3">
                {noShows.map((n, i) => (
                  <div
                    key={i}
                    className="space-y-4 border-t border-border pt-4"
                    data-testid={`noshow-row-${i}`}
                  >
                    <div className="flex items-center justify-between gap-3">
                      <h4 className="text-sm font-semibold">Follow-up {i + 1}</h4>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="size-11"
                        onClick={() => setNoShows((ns) => ns.filter((_, idx) => idx !== i))}
                        data-testid={`noshow-remove-${i}`}
                        aria-label={`Remove follow-up ${i + 1}`}
                      >
                        <Trash2 className="size-4" />
                      </Button>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
                      <TimingInput
                        value={n.value}
                        unit={n.unit}
                        onValue={(v) => patchNoShow(i, { value: v })}
                        onUnit={(u) => patchNoShow(i, { unit: u })}
                        suffixLabel="after the no-show"
                        idPrefix={`noshow-${i}`}
                      />
                      <div className="flex items-center gap-3">
                        <ChannelToggles
                          sms={n.sms}
                          email={n.email}
                          onSms={(v) => patchNoShow(i, { sms: v })}
                          onEmail={(v) => patchNoShow(i, { email: v })}
                          idPrefix={`noshow-${i}`}
                        />
                      </div>
                    </div>
                    <MessageTextarea
                      value={n.text}
                      onChange={(t) => patchNoShow(i, { text: t })}
                      placeholder="Sorry we missed you for {{title}}. Reply here and we'll get you rebooked."
                      testid={`noshow-text-${i}`}
                      label={`Follow-up ${i + 1} message`}
                    />
                    {!n.sms && !n.email && (
                      <p className="text-sm text-muted-foreground">SMS and email are off for this follow-up.</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-5">
            <p className="max-w-md text-sm text-muted-foreground">
              Saving updates the managed reminder and no-show automation rules for this workspace.
            </p>
            <Button
              onClick={() => void save()}
              disabled={saving || loadState !== "ready"}
              data-testid="booking-messages-save"
            >
              {saving && <Loader2 className="size-4 animate-spin" />}
              {saving ? "Saving..." : "Save messages"}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
