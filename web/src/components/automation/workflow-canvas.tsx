"use client";

import * as React from "react";
import {
  CornerDownRight,
  Pencil,
  Plus,
  Settings2,
  Trash2,
  Workflow,
  Zap,
  type LucideIcon,
} from "lucide-react";

import {
  CANVAS_ACTION_ICONS as ACTION_ICONS,
  InsertPlus,
  PaletteButton,
} from "@/components/automation/canvas-primitives";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";
import {
  ActionForm,
  ACTION_TYPE_LABELS,
  ACTION_TYPES,
  TRIGGER_LABELS,
  actionSummary,
  defaultAction,
  validateAction,
  type AutomationAction,
  type AutomationRule,
  type StageOption,
} from "@/components/automation/rule-editor";

function Connector({
  onInsert,
  insertLabel = "Add action",
}: {
  onInsert?: () => void;
  insertLabel?: string;
}) {
  return (
    <div className="relative flex h-9 w-full items-center justify-center">
      <svg
        className="pointer-events-none absolute inset-0 h-full w-full"
        aria-hidden
      >
        <line
          x1="50%"
          y1="0"
          x2="50%"
          y2="100%"
          stroke="hsl(var(--border))"
          strokeWidth="2"
        />
      </svg>
      {onInsert && (
        <InsertPlus
          onClick={onInsert}
          label={insertLabel}
          className="relative z-10 hover:border-primary hover:text-primary"
        />
      )}
    </div>
  );
}

function CanvasNode({
  icon: Icon,
  tint,
  label,
  summary,
  disabled,
  child,
  selected,
  onClick,
  onRemove,
}: {
  icon: LucideIcon;
  tint: string;
  label: string;
  summary?: React.ReactNode;
  disabled?: boolean;

  child?: React.ReactNode;
  selected?: boolean;
  onClick?: () => void;
  onRemove?: () => void;
}) {
  return (
    <div className="w-full">
      <div
        role={onClick ? "button" : undefined}
        tabIndex={onClick ? 0 : undefined}
        onClick={onClick}
        onKeyDown={(e) => {
          if (onClick && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            onClick();
          }
        }}
        className={cn(
          "group relative flex items-center gap-3 rounded-xl border bg-card px-3.5 py-3 text-left transition-all",
          onClick && "cursor-pointer",
          selected
            ? "border-primary ring-2 ring-primary/30"
            : "border-border hover:border-primary/40",
          disabled && "opacity-55"
        )}
      >
        <div
          className={cn(
            "flex size-9 shrink-0 items-center justify-center rounded-lg",
            tint
          )}
        >
          <Icon className="size-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold text-foreground">
            {label}
          </div>
          {summary != null && (
            <div className="truncate text-xs text-muted-foreground">{summary}</div>
          )}
        </div>
        {onRemove && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onRemove();
            }}
            aria-label={`Remove ${label}`}
            className="rounded-md p-1 text-muted-foreground opacity-0 transition-opacity hover:bg-muted hover:text-destructive group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100"
          >
            <Trash2 className="size-4" />
          </button>
        )}
        {onClick && (
          <Pencil className="size-4 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100" />
        )}
      </div>
      {child}
    </div>
  );
}

function ActionPicker({ onPick }: { onPick: (type: string) => void }) {
  return (
    <div className="grid grid-cols-2 gap-2">
      {ACTION_TYPES.map((t) => {
        const Icon = ACTION_ICONS[t] ?? Settings2;
        return (
          <PaletteButton
            key={t}
            icon={Icon}
            label={ACTION_TYPE_LABELS[t] ?? t}
            onClick={() => onPick(t)}
            className="border-rule-strong"
          />
        );
      })}
    </div>
  );
}

type ConditionRow = { field: string; value: string };

type PanelState =
  | { kind: "trigger" }
  | { kind: "conditions" }
  | { kind: "action"; index: number }
  | { kind: "insert"; index: number }
  | null;

export function WorkflowCanvas({
  rule,
  triggers,
  stageOptions,
  saving,
  onSave,
  onBack,
}: {
  rule: AutomationRule;
  triggers: string[];
  stageOptions: StageOption[];
  saving: boolean;
  onSave: (rule: AutomationRule) => void;
  onBack: () => void;
}) {
  const [trigger, setTrigger] = React.useState(
    rule.trigger ?? rule.event ?? triggers[0] ?? "lead_created"
  );
  const [enabled, setEnabled] = React.useState(rule.enabled !== false);
  const [conditions, setConditions] = React.useState<ConditionRow[]>(
    Object.entries(rule.conditions ?? {}).map(([field, value]) => ({
      field,
      value: String(value),
    }))
  );
  const [actions, setActions] = React.useState<AutomationAction[]>(
    rule.actions?.length ? rule.actions.map((a) => ({ ...a })) : []
  );
  const [panel, setPanel] = React.useState<PanelState>(null);
  const [error, setError] = React.useState<string | null>(null);

  const buildRule = React.useCallback((): AutomationRule => {
    const conds: Record<string, string> = {};
    for (const c of conditions) {
      const f = c.field.trim();
      if (f) conds[f] = c.value;
    }
    const out: AutomationRule = {
      key: rule.key,
      trigger,
      enabled,
      actions,
    };
    if (Object.keys(conds).length > 0) out.conditions = conds;
    return out;
  }, [rule.key, trigger, enabled, conditions, actions]);

  const handleSave = () => {
    const r = buildRule();
    if (!r.trigger) {
      setError("A trigger is required.");
      return;
    }
    if (!r.actions.length) {
      setError("Add at least one action.");
      return;
    }
    for (const a of r.actions) {
      const e = validateAction(a, false);
      if (e) {
        setError(e);
        return;
      }
    }
    setError(null);
    onSave(r);
  };

  const setAction = (i: number, next: AutomationAction) =>
    setActions((prev) => prev.map((a, idx) => (idx === i ? next : a)));
  const removeAction = (i: number) =>
    setActions((prev) => prev.filter((_, idx) => idx !== i));
  const insertAction = (i: number, action: AutomationAction) =>
    setActions((prev) => [...prev.slice(0, i), action, ...prev.slice(i)]);

  const conditionChips = conditions.filter((c) => c.field.trim());

  const editingIndex = panel?.kind === "action" ? panel.index : -1;

  return (
    <div className="space-y-4">

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-3">
        <div className="flex items-center gap-3">
          <Button variant="outline" onClick={onBack}>
            ← Back to list
          </Button>
          <div>
            <h2 className="text-lg font-semibold text-foreground">{rule.key}</h2>
            <p className="text-xs text-muted-foreground">
              Visual workflow - click any node to edit
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm font-medium text-foreground">
            <Switch checked={enabled} onCheckedChange={setEnabled} />
            {enabled ? "Enabled" : "Disabled"}
          </label>
          <Button onClick={handleSave} disabled={saving}>
            {saving ? "Saving…" : "Save workflow"}
          </Button>
        </div>
      </div>

      {error && (
        <p className="text-xs font-medium text-destructive">{error}</p>
      )}

      <div
        className={cn(
          "rounded-xl border border-border bg-muted/30 px-4 py-8 sm:px-6",
          !enabled && "opacity-90"
        )}
      >
        <div className="mx-auto flex w-full max-w-md flex-col items-stretch">

          <CanvasNode
            icon={Zap}
            tint="bg-warning-bg text-warning-text"
            label="Trigger"
            summary={TRIGGER_LABELS[trigger] ?? trigger}
            disabled={!enabled}
            selected={panel?.kind === "trigger"}
            onClick={() => setPanel({ kind: "trigger" })}
          />

          <Connector />

          <CanvasNode
            icon={Settings2}
            tint="bg-panel-3 text-muted-foreground"
            label="Conditions"
            disabled={!enabled}
            selected={panel?.kind === "conditions"}
            onClick={() => setPanel({ kind: "conditions" })}
            summary={
              conditionChips.length === 0 ? (
                "Always runs (no conditions)"
              ) : (
                <span className="flex flex-wrap gap-1 pt-0.5">
                  {conditionChips.map((c, i) => (
                    <span
                      key={i}
                      className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-muted-foreground"
                    >
                      {c.field} = {c.value || "∅"}
                    </span>
                  ))}
                </span>
              )
            }
          />

          {actions.length === 0 ? (
            <>
              <Connector onInsert={() => setPanel({ kind: "insert", index: 0 })} />
              <button
                type="button"
                onClick={() => setPanel({ kind: "insert", index: 0 })}
                className="flex items-center justify-center gap-2 rounded-xl border border-dashed border-border bg-card px-3.5 py-4 text-sm font-medium text-muted-foreground transition-colors hover:border-primary hover:text-primary"
              >
                <Plus className="size-4" /> Add first action
              </button>
            </>
          ) : (
            actions.map((a, i) => {
              const Icon = ACTION_ICONS[a.type] ?? Settings2;
              const isSchedule = a.type === "schedule";
              const nested =
                isSchedule && a.action && typeof a.action === "object"
                  ? (a.action as AutomationAction)
                  : null;
              const NestedIcon = nested
                ? ACTION_ICONS[nested.type] ?? Settings2
                : Settings2;
              return (
                <React.Fragment key={i}>
                  <Connector
                    onInsert={() => setPanel({ kind: "insert", index: i })}
                  />
                  <CanvasNode
                    icon={Icon}
                    tint="bg-panel-3 text-muted-foreground"
                    label={ACTION_TYPE_LABELS[a.type] ?? a.type}
                    summary={actionSummary(a)}
                    disabled={!enabled}
                    selected={editingIndex === i}
                    onClick={() => setPanel({ kind: "action", index: i })}
                    onRemove={() => {
                      removeAction(i);
                      if (editingIndex === i) setPanel(null);
                    }}
                    child={
                      nested ? (
                        <div className="ml-6 mt-2 border-l-2 border-dashed border-border pl-4">
                          <div className="flex items-center gap-2.5 rounded-lg border border-border bg-muted/30 px-3 py-2">
                            <CornerDownRight className="size-3.5 shrink-0 text-muted-foreground" />
                            <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-panel-3 text-muted-foreground">
                              <NestedIcon className="size-3.5" />
                            </span>
                            <div className="min-w-0 flex-1">
                              <div className="truncate text-xs font-semibold text-foreground">
                                Then: {ACTION_TYPE_LABELS[nested.type] ?? nested.type}
                              </div>
                              <div className="truncate text-xs text-muted-foreground">
                                {actionSummary(nested)}
                              </div>
                            </div>
                          </div>
                        </div>
                      ) : undefined
                    }
                  />
                </React.Fragment>
              );
            })
          )}

          {actions.length > 0 && (
            <Connector
              onInsert={() => setPanel({ kind: "insert", index: actions.length })}
            />
          )}
          {actions.length > 0 && (
            <button
              type="button"
              onClick={() => setPanel({ kind: "insert", index: actions.length })}
              className="flex items-center justify-center gap-2 rounded-full border border-dashed border-border bg-card px-3.5 py-2 text-xs font-medium text-muted-foreground transition-colors hover:border-primary hover:text-primary"
            >
              <Plus className="size-3.5" /> Add action
            </button>
          )}
        </div>
      </div>

      <SlideOverPanel
        open={panel !== null}
        onClose={() => setPanel(null)}
        title={panelTitle(panel)}
        subtitle={panelSubtitle(panel)}
        width="lg"
        footer={
          <Button onClick={() => setPanel(null)}>
            Done
          </Button>
        }
      >
        {panel?.kind === "trigger" && (
          <div className="space-y-1.5">
            <Label>Trigger</Label>
            <Select value={trigger} onValueChange={setTrigger}>
              <SelectTrigger className="h-11">
                <SelectValue placeholder="Select a trigger" />
              </SelectTrigger>
              <SelectContent>
                {triggers.map((t) => (
                  <SelectItem key={t} value={t}>
                    {TRIGGER_LABELS[t] ?? t}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}

        {panel?.kind === "conditions" && (
          <ConditionsEditor
            conditions={conditions}
            onChange={setConditions}
          />
        )}

        {panel?.kind === "action" && actions[panel.index] && (
          <ActionForm
            action={actions[panel.index]}
            onChange={(next) => setAction(panel.index, next)}
            stageOptions={stageOptions}
          />
        )}

        {panel?.kind === "insert" && (
          <ActionPicker
            onPick={(type) => {
              const idx = panel.index;
              insertAction(idx, defaultAction(type));
              setPanel({ kind: "action", index: idx });
            }}
          />
        )}
      </SlideOverPanel>
    </div>
  );
}

function panelTitle(panel: PanelState): string {
  if (!panel) return "";
  switch (panel.kind) {
    case "trigger":
      return "Edit trigger";
    case "conditions":
      return "Edit conditions";
    case "action":
      return "Edit action";
    case "insert":
      return "Add an action";
  }
}

function panelSubtitle(panel: PanelState): string {
  if (!panel) return "";
  switch (panel.kind) {
    case "trigger":
      return "When this workflow runs";
    case "conditions":
      return "All must match (case-insensitive)";
    case "action":
      return "Configure this step";
    case "insert":
      return "Pick a step type to insert";
  }
}

function ConditionsEditor({
  conditions,
  onChange,
}: {
  conditions: ConditionRow[];
  onChange: (next: ConditionRow[]) => void;
}) {
  const setRow = (i: number, patch: Partial<ConditionRow>) =>
    onChange(conditions.map((c, idx) => (idx === i ? { ...c, ...patch } : c)));
  const add = () => onChange([...conditions, { field: "", value: "" }]);
  const remove = (i: number) =>
    onChange(conditions.filter((_, idx) => idx !== i));

  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground">
        Each condition is a case-insensitive equality on a field from the contact
        or the trigger event. Leave empty to run on every event.
      </p>
      {conditions.length === 0 && (
        <p className="text-xs text-muted-foreground">No conditions - always runs.</p>
      )}
      {conditions.map((c, i) => (
        <div key={i} className="flex items-center gap-2">
          <Input
            value={c.field}
            onChange={(e) => setRow(i, { field: e.target.value })}
            placeholder="field (e.g. source)"
            className="flex-1"
          />
          <span className="text-xs text-muted-foreground">equals</span>
          <Input
            value={c.value}
            onChange={(e) => setRow(i, { value: e.target.value })}
            placeholder="value"
            className="flex-1"
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={() => remove(i)}
            aria-label="Remove condition"
          >
            <Trash2 className="size-4 text-destructive" />
          </Button>
        </div>
      ))}
      <Button type="button" variant="outline" onClick={add}>
        <Plus className="size-3.5" /> Add condition
      </Button>
      <p className="pt-2 text-xs text-muted-foreground">
        <Workflow className="mr-1 inline size-3" />
        Conditions gate the whole action chain.
      </p>
    </div>
  );
}
