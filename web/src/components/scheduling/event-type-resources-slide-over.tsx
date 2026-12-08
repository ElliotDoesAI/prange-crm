"use client";

import * as React from "react";
import { Boxes } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Skeleton } from "@/components/ui/skeleton";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import {
  schedulingApi,
  type CalendarResource,
  type EventTypeResourceLink,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

export function EventTypeResourcesSlideOver({
  open,
  onClose,
  calendarId,
  eventTypeId,
  eventTypeName,
}: {
  open: boolean;
  onClose: () => void;
  calendarId: string;
  eventTypeId: string;
  eventTypeName: string;
}) {
  const [resources, setResources] = React.useState<CalendarResource[] | null>(
    null
  );

  const [selection, setSelection] = React.useState<
    Record<string, { enabled: boolean; qty: number }>
  >({});
  const [saving, setSaving] = React.useState(false);

  const [loadFailed, setLoadFailed] = React.useState(false);

  const requestRef = React.useRef(0);

  const load = React.useCallback(async () => {
    const gen = ++requestRef.current;
    setLoadFailed(false);
    try {
      const [allResources, links] = await Promise.all([
        schedulingApi.listResources(calendarId),
        schedulingApi.listEventTypeResources(eventTypeId),
      ]);
      if (gen !== requestRef.current) return;
      setResources(allResources);
      const byId = new Map(links.map((l) => [l.calendar_resource_id, l]));
      setSelection(
        Object.fromEntries(
          allResources.map((r) => [
            r.id,
            {
              enabled: byId.has(r.id),
              qty: byId.get(r.id)?.quantity_required ?? 1,
            },
          ])
        )
      );
    } catch (err) {
      if (gen !== requestRef.current) return;
      toast.error(apiMessage(err, "Failed to load resources"));
      setLoadFailed(true);
      setResources(null);
    }
  }, [calendarId, eventTypeId]);

  React.useEffect(() => {
    if (!open) return;
    setResources(null);
    setLoadFailed(false);
    void load();
    return () => {
      requestRef.current++;
    };
  }, [open, load]);

  const save = async () => {

    if (resources === null || loadFailed) return;
    setSaving(true);
    try {
      const links: EventTypeResourceLink[] = Object.entries(selection)
        .filter(([, v]) => v.enabled)
        .map(([id, v]) => ({
          calendar_resource_id: id,
          quantity_required: Math.max(1, v.qty),
        }));
      await schedulingApi.setEventTypeResources(eventTypeId, links);
      toast.success("Required resources saved");
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save required resources"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title="Required resources"
      subtitle={eventTypeName}
      footer={
        <div className="flex items-center justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving || resources === null || loadFailed}>
            {saving ? "Saving…" : "Save resources"}
          </Button>
        </div>
      }
    >
      {resources === null ? (
        loadFailed ? (
          <div
            data-testid="event-resources-load-error"
            className="rounded-xl border border-border bg-card p-6 text-center"
          >
            <p className="text-sm font-semibold text-foreground">
              Couldn&apos;t load required resources
            </p>
            <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">
              The current links didn&apos;t load, so saving now could overwrite
              unseen requirements. Retry before changing anything.
            </p>
            <Button variant="outline" size="sm" className="mt-4" onClick={() => void load()}>
              Retry
            </Button>
          </div>
        ) : (
          <div className="space-y-2">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
          </div>
        )
      ) : resources.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border bg-muted/20 px-5 py-8 text-center">
          <Boxes className="mx-auto mb-2 size-5 text-muted-foreground" />
          <p className="text-sm text-muted-foreground">
            No resources yet. Add rooms or equipment in this calendar&apos;s Resources section first.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {resources.map((r) => {
            const sel = selection[r.id] ?? { enabled: false, qty: 1 };
            return (
              <div
                key={r.id}
                className="space-y-4 rounded-xl border border-border bg-card p-4"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <span className="break-words text-sm font-semibold text-foreground">
                      {r.name}
                    </span>
                    <p className="mt-1 text-sm text-muted-foreground">
                      {r.quantity} available
                    </p>
                  </div>
                  <Switch
                    checked={sel.enabled}
                    onCheckedChange={(v) =>
                      setSelection((s) => ({
                        ...s,
                        [r.id]: { ...sel, enabled: v },
                      }))
                    }
                    aria-label={`Require ${r.name}`}
                  />
                </div>
                {sel.enabled && (
                  <div className="flex items-center justify-between gap-4 border-t border-border pt-4">
                    <label htmlFor={`resource-units-${r.id}`} className="text-sm font-medium">
                      Units per booking
                    </label>
                    <Input
                      id={`resource-units-${r.id}`}
                      type="number"
                      min={1}
                      max={r.quantity}
                      value={sel.qty}
                      onChange={(e) =>
                        setSelection((s) => ({
                          ...s,
                          [r.id]: {
                            ...sel,
                            qty: Math.max(1, parseInt(e.target.value, 10) || 1),
                          },
                        }))
                      }
                      className="w-24 shrink-0"
                    />
                  </div>
                )}
              </div>
            );
          })}
          <p className="text-sm leading-relaxed text-muted-foreground">
            A booking slot needs enough free units of every selected resource for
            the whole appointment.
          </p>
        </div>
      )}
    </SlideOverPanel>
  );
}
