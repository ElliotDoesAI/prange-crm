"use client";

import * as React from "react";
import { GripVertical, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  FIELD_TYPE_META,
  FORM_FIELD_TYPES,
  DISPLAY_FIELD_TYPES,
  OPTION_FIELD_TYPES,
  newFieldId,
  type FormField,
  type FormFieldType,
  type FormSchema,
} from "@/lib/forms";
import { FieldEditor } from "@/components/forms/field-editor";

interface FormBuilderProps {
  schema: FormSchema;
  onChange: (schema: FormSchema) => void;
}

function defaultField(type: FormFieldType): FormField {
  const id = newFieldId();
  const label = FIELD_TYPE_META[type].label;
  const base: FormField = { id, type, width: "full" };
  if (DISPLAY_FIELD_TYPES.has(type)) {
    return type === "divider" ? base : { ...base, content: type === "heading" ? "Section heading" : "Add some text here." };
  }
  const withKey: FormField = { ...base, key: `field_${id.slice(2)}`, label };
  if (OPTION_FIELD_TYPES.has(type)) {
    return {
      ...withKey,
      options: [
        { value: "option_1", label: "Option 1" },
        { value: "option_2", label: "Option 2" },
      ],
    };
  }
  if (type === "consent") {
    return { ...withKey, consent_text: "I agree to be contacted about my inquiry." };
  }
  return withKey;
}

export function FormBuilder({ schema, onChange }: FormBuilderProps) {
  const fields = schema.steps[0]?.fields || [];
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const dragId = React.useRef<string | null>(null);

  function setFields(next: FormField[]) {
    const steps = [...schema.steps];
    steps[0] = { ...steps[0], fields: next };
    onChange({ ...schema, steps });
  }

  function addField(type: FormFieldType) {
    setFields([...fields, defaultField(type)]);
  }

  function updateField(next: FormField) {
    setFields(fields.map((f) => (f.id === next.id ? next : f)));
  }

  function deleteField(id: string) {
    setFields(fields.filter((f) => f.id !== id));
  }

  function reorder(targetId: string) {
    const from = fields.findIndex((f) => f.id === dragId.current);
    const to = fields.findIndex((f) => f.id === targetId);
    if (from === -1 || to === -1 || from === to) return;
    const next = [...fields];
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    setFields(next);
  }

  const selected = fields.find((f) => f.id === selectedId) || null;

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[240px_1fr]">

      <section aria-label="Field palette" className="space-y-3 rounded-xl border border-border bg-card p-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Fields</p>
        <div className="grid grid-cols-2 gap-1.5">
          {FORM_FIELD_TYPES.filter((t) => FIELD_TYPE_META[t].category === "input").map((t) => (
            <Button
              key={t}
              variant="outline"
              size="sm"
              className="justify-start text-xs"
              data-testid={`form-palette-${t}`}
              onClick={() => addField(t)}
            >
              <Plus className="size-3" /> {FIELD_TYPE_META[t].label}
            </Button>
          ))}
        </div>
        <p className="pt-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Layout</p>
        <div className="grid grid-cols-2 gap-1.5">
          {FORM_FIELD_TYPES.filter((t) => FIELD_TYPE_META[t].category === "layout").map((t) => (
            <Button
              key={t}
              variant="outline"
              size="sm"
              className="justify-start text-xs"
              data-testid={`form-palette-${t}`}
              onClick={() => addField(t)}
            >
              <Plus className="size-3" /> {FIELD_TYPE_META[t].label}
            </Button>
          ))}
        </div>
      </section>

      <section aria-label="Form canvas" className="min-h-[300px] rounded-xl border border-dashed border-border bg-card p-4">
        {fields.length === 0 ? (
          <p className="py-16 text-center text-sm text-muted-foreground">
            Add fields from the palette to build your form.
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {fields.map((f) => {
              const span = f.width === "half" ? "sm:col-span-1" : "sm:col-span-2";
              return (
                <div
                  key={f.id}
                  data-testid={`form-canvas-field-${f.id}`}
                  draggable
                  onDragStart={() => {
                    dragId.current = f.id;
                  }}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => reorder(f.id)}
                  onClick={() => setSelectedId(f.id)}
                  className={cn(
                    span,
                    "group flex items-start gap-2 rounded-lg border border-border bg-card p-3 transition-all hover:ring-2 hover:ring-primary/30",
                    selectedId === f.id && "ring-2 ring-primary/60"
                  )}
                >
                  <span className="mt-0.5 cursor-grab text-muted-foreground opacity-0 group-hover:opacity-100">
                    <GripVertical className="size-4" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-foreground">
                      {DISPLAY_FIELD_TYPES.has(f.type) ? f.content || FIELD_TYPE_META[f.type].label : f.label || "Untitled"}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {FIELD_TYPE_META[f.type].label}
                      {f.required ? " - required" : ""}
                    </p>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="opacity-0 group-hover:opacity-100"
                    onClick={(e) => {
                      e.stopPropagation();
                      deleteField(f.id);
                    }}
                  >
                    <Trash2 className="size-3.5" />
                  </Button>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <FieldEditor
        field={selected}
        onClose={() => setSelectedId(null)}
        onChange={updateField}
        onDelete={deleteField}
      />
    </div>
  );
}
