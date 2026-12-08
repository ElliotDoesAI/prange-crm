"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { Check, Loader2, CalendarClock, X } from "lucide-react";

import {
  publicSchedulingApi,
  browserTimezone,
  type PublicManageInfo,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

type Step = "loading" | "ready" | "rescheduled" | "cancelled" | "error";

export default function ManageBookingPage() {
  const params = useParams<{ token: string }>();
  const token = params.token;
  const tz = browserTimezone();

  const [step, setStep] = React.useState<Step>("loading");
  const [info, setInfo] = React.useState<PublicManageInfo | null>(null);
  const [errorMsg, setErrorMsg] = React.useState("");

  const [newStart, setNewStart] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [actionError, setActionError] = React.useState("");

  const [confirmCancel, setConfirmCancel] = React.useState(false);
  const [retryNonce, setRetryNonce] = React.useState(0);

  React.useEffect(() => {
    let active = true;
    setStep("loading");
    setInfo(null);
    setErrorMsg("");
    setActionError("");
    setConfirmCancel(false);
    publicSchedulingApi
      .manageInfo(token)
      .then((data) => {
        if (!active) return;
        setInfo(data);
        const d = new Date(data.start);
        const pad = (n: number) => String(n).padStart(2, "0");
        setNewStart(
          `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
        );
        setStep("ready");
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(apiMessage(err, "This link is invalid or has expired."));
        setStep("error");
      });
    return () => {
      active = false;
    };
  }, [token, retryNonce]);

  const reschedule = async () => {
    if (!newStart) return;
    setActionError("");
    setBusy(true);
    try {
      const iso = new Date(newStart).toISOString();
      await publicSchedulingApi.rescheduleByToken(token, iso);
      setStep("rescheduled");
    } catch (err) {
      setActionError(
        apiMessage(err, "That time is no longer available. Please pick another.")
      );
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    setActionError("");
    setBusy(true);
    try {
      await publicSchedulingApi.cancelByToken(token);
      setStep("cancelled");
    } catch (err) {
      setActionError(apiMessage(err, "Could not cancel. Please try again."));
    } finally {
      setBusy(false);
    }
  };

  const card = (children: React.ReactNode) => (
    <div className="overflow-hidden rounded-2xl bg-card p-6 shadow-sm ring-1 ring-border">
      {children}
    </div>
  );

  if (step === "loading") {
    return card(
      <div className="flex items-center justify-center py-8">
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-6 animate-spin" aria-hidden="true" />
          Loading your appointment…
        </p>
      </div>
    );
  }

  if (step === "error" || !info) {
    return card(
      <div role="alert" className="py-6 text-center">
        <p className="text-lg font-semibold text-foreground">Link unavailable</p>
        <p className="mt-1 text-sm text-muted-foreground">{errorMsg}</p>
        <button
          type="button"
          onClick={() => setRetryNonce((n) => n + 1)}
          className="mt-4 inline-flex min-h-[44px] items-center rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          Retry
        </button>
      </div>
    );
  }

  if (step === "cancelled") {
    return card(
      <div className="py-6 text-center">
        <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-muted">
          <X className="size-6 text-muted-foreground" aria-hidden="true" />
        </div>
        <h2 className="mt-4 text-lg font-bold text-foreground">
          Appointment cancelled
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Your appointment has been cancelled.
        </p>
      </div>
    );
  }

  if (step === "rescheduled") {
    return card(
      <div className="py-6 text-center">
        <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-green-100">
          <Check className="size-6 text-green-600" aria-hidden="true" />
        </div>
        <h2 className="mt-4 text-lg font-bold text-foreground">Rescheduled!</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          A new confirmation has been sent to you.
        </p>
      </div>
    );
  }

  return card(
    <>
      <div className="flex items-center gap-3 border-b border-border pb-4">
        <span aria-hidden="true" className="flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary">
          <CalendarClock className="size-5" />
        </span>
        <div className="min-w-0">
          <h1 className="text-base font-bold text-foreground">{info.title}</h1>
          <p className="text-sm text-muted-foreground">
            {new Date(info.start).toLocaleString("en-US", {
              weekday: "long",
              month: "long",
              day: "numeric",
              hour: "numeric",
              minute: "2-digit",
            })}{" "}
            ({tz})
          </p>
        </div>
      </div>

      {info.status === "cancelled" ? (
        <p role="status" className="py-6 text-center text-sm text-muted-foreground">
          This appointment is already cancelled.
        </p>
      ) : (
        <div className="space-y-5 pt-5">
          {info.can_reschedule && (
            <div className="space-y-2 rounded-xl border border-border bg-card p-4">
              <label htmlFor="manage-new-start" className="block text-sm font-medium text-foreground">
                Reschedule to
              </label>
              <input
                id="manage-new-start"
                type="datetime-local"
                value={newStart}
                onChange={(e) => setNewStart(e.target.value)}
                className="w-full min-h-[44px] rounded-lg border border-border bg-card px-3 py-2 text-base text-foreground outline-none focus:border-primary focus-visible:ring-2 focus:ring-2 focus:ring-primary/20 sm:text-sm"
              />
              <p className="text-xs text-muted-foreground">
                Pick a new date and time. The new time is re-checked against availability before it saves.
              </p>
              <button
                type="button"
                onClick={reschedule}
                disabled={busy || !newStart}
                className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg bg-primary py-2.5 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-60"
              >
                {busy && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
                Reschedule
              </button>
            </div>
          )}

          {info.can_cancel && (
            <div className={info.can_reschedule ? "border-t border-border pt-5" : ""}>
              {!confirmCancel ? (
                <button
                  type="button"
                  onClick={() => setConfirmCancel(true)}
                  disabled={busy}
                  className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg border border-destructive/30 py-2.5 text-sm font-semibold text-destructive transition-colors hover:bg-destructive/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-60"
                >
                  Cancel appointment
                </button>
              ) : (
                <div role="alertdialog" aria-label="Confirm cancellation" className="space-y-3 rounded-xl border border-destructive/40 bg-card p-4">
                  <div>
                    <p className="text-sm font-semibold text-foreground">Cancel this appointment?</p>
                    <p className="mt-0.5 text-sm text-muted-foreground">This cannot be undone. You can reschedule instead if another time works.</p>
                  </div>
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <button
                      type="button"
                      onClick={() => setConfirmCancel(false)}
                      disabled={busy}
                      className="flex min-h-[44px] flex-1 items-center justify-center rounded-lg border border-border px-4 py-2 text-sm font-semibold text-foreground transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-60"
                    >
                      Keep appointment
                    </button>
                    <button
                      type="button"
                      onClick={cancel}
                      disabled={busy}
                      className="flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-lg bg-destructive px-4 py-2 text-sm font-semibold text-destructive-foreground transition-colors hover:bg-destructive/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-60"
                    >
                      {busy && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
                      Yes, cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {actionError && (
            <p role="alert" className="rounded-lg border border-destructive/40 bg-card px-4 py-3 text-sm text-destructive">{actionError}</p>
          )}
        </div>
      )}
    </>
  );
}
