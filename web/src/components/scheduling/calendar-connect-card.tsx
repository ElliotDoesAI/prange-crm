"use client";

import * as React from "react";
import {
  CalendarCheck,
  ExternalLink,
  Loader2,
  RefreshCw,
  AlertTriangle,
} from "lucide-react";

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { PillBadge } from "@/components/ui/pill-badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { ApiError } from "@/lib/api";
import {
  calendarConnectApi,
  type CalendarConnectStatus,
} from "@/lib/calendar-connect";
import { hasSyncWarnings, syncWarningText } from "@/lib/scheduling";
import { cn } from "@/lib/utils";

export function CalendarConnectCard() {
  const [status, setStatus] = React.useState<CalendarConnectStatus | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const [saving, setSaving] = React.useState(false);

  const [conflictSel, setConflictSel] = React.useState<Set<string>>(new Set());
  const [writeTarget, setWriteTarget] = React.useState<string>("primary");

  const hydrate = React.useCallback((s: CalendarConnectStatus) => {
    setStatus(s);
    const writable = s.calendars.filter((c) => c.writable).map((c) => c.id);

    const initial = s.conflict_calendar_ids ?? writable;
    setConflictSel(new Set(initial));
    setWriteTarget(s.write_calendar_id || "primary");
  }, []);

  const load = React.useCallback(async () => {
    setLoading(true);
    try {
      hydrate(await calendarConnectApi.getStatus());
    } catch {
      setStatus(null);
    } finally {
      setLoading(false);
    }
  }, [hydrate]);

  React.useEffect(() => {
    void load();
  }, [load]);

  React.useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const result = params.get("calendar");
    if (result === "connected") toast.success("Google Calendar connected");
    else if (result === "error")
      toast.error("Could not connect Google Calendar - please try again");
    if (result) {
      params.delete("calendar");
      const qs = params.toString();
      window.history.replaceState(
        {},
        "",
        window.location.pathname + (qs ? `?${qs}` : "")
      );
    }
  }, []);

  const connect = async () => {
    setBusy(true);
    try {
      const { url } = await calendarConnectApi.getConnectUrl();
      window.location.href = url;
    } catch (err) {
      toast.error(
        err instanceof ApiError && err.status === 503
          ? "Google OAuth isn't configured on the server yet"
          : "Failed to start the Google connect flow"
      );
      setBusy(false);
    }
  };

  const disconnect = async () => {
    if (
      !window.confirm(
        "Disconnect your Google Calendar? Bookings will stop syncing to it."
      )
    )
      return;
    setBusy(true);
    try {
      await calendarConnectApi.disconnect();
      toast.success("Google Calendar disconnected");
      await load();
    } catch {
      toast.error("Failed to disconnect");
    } finally {
      setBusy(false);
    }
  };

  const toggleConflict = (id: string) => {
    setConflictSel((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const saveConfig = async () => {
    if (!status) return;
    setSaving(true);
    try {
      const writableIds = status.calendars.filter((c) => c.writable).map((c) => c.id);
      const selected = Array.from(conflictSel);

      const allWritable =
        writableIds.length > 0 &&
        writableIds.every((id) => conflictSel.has(id)) &&
        selected.every((id) => writableIds.includes(id));
      const next = await calendarConnectApi.saveConfig({
        conflict_calendar_ids: allWritable ? null : selected,
        write_calendar_id: writeTarget || "primary",
      });
      hydrate(next);
      toast.success("Calendar preferences saved");
    } catch (err) {
      toast.error(
        err instanceof ApiError ? err.message : "Failed to save preferences"
      );
    } finally {
      setSaving(false);
    }
  };

  const writableCals = status?.calendars.filter((c) => c.writable) ?? [];

  return (
    <Card className="gap-6 py-5 shadow-none ring-border sm:py-6" data-testid="calendar-connect-card">
      <CardHeader className="gap-2 px-4 sm:px-6">
        <CardTitle className="flex items-center gap-2 text-base font-semibold">
          <CalendarCheck className="size-4 text-muted-foreground" />
          Google Calendar
        </CardTitle>
        <CardDescription>
          Your account in this workspace. Use Google Calendar to check busy times and sync bookings, without sharing your calendar manually.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6 px-4 sm:px-6">
        {loading ? (
          <div role="status" aria-label="Loading your calendar connection" className="space-y-4">
            <Skeleton className="h-20 w-full rounded-lg" />
            <Skeleton className="h-40 w-full rounded-lg" />
          </div>
        ) : status === null ? (
          <div role="alert" className="space-y-4 rounded-lg border border-border bg-secondary/50 p-4">
            <div className="flex items-start gap-3">
              <AlertTriangle className="mt-0.5 size-5 shrink-0 text-amber-700" />
              <div>
                <h3 className="text-sm font-semibold">Connection unavailable</h3>
                <p className="mt-1 text-sm text-muted-foreground">Couldn&apos;t load your calendar connection.</p>
              </div>
            </div>
            <Button variant="outline" onClick={() => void load()}>Retry</Button>
          </div>
        ) : !status.oauth_configured ? (
          <div className="space-y-2 rounded-lg border border-border bg-secondary/50 p-4">
            <h3 className="text-sm font-semibold">Google Calendar setup required</h3>
            <p className="text-sm text-muted-foreground">Google Calendar connect isn&apos;t configured on the server yet.</p>
          </div>
        ) : !status.connected ? (

          <div className="flex flex-col items-start gap-4 rounded-lg border border-dashed border-border p-4 sm:p-5">
            <div className="flex items-center gap-2">
              <PillBadge tone="neutral" dot>
                Not connected
              </PillBadge>
            </div>
            <p className="text-sm text-muted-foreground">
              Connect your Google account. We request calendar access, not Gmail access.
            </p>
            <Button disabled={busy} onClick={() => void connect()}>
              {busy ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <ExternalLink className="size-4" />
              )}
              Connect Google Calendar
            </Button>
          </div>
        ) : (

          <div className="space-y-6">
            <div className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-border bg-secondary/50 p-4">
              <div className="min-w-0 flex-1 basis-48 space-y-1">
                <p className="text-xs font-medium text-muted-foreground">Connected account</p>
                <p className="break-all text-sm font-semibold text-foreground">
                  {status.email || "Google account"}
                </p>
                <p className="text-xs text-muted-foreground">
                  {status.connected_at
                    ? `Connected ${new Date(status.connected_at).toLocaleDateString()}`
                    : "Connected"}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {status.needs_reconnect ? (
                  <PillBadge tone="warning" dot>
                    Reconnect needed
                  </PillBadge>
                ) : (
                  <PillBadge tone="success" dot>
                    Connected
                  </PillBadge>
                )}
              </div>
            </div>

            {status.needs_reconnect && (
              <div role="status" className="flex items-start gap-3 rounded-lg border border-amber-500/25 bg-amber-500/10 p-4 text-sm text-amber-700">
                <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                <div className="space-y-3">
                  <span>
                    Your Google access expired. Reconnect to keep bookings syncing to
                    your calendar.
                  </span>
                  <div>
                    <Button disabled={busy} onClick={() => void connect()}>
                      {busy ? (
                        <Loader2 className="size-3.5 animate-spin" />
                      ) : (
                        <RefreshCw className="size-3.5" />
                      )}
                      Reconnect
                    </Button>
                  </div>
                </div>
              </div>
            )}

            {!status.needs_reconnect && hasSyncWarnings(status.sync_warnings) && (
              <div
                data-testid="calendar-connect-sync-warning"
                role="status"
                className="flex items-start gap-3 rounded-lg border border-amber-500/25 bg-amber-500/10 p-4 text-sm text-amber-700"
              >
                <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                <div className="space-y-2">
                  <span className="font-medium">
                    Connected, but the last Google sync failed:
                  </span>
                  <ul className="list-disc space-y-0.5 pl-4">
                    {Object.entries(status.sync_warnings ?? {}).map(([op, w]) => (
                      <li key={op}>{syncWarningText(op, w.code)}</li>
                    ))}
                  </ul>
                  <p>Your CRM bookings are still saved. Reconnect if this keeps happening.</p>
                </div>
              </div>
            )}

            {!status.needs_reconnect && status.calendars.length > 0 && (
              <div className="space-y-6">
                <fieldset className="min-w-0 space-y-3">
                  <legend className="text-sm font-semibold">Check for conflicts</legend>
                  <p className="text-sm text-muted-foreground">Busy times on selected calendars are checked when finding available slots.</p>
                  <div className="space-y-2">
                    {status.calendars.map((c) => {
                      const on = conflictSel.has(c.id);
                      return (
                        <label
                          key={c.id}
                          className={cn(
                            "flex min-h-14 w-full cursor-pointer items-start gap-3 rounded-lg border p-3 text-sm transition-colors",
                            on ? "border-primary/40 bg-primary/5" : "border-border hover:bg-muted/40"
                          )}
                        >
                          <input
                            type="checkbox"
                            checked={on}
                            onChange={() => toggleConflict(c.id)}
                            className="mt-0.5 size-4 shrink-0 rounded border-input accent-primary focus-visible:outline-ring"
                          />
                          <span className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
                            <span className="min-w-0 break-words">{c.summary}</span>
                            <span className="flex shrink-0 gap-2">
                              {c.primary && <PillBadge tone="neutral" size="sm">Primary</PillBadge>}
                              {!c.writable && <PillBadge tone="neutral" size="sm">Read-only</PillBadge>}
                            </span>
                          </span>
                        </label>
                      );
                    })}
                  </div>
                  {conflictSel.size === 0 && (
                    <p className="text-sm text-amber-700">No Google calendars selected for conflict checks.</p>
                  )}
                </fieldset>

                <div className="space-y-3 border-t border-border pt-6">
                  <h3 id="booking-destination-label" className="text-sm font-semibold">Write bookings to</h3>
                  <p className="text-sm text-muted-foreground">New bookings sync to this calendar.</p>
                  <Select value={writeTarget === "primary" ? writableCals.find((c) => c.primary)?.id ?? writeTarget : writeTarget} onValueChange={setWriteTarget} disabled={writableCals.length === 0}>
                    <SelectTrigger aria-labelledby="booking-destination-label" className="bg-card">
                      {writableCals.length === 0 ? <span>No writable calendars available</span> : <SelectValue />}
                    </SelectTrigger>
                    <SelectContent>
                      {writableCals.map((c) => (
                        <SelectItem key={c.id} value={c.id}>
                          {c.summary}
                          {c.primary ? " (Primary)" : ""}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>

                <div className="flex justify-end border-t border-border pt-5">
                  <Button disabled={saving} onClick={() => void saveConfig()}>
                    {saving && <Loader2 className="size-4 animate-spin" />}
                    Save preferences
                  </Button>
                </div>
              </div>
            )}

            {!status.needs_reconnect && status.calendars.length === 0 && (
              <div className="space-y-3 rounded-lg border border-dashed border-border p-4">
                <h3 className="text-sm font-semibold">No calendars available</h3>
                <p className="text-sm text-muted-foreground">No calendars are available to choose. Reload to check again.</p>
                <Button variant="outline" disabled={busy} onClick={() => void load()}>Reload connection</Button>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
              <p className="max-w-sm text-sm text-muted-foreground">Disconnecting stops bookings syncing to this account.</p>
              <Button variant="outline" disabled={busy} onClick={() => void disconnect()}>Disconnect</Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
