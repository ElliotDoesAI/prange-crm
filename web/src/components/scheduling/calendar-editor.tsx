"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import {
  schedulingApi,
  CALENDAR_TYPES,
  CALENDAR_TYPE_LABELS,
  RR_STRATEGIES,
  RR_STRATEGY_LABELS,
  type Calendar,
  type CalendarType,
  type RrStrategy,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

export function CalendarEditor({
  open,
  onClose,
  calendar,
  initialType,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  calendar: Calendar | null;

  initialType?: CalendarType | null;
  onSaved: (saved: Calendar) => void;
}) {
  const isNew = calendar === null;

  const typeLocked = isNew && !!initialType;
  const [name, setName] = React.useState("");
  const [slug, setSlug] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [type, setType] = React.useState<CalendarType>("round_robin");
  const [rrStrategy, setRrStrategy] = React.useState<RrStrategy>("availability");
  const [autoConfirm, setAutoConfirm] = React.useState(true);
  const [isActive, setIsActive] = React.useState(true);
  const [saving, setSaving] = React.useState(false);

  React.useEffect(() => {
    if (!open) return;
    setName(calendar?.name ?? "");
    setSlug(calendar?.slug ?? "");
    setDescription(calendar?.description ?? "");
    setType(calendar?.calendar_type ?? initialType ?? "round_robin");
    setRrStrategy(calendar?.rr_strategy ?? "availability");
    setAutoConfirm(calendar?.auto_confirm ?? true);
    setIsActive(calendar?.is_active ?? true);
  }, [open, calendar, initialType]);

  const save = async () => {
    if (!name.trim()) {
      toast.error("Name is required");
      return;
    }
    setSaving(true);
    try {
      let saved: Calendar;
      if (isNew) {
        saved = await schedulingApi.createCalendar({
          name: name.trim(),
          description: description.trim() || null,
          slug: slug.trim() || undefined,
          calendar_type: type,
          rr_strategy: rrStrategy,
          auto_confirm: autoConfirm,
        });
      } else {
        saved = await schedulingApi.updateCalendar(calendar!.id, {
          name: name.trim(),
          description: description.trim() || null,
          calendar_type: type,
          rr_strategy: rrStrategy,
          auto_confirm: autoConfirm,
          is_active: isActive,
        });
      }
      toast.success(isNew ? "Calendar created" : "Calendar saved");
      onSaved(saved);
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save calendar"));
    } finally {
      setSaving(false);
    }
  };

  const isRoundRobin = type === "round_robin";

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title={isNew ? "New calendar" : `Edit ${calendar!.name}`}
      subtitle="Calendar details and booking preferences"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving…" : isNew ? "Create calendar" : "Save changes"}
          </Button>
        </>
      }
    >
      <div className="space-y-8">
        <section aria-label="Calendar details" className="space-y-5">
        <h3 className="text-[15px] font-semibold text-foreground">Calendar details</h3>
        <div className="space-y-2">
          <Label htmlFor="cal-name">Name</Label>
          <Input
            id="cal-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Sales Calendar"
          />
        </div>

        {isNew && (
          <div className="space-y-1.5">
            <Label htmlFor="cal-slug">URL slug</Label>
            <div className="flex">
              <span className="inline-flex items-center rounded-l-lg border border-r-0 border-input bg-muted px-2.5 text-sm text-muted-foreground">
                /book/
              </span>
              <Input
                id="cal-slug"
                value={slug}
                onChange={(e) =>

                  setSlug(e.target.value.replace(/^\/?book\//, "").replace(/^\//, ""))
                }
                placeholder="auto from name"
                className="min-w-0 rounded-l-none"
              />
            </div>
            <p className="break-all text-xs text-muted-foreground">
              Public booking URL: /book/
              <span className="font-medium text-foreground">
                {slug || "<slug>"}
              </span>
              /&lt;event&gt;
            </p>
          </div>
        )}

        <div className="space-y-1.5">
          <Label htmlFor="cal-desc">Description</Label>
          <textarea
            id="cal-desc"
            rows={3}
            className="w-full rounded-lg border border-input bg-card px-3 py-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/50"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Optional"
          />
        </div>

        </section>

        <section aria-label="Booking preferences" className="space-y-5 border-t border-border pt-6">
        <h3 className="text-[15px] font-semibold text-foreground">Booking preferences</h3>
        <div className="space-y-2">
          <Label>Calendar type</Label>
          {typeLocked ? (
            <div className="flex min-h-11 items-center rounded-lg border border-border bg-muted/30 px-3 text-sm font-medium text-foreground">
              {CALENDAR_TYPE_LABELS[type]}
            </div>
          ) : (
            <Select value={type} onValueChange={(v) => setType(v as CalendarType)}>
              <SelectTrigger aria-label="Calendar type">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {CALENDAR_TYPES.map((t) => (
                  <SelectItem key={t} value={t}>
                    {CALENDAR_TYPE_LABELS[t]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
          <p className="text-xs leading-relaxed text-muted-foreground">
            {type === "round_robin" &&
              "Rotates bookings across team members by availability/priority."}
            {type === "collective" &&
              "Intersects all members' availability; the primary member owns the appointment."}
            {type === "class" &&
              "Single host; multiple seats per slot (group booking)."}
            {type === "personal" && "A single member's own calendar."}
            {type === "event" && "Single-host event slots."}
          </p>
        </div>

        {isRoundRobin && (
          <div className="space-y-1.5">
            <Label>Round-robin strategy</Label>
            <Select
              value={rrStrategy}
              onValueChange={(v) => setRrStrategy(v as RrStrategy)}
            >
              <SelectTrigger aria-label="Round-robin strategy">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {RR_STRATEGIES.map((s) => (
                  <SelectItem key={s} value={s}>
                    {RR_STRATEGY_LABELS[s]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}

        <div className="flex items-start justify-between gap-4 rounded-xl border border-border bg-card p-4">
          <div>
            <p className="text-sm font-medium text-foreground">Auto-confirm</p>
            <p className="text-xs text-muted-foreground">
              Confirm new bookings immediately. Turn off to keep them pending.
            </p>
          </div>
          <Switch
            checked={autoConfirm}
            onCheckedChange={setAutoConfirm}
            aria-label="Auto-confirm"
          />
        </div>

        {!isNew && (
          <div className="flex items-start justify-between gap-4 rounded-xl border border-border bg-card p-4">
            <div>
              <p className="text-sm font-medium text-foreground">Active</p>
              <p className="text-xs text-muted-foreground">
                Inactive calendars are hidden from the public booking page.
              </p>
            </div>
            <Switch
              checked={isActive}
              onCheckedChange={setIsActive}
              aria-label="Active"
            />
          </div>
        )}
        </section>
      </div>
    </SlideOverPanel>
  );
}
