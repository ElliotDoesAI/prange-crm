"use client";

import * as React from "react";
import { Plus, Boxes, Trash2, Pencil } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { PillBadge } from "@/components/ui/pill-badge";
import { Skeleton } from "@/components/ui/skeleton";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { schedulingApi, type CalendarResource } from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

export function ResourcesSlideOver({
  open,
  onClose,
  calendarId,
  onChanged,
}: {
  open: boolean;
  onClose: () => void;
  calendarId: string;

  onChanged?: () => void;
}) {
  const [resources, setResources] = React.useState<CalendarResource[] | null>(
    null
  );

  const [loadFailed, setLoadFailed] = React.useState(false);
  const [editing, setEditing] = React.useState<CalendarResource | null>(null);
  const [creating, setCreating] = React.useState(false);

  const requestRef = React.useRef(0);

  const load = React.useCallback(async () => {
    const gen = ++requestRef.current;
    setLoadFailed(false);
    try {
      const items = await schedulingApi.listResources(calendarId);
      if (gen !== requestRef.current) return;
      setResources(items);
    } catch (err) {
      if (gen !== requestRef.current) return;
      toast.error(apiMessage(err, "Failed to load resources"));
      setLoadFailed(true);
      setResources(null);
    }
  }, [calendarId]);

  React.useEffect(() => {
    if (!open) return;
    setResources(null);
    setLoadFailed(false);
    setEditing(null);
    setCreating(false);
    void load();
    return () => {
      requestRef.current++;
    };
  }, [open, load]);

  const afterMutate = async () => {
    setEditing(null);
    setCreating(false);
    await load();
    onChanged?.();
  };

  const remove = async (r: CalendarResource) => {
    if (
      !window.confirm(
        `Delete resource "${r.name}"? Event types requiring it lose the constraint.`
      )
    )
      return;
    try {
      await schedulingApi.deleteResource(calendarId, r.id);
      toast.success("Resource deleted");
      await afterMutate();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to delete resource"));
    }
  };

  const showForm = creating || editing !== null;

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title={showForm ? (editing ? "Edit resource" : "New resource") : "Resources"}
      subtitle="Rooms and equipment for this calendar"
      headerActions={
        !showForm && !loadFailed && resources !== null ? (
          <Button size="sm" onClick={() => setCreating(true)}>
            <Plus className="size-4" /> Add
          </Button>
        ) : undefined
      }
      footer={!showForm ? (
        <Button variant="outline" onClick={onClose}>
          Done
        </Button>
      ) : undefined}
    >
      {showForm ? (
        <ResourceForm
          calendarId={calendarId}
          resource={editing}
          onCancel={() => {
            setEditing(null);
            setCreating(false);
          }}
          onSaved={afterMutate}
        />
      ) : resources === null ? (
        loadFailed ? (
          <div
            data-testid="resources-load-error"
            className="rounded-xl border border-border bg-card p-6 text-center"
          >
            <p className="text-sm font-semibold text-foreground">
              Couldn&apos;t load resources
            </p>
            <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">
              Retry to load resources.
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
        <div className="rounded-xl border border-dashed border-border bg-muted/20 px-5 py-10 text-center">
          <Boxes className="mx-auto mb-3 size-6 text-muted-foreground" />
          <h3 className="text-sm font-semibold">No resources yet</h3>
          <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">
            Add a room or piece of equipment, then link it to the event types that need it.
          </p>
          <Button variant="outline" className="mt-5" onClick={() => setCreating(true)}>
            <Plus className="size-4" /> Add resource
          </Button>
        </div>
      ) : (
        <div className="space-y-3">
          {resources.map((r) => (
            <div
              key={r.id}
              className="flex items-start justify-between gap-3 rounded-xl border border-border bg-card p-4"
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="break-words text-sm font-semibold text-foreground">
                    {r.name}
                  </span>
                  {!r.is_active && (
                    <PillBadge tone="neutral" size="sm">
                      Inactive
                    </PillBadge>
                  )}
                </div>
                <p className="mt-2 text-sm text-muted-foreground">{r.quantity} {r.quantity === 1 ? "unit" : "units"}</p>
                {r.description && <p className="mt-1 break-words text-sm text-muted-foreground">{r.description}</p>}
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setEditing(r)}
                  aria-label="Edit resource"
                >
                  <Pencil className="size-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => remove(r)}
                  aria-label="Delete resource"
                >
                  <Trash2 className="size-4" />
                </Button>
              </div>
            </div>
          ))}
          <p className="pt-2 text-sm leading-relaxed text-muted-foreground">
            Link resources from an event type&apos;s Required resources control.
            Booking slots must have enough free units for the whole appointment.
          </p>
        </div>
      )}
    </SlideOverPanel>
  );
}

function ResourceForm({
  calendarId,
  resource,
  onCancel,
  onSaved,
}: {
  calendarId: string;
  resource: CalendarResource | null;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = React.useState(resource?.name ?? "");
  const [description, setDescription] = React.useState(
    resource?.description ?? ""
  );
  const [quantity, setQuantity] = React.useState(resource?.quantity ?? 1);
  const [isActive, setIsActive] = React.useState(resource?.is_active ?? true);
  const [saving, setSaving] = React.useState(false);

  const save = async () => {
    if (!name.trim()) {
      toast.error("Name is required");
      return;
    }
    setSaving(true);
    try {
      if (resource) {
        await schedulingApi.updateResource(calendarId, resource.id, {
          name: name.trim(),
          description: description.trim() || null,
          quantity,
          is_active: isActive,
        });
      } else {
        await schedulingApi.createResource(calendarId, {
          name: name.trim(),
          description: description.trim() || undefined,
          quantity,
          is_active: isActive,
        });
      }
      toast.success(resource ? "Resource saved" : "Resource created");
      onSaved();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save resource"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <Label htmlFor="resource-name">Name</Label>
        <Input
          id="resource-name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Treatment room A"
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="resource-desc">Description</Label>
        <textarea
          id="resource-desc"
          rows={3}
          className="w-full rounded-lg border border-input bg-card px-3 py-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/50"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Optional"
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="resource-qty">Quantity</Label>
        <Input
          id="resource-qty"
          type="number"
          min={1}
          value={quantity}
          onChange={(e) =>
            setQuantity(Math.max(1, parseInt(e.target.value, 10) || 1))
          }
          className="w-28"
        />
        <p className="text-xs leading-relaxed text-muted-foreground">
          Units that can be booked at the same time, such as three identical chairs.
        </p>
      </div>

      <div className="flex items-center justify-between gap-4 rounded-xl border border-border bg-card p-4">
        <span className="text-sm font-medium text-foreground">Active</span>
        <Switch
          checked={isActive}
          onCheckedChange={setIsActive}
          aria-label="Toggle active"
        />
      </div>

      <div className="flex items-center justify-end gap-2 border-t border-border pt-5">
        <Button variant="outline" onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
        <Button onClick={save} disabled={saving}>
          {saving ? "Saving…" : resource ? "Save resource" : "Create resource"}
        </Button>
      </div>
    </div>
  );
}
