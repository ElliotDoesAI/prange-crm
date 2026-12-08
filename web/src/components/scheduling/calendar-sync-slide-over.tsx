"use client";

import * as React from "react";
import { CalendarClock, ExternalLink, RefreshCw, AlertTriangle } from "lucide-react";

import { Button, buttonVariants } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { PillBadge } from "@/components/ui/pill-badge";
import { Skeleton } from "@/components/ui/skeleton";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { apiFetch } from "@/lib/api";
import {
  hasSyncWarnings,
  schedulingApi,
  syncWarningText,
  type CalendarSyncStatus,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

interface StaffMember {
  user_id: string;
  email: string;
  role: string;
}

export function CalendarSyncSlideOver({
  open,
  onClose,
  calendarId,
}: {
  open: boolean;
  onClose: () => void;
  calendarId: string;
}) {
  const [status, setStatus] = React.useState<CalendarSyncStatus | null>(null);
  const [staff, setStaff] = React.useState<StaffMember[]>([]);
  const [busyId, setBusyId] = React.useState<string | null>(null);

  const [loadFailed, setLoadFailed] = React.useState(false);

  const requestRef = React.useRef(0);

  const load = React.useCallback(async () => {
    const gen = ++requestRef.current;
    setLoadFailed(false);
    try {
      const next = await schedulingApi.getSyncStatus(calendarId);
      if (gen !== requestRef.current) return;
      setStatus(next);
    } catch (err) {
      if (gen !== requestRef.current) return;
      toast.error(apiMessage(err, "Failed to load calendar sync status"));
      setLoadFailed(true);
      setStatus(null);
    }
  }, [calendarId]);

  const loadStaff = React.useCallback(async () => {
    const gen = requestRef.current;
    try {
      const next = await apiFetch<StaffMember[]>("/api/v1/staff");
      if (gen !== requestRef.current) return;
      setStaff(next);
    } catch {
      if (gen !== requestRef.current) return;
      setStaff([]);
    }
  }, []);

  React.useEffect(() => {
    if (!open) return;
    setStatus(null);
    setLoadFailed(false);
    void load();
    void loadStaff();
    return () => {
      requestRef.current++;
    };
  }, [open, load, loadStaff]);

  const emailOf = (userId: string) =>
    staff.find((s) => s.user_id === userId)?.email ?? `${userId.slice(0, 8)}…`;

  const toggle = async (memberUserId: string, enabled: boolean) => {

    if (status === null || loadFailed) return;
    setBusyId(memberUserId);
    try {
      const res = await schedulingApi.setMemberSync(calendarId, memberUserId, {
        enabled,
        google_calendar_id: "primary",
      });
      setStatus((prev) =>
        prev
          ? {
              ...prev,
              members: prev.members.map((m) =>
                m.member_user_id === memberUserId
                  ? { ...m, sync_enabled: res.sync_enabled }
                  : m
              ),
            }
          : prev
      );
      if (enabled && res.reconsent_required) {
        toast.success("Sync saved", {
          description:
            "Reconnect the Google calendar to grant read access - it activates once granted.",
        });
      } else {
        toast.success(enabled ? "Calendar sync on" : "Calendar sync off");
      }
    } catch (err) {
      toast.error(apiMessage(err, "Failed to update calendar sync"));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title="Calendar sync"
      subtitle="Google connections for this calendar"
      footer={
        <Button variant="outline" onClick={onClose}>
          Done
        </Button>
      }
    >
      {status === null ? (
        loadFailed ? (
          <div
            data-testid="calendar-sync-load-error"
            className="rounded-xl border border-border bg-card p-6 text-center"
          >
            <p className="text-sm font-semibold text-foreground">
              Couldn&apos;t load calendar sync
            </p>
            <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">
              Connection and warning state didn&apos;t load, so toggles stay
              hidden until the current state is visible. Retry to load.
            </p>
            <Button variant="outline" size="sm" className="mt-4" onClick={() => { void load(); void loadStaff(); }}>
              Retry
            </Button>
          </div>
        ) : (
          <div className="space-y-3">
            <Skeleton className="h-20 w-full" />
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
          </div>
        )
      ) : (
        <div className="space-y-6">

          <section aria-label="Shared fallback calendar" className="space-y-4 rounded-xl border border-border bg-muted/20 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <CalendarClock className="size-4 text-muted-foreground" />
                <h3 className="text-sm font-semibold text-foreground">
                  Shared fallback calendar
                </h3>
              </div>
              {status.connected ? (
                status.freebusy_scope_granted ? (
                  <PillBadge tone="success" dot>
                    Read access granted
                  </PillBadge>
                ) : (
                  <PillBadge tone="warning" dot>
                    Reconnect needed
                  </PillBadge>
                )
              ) : (
                <PillBadge tone="neutral" dot>
                  Not connected
                </PillBadge>
              )}
            </div>

            {status.connected && status.account_email && (
              <p className="break-words text-sm text-muted-foreground">
                Connected as{" "}
                <span className="font-medium text-foreground">
                  {status.account_email}
                </span>
              </p>
            )}

            {status.reconsent_required && (
              <div className="flex items-start gap-3 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-700">
                <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
                <span>
                  Reconnect to grant Google Calendar read access. Shared sync
                  preferences are saved, but cannot check busy times or push bookings
                  until access is granted.
                </span>
              </div>
            )}
            <p className="text-sm leading-relaxed text-muted-foreground">
              Used only for members without a personal connection. Each member can
              connect their own account in Settings / Connect Calendar.
            </p>

            {status.connect_url && (
              <a
                href={status.connect_url}
                className={buttonVariants({
                  variant: "outline",
                  size: "sm",
                  className: "mt-1",
                })}
              >
                {status.connected ? (
                  <>
                    <RefreshCw className="size-3.5" /> Reconnect Google
                  </>
                ) : (
                  <>
                    <ExternalLink className="size-3.5" /> Connect Google
                  </>
                )}
              </a>
            )}
          </section>

          {status.members.some((m) => hasSyncWarnings(m.sync_warnings)) && (
            <div
              data-testid="calendar-sync-warnings"
              className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-700"
            >
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
              <div className="space-y-1">
                <span className="font-medium">
                  The last Google sync failed for:
                </span>
                <ul className="list-disc space-y-0.5 pl-4">
                  {status.members
                    .filter((m) => hasSyncWarnings(m.sync_warnings))
                    .flatMap((m) =>
                      Object.entries(m.sync_warnings ?? {}).map(([op, w]) => (
                        <li key={`${m.member_user_id}:${op}`}>
                          {emailOf(m.member_user_id)} - {syncWarningText(op, w.code)}
                        </li>
                      ))
                    )}
                </ul>
                <span>
                  CRM bookings are still saved. The warning clears on the next
                  successful sync.
                </span>
              </div>
            </div>
          )}

          <section aria-label="Member connections" className="space-y-3">
            <div>
              <h3 className="text-sm font-semibold">Member connections</h3>
              <p className="mt-1 text-sm text-muted-foreground">Check busy times and sync bookings to Google.</p>
            </div>
            {status.members.length === 0 ? (
              <p className="rounded-xl border border-dashed border-border px-4 py-6 text-center text-sm text-muted-foreground">
                Add calendar members before setting up sync.
              </p>
            ) : (
              status.members.map((m) => {
                const selfConnected = Boolean(m.connected_email);
                return (
                  <div
                    key={m.member_user_id}
                    className="space-y-3 rounded-xl border border-border bg-card p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <span className="min-w-0 break-all text-sm font-semibold text-foreground">
                        {emailOf(m.member_user_id)}
                      </span>
                      {selfConnected ? (
                        <PillBadge tone="success" dot>
                          Connected
                        </PillBadge>
                      ) : (
                        <Switch
                          checked={m.sync_enabled}
                          disabled={busyId === m.member_user_id}
                          onCheckedChange={(v) => toggle(m.member_user_id, v)}
                          aria-label={`Shared-calendar sync for ${emailOf(m.member_user_id)}`}
                        />
                      )}
                    </div>
                    {selfConnected ? (
                      <p className="break-words text-sm text-muted-foreground">
                        Personal calendar: {" "}
                        <span className="font-medium text-foreground">
                          {m.connected_email}
                        </span>
                      </p>
                    ) : (
                      <p className="text-sm text-muted-foreground">
                        No personal connection. Shared-calendar sync is {m.sync_enabled ? "on" : "off"}.
                      </p>
                    )}
                  </div>
                );
              })
            )}
            <p className="text-xs leading-relaxed text-muted-foreground">
              A connection confirms access, not a successful sync. Saved Google
              failures are shown above; CRM bookings remain saved.
            </p>
          </section>
        </div>
      )}
    </SlideOverPanel>
  );
}
