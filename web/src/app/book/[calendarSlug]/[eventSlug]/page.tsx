"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import {
  Clock,
  Calendar as CalendarIcon,
  ChevronLeft,
  Check,
  MapPin,
  Globe,
  Loader2,
} from "lucide-react";

import { SlotPicker } from "@/components/scheduling/slot-picker";
import {
  publicSchedulingApi,
  ymd,
  browserTimezone,
  locationLabel,
  type PublicEventInfo,
  type Slot,
  type FormField,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

type Step = "loading" | "error" | "pick" | "form" | "done";

function startOfMonth(d: Date): Date {
  return new Date(d.getFullYear(), d.getMonth(), 1);
}

function fullDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function tzLabel(tz: string, ref?: string | Date): string {
  try {

    const at = ref ? new Date(ref) : new Date();
    if (Number.isNaN(at.getTime())) return tz;
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: tz,
      timeZoneName: "shortOffset",
    }).formatToParts(at);
    const off = parts.find((p) => p.type === "timeZoneName")?.value ?? "";
    const abbr =
      new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "short" })
        .formatToParts(at)
        .find((p) => p.type === "timeZoneName")?.value ?? "";
    return `${off.replace("GMT", "GMT")} ${tz}${abbr ? ` (${abbr})` : ""}`;
  } catch {
    return tz;
  }
}

export default function PublicBookingPage() {
  const params = useParams<{ calendarSlug: string; eventSlug: string }>();
  const calendarSlug = params.calendarSlug;
  const eventSlug = params.eventSlug;
  const tz = browserTimezone();

  const [step, setStep] = React.useState<Step>("loading");
  const [info, setInfo] = React.useState<PublicEventInfo | null>(null);
  const [errorMsg, setErrorMsg] = React.useState("");

  const [month, setMonth] = React.useState<Date>(() => startOfMonth(new Date()));
  const [monthSlots, setMonthSlots] = React.useState<Slot[] | null>(null);
  const [slotsLoading, setSlotsLoading] = React.useState(false);
  const [slotsError, setSlotsError] = React.useState<string | null>(null);
  const [selectedSlot, setSelectedSlot] = React.useState<Slot | null>(null);

  const slotsRequestId = React.useRef(0);

  React.useEffect(() => {
    let active = true;
    setInfo(null);
    setErrorMsg("");
    setStep("loading");
    setSelectedSlot(null);
    setMonth(startOfMonth(new Date()));
    setMonthSlots(null);
    setSlotsError(null);
    setSlotsLoading(false);
    slotsRequestId.current += 1;
    publicSchedulingApi
      .eventInfo(calendarSlug, eventSlug)
      .then((data) => {
        if (!active) return;
        setInfo(data);
        setStep("pick");
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(apiMessage(err, "This booking link is unavailable."));
        setStep("error");
      });
    return () => {
      active = false;
    };
  }, [calendarSlug, eventSlug]);

  const loadSlots = React.useCallback(() => {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const from = month > today ? month : today;
    const to = new Date(month.getFullYear(), month.getMonth() + 1, 0);
    if (to < from) return;
    const requestId = ++slotsRequestId.current;

    setMonthSlots(null);
    setSlotsError(null);
    setSlotsLoading(true);
    publicSchedulingApi
      .slots(calendarSlug, eventSlug, ymd(from), ymd(to))
      .then((slots) => {
        if (slotsRequestId.current !== requestId) return;
        setMonthSlots(slots);
      })
      .catch((err) => {
        if (slotsRequestId.current !== requestId) return;
        setSlotsError(
          apiMessage(err, "Times could not load. Check your connection and try again.")
        );
      })
      .finally(() => {
        if (slotsRequestId.current !== requestId) return;
        setSlotsLoading(false);
      });
  }, [month, calendarSlug, eventSlug]);

  React.useEffect(() => {
    if (step !== "pick") return;
    loadSlots();

    return () => {
      slotsRequestId.current += 1;
    };
  }, [step, loadSlots]);

  const retrySlots = React.useCallback(() => {
    loadSlots();
  }, [loadSlots]);

  if (step === "loading") {
    return (
      <Centered>
        <Loader2 className="size-6 animate-spin text-muted-foreground" />
      </Centered>
    );
  }

  if (step === "error" || !info) {
    return (
      <Centered>
        <div className="text-center">
          <p className="text-lg font-semibold text-foreground">Unavailable</p>
          <p className="mt-1 text-sm text-muted-foreground">{errorMsg}</p>
        </div>
      </Centered>
    );
  }

  const et = info.event_type;
  const cal = info.calendar;
  const loc = et.location_config;
  const initial = (cal.name || et.name || "?").trim().charAt(0).toUpperCase();

  return (
    <>

      <div data-owner-brand-slot="pending" aria-hidden="true" />
    <div className="overflow-hidden rounded-2xl bg-card shadow-sm ring-1 ring-border">
      <div className="grid grid-cols-1 md:grid-cols-[300px_1fr]">

        <aside data-ui-surface="dark" className="border-b border-border bg-background p-6 text-foreground md:border-b-0 md:border-r">
          <div aria-hidden="true" className="flex size-16 items-center justify-center rounded-full bg-primary text-2xl font-bold text-primary-foreground">
            {initial}
          </div>
          <h1 className="mt-4 text-xl font-bold text-foreground">{et.name}</h1>
          <div className="mt-3 space-y-2 text-sm text-muted-foreground">
            <div className="flex items-center gap-2">
              <Clock className="size-4" /> {et.duration_min} min
            </div>
            {selectedSlot && (
              <div className="flex items-center gap-2">
                <CalendarIcon className="size-4" /> {fullDate(selectedSlot.start)}
              </div>
            )}
            {loc && (
              <div className="flex items-center gap-2">
                <MapPin className="size-4" />
                {locationLabel(loc)}
              </div>
            )}
          </div>
          {et.description && (
            <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
              {et.description}
            </p>
          )}
        </aside>

        <div className="p-3 sm:p-6">
          {step === "pick" && (
            <PickStep
              tz={tz}
              month={month}
              onMonthChange={setMonth}
              monthSlots={monthSlots}
              slotsLoading={slotsLoading}
              slotsError={slotsError}
              onRetrySlots={retrySlots}
              onSelectSlot={(s) => {
                setSelectedSlot(s);
                setStep("form");
              }}
            />
          )}

          {step === "form" && selectedSlot && (
            <BookingForm
              tz={tz}
              slot={selectedSlot}
              consentText={info.sms_consent_text}
              formFields={et.form_fields ?? []}
              onBack={() => setStep("pick")}
              calendarSlug={calendarSlug}
              eventSlug={eventSlug}
              onBooked={() => setStep("done")}
            />
          )}

          {step === "done" && selectedSlot && (
            <Confirmation
              tz={tz}
              slot={selectedSlot}
              eventName={et.name}
              calendarName={info.calendar.name}
            />
          )}
        </div>
      </div>
    </div>
    </>
  );
}

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-1 items-center justify-center">{children}</div>
  );
}

function PickStep({
  tz,
  month,
  onMonthChange,
  monthSlots,
  slotsLoading,
  slotsError,
  onRetrySlots,
  onSelectSlot,
}: {
  tz: string;
  month: Date;
  onMonthChange: (d: Date) => void;
  monthSlots: Slot[] | null;
  slotsLoading: boolean;
  slotsError: string | null;
  onRetrySlots: () => void;
  onSelectSlot: (s: Slot) => void;
}) {
  const [selected, setSelected] = React.useState<Slot | null>(null);

  const tzRef = selected?.start ?? monthSlots?.[0]?.start;

  return (
    <div>
      <h2 className="mb-4 text-lg font-semibold text-foreground">
        Select Date &amp; Time
      </h2>

      {slotsError && (
        <div role="alert" className="mb-4 rounded-lg border border-destructive/40 bg-card px-4 py-3">
          <p className="text-sm font-medium text-foreground">Times could not load.</p>
          <p className="mt-0.5 text-sm text-muted-foreground">{slotsError}</p>
          <button
            type="button"
            onClick={onRetrySlots}
            className="mt-2 inline-flex min-h-[44px] items-center rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            Retry
          </button>
        </div>
      )}
      <SlotPicker
        variant="public"
        slots={monthSlots}
        selected={selected?.start ?? ""}
        onSelect={(s) => {
          setSelected(s);
          onSelectSlot(s);
        }}
        month={month}
        onMonthChange={onMonthChange}
        monthLoading={slotsLoading}
      />

      <div className="mt-5 max-w-xs">
        <p className="mb-1 text-sm font-medium text-foreground">Time zone</p>
        <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-sm text-foreground">
          <Globe className="size-4 shrink-0 text-muted-foreground" />
          <span className="truncate">{tzLabel(tz, tzRef)}</span>
        </div>
      </div>
    </div>
  );
}

function BookingForm({
  tz,
  slot,
  consentText,
  formFields,
  onBack,
  calendarSlug,
  eventSlug,
  onBooked,
}: {
  tz: string;
  slot: Slot;
  consentText: string;
  formFields: FormField[];
  onBack: () => void;
  calendarSlug: string;
  eventSlug: string;
  onBooked: (result: {
    reschedule_token: string | null;
    cancel_token: string | null;
  }) => void;
}) {
  const [firstName, setFirstName] = React.useState("");
  const [lastName, setLastName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [smsConsent, setSmsConsent] = React.useState(false);
  const [phone, setPhone] = React.useState("");
  const [notes, setNotes] = React.useState("");
  const [formData, setFormData] = React.useState<Record<string, string>>({});
  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    const name = `${firstName.trim()} ${lastName.trim()}`.trim();
    if (!name) {
      setError("Please enter your name.");
      return;
    }
    if (!email.trim() && !phone.trim()) {
      setError("Please provide an email or phone number.");
      return;
    }
    for (const f of formFields) {
      if (f.required && !formData[f.key]?.trim()) {
        setError(`Please answer: ${f.label || f.key}`);
        return;
      }
    }
    setSubmitting(true);
    try {
      const allData = {
        ...formData,
        ...(notes.trim() ? { "Additional Information": notes.trim() } : {}),
      };
      const res = await publicSchedulingApi.book(calendarSlug, eventSlug, {
        event_type_slug: eventSlug,
        start: slot.start,
        name,
        email: email.trim() || undefined,
        phone: phone.trim() || undefined,
        sms_consent: Boolean(phone.trim() && smsConsent),
        sms_consent_text: phone.trim() && smsConsent ? consentText : undefined,
        timezone: tz,
        form_data: Object.keys(allData).length ? allData : undefined,
      });
      onBooked(res);
    } catch (err) {
      setError(apiMessage(err, "Could not complete booking. Please try again."));
      setSubmitting(false);
    }
  };

  const labelCls = "mb-1 block text-sm font-medium text-foreground";
  const inputCls =
    "w-full min-h-[44px] rounded-lg border border-border bg-card px-3 py-2 text-base text-foreground outline-none focus-visible:ring-2 focus:border-primary focus:ring-2 focus:ring-primary/20 sm:text-sm";

  return (
    <form onSubmit={submit}>
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-lg font-semibold text-foreground">Enter Details</h2>
        <button
          type="button"
          onClick={onBack}
          className="flex min-h-[44px] items-center gap-1 rounded text-sm text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          <ChevronLeft className="size-4" /> Back
        </button>
      </div>

      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="bk-first-name" className={labelCls}>First Name *</label>
            <input
              id="bk-first-name"
              className={inputCls}
              value={firstName}
              onChange={(e) => setFirstName(e.target.value)}
              required
              autoComplete="given-name"
            />
          </div>
          <div>
            <label htmlFor="bk-last-name" className={labelCls}>Last Name <span className="font-normal text-muted-foreground">(optional)</span></label>
            <input
              id="bk-last-name"
              className={inputCls}
              value={lastName}
              onChange={(e) => setLastName(e.target.value)}
              autoComplete="family-name"
            />
          </div>
        </div>

        <fieldset aria-describedby="bk-contact-help">
          <legend className="text-sm font-medium text-foreground">How do we reach you?</legend>
          <p id="bk-contact-help" className="mt-0.5 text-xs text-muted-foreground">
            Enter an email address or phone number for your booking.
          </p>
          <div className="mt-2 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="bk-phone" className={labelCls}>Phone</label>
              <input
                id="bk-phone"
                type="tel"
                className={inputCls}
                value={phone}
                onChange={(e) => { setPhone(e.target.value); setSmsConsent(false); }}
                placeholder="Phone number"
                autoComplete="tel"
              />
            </div>
            <div>
              <label htmlFor="bk-email" className={labelCls}>Email</label>
              <input
                id="bk-email"
                type="email"
                className={inputCls}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
              />
            </div>
          </div>
          <label className="mt-3 flex items-start gap-2 text-sm">
            <input type="checkbox" checked={smsConsent} disabled={!phone.trim()}
              onChange={(e) => setSmsConsent(e.target.checked)} />
            {consentText}
          </label>
        </fieldset>

        <div>
          <label htmlFor="bk-notes" className={labelCls}>Additional Information</label>
          <textarea
            id="bk-notes"
            className={inputCls}
            rows={3}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Is there anything you would like us to know before your appointment?"
          />
        </div>

        {formFields.map((f) => (
          <div key={f.key}>
            <label htmlFor={`bk-field-${f.key}`} className={labelCls}>
              {f.label || f.key}
              {f.required && " *"}
            </label>
            {f.type === "textarea" ? (
              <textarea
                id={`bk-field-${f.key}`}
                className={inputCls}
                rows={3}
                value={formData[f.key] ?? ""}
                required={f.required || undefined}
                aria-required={f.required || undefined}
                onChange={(e) =>
                  setFormData((d) => ({ ...d, [f.key]: e.target.value }))
                }
              />
            ) : f.type === "select" ? (
              <select
                id={`bk-field-${f.key}`}
                className={inputCls}
                value={formData[f.key] ?? ""}
                required={f.required || undefined}
                aria-required={f.required || undefined}
                onChange={(e) =>
                  setFormData((d) => ({ ...d, [f.key]: e.target.value }))
                }
              >
                <option value="">Select…</option>
                {(f.options ?? []).map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            ) : (
              <input
                id={`bk-field-${f.key}`}
                type={
                  f.type === "email"
                    ? "email"
                    : f.type === "phone"
                      ? "tel"
                      : f.type === "number"
                        ? "number"
                        : "text"
                }
                className={inputCls}
                value={formData[f.key] ?? ""}
                required={f.required || undefined}
                aria-required={f.required || undefined}
                onChange={(e) =>
                  setFormData((d) => ({ ...d, [f.key]: e.target.value }))
                }
              />
            )}
          </div>
        ))}

        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

        <div className="flex justify-end pt-2">
          <button
            type="submit"
            disabled={submitting}
            className="flex min-h-[44px] items-center justify-center gap-2 rounded-lg bg-primary px-6 py-2.5 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-60"
          >
            {submitting && <Loader2 className="size-4 animate-spin" />}
            {submitting ? "Booking…" : "Continue"}
          </button>
        </div>
      </div>
    </form>
  );
}

function Confirmation({
  tz,
  slot,
  eventName,
  calendarName,
}: {
  tz: string;
  slot: Slot;
  eventName: string;
  calendarName: string;
}) {
  return (
    <div className="py-10 text-center">
      <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-green-100">
        <Check className="size-6 text-green-600" />
      </div>
      <h2 className="mt-4 text-lg font-bold text-foreground">
        You&apos;re booked!
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        {eventName} with {calendarName}
      </p>
      <div className="mx-auto mt-4 max-w-xs rounded-lg bg-muted px-4 py-3 text-sm text-foreground">
        {new Date(slot.start).toLocaleDateString("en-US", {
          weekday: "long",
          month: "long",
          day: "numeric",
        })}
        <br />
        {new Date(slot.start).toLocaleTimeString("en-US", {
          hour: "numeric",
          minute: "2-digit",
        })}{" "}
        <span className="text-muted-foreground">({tz})</span>
      </div>
      <p className="mt-4 text-xs text-muted-foreground">
        A confirmation with reschedule and cancel links has been sent to you.
      </p>
    </div>
  );
}
