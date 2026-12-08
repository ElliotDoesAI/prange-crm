"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Boxes,
  CalendarClock,
  ChevronLeft,
  Clock,
  Copy,
  ExternalLink,
  Link2,
  Pencil,
  Plus,
  Trash2,
  Users,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { PillBadge } from "@/components/ui/pill-badge";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import {
  schedulingApi,
  CALENDAR_TYPE_LABELS,
  type Calendar,
  type CalendarMember,
  type EventType,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";
import { EventTypeEditor } from "@/components/scheduling/event-type-editor";
import { MembersEditor } from "@/components/scheduling/members-editor";
import { AvailabilitySlideOver } from "@/components/scheduling/availability-slide-over";
import { CalendarSyncSlideOver } from "@/components/scheduling/calendar-sync-slide-over";
import { ResourcesSlideOver } from "@/components/scheduling/resources-slide-over";
import { EventTypeResourcesSlideOver } from "@/components/scheduling/event-type-resources-slide-over";

export function CalendarDetail({
  calendar,
  resourcesEnabled,
  onBack,
  onEdit,
  onDelete,
  fromHref,
}: {
  calendar: Calendar;
  resourcesEnabled: boolean;
  onBack: () => void;
  onEdit: () => void;
  onDelete: () => void;

  fromHref?: string | null;
}) {
  const router = useRouter();
  const [eventTypes, setEventTypes] = React.useState<EventType[] | null>(null);
  const [members, setMembers] = React.useState<CalendarMember[]>([]);

  const [etEditorOpen, setEtEditorOpen] = React.useState(false);
  const [editingEt, setEditingEt] = React.useState<EventType | null>(null);

  const [editorDirty, setEditorDirty] = React.useState(false);

  const [discardOpen, setDiscardOpen] = React.useState(false);
  const pendingExitRef = React.useRef<(() => void) | null>(null);
  const runOrDeferExit = (exit: () => void) => {
    if (!etEditorOpen || !editorDirty) {
      exit();
      return;
    }
    pendingExitRef.current = exit;
    setDiscardOpen(true);
  };
  const confirmDiscardExit = () => {
    const exit = pendingExitRef.current;
    pendingExitRef.current = null;
    if (exit) exit();
  };
  const [membersOpen, setMembersOpen] = React.useState(false);
  const [availOpen, setAvailOpen] = React.useState(false);
  const [syncOpen, setSyncOpen] = React.useState(false);
  const [resourcesOpen, setResourcesOpen] = React.useState(false);

  const [resourceEt, setResourceEt] = React.useState<EventType | null>(null);

  const loadEventTypes = React.useCallback(async () => {
    try {
      setEventTypes(await schedulingApi.listEventTypes(calendar.id));
    } catch {
      setEventTypes([]);
    }
  }, [calendar.id]);

  const loadMembers = React.useCallback(async () => {
    try {
      setMembers(await schedulingApi.listMembers(calendar.id));
    } catch {
      setMembers([]);
    }
  }, [calendar.id]);

  React.useEffect(() => {
    setEventTypes(null);
    void loadEventTypes();
    void loadMembers();
  }, [loadEventTypes, loadMembers]);

  const isClass = calendar.calendar_type === "class";

  const openCreateEt = () => {

    if (etEditorOpen && editingEt === null) return;
    runOrDeferExit(() => {
      setEditingEt(null);
      setEtEditorOpen(true);
    });
  };
  const openEditEt = (et: EventType) => {

    if (etEditorOpen && editingEt?.id === et.id) return;
    runOrDeferExit(() => {
      setEditingEt(et);
      setEtEditorOpen(true);
    });
  };
  const closeEtEditor = () => {
    setEtEditorOpen(false);
    setEditorDirty(false);
  };
  const showEtList = () => {
    runOrDeferExit(closeEtEditor);
  };
  const exitToAllCalendars = () => {
    runOrDeferExit(onBack);
  };

  const exitToFromHref = () => {
    if (!fromHref) return;
    const href = fromHref;
    runOrDeferExit(() => router.push(href));
  };

  const deleteEt = async (et: EventType) => {
    if (!window.confirm(`Delete event type "${et.name}"?`)) return;
    try {
      await schedulingApi.deleteEventType(et.id);
      toast.success("Event type deleted");
      await loadEventTypes();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to delete event type"));
    }
  };

  const copyBookingLink = (et: EventType) => {
    const url = `${window.location.origin}/book/${calendar.slug}/${et.slug}`;
    void navigator.clipboard.writeText(url);
    toast.success("Booking link copied");
  };

  return (
    <>
      {fromHref && (
        <Link
          href={fromHref}
          data-testid="calendar-back-from-settings"
          className="mb-2 inline-flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground"
          onClick={(e) => {

            if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button === 1) return;
            e.preventDefault();
            exitToFromHref();
          }}
        >
          <ChevronLeft className="size-4" /> Back to calendar
        </Link>
      )}
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[240px_minmax(0,1fr)]">
      <aside className="min-w-0 space-y-4 border-b border-border pb-5 lg:border-b-0 lg:border-r lg:pb-0 lg:pr-5">
      <h2 className="text-sm font-semibold">Calendar settings</h2>
      <p className="hidden text-xs text-muted-foreground lg:block">Changes apply to this workspace.</p>
      <button
        type="button"
        onClick={exitToAllCalendars}
        className="inline-flex items-center gap-1 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground"
      >
        <ChevronLeft className="size-4" /> All calendars
      </button>

      <div className="space-y-2">
        <p className="break-words text-sm font-semibold">{calendar.name}</p>
        <p className="text-xs text-muted-foreground">{CALENDAR_TYPE_LABELS[calendar.calendar_type] ?? calendar.calendar_type}{calendar.auto_confirm ? " · Auto-confirm" : ""}</p>
      </div>
      <nav aria-label="Calendar configuration" className="flex gap-2 overflow-x-auto lg:flex-col [&>button]:shrink-0 [&>button]:justify-start">
          <Button variant="secondary" onClick={showEtList}>
            <CalendarClock className="size-4" /> Event types
          </Button>
          <Button variant="ghost" onClick={() => setAvailOpen(true)}>
            <Clock className="size-3.5" /> Availability
          </Button>
          <Button
            variant="ghost"
            onClick={() => setMembersOpen(true)}
          >
            <Users className="size-3.5" /> Members ({members.length})
          </Button>
          <Button
            variant="ghost"
            onClick={() => setSyncOpen(true)}
            title="Connect members' real Google calendars (block busy times + push bookings)"
          >
            <CalendarClock className="size-3.5" /> Calendar sync
          </Button>
          {resourcesEnabled && (
            <Button
              variant="ghost"
              onClick={() => setResourcesOpen(true)}
              title="Rooms, equipment & other finite assets bookings consume"
            >
              <Boxes className="size-3.5" /> Resources
            </Button>
          )}
      <div className="flex shrink-0 items-center gap-2 lg:mt-2 lg:border-t lg:border-border lg:pt-4">
        <Button variant="outline" onClick={onEdit}><Pencil className="size-3.5" /> Edit calendar</Button>
        <Button variant="ghost" size="icon" onClick={onDelete} aria-label="Delete calendar"><Trash2 className="size-4" /></Button>
      </div>
      </nav>
      </aside>

      <div className="min-w-0">
      {!etEditorOpen && <>
        <div className="mb-6 border-b border-border pb-5">
          <h2 className="text-lg font-bold tracking-tight text-foreground">{calendar.name}</h2>
          {calendar.description && <p className="mt-1 text-sm text-muted-foreground">{calendar.description}</p>}
          <p className="mt-3 flex items-center gap-1 break-all text-xs text-muted-foreground"><Link2 className="size-3 shrink-0" /> /book/{calendar.slug}</p>
        </div>

      <div className="overflow-hidden rounded-xl border border-border bg-card">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4">
          <h3 className="text-sm font-semibold text-foreground">Event types</h3>
          <Button size="sm" onClick={openCreateEt}>
            <Plus className="size-4" /> New event type
          </Button>
        </div>

        {eventTypes === null ? (
          <div className="space-y-2 p-4">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
          </div>
        ) : eventTypes.length === 0 ? (
          <EmptyState
            compact
            icon={<Clock className="size-5" />}
            title="No event types"
            description="Add a bookable meeting type (duration, buffers, intake form)."
            action={
              <Button size="sm" onClick={openCreateEt}>
                <Plus className="size-4" /> New event type
              </Button>
            }
          />
        ) : (
          <div className="divide-y divide-border">
            {eventTypes.map((et) => (
              <div
                key={et.id}
                className="flex flex-wrap items-center justify-between gap-4 px-5 py-5"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={() => openEditEt(et)} className="break-words text-left text-sm font-semibold text-foreground hover:text-accent-text">
                      {et.name}
                    </button>
                    {!et.is_active && (
                      <PillBadge tone="neutral" size="sm">
                        Inactive
                      </PillBadge>
                    )}
                  </div>
                  <p className="mt-2 text-xs text-muted-foreground">
                    {et.duration_min} min
                    {(et.pre_buffer_min > 0 || et.post_buffer_min > 0) &&
                      ` · buffers ${et.pre_buffer_min}/${et.post_buffer_min}`}
                    {et.per_slot_cap > 1 && ` · ${et.per_slot_cap} seats`}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => copyBookingLink(et)}
                    aria-label="Copy booking link"
                    title="Copy public booking link"
                  >
                    <Copy className="size-4" />
                  </Button>
                  <a
                    href={`/book/${calendar.slug}/${et.slug}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground hover:bg-muted"
                    aria-label="Open booking page"
                    title="Open public booking page"
                  >
                    <ExternalLink className="size-4" />
                  </a>
                  {resourcesEnabled && (
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => setResourceEt(et)}
                      aria-label="Required resources"
                      title="Required resources (rooms/equipment)"
                    >
                      <Boxes className="size-4" />
                    </Button>
                  )}
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => openEditEt(et)}
                    aria-label="Edit event type"
                  >
                    <Pencil className="size-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => deleteEt(et)}
                    aria-label="Delete event type"
                  >
                    <Trash2 className="size-4" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      </>}
      <EventTypeEditor
        inline
        open={etEditorOpen}
        onClose={closeEtEditor}
        calendarId={calendar.id}
        isClassCalendar={isClass}
        eventType={editingEt}
        onSaved={loadEventTypes}
        onDirtyChange={setEditorDirty}
      />
      </div>
      <MembersEditor
        open={membersOpen}
        onClose={() => setMembersOpen(false)}
        calendarId={calendar.id}
        current={members}
        onSaved={loadMembers}
      />
      <AvailabilitySlideOver
        open={availOpen}
        onClose={() => setAvailOpen(false)}
        calendarId={calendar.id}
      />
      <CalendarSyncSlideOver
        open={syncOpen}
        onClose={() => setSyncOpen(false)}
        calendarId={calendar.id}
      />
      {resourcesEnabled && (
        <>
          <ResourcesSlideOver
            open={resourcesOpen}
            onClose={() => setResourcesOpen(false)}
            calendarId={calendar.id}
          />
          <EventTypeResourcesSlideOver
            open={resourceEt !== null}
            onClose={() => setResourceEt(null)}
            calendarId={calendar.id}
            eventTypeId={resourceEt?.id ?? ""}
            eventTypeName={resourceEt?.name ?? ""}
          />
        </>
      )}
      <ConfirmDialog
        open={discardOpen}
        onOpenChange={(v) => {
          setDiscardOpen(v);
          if (!v) pendingExitRef.current = null;
        }}
        title="Discard unsaved changes?"
        description="Your event-type edits will be lost."
        cancelLabel="Keep editing"
        confirmLabel="Discard changes"
        destructive
        onConfirm={confirmDiscardExit}
      />
      </div>
    </>
  );
}
