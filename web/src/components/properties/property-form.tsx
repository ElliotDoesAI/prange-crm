"use client";

import * as React from "react";

import { ApiError } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { SlideOverPanel, SlideOverField } from "@/components/ui/slide-over-panel";
import {
  createProperty,
  updateProperty,
  type Property,
  type PropertyInput,
} from "@/lib/properties";

function messageOf(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        const d = (parsed as { detail: unknown }).detail;
        if (Array.isArray(d)) {
          const parts = d.map((e) => {
            if (typeof e === "string") return e;
            if (e !== null && typeof e === "object") {
              const m = (e as { msg?: unknown }).msg;
              const loc = (e as { loc?: unknown }).loc;
              const where = Array.isArray(loc) ? `${loc.slice(1).join(".")}: ` : "";
              return typeof m === "string" ? where + m : JSON.stringify(e);
            }
            return String(e);
          });
          return parts.join("; ") || body || err.message;
        }
        return String(d);
      }
    } catch {

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

interface PropertyFormProps {
  open: boolean;
  onClose: () => void;
  contactId: string;

  initial: Property | null;
  onSaved: (property: Property) => void;
}

export function PropertyForm({
  open,
  onClose,
  contactId,
  initial,
  onSaved,
}: PropertyFormProps) {
  const [address, setAddress] = React.useState("");
  const [city, setCity] = React.useState("");
  const [state, setState] = React.useState("");
  const [postal, setPostal] = React.useState("");
  const [accessNotes, setAccessNotes] = React.useState("");
  const [notes, setNotes] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [formError, setFormError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!open) return;
    setAddress(initial?.address_line1 ?? "");
    setCity(initial?.city ?? "");
    setState(initial?.state ?? "");
    setPostal(initial?.postal_code ?? "");
    setAccessNotes(initial?.access_notes ?? "");
    setNotes(initial?.notes ?? "");
    setSaving(false);
    setFormError(null);
  }, [open, initial]);

  const editing = initial !== null;

  async function handleSave() {
    if (saving) return;
    if (!address.trim()) {
      setFormError("Add a street address so the crew knows which site this is.");
      return;
    }
    setSaving(true);
    setFormError(null);
    const input: PropertyInput = {
      address_line1: address.trim(),
      city: city.trim() || null,
      state: state.trim() || null,
      postal_code: postal.trim() || null,
      access_notes: accessNotes.trim() || null,
      notes: notes.trim() || null,
    };
    try {
      const saved = editing
        ? await updateProperty(initial.id, input)
        : await createProperty({ ...input, contact_id: contactId });
      onSaved(saved);
      toast.success(editing ? "Site updated" : "Site added");
      onClose();
    } catch (err) {
      setFormError(messageOf(err));
    } finally {
      setSaving(false);
    }
  }

  const inputClass =
    "min-h-11 w-full rounded-lg border border-input bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      title={editing ? "Edit site" : "Add site"}
      subtitle={editing ? undefined : "A service address on this contact"}
      width="md"
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="min-h-11 rounded-lg border border-input px-4 text-sm text-foreground hover:bg-muted disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="min-h-11 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
          >
            {saving ? "Saving…" : editing ? "Save changes" : "Add site"}
          </button>
        </>
      }
    >
      <div className="rounded-xl border border-border bg-muted/30 p-4">
        <p className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
          Address
        </p>
        <div className="mt-2 space-y-2">
          <label className="block">
            <span className="mb-1 block text-xs text-muted-foreground">
              Street address
            </span>
            <input
              className={inputClass}
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="Service address"
              autoComplete="street-address"
            />
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="mb-1 block text-xs text-muted-foreground">City</span>
              <input
                className={inputClass}
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="City"
                autoComplete="address-level2"
              />
            </label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="mb-1 block text-xs text-muted-foreground">
                  State
                </span>
                <input
                  className={inputClass}
                  value={state}
                  onChange={(e) => setState(e.target.value)}
                  placeholder="ST"
                  autoComplete="address-level1"
                />
              </label>
              <label className="block">
                <span className="mb-1 block text-xs text-muted-foreground">ZIP</span>
                <input
                  className={inputClass}
                  value={postal}
                  onChange={(e) => setPostal(e.target.value)}
                  placeholder="ZIP"
                  autoComplete="postal-code"
                />
              </label>
            </div>
          </div>
        </div>
      </div>

      <div className="mt-3 rounded-xl border border-border bg-muted/30 p-4">
        <p className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
          Site notes
        </p>
        <div className="mt-2 space-y-2">
          <label className="block">
            <span className="mb-1 block text-xs text-muted-foreground">
              Access notes (gates, dogs, parking)
            </span>
            <textarea
              className={`${inputClass} min-h-20 resize-y`}
              value={accessNotes}
              onChange={(e) => setAccessNotes(e.target.value)}
              placeholder="Gate code, dog on site, park in driveway…"
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs text-muted-foreground">
              Notes
            </span>
            <textarea
              className={`${inputClass} min-h-20 resize-y`}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Anything the crew should know…"
            />
          </label>
        </div>
      </div>

      {formError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {formError}
        </p>
      )}

      <div className="mt-3">
        <SlideOverField label="Record">
          {editing
            ? "Saving updates this site only. Other sites on this contact are untouched."
            : "The new site is attached to this contact. Sites cannot be deleted or detached yet."}
        </SlideOverField>
      </div>
    </SlideOverPanel>
  );
}
