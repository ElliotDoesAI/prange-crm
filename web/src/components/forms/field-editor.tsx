"use client";

import * as React from "react";
import { Plus, Trash2 } from "lucide-react";

import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { SegmentedControl } from "@/components/ui/segmented-control";
import {
  DISPLAY_FIELD_TYPES,
  OPTION_FIELD_TYPES,
  slugifyKey,
  type FieldOption,
  type FormField,
} from "@/lib/forms";

interface FieldEditorProps {
  field: FormField | null;
  onClose: () => void;
  onChange: (field: FormField) => void;
  onDelete: (fieldId: string) => void;
}

export function FieldEditor({ field, onClose, onChange, onDelete }: FieldEditorProps) {
  const [draft, setDraft] = React.useState<FormField | null>(field);
  const [keyEdited, setKeyEdited] = React.useState(true);

  React.useEffect(() => {
    setDraft(field);
    setKeyEdited(!!field?.key);
  }, [field]);

  const isDirty =
    !!field && !!draft && JSON.stringify(draft) !== JSON.stringify(field);
  const guard = useDiscardGuard({
    isDirty,
    onClose,
    description: "Your field edits will be lost.",
  });

  if (!draft) return null;
  const current: FormField = draft;
  const isDisplay = DISPLAY_FIELD_TYPES.has(current.type);
  const hasOptions = OPTION_FIELD_TYPES.has(current.type);

  function patch(p: Partial<FormField>) {
    setDraft((d) => (d ? { ...d, ...p } : d));
  }

  function save() {
    onChange(current);
    onClose();
  }

  function addOption() {
    const options: FieldOption[] = [
      ...(current.options || []),
      { value: `opt_${(current.options?.length || 0) + 1}`, label: "New option" },
    ];
    patch({ options });
  }

  function updateOption(i: number, patchOpt: Partial<FieldOption>) {
    const options = [...(current.options || [])];
    options[i] = { ...options[i], ...patchOpt };
    patch({ options });
  }

  function removeOption(i: number) {
    const options = (current.options || []).filter((_, idx) => idx !== i);
    patch({ options });
  }

  return (
    <SlideOverPanel
      open={!!field}
      onClose={guard.requestClose}
      title={isDisplay ? "Edit content block" : "Edit field"}
      footer={
        <>
          <Button
            variant="ghost"
            className="mr-auto text-destructive hover:text-destructive"
            onClick={() => {
              onDelete(current.id);
              onClose();
            }}
          >
            <Trash2 className="size-4" /> Delete
          </Button>
          <Button variant="outline" onClick={guard.requestClose}>
            Cancel
          </Button>
          <Button onClick={save}>Save</Button>
        </>
      }
    >
      <div className="space-y-4">
        {(draft.type === "heading" || draft.type === "paragraph") && (
          <section aria-label="Content" className="space-y-1.5 rounded-xl border border-border bg-card p-4">
            <h3 className="text-sm font-semibold text-foreground">Content</h3>
            {draft.type === "heading" ? (
              <Input value={draft.content || ""} onChange={(e) => patch({ content: e.target.value })} />
            ) : (
              <textarea
                rows={4}
                value={draft.content || ""}
                onChange={(e) => patch({ content: e.target.value })}
                className="w-full resize-none rounded-md border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40"
              />
            )}
          </section>
        )}

        {!isDisplay && (
          <section aria-label="Field basics" className="space-y-3 rounded-xl border border-border bg-card p-4">
            <h3 className="text-sm font-semibold text-foreground">What the visitor sees</h3>
            <div className="space-y-1.5">
              <Label>Label</Label>
              <Input
                value={draft.label || ""}
                onChange={(e) => {
                  const label = e.target.value;
                  patch({ label, ...(!keyEdited ? { key: slugifyKey(label) } : {}) });
                }}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Field key (used in logic + contact data)</Label>
              <Input
                value={draft.key || ""}
                onChange={(e) => {
                  setKeyEdited(true);
                  patch({ key: slugifyKey(e.target.value) });
                }}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Placeholder</Label>
              <Input value={draft.placeholder || ""} onChange={(e) => patch({ placeholder: e.target.value })} />
            </div>
            <div className="flex items-center justify-between">
              <Label htmlFor="field-required">Required</Label>
              <Switch
                id="field-required"
                checked={!!draft.required}
                onCheckedChange={(v) => patch({ required: v })}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Width</Label>
              <SegmentedControl
                size="sm"
                value={draft.width || "full"}
                onValueChange={(v) => patch({ width: v as "full" | "half" })}
                options={[
                  { value: "full", label: "Full" },
                  { value: "half", label: "Half" },
                ]}
              />
            </div>
            {draft.type === "consent" && (
              <div className="space-y-1.5">
                <label>Permission to record
                  <select className="block" value={draft.consent_channel || ""}
                    onChange={e => patch({ consent_channel: e.target.value === "sms" ? "sms" : e.target.value === "email" ? "email" : undefined })}>
                    <option value="">Acknowledgement only</option>
                    <option value="sms">Text messages</option><option value="email">Email</option>
                  </select>
                </label>
                <Label>Consent text</Label>
                <textarea
                  rows={2}
                  value={draft.consent_text || ""}
                  onChange={(e) => patch({ consent_text: e.target.value })}
                  className="w-full resize-none rounded-md border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40"
                />
              </div>
            )}
            {draft.type === "hidden" && (
              <>
                <div className="space-y-1.5">
                  <Label>Default value</Label>
                  <Input value={draft.default || ""} onChange={(e) => patch({ default: e.target.value })} />
                </div>
                <div className="space-y-1.5">
                  <Label>Capture from query param</Label>
                  <Input
                    placeholder="e.g. utm_campaign"
                    value={draft.query_param || ""}
                    onChange={(e) => patch({ query_param: e.target.value })}
                  />
                </div>
              </>
            )}
            {hasOptions && (
              <div className="space-y-2 border-t border-border pt-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Label>Options</Label>
                  <Button variant="outline" size="sm" onClick={addOption}>
                    <Plus className="size-3.5" /> Add
                  </Button>
                </div>
                <div className="space-y-2">
                  {(draft.options || []).map((o, i) => (
                    <div key={i} className="flex items-center gap-2">
                      <Input
                        value={o.label}
                        onChange={(e) =>
                          updateOption(i, { label: e.target.value, value: slugifyKey(e.target.value) })
                        }
                        placeholder="Option label"
                      />
                      <Button variant="ghost" size="icon" onClick={() => removeOption(i)}>
                        <Trash2 className="size-3.5" />
                      </Button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}
      </div>
      <ConfirmDialog {...guard.dialogProps} />
    </SlideOverPanel>
  );
}
