"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import {
  DISPLAY_FIELD_TYPES,
  OPTION_FIELD_TYPES,
  evaluateLogic,
  missingRequired,
  type FormField,
  type FormSchema,
} from "@/lib/forms-public";

interface PublicFormRendererProps {
  schema: FormSchema;
  submitLabel?: string;
  mode?: "live" | "edit";

  initialValues?: Record<string, string | string[]>;
  submitting?: boolean;
  onSubmit?: (values: Record<string, string | string[]>, hp: string) => void;

  selectedFieldId?: string | null;
  onSelectField?: (fieldId: string) => void;
  className?: string;
}

function FieldFrame({
  field,
  selected,
  onSelect,
  children,
}: {
  field: FormField;
  selected: boolean;
  onSelect?: () => void;
  children: React.ReactNode;
}) {
  const span = field.width === "half" ? "sm:col-span-1" : "sm:col-span-2 col-span-1";
  return (
    <div
      className={cn(
        span,
        onSelect &&
          "cursor-pointer rounded-md p-1.5 ring-1 ring-transparent transition-colors hover:ring-primary/30",
        selected && "ring-2 ring-primary/60"
      )}
      onClick={onSelect}
      data-field-id={field.id}
    >
      {children}
    </div>
  );
}

export function PublicFormRenderer({
  schema,
  submitLabel = "Submit",
  mode = "live",
  initialValues,
  submitting,
  onSubmit,
  selectedFieldId,
  onSelectField,
  className,
}: PublicFormRendererProps) {
  const [values, setValues] = React.useState<Record<string, string | string[]>>(
    () => initialValues || {}
  );
  const [hp, setHp] = React.useState("");
  const [touched, setTouched] = React.useState(false);

  React.useEffect(() => {
    if (initialValues) setValues((v) => ({ ...initialValues, ...v }));

  }, []);

  const logic = React.useMemo(() => evaluateLogic(schema, values), [schema, values]);
  const missing = React.useMemo(
    () => (touched ? missingRequired(schema, values, logic.hidden) : []),
    [schema, values, logic.hidden, touched]
  );

  function set(key: string, v: string | string[]) {
    setValues((prev) => ({ ...prev, [key]: v }));
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    const stillMissing = missingRequired(schema, values, logic.hidden);
    if (stillMissing.length > 0) return;
    onSubmit?.(values, hp);
  }

  const fields = (schema.steps || []).flatMap((s) => s.fields || []);

  return (
    <form onSubmit={handleSubmit} className={cn("space-y-5", className)} noValidate>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {fields.map((f) => {
          if (logic.hidden.has(f.key || "") && f.type !== "hidden") return null;
          if (f.type === "hidden") return null;
          const selected = selectedFieldId === f.id;
          const onSelect = onSelectField ? () => onSelectField(f.id) : undefined;

          if (f.type === "heading") {
            return (
              <FieldFrame key={f.id} field={{ ...f, width: "full" }} selected={selected} onSelect={onSelect}>
                <h3 className="text-lg font-semibold text-foreground">{f.content}</h3>
              </FieldFrame>
            );
          }
          if (f.type === "paragraph") {
            return (
              <FieldFrame key={f.id} field={{ ...f, width: "full" }} selected={selected} onSelect={onSelect}>
                <p className="text-sm text-muted-foreground">{f.content}</p>
              </FieldFrame>
            );
          }
          if (f.type === "divider") {
            return (
              <FieldFrame key={f.id} field={{ ...f, width: "full" }} selected={selected} onSelect={onSelect}>
                <hr className="border-border" />
              </FieldFrame>
            );
          }

          const key = f.key || f.id;
          const isMissing = missing.includes(key);

          if (f.type === "consent") {
            return (
              <FieldFrame key={f.id} field={{ ...f, width: "full" }} selected={selected} onSelect={onSelect}>
                <label className="flex items-start gap-2 text-sm text-foreground">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={values[key] === "true"}
                    onChange={(e) => set(key, e.target.checked ? "true" : "")}
                  />
                  <span>{f.consent_channel === "sms" ? "I agree to receive text messages. " : f.consent_channel === "email" ? "I agree to receive email. " : ""}{f.consent_text || f.label}</span>
                </label>
                {isMissing && <p className="mt-1 text-xs text-destructive">Required</p>}
              </FieldFrame>
            );
          }

          if (OPTION_FIELD_TYPES.has(f.type)) {
            const options = f.options || [];
            if (f.type === "select") {
              return (
                <FieldFrame key={f.id} field={f} selected={selected} onSelect={onSelect}>
                  <Label className="mb-1.5 block text-sm">{f.label}</Label>
                  <select
                    className="w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40"
                    value={(values[key] as string) || ""}
                    onChange={(e) => set(key, e.target.value)}
                  >
                    <option value="">{f.placeholder || "Select..."}</option>
                    {options.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                  {isMissing && <p className="mt-1 text-xs text-destructive">Required</p>}
                </FieldFrame>
              );
            }
            if (f.type === "radio") {
              return (
                <FieldFrame key={f.id} field={f} selected={selected} onSelect={onSelect}>
                  <Label className="mb-1.5 block text-sm">{f.label}</Label>
                  <div className="space-y-1.5">
                    {options.map((o) => (
                      <label key={o.value} className="flex items-center gap-2 text-sm">
                        <input
                          type="radio"
                          name={key}
                          value={o.value}
                          checked={values[key] === o.value}
                          onChange={() => set(key, o.value)}
                        />
                        {o.label}
                      </label>
                    ))}
                  </div>
                  {isMissing && <p className="mt-1 text-xs text-destructive">Required</p>}
                </FieldFrame>
              );
            }

            const arr = Array.isArray(values[key]) ? (values[key] as string[]) : [];
            return (
              <FieldFrame key={f.id} field={f} selected={selected} onSelect={onSelect}>
                <Label className="mb-1.5 block text-sm">{f.label}</Label>
                <div className="space-y-1.5">
                  {options.map((o) => (
                    <label key={o.value} className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={arr.includes(o.value)}
                        onChange={(e) =>
                          set(
                            key,
                            e.target.checked
                              ? [...arr, o.value]
                              : arr.filter((v) => v !== o.value)
                          )
                        }
                      />
                      {o.label}
                    </label>
                  ))}
                </div>
                {isMissing && <p className="mt-1 text-xs text-destructive">Required</p>}
              </FieldFrame>
            );
          }

          if (f.type === "textarea") {
            return (
              <FieldFrame key={f.id} field={f} selected={selected} onSelect={onSelect}>
                <Label className="mb-1.5 block text-sm">{f.label}</Label>
                <textarea
                  rows={3}
                  placeholder={f.placeholder}
                  value={(values[key] as string) || ""}
                  onChange={(e) => set(key, e.target.value)}
                  className="w-full resize-none rounded-md border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40"
                />
                {isMissing && <p className="mt-1 text-xs text-destructive">Required</p>}
              </FieldFrame>
            );
          }

          const inputType =
            f.type === "email"
              ? "email"
              : f.type === "phone"
                ? "tel"
                : f.type === "number"
                  ? "number"
                  : f.type === "date"
                    ? "date"
                    : "text";
          return (
            <FieldFrame key={f.id} field={f} selected={selected} onSelect={onSelect}>
              <Label className="mb-1.5 block text-sm">{f.label}</Label>
              <Input
                type={inputType}
                placeholder={f.placeholder}
                value={(values[key] as string) || ""}
                onChange={(e) => set(key, e.target.value)}
              />
              {isMissing && <p className="mt-1 text-xs text-destructive">Required</p>}
            </FieldFrame>
          );
        })}
      </div>

      <div aria-hidden style={{ position: "absolute", left: "-5000px", opacity: 0, height: 0 }}>
        <label>
          Leave this field blank
          <input
            type="text"
            tabIndex={-1}
            autoComplete="off"
            value={hp}
            onChange={(e) => setHp(e.target.value)}
          />
        </label>
      </div>

      <Button type="submit" disabled={mode === "edit" || submitting} className="w-full sm:w-auto">
        {submitting ? "Submitting..." : submitLabel}
      </Button>
    </form>
  );
}
