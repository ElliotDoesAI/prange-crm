"use client";

import * as React from "react";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { PillBadge } from "@/components/ui/pill-badge";
import type { FormSettings as FormSettingsType } from "@/lib/forms";

interface FormSettingsProps {
  settings: FormSettingsType;
  onChange: (settings: FormSettingsType) => void;
  hasConnectedMailbox?: boolean;
}

function ChipInput({
  values,
  onChange,
  placeholder,
}: {
  values: string[];
  onChange: (v: string[]) => void;
  placeholder: string;
}) {
  const [draft, setDraft] = React.useState("");
  function add() {
    const v = draft.trim();
    if (v && !values.includes(v)) onChange([...values, v]);
    setDraft("");
  }
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1.5">
        {values.map((v) => (
          <PillBadge key={v} onRemove={() => onChange(values.filter((x) => x !== v))}>
            {v}
          </PillBadge>
        ))}
      </div>
      <Input
        value={draft}
        placeholder={placeholder}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            add();
          }
        }}
        onBlur={add}
      />
    </div>
  );
}

export function FormSettings({ settings, onChange, hasConnectedMailbox = true }: FormSettingsProps) {
  function patch(p: Partial<FormSettingsType>) {
    onChange({ ...settings, ...p });
  }

  return (
    <div className="max-w-2xl space-y-4">
      <section aria-label="What happens after submit" className="space-y-2 rounded-xl border border-border bg-card p-4">
        <h3 className="text-sm font-semibold text-foreground">What happens after submit?</h3>
        <Label>After submit</Label>
        <SegmentedControl
          value={settings.thank_you.mode}
          onValueChange={(v) =>
            patch({ thank_you: { ...settings.thank_you, mode: v as "message" | "redirect" } })
          }
          options={[
            { value: "message", label: "Show a message" },
            { value: "redirect", label: "Redirect" },
          ]}
        />
        {settings.thank_you.mode === "message" ? (
          <textarea
            rows={2}
            value={settings.thank_you.message || ""}
            onChange={(e) =>
              patch({ thank_you: { ...settings.thank_you, message: e.target.value } })
            }
            className="w-full resize-none rounded-md border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40"
          />
        ) : (
          <Input
            placeholder="https://example.com/thanks"
            value={settings.thank_you.redirect_url || ""}
            onChange={(e) =>
              patch({ thank_you: { ...settings.thank_you, redirect_url: e.target.value } })
            }
          />
        )}
      </section>

      <section aria-label="Lead handling" className="space-y-4 rounded-xl border border-border bg-card p-4">
        <h3 className="text-sm font-semibold text-foreground">How are leads handled?</h3>
      <div className="space-y-2">
        <Label>Disqualify message</Label>
        <p className="text-xs text-muted-foreground">Shown when a logic rule disqualifies the submission.</p>
        <Input
          value={settings.disqualify_message}
          onChange={(e) => patch({ disqualify_message: e.target.value })}
        />
      </div>

      <div className="space-y-2">
        <Label>Tags applied to every lead</Label>
        <ChipInput values={settings.tags} onChange={(tags) => patch({ tags })} placeholder="Add a tag and press Enter" />
      </div>

      <div className="space-y-2">
        <Label>Notify staff on submit</Label>
        <ChipInput
          values={settings.notify_emails}
          onChange={(notify_emails) => patch({ notify_emails })}
          placeholder="team@example.com"
        />
        {!hasConnectedMailbox && (
          <p className="text-xs text-warning">
            Needs a connected mailbox (Settings) to send staff notifications.
          </p>
        )}
      </div>
      </section>

      <section aria-label="Protection" className="space-y-4 rounded-xl border border-border bg-card p-4">
        <h3 className="text-sm font-semibold text-foreground">Spam and duplicates</h3>
      <div className="flex items-center justify-between">
        <div>
          <Label htmlFor="form-honeypot">Spam protection (honeypot)</Label>
          <p className="text-xs text-muted-foreground">Silently drops bot submissions.</p>
        </div>
        <Switch id="form-honeypot" checked={settings.honeypot} onCheckedChange={(v) => patch({ honeypot: v })} />
      </div>

      <div className="space-y-1.5">
        <Label>Duplicate window (minutes)</Label>
        <p className="text-xs text-muted-foreground">
          A repeat submission with the same email inside this window is recorded but doesn&apos;t re-fire.
        </p>
        <Input
          type="number"
          min={0}
          max={10080}
          value={settings.duplicate_window_min}
          onChange={(e) => patch({ duplicate_window_min: Number(e.target.value) || 0 })}
          className="w-32"
        />
      </div>
      </section>
    </div>
  );
}
