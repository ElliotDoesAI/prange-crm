"use client";

import * as React from "react";
import { Plus, Trash2 } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { InspectorRow } from "@/components/funnels/blocks/shared";
import type {
  FunnelRule,
  RuleAction,
  RuleCondition,
  FunnelStepV2,
} from "@/lib/funnels";
import type { FunnelEditor } from "./use-funnel-editor";

const OPS: { value: string; label: string }[] = [
  { value: "eq", label: "equals" },
  { value: "in", label: "is any of" },
  { value: "range", label: "in range" },
];

const ACTIONS: { value: RuleAction; label: string }[] = [
  { value: "goto_step", label: "Go to page" },
  { value: "set_score", label: "Add score" },
  { value: "disqualify", label: "Disqualify" },
  { value: "tag", label: "Add tag" },
];

function stepName(steps: FunnelStepV2[], id: string | null | undefined): string {
  if (!id) return "-";
  const i = steps.findIndex((s) => s.id === id);
  return i === -1 ? "-" : steps[i].config.name?.trim() || `Page ${i + 1}`;
}

function condLabel(c: RuleCondition): string {
  if (c.any) return `any of ${c.any.length} conditions`;
  if (c.all) return `all of ${c.all.length} conditions`;
  const op = c.op ?? "eq";
  if (op === "range") return `answer in ${c.min ?? 0}-${c.max ?? 0}`;
  const v = Array.isArray(c.value) ? c.value.join(", ") : c.value;
  return `answer ${op === "in" ? "is any of" : "equals"} ${v ?? ""}`;
}

export function LogicPanel({ editor }: { editor: FunnelEditor }) {
  const { state } = editor;
  const step = state.steps.find((s) => s.id === state.selection?.stepId);
  const steps = [...state.steps].sort((a, b) => a.order_index - b.order_index);
  const rules = state.rules.filter((r) => r.from_step_id === step?.id);

  if (!step)
    return (
      <div className="p-4 text-sm text-muted-foreground">Select a page.</div>
    );

  const addRule = () =>
    void editor.addRule({
      from_step_id: step.id,
      condition: { op: "eq", value: "" },
      action: "goto_step",
      target_step_id: steps.find((s) => s.id !== step.id)?.id ?? null,
      score_delta: 0,
      meta: {},
    });

  return (
    <div className="space-y-4 p-4" data-testid="logic-panel">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold">Logic</h3>
        <p className="text-xs text-muted-foreground">
          Rules that fire from{" "}
          <span className="font-medium">{stepName(steps, step.id)}</span> - branch pages, add score, disqualify, or tag.
        </p>
      </div>

      {rules.length === 0 && (
        <p className="rounded-md border border-dashed border-border p-3 text-xs text-muted-foreground">
          No rules yet. Add one to branch or score based on the answer.
        </p>
      )}

      <div className="space-y-3">
        {rules.map((rule) => (
          <RuleCard
            key={rule.id}
            rule={rule}
            steps={steps}
            currentStepId={step.id}
            editor={editor}
          />
        ))}
      </div>

      <Button type="button" variant="outline" size="sm" onClick={addRule} data-testid="add-rule">
        <Plus className="mr-1.5 size-4" /> Add rule
      </Button>
    </div>
  );
}

function RuleCard({
  rule,
  steps,
  currentStepId,
  editor,
}: {
  rule: FunnelRule;
  steps: FunnelStepV2[];
  currentStepId: string;
  editor: FunnelEditor;
}) {
  const c = rule.condition ?? {};
  const op = c.op ?? "eq";
  const setCond = (patch: Partial<RuleCondition>) =>
    editor.editRule(rule.id, { condition: { ...c, ...patch } });

  return (
    <section aria-label="Branching rule" className="space-y-2.5 rounded-xl border border-border bg-card p-3">
      <p className="text-xs font-medium text-muted-foreground">When {condLabel(c)}</p>

      <InspectorRow label="Condition">
        <div className="flex gap-1.5">
          <select
            value={op}
            onChange={(e) => setCond({ op: e.target.value as RuleCondition["op"] })}
            className="rounded-md border border-input bg-background px-2 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
          >
            {OPS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          {op === "range" ? (
            <>
              <Input
                type="number"
                value={c.min ?? ""}
                placeholder="min"
                onChange={(e) => setCond({ min: Number(e.target.value) })}
                className="w-20"
              />
              <Input
                type="number"
                value={c.max ?? ""}
                placeholder="max"
                onChange={(e) => setCond({ max: Number(e.target.value) })}
                className="w-20"
              />
            </>
          ) : (
            <Input
              value={Array.isArray(c.value) ? c.value.join(", ") : (c.value ?? "")}
              placeholder={op === "in" ? "a, b, c" : "value"}
              onChange={(e) =>
                setCond({
                  value:
                    op === "in"
                      ? e.target.value.split(",").map((s) => s.trim()).filter(Boolean)
                      : e.target.value,
                })
              }
            />
          )}
        </div>
      </InspectorRow>

      <InspectorRow label="Then">
        <select
          value={rule.action}
          onChange={(e) =>
            editor.editRule(rule.id, { action: e.target.value as RuleAction })
          }
          className="w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
        >
          {ACTIONS.map((a) => (
            <option key={a.value} value={a.value}>
              {a.label}
            </option>
          ))}
        </select>
      </InspectorRow>

      {rule.action === "goto_step" && (
        <InspectorRow label="Go to">
          <select
            value={rule.target_step_id ?? ""}
            onChange={(e) =>
              editor.editRule(rule.id, { target_step_id: e.target.value || null })
            }
            className="w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
          >
            <option value="">Select a page...</option>
            {steps
              .filter((s) => s.id !== currentStepId)
              .map((s, i) => (
                <option key={s.id} value={s.id}>
                  {s.config.name?.trim() || `Page ${steps.indexOf(s) + 1}`}
                </option>
              ))}
          </select>
        </InspectorRow>
      )}

      {rule.action === "set_score" && (
        <InspectorRow label="Score change">
          <Input
            type="number"
            value={rule.score_delta}
            onChange={(e) =>
              editor.editRule(rule.id, { score_delta: Number(e.target.value) })
            }
            className="w-24"
          />
        </InspectorRow>
      )}

      {rule.action === "tag" && (
        <InspectorRow label="Tag">
          <Input
            value={(rule.meta?.tag as string) ?? ""}
            onChange={(e) =>
              editor.editRule(rule.id, { meta: { ...rule.meta, tag: e.target.value } })
            }
            placeholder="e.g. hot-lead"
          />
        </InspectorRow>
      )}

      <div className="flex justify-end">
        <button
          type="button"
          onClick={() => void editor.deleteRule(rule.id)}
          className="grid size-7 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-destructive"
          aria-label="Delete rule"
        >
          <Trash2 className="size-4" />
        </button>
      </div>
    </section>
  );
}
