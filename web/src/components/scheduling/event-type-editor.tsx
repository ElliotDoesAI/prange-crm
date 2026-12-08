"use client";

import * as React from "react";
import { Plus, Trash2, GripVertical } from "lucide-react";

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
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { toast } from "@/components/ui/sonner";
import {
  schedulingApi,
  LOCATION_KINDS,
  LOCATION_KIND_LABELS,
  FORM_FIELD_TYPES,
  normalizeLocationType,
  type EventType,
  type FormField,
  type LocationKind,
  type LocationConfig,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

const LOCATION_NEEDS_VALUE: Record<string, { label: string; placeholder: string }> = {
  custom: { label: "Meeting link / instructions", placeholder: "https://… or details" },
  in_person: { label: "Address", placeholder: "123 Main St, City" },
  phone: { label: "Phone number", placeholder: "+1…" },
};

interface Draft {
  name: string;
  slug: string;
  description: string;
  duration_min: number;
  slot_interval_min: number;
  pre_buffer_min: number;
  post_buffer_min: number;
  min_notice_min: number;
  booking_range_days: number;
  per_slot_cap: number;
  per_day_cap: number | null;
  location_kind: LocationKind;
  location_value: string;
  form_fields: FormField[];
  allow_reschedule: boolean;
  allow_cancel: boolean;
  is_active: boolean;
}

function toDraft(et: EventType | null): Draft {
  const loc = (et?.location_config ?? null) as LocationConfig | null;
  return {
    name: et?.name ?? "",
    slug: et?.slug ?? "",
    description: et?.description ?? "",
    duration_min: et?.duration_min ?? 30,
    slot_interval_min: et?.slot_interval_min ?? 30,
    pre_buffer_min: et?.pre_buffer_min ?? 0,
    post_buffer_min: et?.post_buffer_min ?? 0,
    min_notice_min: et?.min_notice_min ?? 0,
    booking_range_days: et?.booking_range_days ?? 30,
    per_slot_cap: et?.per_slot_cap ?? 1,
    per_day_cap: et?.per_day_cap ?? null,
    location_kind: normalizeLocationType(loc),
    location_value: loc?.location ?? "",
    form_fields: et?.form_fields ?? [],
    allow_reschedule: et?.allow_reschedule ?? true,
    allow_cancel: et?.allow_cancel ?? true,
    is_active: et?.is_active ?? true,
  };
}

function NumberField({
  label,
  value,
  onChange,
  min = 0,
  hint,
  suffix,
  nullable,
}: {
  label: string;
  value: number | null;
  onChange: (v: number | null) => void;
  min?: number;
  hint?: string;
  suffix?: string;
  nullable?: boolean;
}) {
  const id = React.useId();
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-2">
        <Input
          id={id}
          type="number"
          min={min}
          value={value ?? ""}
          placeholder={nullable ? "No limit" : undefined}
          onChange={(e) => {
            const raw = e.target.value;
            if (raw === "") {
              onChange(nullable ? null : 0);
            } else {
              onChange(Math.max(min, parseInt(raw, 10) || 0));
            }
          }}
          className="min-w-0 flex-1 bg-card"
        />
        {suffix && (
          <span className="text-xs text-muted-foreground">{suffix}</span>
        )}
      </div>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function EventTypeEditor({
  open,
  onClose,
  calendarId,
  isClassCalendar,
  eventType,
  onSaved,
  inline = false,
  onDirtyChange,
}: {
  inline?: boolean;
  open: boolean;
  onClose: () => void;
  calendarId: string;
  isClassCalendar: boolean;
  eventType: EventType | null;
  onSaved: () => void;

  onDirtyChange?: (dirty: boolean) => void;
}) {
  const isNew = eventType === null;
  const [draft, setDraft] = React.useState<Draft>(() => toDraft(eventType));
  const [saving, setSaving] = React.useState(false);
  const initialRef = React.useRef<string>(JSON.stringify(toDraft(eventType)));

  const prevDirtyRef = React.useRef(false);
  React.useEffect(() => {
    if (open) {
      const fresh = toDraft(eventType);
      setDraft(fresh);
      initialRef.current = JSON.stringify(fresh);

      if (prevDirtyRef.current) {
        prevDirtyRef.current = false;
        onDirtyChange?.(false);
      }
    }

  }, [open, eventType]);

  const isDirty = React.useMemo(
    () => JSON.stringify(draft) !== initialRef.current,
    [draft]
  );

  React.useEffect(() => {
    if (prevDirtyRef.current !== isDirty) {
      prevDirtyRef.current = isDirty;
      onDirtyChange?.(isDirty);
    }
  }, [isDirty, onDirtyChange]);

  const [discardOpen, setDiscardOpen] = React.useState(false);
  const requestClose = React.useCallback(() => {
    if (!isDirty) {
      onDirtyChange?.(false);
      onClose();
      return;
    }
    setDiscardOpen(true);
  }, [isDirty, onClose, onDirtyChange]);
  const confirmDiscard = React.useCallback(() => {
    setDiscardOpen(false);
    onDirtyChange?.(false);
    onClose();
  }, [onClose, onDirtyChange]);
  const discardDialog = (
    <ConfirmDialog
      open={discardOpen}
      onOpenChange={setDiscardOpen}
      title="Discard unsaved changes?"
      description="Your event-type edits will be lost."
      cancelLabel="Keep editing"
      confirmLabel="Discard changes"
      destructive
      onConfirm={confirmDiscard}
    />
  );

  const patch = (p: Partial<Draft>) => setDraft((d) => ({ ...d, ...p }));

  const save = async () => {
    if (!draft.name.trim()) {
      toast.error("Name is required");
      return;
    }
    setSaving(true);
    const locationNeedsValue = draft.location_kind in LOCATION_NEEDS_VALUE;
    const body = {
      name: draft.name.trim(),
      description: draft.description.trim() || null,
      duration_min: draft.duration_min,
      slot_interval_min: draft.slot_interval_min,
      pre_buffer_min: draft.pre_buffer_min,
      post_buffer_min: draft.post_buffer_min,
      min_notice_min: draft.min_notice_min,
      booking_range_days: draft.booking_range_days,
      per_slot_cap: draft.per_slot_cap,
      per_day_cap: draft.per_day_cap,
      location_config: {
        type: draft.location_kind,
        ...(locationNeedsValue ? { location: draft.location_value } : {}),
      },
      form_fields: draft.form_fields,
      allow_reschedule: draft.allow_reschedule,
      allow_cancel: draft.allow_cancel,
      is_active: draft.is_active,
    };
    try {
      if (isNew) {
        await schedulingApi.createEventType(calendarId, {
          ...body,
          slug: draft.slug.trim() || undefined,
        } as Partial<EventType>);
      } else {
        await schedulingApi.updateEventType(eventType!.id, body as Partial<EventType>);
      }
      toast.success(isNew ? "Event type created" : "Event type saved");
      onDirtyChange?.(false);
      prevDirtyRef.current = false;
      initialRef.current = JSON.stringify(draft);
      onSaved();
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save event type"));
    } finally {
      setSaving(false);
    }
  };

  const needsLocationValue = draft.location_kind in LOCATION_NEEDS_VALUE;

  const footer = (
    <>
      <Button variant="outline" onClick={requestClose} disabled={saving}>Cancel</Button>
      <Button onClick={save} disabled={saving}>
        {saving ? "Saving…" : isNew ? "Create event type" : "Save changes"}
      </Button>
    </>
  );
  const fields = (
      <div className="space-y-8 [&>section+section]:border-t [&>section+section]:border-border [&>section+section]:pt-6">

        <section className="space-y-5">
          <div><h3 className="text-[15px] font-semibold">Event details</h3><p className="mt-1 text-sm text-muted-foreground">The information people see when they book.</p></div>
          <div className="space-y-1.5">
            <Label htmlFor="et-name">Name</Label>
            <Input
              id="et-name"
              className="bg-card"
              autoFocus={inline}
              value={draft.name}
              onChange={(e) => patch({ name: e.target.value })}
              placeholder="30 Minute Consultation"
            />
          </div>
          {isNew && (
            <div className="space-y-1.5">
              <Label htmlFor="et-slug">URL slug</Label>
              <Input
                id="et-slug"
                className="bg-card"
                value={draft.slug}
                onChange={(e) => patch({ slug: e.target.value })}
                placeholder="auto from name"
              />
              <p className="text-xs text-muted-foreground">
                Public booking URL: /book/&lt;calendar&gt;/&lt;slug&gt;
              </p>
            </div>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="et-desc">Description</Label>
            <textarea
              id="et-desc"
              value={draft.description}
              onChange={(e) => patch({ description: e.target.value })}
              placeholder="Shown on the public booking page"
              rows={3}
              className="w-full rounded-lg border border-input bg-card px-3 py-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/50"
            />
          </div>
        </section>

        <section className="space-y-5">
          <div><h3 className="text-[15px] font-semibold text-foreground">Event timing</h3><p className="mt-1 text-sm text-muted-foreground">Set the duration and spacing of bookable times.</p></div>
          <div className="grid gap-5 sm:grid-cols-2">
            <NumberField
              label="Meeting duration"
              value={draft.duration_min}
              onChange={(v) => patch({ duration_min: v ?? 30 })}
              min={1}
              suffix="min"
            />
            <NumberField
              label="Meeting interval"
              value={draft.slot_interval_min}
              onChange={(v) => patch({ slot_interval_min: v ?? 30 })}
              min={1}
              suffix="min"
              hint="Spacing between slot start times"
            />
          </div>
        </section>

        <section className="space-y-5">
          <h3 className="text-[15px] font-semibold text-foreground">
            Booking rules
          </h3>
          <div className="grid gap-5 sm:grid-cols-2">
            <NumberField
              label="Minimum scheduling notice"
              value={draft.min_notice_min}
              onChange={(v) => patch({ min_notice_min: v ?? 0 })}
              suffix="min"
            />
            <NumberField
              label="Date range"
              value={draft.booking_range_days}
              onChange={(v) => patch({ booking_range_days: v ?? 30 })}
              min={1}
              suffix="days"
              hint="How far ahead bookings open"
            />
          </div>
          <div className="grid gap-5 sm:grid-cols-2">
            <NumberField
              label="Pre buffer time"
              value={draft.pre_buffer_min}
              onChange={(v) => patch({ pre_buffer_min: v ?? 0 })}
              suffix="min"
            />
            <NumberField
              label="Post buffer time"
              value={draft.post_buffer_min}
              onChange={(v) => patch({ post_buffer_min: v ?? 0 })}
              suffix="min"
            />
          </div>
          <div className="grid gap-5 sm:grid-cols-2">
            <NumberField
              label={
                isClassCalendar ? "Seats per class" : "Maximum bookings per slot"
              }
              value={draft.per_slot_cap}
              onChange={(v) => patch({ per_slot_cap: v ?? 1 })}
              min={1}
            />
            <NumberField
              label="Maximum bookings per day"
              value={draft.per_day_cap}
              onChange={(v) => patch({ per_day_cap: v })}
              min={1}
              nullable
            />
          </div>
        </section>

        <section className="space-y-3">
          <h3 className="text-[15px] font-semibold text-foreground">Location</h3>
          <div className="space-y-1.5">
            <Label className="text-xs">Meeting location</Label>
            <Select
              value={draft.location_kind}
              onValueChange={(v) => patch({ location_kind: v as LocationKind })}
            >
              <SelectTrigger aria-label="Meeting location">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {LOCATION_KINDS.map((k) => (
                  <SelectItem key={k} value={k}>
                    {LOCATION_KIND_LABELS[k]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {needsLocationValue && (
            <div className="space-y-1.5">
              <Label htmlFor="et-location-value">
                {LOCATION_NEEDS_VALUE[draft.location_kind].label}
              </Label>
              <Input
                id="et-location-value"
                value={draft.location_value}
                onChange={(e) => patch({ location_value: e.target.value })}
                placeholder={LOCATION_NEEDS_VALUE[draft.location_kind].placeholder}
              />
            </div>
          )}
        </section>

        <FormFieldsBuilder
          fields={draft.form_fields}
          onChange={(form_fields) => patch({ form_fields })}
        />

        <section className="space-y-3">
          <h3 className="text-[15px] font-semibold text-foreground">Policy</h3>
          <ToggleRow
            label="Allow rescheduling"
            checked={draft.allow_reschedule}
            onChange={(allow_reschedule) => patch({ allow_reschedule })}
          />
          <ToggleRow
            label="Allow cancellation"
            checked={draft.allow_cancel}
            onChange={(allow_cancel) => patch({ allow_cancel })}
          />
          <ToggleRow
            label="Active"
            description="Inactive event types are hidden from the public page"
            checked={draft.is_active}
            onChange={(is_active) => patch({ is_active })}
          />
        </section>
      </div>
  );

  if (inline) {
    if (!open) return null;
    return (
      <div className="min-w-0" data-testid="event-type-editor-inline">
        <div className="mb-7 border-b border-border pb-4">
          <h2 className="text-lg font-bold tracking-tight text-foreground">{isNew ? "New event type" : eventType!.name}</h2>
          <p className="mt-1 text-sm text-muted-foreground">Event details, booking rules and intake questions.</p>
        </div>
        {fields}
        <div className="sticky bottom-0 mt-8 flex flex-wrap items-center justify-end gap-2 border-t border-border bg-background py-4">{footer}</div>
        {discardDialog}
      </div>
    );
  }
  return (
    <SlideOverPanel open={open} onClose={requestClose} width="lg" title={isNew ? "New event type" : `Edit ${eventType!.name}`} subtitle="Event details, booking rules and intake questions" footer={footer}>
      {fields}
      {discardDialog}
    </SlideOverPanel>
  );
}

function ToggleRow({
  label,
  description,
  checked,
  onChange,
}: {
  label: string;
  description?: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-xl border border-border bg-card p-4">
      <div className="min-w-0">
        <p className="text-sm font-medium text-foreground">{label}</p>
        {description && (
          <p className="text-xs text-muted-foreground">{description}</p>
        )}
      </div>
      <Switch checked={checked} onCheckedChange={onChange} aria-label={label} />
    </div>
  );
}

function FormFieldsBuilder({
  fields,
  onChange,
}: {
  fields: FormField[];
  onChange: (next: FormField[]) => void;
}) {
  const add = () =>
    onChange([
      ...fields,
      { key: `field_${fields.length + 1}`, label: "", type: "text", required: false },
    ]);

  const patch = (idx: number, p: Partial<FormField>) =>
    onChange(fields.map((f, i) => (i === idx ? { ...f, ...p } : f)));

  const remove = (idx: number) =>
    onChange(fields.filter((_, i) => i !== idx));

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-[15px] font-semibold text-foreground">Forms</h3>
        <Button type="button" variant="outline" size="sm" onClick={add}>
          <Plus className="size-3.5" /> Add field
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Name, email and phone are always collected. Add extra questions here.
      </p>
      {fields.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border/60 px-3 py-3 text-center text-sm text-muted-foreground">
          No custom fields.
        </p>
      ) : (
        <div className="space-y-2">
          {fields.map((f, idx) => (
            <div
              key={idx}
              className="space-y-2 rounded-lg border border-border/60 px-3 py-2.5"
            >
              <div className="flex flex-wrap items-center gap-2">
                <GripVertical className="size-4 shrink-0 text-muted-foreground" />
                <Input
                  value={f.label}
                  onChange={(e) =>
                    patch(idx, {
                      label: e.target.value,
                      key:
                        f.key ||
                        e.target.value
                          .toLowerCase()
                          .replace(/[^a-z0-9]+/g, "_")
                          .replace(/^_|_$/g, ""),
                    })
                  }
                  placeholder="Question label"
                  aria-label="Question label"
                  className="min-w-0 flex-1"
                />
                <Select
                  value={f.type}
                  onValueChange={(v) =>
                    patch(idx, { type: v as FormField["type"] })
                  }
                >
                  <SelectTrigger className="w-32" aria-label="Question type">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {FORM_FIELD_TYPES.map((t) => (
                      <SelectItem key={t} value={t}>
                        {t}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={() => remove(idx)}
                  aria-label="Remove field"
                >
                  <Trash2 className="size-3.5" />
                </Button>
              </div>
              <div className="flex items-center gap-4 pl-6">
                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Switch
                    checked={!!f.required}
                    onCheckedChange={(required) => patch(idx, { required })}
                    aria-label="Required"
                  />
                  Required
                </label>
                {f.type === "select" && (
                  <Input
                    value={(f.options ?? []).join(", ")}
                    onChange={(e) =>
                      patch(idx, {
                        options: e.target.value
                          .split(",")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      })
                    }
                    placeholder="Comma-separated options"
                    aria-label="Question options"
                    className="min-w-0 flex-1"
                  />
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
