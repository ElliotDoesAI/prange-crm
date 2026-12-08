"use client";

import * as React from "react";
import { Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { FORM_LOGIC_ACTIONS, FORM_LOGIC_OPS, type FormSchema, type LogicRule } from "@/lib/forms";

interface LogicEditorProps {
  schema: FormSchema;
  onChange: (schema: FormSchema) => void;
}

const OP_LABEL: Record<string, string> = {
  equals: "equals",
  not_equals: "does not equal",
  contains: "contains",
  empty: "is empty",
  not_empty: "is not empty",
  gt: "is greater than",
  lt: "is less than",
  checked: "is checked",
};

const ACTION_LABEL: Record<string, string> = {
  show: "Show fields",
  hide: "Hide fields",
  disqualify: "Disqualify submission",
  redirect: "Redirect to URL",
};

function emptyRule(): LogicRule {
  return { match: "and", conditions: [{ field: "", op: "equals", value: "" }], action: "show", targets: [] };
}

export function LogicEditor({ schema, onChange }: LogicEditorProps) {
  const fields = schema.steps[0]?.fields || [];
  const fieldOptions = fields.filter((f) => f.key).map((f) => ({ key: f.key as string, label: f.label || f.key }));
  const rules = schema.logic || [];

  function setRules(next: LogicRule[]) {
    onChange({ ...schema, logic: next });
  }

  function updateRule(i: number, patch: Partial<LogicRule>) {
    const next = [...rules];
    next[i] = { ...next[i], ...patch };
    setRules(next);
  }

  function updateCondition(i: number, ci: number, patch: Partial<LogicRule["conditions"][number]>) {
    const rule = rules[i];
    const conditions = [...rule.conditions];
    conditions[ci] = { ...conditions[ci], ...patch };
    updateRule(i, { conditions });
  }

  return (
    <div className="max-w-2xl space-y-4">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold text-foreground">Guide visitors down the right path</h3>
        <p className="text-xs text-muted-foreground">
          When an answer matches, show or hide fields, disqualify, or redirect. Rules run in order.
        </p>
      </div>
      {rules.length === 0 && (
        <p className="text-sm text-muted-foreground">
          No conditional rules yet. Add one to show/hide fields, disqualify, or redirect based on an answer.
        </p>
      )}

      {rules.map((rule, i) => (
        <section key={i} aria-label={`Rule ${i + 1}`} className="space-y-3 rounded-xl border border-border bg-card p-4" data-testid={`logic-rule-${i}`}>
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              WHEN
            </span>
            <div className="flex items-center gap-2">
              {rule.conditions.length > 1 && (
                <SegmentedControl
                  size="sm"
                  value={rule.match}
                  onValueChange={(v) => updateRule(i, { match: v as "and" | "or" })}
                  options={[
                    { value: "and", label: "ALL" },
                    { value: "or", label: "ANY" },
                  ]}
                />
              )}
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setRules(rules.filter((_, idx) => idx !== i))}
              >
                <Trash2 className="size-3.5" />
              </Button>
            </div>
          </div>

          {rule.conditions.map((cond, ci) => (
            <div key={ci} className="flex flex-wrap items-center gap-2">
              <select
                className="rounded-md border border-input bg-transparent px-2 py-1.5 text-sm"
                value={cond.field}
                onChange={(e) => updateCondition(i, ci, { field: e.target.value })}
              >
                <option value="">field...</option>
                {fieldOptions.map((f) => (
                  <option key={f.key} value={f.key}>
                    {f.label}
                  </option>
                ))}
              </select>
              <select
                className="rounded-md border border-input bg-transparent px-2 py-1.5 text-sm"
                value={cond.op}
                onChange={(e) => updateCondition(i, ci, { op: e.target.value as (typeof FORM_LOGIC_OPS)[number] })}
              >
                {FORM_LOGIC_OPS.map((op) => (
                  <option key={op} value={op}>
                    {OP_LABEL[op]}
                  </option>
                ))}
              </select>
              {!["empty", "not_empty", "checked"].includes(cond.op) && (
                <Input
                  className="w-40"
                  value={cond.value ?? ""}
                  onChange={(e) => updateCondition(i, ci, { value: e.target.value })}
                  placeholder="value"
                />
              )}
              {rule.conditions.length > 1 && (
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() =>
                    updateRule(i, { conditions: rule.conditions.filter((_, idx) => idx !== ci) })
                  }
                >
                  <Trash2 className="size-3.5" />
                </Button>
              )}
            </div>
          ))}
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              updateRule(i, { conditions: [...rule.conditions, { field: "", op: "equals", value: "" }] })
            }
          >
            <Plus className="size-3.5" /> Add condition
          </Button>

          <div className="border-t border-border pt-3">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">THEN</span>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <select
                className="rounded-md border border-input bg-transparent px-2 py-1.5 text-sm"
                value={rule.action}
                onChange={(e) => updateRule(i, { action: e.target.value as (typeof FORM_LOGIC_ACTIONS)[number] })}
              >
                {FORM_LOGIC_ACTIONS.map((a) => (
                  <option key={a} value={a}>
                    {ACTION_LABEL[a]}
                  </option>
                ))}
              </select>

              {(rule.action === "show" || rule.action === "hide") && (
                <select
                  multiple
                  className="min-w-[10rem] rounded-md border border-input bg-transparent px-2 py-1.5 text-sm"
                  value={rule.targets || []}
                  onChange={(e) =>
                    updateRule(i, {
                      targets: Array.from(e.target.selectedOptions).map((o) => o.value),
                    })
                  }
                >
                  {fieldOptions.map((f) => (
                    <option key={f.key} value={f.key}>
                      {f.label}
                    </option>
                  ))}
                </select>
              )}
              {rule.action === "disqualify" && (
                <Input
                  className="min-w-[16rem] flex-1"
                  placeholder="Message shown to the visitor"
                  value={rule.message || ""}
                  onChange={(e) => updateRule(i, { message: e.target.value })}
                />
              )}
              {rule.action === "redirect" && (
                <Input
                  className="min-w-[16rem] flex-1"
                  placeholder="https://..."
                  value={rule.redirect_url || ""}
                  onChange={(e) => updateRule(i, { redirect_url: e.target.value })}
                />
              )}
            </div>
          </div>
        </section>
      ))}

      <Button variant="outline" onClick={() => setRules([...rules, emptyRule()])} data-testid="logic-add-rule">
        <Plus className="size-4" /> Add rule
      </Button>
    </div>
  );
}
