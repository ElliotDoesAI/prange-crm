"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { schedulingApi, browserTimezone } from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";
import {
  AvailabilityEditor,
  type AvailabilityEditorValue,
} from "@/components/scheduling/availability-editor";

export function AvailabilitySlideOver({
  open,
  onClose,
  calendarId,
}: {
  open: boolean;
  onClose: () => void;
  calendarId: string;
}) {
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);

  const [loadFailed, setLoadFailed] = React.useState(false);
  const [value, setValue] = React.useState<AvailabilityEditorValue>({
    timezone: browserTimezone(),
    weekly: [],
    overrides: [],
  });

  const requestRef = React.useRef(0);

  const load = React.useCallback(async () => {
    const gen = ++requestRef.current;
    setLoading(true);
    setLoadFailed(false);
    try {
      const items = await schedulingApi.getAvailability(calendarId);
      if (gen !== requestRef.current) return;

      const def = items.find((s) => s.member_user_id === null) ?? items[0];
      if (def) {
        setValue({
          timezone: def.timezone,
          weekly: def.weekly ?? [],
          overrides: def.overrides ?? [],
        });
      } else {
        setValue({
          timezone: browserTimezone(),
          weekly: [],
          overrides: [],
        });
      }
    } catch (err) {
      if (gen !== requestRef.current) return;
      toast.error(apiMessage(err, "Failed to load availability"));
      setLoadFailed(true);
    } finally {
      if (gen === requestRef.current) setLoading(false);
    }
  }, [calendarId]);

  React.useEffect(() => {
    if (!open) return;
    void load();
    return () => {

      requestRef.current++;
    };
  }, [open, load]);

  const save = async () => {

    if (loading || loadFailed) return;
    setSaving(true);
    try {
      await schedulingApi.setAvailability(calendarId, {
        member_user_id: null,
        timezone: value.timezone,
        weekly: value.weekly,
        overrides: value.overrides,
      });
      toast.success("Availability saved");
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save availability"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      className="sm:max-w-2xl"
      title="Availability"
      subtitle="Default booking hours for this calendar"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving || loading || loadFailed}>
            {saving ? "Saving…" : "Save availability"}
          </Button>
        </>
      }
    >
      {loading ? (
        <div className="space-y-3">
          <Skeleton className="h-8 w-48" />
          {[...Array(7)].map((_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      ) : loadFailed ? (
        <div
          data-testid="availability-load-error"
          className="rounded-xl border border-border bg-card p-6 text-center"
        >
          <p className="text-sm font-semibold text-foreground">
            Couldn&apos;t load availability
          </p>
          <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">
            The current schedule didn&apos;t load, so there is nothing to edit
            yet. Retry before making changes.
          </p>
          <Button variant="outline" size="sm" className="mt-4" onClick={() => void load()}>
            Retry
          </Button>
        </div>
      ) : (
        <AvailabilityEditor value={value} onChange={setValue} />
      )}
    </SlideOverPanel>
  );
}
