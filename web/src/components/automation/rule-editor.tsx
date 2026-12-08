"use client";

import * as React from "react";
import { Plus, Trash2, ChevronDown } from "lucide-react";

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
import { cn } from "@/lib/utils";
import { formsApi, type FormListItem } from "@/lib/forms";
import { triggerLinksApi, type TriggerLink } from "@/lib/trigger-links";

export type AutomationAction = { type: string; [k: string]: unknown };

export type AutomationRule = {
  key: string;
  trigger?: string;
  event?: string;
  enabled?: boolean;
  conditions?: Record<string, string>;
  actions: AutomationAction[];
};

type ConditionRow = { field: string; value: string };

export const ACTION_TYPE_LABELS: Record<string, string> = {
  add_tag: "Add tag",

  send_email: "Send email",
  move_stage: "Move stage",
  notify: "Notify team",
  webhook: "Webhook",
  http_request: "HTTP request",
  schedule: "Wait / schedule",
  cancel_scheduled: "Cancel scheduled",
};

export const ACTION_TYPES = Object.keys(ACTION_TYPE_LABELS);

export const SCHEDULABLE_ACTION_TYPES = ACTION_TYPES.filter((t) => t !== "schedule");

export const TRIGGER_LABELS: Record<string, string> = {
  lead_created: "Lead created",
  appointment_booked: "Appointment booked",
  appointment_rescheduled: "Appointment rescheduled",
  appointment_canceled: "Appointment canceled",
  appointment_no_show: "Appointment no-show",
  appointment_showed: "Appointment showed",
  message_received: "Inbound message received",
  stage_changed: "Pipeline stage changed",
  opportunity_won: "Opportunity won",
  no_reply: "No reply (stalled conversation)",
  onboarding_submitted: "Onboarding form submitted",
  form_submitted: "Form submitted",
  trigger_link_clicked: "Trigger link clicked",
};

export type StageOption = { pipeline: string; name: string };

const MERGE_TOKENS = [
  "{{first_name}}",
  "{{last_name}}",
  "{{phone}}",
  "{{email}}",
  "{{company}}",
  "{{custom_values.x}}",
];

export function defaultAction(type: string): AutomationAction {
  switch (type) {
    case "add_tag":
      return { type, tag: "" };
    case "send_sms":
      return { type, body: "" };
    case "send_email":
      return { type, subject_template: "", body_template: "" };
    case "move_stage":
      return { type, stage_name: "" };
    case "notify":
      return { type, title: "", body_template: "" };
    case "webhook":
      return { type, url: "" };
    case "http_request":
      return { type, url: "", method: "POST" };
    case "schedule":
      return { type, delay_minutes: 60, action: { type: "notify", title:"", body_template: "" } };
    case "cancel_scheduled":
      return { type, dedupe_key: "" };
    default:
      return { type };
  }
}

function TokenHelper({
  onInsert,
  triggerLinks,
}: {
  onInsert: (token: string) => void;
  triggerLinks?: Pick<TriggerLink, "slug" | "name">[];
}) {
  return (
    <div className="flex flex-wrap items-center gap-1 pt-1">
      <span className="text-xs text-muted-foreground">Insert:</span>
      {MERGE_TOKENS.map((t) => (
        <button
          key={t}
          type="button"
          onClick={() => onInsert(t)}
          className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-muted-foreground hover:bg-secondary hover:text-secondary-foreground"
        >
          {t}
        </button>
      ))}
      {triggerLinks && triggerLinks.length > 0 && (
        <select
          aria-label="Insert trigger link"
          value=""
          onChange={(e) => {
            if (e.target.value) onInsert(`{{trigger_link.${e.target.value}}}`);
            e.currentTarget.value = "";
          }}
          className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-muted-foreground hover:bg-secondary hover:text-secondary-foreground"
        >
          <option value="">Insert trigger link…</option>
          {triggerLinks.map((l) => (
            <option key={l.slug} value={l.slug}>
              {l.name}
            </option>
          ))}
        </select>
      )}
    </div>
  );
}

export function ActionForm({
  action,
  onChange,
  onRemove,
  stageOptions,
  triggerLinks = [],
  nested = false,
}: {
  action: AutomationAction;
  onChange: (next: AutomationAction) => void;
  onRemove?: () => void;
  stageOptions: StageOption[];
  triggerLinks?: Pick<TriggerLink, "slug" | "name">[];
  nested?: boolean;
}) {
  const set = (patch: Record<string, unknown>) => onChange({ ...action, ...patch });
  const type = action.type;
  const types = nested ? SCHEDULABLE_ACTION_TYPES : ACTION_TYPES;

  const changeType = (next: string) => onChange(defaultAction(next));

  const appendToken = (field: string, token: string) => {
    const cur = typeof action[field] === "string" ? (action[field] as string) : "";
    set({ [field]: cur ? `${cur} ${token}` : token });
  };

  return (
    <div
      className={cn(
        "space-y-2.5 rounded-lg border border-border p-3",
        nested ? "bg-muted/20" : "bg-card"
      )}
    >
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <Select value={type} onValueChange={changeType}>
            <SelectTrigger className="h-11">
              <SelectValue placeholder="Action type" />
            </SelectTrigger>
            <SelectContent>
              {types.map((t) => (
                <SelectItem key={t} value={t}>
                  {ACTION_TYPE_LABELS[t] ?? t}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        {onRemove && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={onRemove}
            aria-label="Remove action"
          >
            <Trash2 className="size-4 text-destructive" />
          </Button>
        )}
      </div>

      {type === "add_tag" && (
        <div className="space-y-1">
          <Label>Tag</Label>
          <Input
            value={String(action.tag ?? "")}
            onChange={(e) => set({ tag: e.target.value })}
            placeholder="e.g. new-lead"
          />
        </div>
      )}

      {type === "send_sms" && (
        <div className="space-y-1">
          <Label>Message body</Label>
          <textarea
            rows={3}
            value={String(action.body ?? "")}
            onChange={(e) => set({ body: e.target.value })}
            placeholder="Hey {{first_name}}, thanks for reaching out!"
            className="w-full resize-y rounded-lg border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring"
          />
          <TokenHelper onInsert={(t) => appendToken("body", t)} triggerLinks={triggerLinks} />
        </div>
      )}

      {type === "send_email" && (
        <div className="space-y-2">
          <div className="space-y-1">
            <Label>Subject</Label>
            <Input
              value={String(action.subject_template ?? "")}
              onChange={(e) => set({ subject_template: e.target.value })}
              placeholder="Your quote from {{company}}"
            />
          </div>
          <div className="space-y-1">
            <Label>Body</Label>
            <textarea
              rows={4}
              value={String(action.body_template ?? "")}
              onChange={(e) => set({ body_template: e.target.value })}
              placeholder="Hi {{first_name}}, ..."
              className="w-full resize-y rounded-lg border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring"
            />
            <TokenHelper onInsert={(t) => appendToken("body_template", t)} triggerLinks={triggerLinks} />
          </div>
        </div>
      )}

      {type === "move_stage" && (
        <div className="space-y-1">
          <Label>Move to stage</Label>
          {stageOptions.length > 0 ? (
            <Select
              value={String(action.stage_name ?? "")}
              onValueChange={(v) => set({ stage_name: v })}
            >
              <SelectTrigger className="h-11">
                <SelectValue placeholder="Select a stage" />
              </SelectTrigger>
              <SelectContent>
                {stageOptions.map((s) => (
                  <SelectItem key={`${s.pipeline}/${s.name}`} value={s.name}>
                    {s.name}
                    {stageOptions.filter((o) => o.name === s.name).length > 1
                      ? ` (${s.pipeline})`
                      : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            <Input
              value={String(action.stage_name ?? "")}
              onChange={(e) => set({ stage_name: e.target.value })}
              placeholder="Stage name (matched case-insensitively)"
            />
          )}
        </div>
      )}

      {type === "notify" && (
        <div className="space-y-2">
          <p className="text-xs text-muted-foreground">
            Alerts your team (a timeline note + a mobile push) - it does NOT message the contact.
          </p>
          <div className="space-y-1">
            <Label>Title (optional)</Label>
            <Input
              value={String(action.title ?? "")}
              onChange={(e) => set({ title: e.target.value })}
              placeholder="New hot lead"
            />
          </div>
          <div className="space-y-1">
            <Label>Message</Label>
            <textarea
              rows={3}
              value={String(action.body_template ?? "")}
              onChange={(e) => set({ body_template: e.target.value })}
              placeholder="{{first_name}} {{last_name}} needs a call back"
              className="w-full resize-y rounded-lg border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring"
            />
            <TokenHelper onInsert={(t) => appendToken("body_template", t)} />
          </div>
        </div>
      )}

      {type === "webhook" && (
        <div className="space-y-1">
          <Label>Webhook URL</Label>
          <Input
            value={String(action.url ?? "")}
            onChange={(e) => set({ url: e.target.value })}
            placeholder="https://hooks.example.com/..."
          />
        </div>
      )}

      {type === "http_request" && (
        <div className="space-y-2">
          <div className="flex gap-2">
            <div className="w-28 space-y-1">
              <Label>Method</Label>
              <Select
                value={String(action.method ?? "POST")}
                onValueChange={(v) => set({ method: v })}
              >
                <SelectTrigger className="h-11">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                    <SelectItem key={m} value={m}>
                      {m}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex-1 space-y-1">
              <Label>URL</Label>
              <Input
                value={String(action.url ?? "")}
                onChange={(e) => set({ url: e.target.value })}
                placeholder="https://api.example.com/..."
              />
            </div>
          </div>
        </div>
      )}

      {type === "cancel_scheduled" && (
        <div className="space-y-1">
          <Label>Dedupe key</Label>
          <Input
            value={String(action.dedupe_key ?? "")}
            onChange={(e) => set({ dedupe_key: e.target.value })}
            placeholder="The key of the scheduled action to cancel"
          />
        </div>
      )}

      {type === "schedule" && (
        <ScheduleFields
          action={action}
          onChange={onChange}
          stageOptions={stageOptions}
          triggerLinks={triggerLinks}
        />
      )}
    </div>
  );
}

export type Timing = "delay_minutes" | "before_start_minutes" | "at";

export function currentTiming(action: AutomationAction): Timing {
  if (action.before_start_minutes != null) return "before_start_minutes";
  if (action.at != null) return "at";
  return "delay_minutes";
}

function ScheduleFields({
  action,
  onChange,
  stageOptions,
  triggerLinks = [],
}: {
  action: AutomationAction;
  onChange: (next: AutomationAction) => void;
  stageOptions: StageOption[];
  triggerLinks?: Pick<TriggerLink, "slug" | "name">[];
}) {
  const timing = currentTiming(action);
  const nested =
    action.action && typeof action.action === "object"
      ? (action.action as AutomationAction)
      : { type: "notify", title:"", body_template: "" };

  const setTiming = (next: Timing) => {

    const base: AutomationAction = { type: "schedule", action: nested };
    if (next === "delay_minutes") base.delay_minutes = 60;
    else if (next === "before_start_minutes") base.before_start_minutes = 60;
    else base.at = "";
    onChange(base);
  };

  const setNested = (n: AutomationAction) => onChange({ ...action, action: n });

  return (
    <div className="space-y-2.5">
      <div className="flex gap-2">
        <div className="w-44 space-y-1">
          <Label>Timing</Label>
          <Select value={timing} onValueChange={(v) => setTiming(v as Timing)}>
            <SelectTrigger className="h-11">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="delay_minutes">After a delay</SelectItem>
              <SelectItem value="before_start_minutes">
                Before appointment
              </SelectItem>
              <SelectItem value="at">At a fixed time</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="flex-1 space-y-1">
          {timing === "at" ? (
            <>
              <Label>Run at (ISO 8601)</Label>
              <Input
                value={String(action.at ?? "")}
                onChange={(e) => onChange({ ...action, at: e.target.value })}
                placeholder="2026-07-01T15:00:00Z"
              />
            </>
          ) : (
            <>
              <Label>Minutes</Label>
              <Input
                type="number"
                min={0}
                value={Number(
                  timing === "delay_minutes"
                    ? action.delay_minutes ?? 0
                    : action.before_start_minutes ?? 0
                )}
                onChange={(e) =>
                  onChange({ ...action, [timing]: Number(e.target.value) || 0 })
                }
              />
            </>
          )}
        </div>
      </div>
      <div className="space-y-1">
        <Label>Then do</Label>
        <ActionForm
          action={nested}
          onChange={setNested}
          stageOptions={stageOptions}
          triggerLinks={triggerLinks}
          nested
        />
      </div>
    </div>
  );
}

export function RuleEditor({
  rule,
  triggers,
  stageOptions,
  onSave,
  onCancel,
  saving,
}: {
  rule: AutomationRule | null;
  triggers: string[];
  stageOptions: StageOption[];
  onSave: (rule: AutomationRule) => void;
  onCancel: () => void;
  saving: boolean;
}) {
  const [key, setKey] = React.useState(rule?.key ?? "");
  const [trigger, setTrigger] = React.useState(
    rule?.trigger ?? rule?.event ?? triggers[0] ?? "lead_created"
  );
  const [enabled, setEnabled] = React.useState(rule?.enabled !== false);
  const [conditions, setConditions] = React.useState<ConditionRow[]>(
    Object.entries(rule?.conditions ?? {}).map(([field, value]) => ({
      field,
      value: String(value),
    }))
  );
  const [actions, setActions] = React.useState<AutomationAction[]>(
    rule?.actions?.length ? rule.actions.map((a) => ({ ...a })) : [defaultAction("add_tag")]
  );
  const [showAdvanced, setShowAdvanced] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [formOptions, setFormOptions] = React.useState<FormListItem[]>([]);
  const [triggerLinkOptions, setTriggerLinkOptions] = React.useState<TriggerLink[]>([]);

  React.useEffect(() => {
    formsApi.list().then(setFormOptions).catch(() => setFormOptions([]));
    triggerLinksApi.list().then(setTriggerLinkOptions).catch(() => setTriggerLinkOptions([]));
  }, []);

  const isEdit = rule !== null;

  const buildRule = React.useCallback((): AutomationRule => {
    const conds: Record<string, string> = {};
    for (const c of conditions) {
      const f = c.field.trim();
      if (f) conds[f] = c.value;
    }
    const out: AutomationRule = {
      key: key.trim(),
      trigger,
      enabled,
      actions,
    };
    if (Object.keys(conds).length > 0) out.conditions = conds;
    return out;
  }, [key, trigger, enabled, conditions, actions]);

  const validate = (r: AutomationRule): string | null => {
    if (!r.key) return "A unique rule key is required.";
    if (!r.trigger) return "A trigger is required.";
    if (!r.actions.length) return "Add at least one action.";
    for (const a of r.actions) {
      const e = validateAction(a, false);
      if (e) return e;
    }
    return null;
  };

  const handleSave = () => {
    const r = buildRule();
    const err = validate(r);
    if (err) {
      setError(err);
      return;
    }
    setError(null);
    onSave(r);
  };

  const setAction = (i: number, next: AutomationAction) =>
    setActions((prev) => prev.map((a, idx) => (idx === i ? next : a)));
  const removeAction = (i: number) =>
    setActions((prev) => prev.filter((_, idx) => idx !== i));
  const addAction = () =>
    setActions((prev) => [...prev, defaultAction("add_tag")]);

  const setCondition = (i: number, patch: Partial<ConditionRow>) =>
    setConditions((prev) => prev.map((c, idx) => (idx === i ? { ...c, ...patch } : c)));
  const addCondition = () =>
    setConditions((prev) => [...prev, { field: "", value: "" }]);
  const removeCondition = (i: number) =>
    setConditions((prev) => prev.filter((_, idx) => idx !== i));

  const getConditionValue = (field: string): string =>
    conditions.find((c) => c.field === field)?.value ?? "";
  const setConditionValue = (field: string, value: string) =>
    setConditions((prev) => {
      const idx = prev.findIndex((c) => c.field === field);
      if (idx === -1) return value ? [...prev, { field, value }] : prev;
      if (!value) return prev.filter((_, i) => i !== idx);
      return prev.map((c, i) => (i === idx ? { ...c, value } : c));
    });

  const previewRule = buildRule();

  return (
    <div className="space-y-4">

      <section aria-label="Trigger" className="space-y-3 rounded-xl border border-border bg-card p-4">
        <h3 className="text-[15px] font-semibold text-foreground">When does it run?</h3>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="rule-key">Rule name (key)</Label>
          <Input
            id="rule-key"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder="welcome-new-lead"
            disabled={isEdit}
          />
          {isEdit && (
            <p className="text-xs text-muted-foreground">
              The key is the rule&apos;s stable id - create a new rule to rename.
            </p>
          )}
        </div>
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
      </div>

      {trigger === "form_submitted" && (
        <div className="space-y-1.5">
          <Label>Form</Label>
          <Select
            value={getConditionValue("form_id")}
            onValueChange={(v) => setConditionValue("form_id", v)}
          >
            <SelectTrigger className="h-11">
              <SelectValue placeholder="Any form" />
            </SelectTrigger>
            <SelectContent>
              {formOptions.map((f) => (
                <SelectItem key={f.id} value={f.id}>
                  {f.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">Leave unset to fire for any form.</p>
        </div>
      )}

      {trigger === "trigger_link_clicked" && (
        <div className="space-y-1.5">
          <Label>Trigger link</Label>
          <Select
            value={getConditionValue("trigger_link_id")}
            onValueChange={(v) => setConditionValue("trigger_link_id", v)}
          >
            <SelectTrigger className="h-11">
              <SelectValue placeholder="Any link" />
            </SelectTrigger>
            <SelectContent>
              {triggerLinkOptions.map((l) => (
                <SelectItem key={l.id} value={l.id}>
                  {l.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">Leave unset to fire for any link.</p>
        </div>
      )}
      </section>

      <section aria-label="Conditions" className="space-y-2 rounded-xl border border-border bg-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[15px] font-semibold text-foreground">Only when…</h3>
          <Label>Conditions (all must match)</Label>
          <Button type="button" variant="outline" onClick={addCondition}>
            <Plus className="size-3.5" /> Add condition
          </Button>
        </div>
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
              onChange={(e) => setCondition(i, { field: e.target.value })}
              placeholder="field (e.g. source)"
              className="flex-1"
            />
            <span className="text-xs text-muted-foreground">equals</span>
            <Input
              value={c.value}
              onChange={(e) => setCondition(i, { value: e.target.value })}
              placeholder="value"
              className="flex-1"
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={() => removeCondition(i)}
              aria-label="Remove condition"
            >
              <Trash2 className="size-4 text-destructive" />
            </Button>
          </div>
        ))}
      </section>

      <section aria-label="Actions" className="space-y-2 rounded-xl border border-border bg-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[15px] font-semibold text-foreground">Do this, in order</h3>
          <Label>Actions (run in order)</Label>
          <Button type="button" variant="outline" onClick={addAction}>
            <Plus className="size-3.5" /> Add action
          </Button>
        </div>
        <div className="space-y-2.5">
          {actions.map((a, i) => (
            <ActionForm
              key={i}
              action={a}
              onChange={(next) => setAction(i, next)}
              onRemove={actions.length > 1 ? () => removeAction(i) : undefined}
              stageOptions={stageOptions}
              triggerLinks={triggerLinkOptions}
            />
          ))}
        </div>
      </section>

      <section aria-label="Enabled and save" className="space-y-3 rounded-xl border border-border bg-card p-4">
      <label className="flex items-center justify-between rounded-lg border border-border px-3 py-2.5">
        <span className="text-sm font-medium text-foreground">Enabled</span>
        <Switch checked={enabled} onCheckedChange={setEnabled} />
      </label>

      <div className="rounded-lg border border-border">
        <button
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="flex w-full items-center justify-between px-3 py-2 text-xs font-medium text-muted-foreground hover:bg-muted/40"
        >
          Advanced - view stored JSON (read-only)
          <ChevronDown
            className={cn("size-4 transition-transform", showAdvanced && "rotate-180")}
          />
        </button>
        {showAdvanced && (
          <pre className="max-h-72 overflow-auto border-t border-border bg-muted/30 p-3 font-mono text-xs text-foreground">
            {JSON.stringify(previewRule, null, 2)}
          </pre>
        )}
      </div>

      <div className="flex items-center justify-between gap-2">
        {error ? (
          <p className="text-xs font-medium text-destructive">{error}</p>
        ) : (
          <span />
        )}
        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="button" onClick={handleSave} disabled={saving}>
            {saving ? "Saving…" : isEdit ? "Save rule" : "Create rule"}
          </Button>
        </div>
      </div>
      </section>
    </div>
  );
}

function timingSummary(action: AutomationAction): string {
  switch (currentTiming(action)) {
    case "before_start_minutes":
      return `${Number(action.before_start_minutes ?? 0)} min before appointment`;
    case "at":
      return `at ${String(action.at ?? " - ")}`;
    default:
      return `after ${Number(action.delay_minutes ?? 0)} min`;
  }
}

export function actionSummary(action: AutomationAction): string {
  switch (action.type) {
    case "add_tag":
      return String(action.tag ?? "") || "(no tag)";
    case "send_sms":
      return truncate(String(action.body ?? "")) || "(empty message)";
    case "send_email":
      return String(action.subject_template ?? "") || "(no subject)";
    case "move_stage":
      return String(action.stage_name ?? "") || "(no stage)";
    case "notify":
      return (
        truncate(String(action.title || action.body_template || "")) ||
        "(empty alert)"
      );
    case "webhook":
    case "http_request":
      return String(action.url ?? "") || "(no URL)";
    case "cancel_scheduled":
      return String(action.dedupe_key ?? "") || "(no key)";
    case "schedule":
      return timingSummary(action);
    default:
      return ACTION_TYPE_LABELS[action.type] ?? action.type;
  }
}

function truncate(s: string, n = 60): string {
  const flat = s.replace(/\s+/g, " ").trim();
  return flat.length > n ? `${flat.slice(0, n - 1)}…` : flat;
}

export function validateAction(action: AutomationAction, nested: boolean): string | null {
  const allowed = nested ? SCHEDULABLE_ACTION_TYPES : ACTION_TYPES;
  if (!allowed.includes(action.type)) return `Unknown action type "${action.type}".`;
  const needStr = (f: string): string | null => {
    const v = action[f];
    return typeof v === "string" && v.trim() ? null : `${ACTION_TYPE_LABELS[action.type]} needs "${f}".`;
  };
  switch (action.type) {
    case "add_tag":
      return needStr("tag");
    case "send_sms":
      return needStr("body");
    case "send_email":
      return needStr("subject_template") || needStr("body_template");
    case "move_stage":
      return needStr("stage_name");
    case "notify":
      return needStr("body_template");
    case "webhook": {
      const e = needStr("url");
      if (e) return e;
      return String(action.url).startsWith("http") ? null : "Webhook URL must be http(s).";
    }
    case "http_request": {
      const e = needStr("url");
      if (e) return e;
      if (!String(action.url).startsWith("http")) return "HTTP request URL must be http(s).";
      return null;
    }
    case "cancel_scheduled":
      return needStr("dedupe_key");
    case "schedule": {
      const timings = ["delay_minutes", "at", "before_start_minutes"].filter(
        (k) => action[k] != null && action[k] !== ""
      );
      if (timings.length !== 1)
        return "Wait/schedule needs exactly one of delay, before-appointment, or fixed time.";
      const inner = action.action as AutomationAction | undefined;
      if (!inner || typeof inner !== "object") return "Wait/schedule needs a nested action.";
      return validateAction(inner, true);
    }
    default:
      return null;
  }
}
