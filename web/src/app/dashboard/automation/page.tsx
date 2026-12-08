"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlarmClock,
  GitBranch,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
  Workflow as WorkflowIcon,
} from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { AUTOMATION_TABS } from "@/lib/section-tabs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SegmentedControl } from "@/components/ui/segmented-control";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { Switch } from "@/components/ui/switch";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { apiFetch, ApiError } from "@/lib/api";
import { ContentState } from "@/components/ui/content-state";
import type { PageLoadState } from "@/lib/use-page-data";
import {
  RuleEditor,
  ACTION_TYPE_LABELS,
  type AutomationRule,
  type StageOption,
} from "@/components/automation/rule-editor";
import dynamic from "next/dynamic";
import { WorkflowCanvas } from "@/components/automation/workflow-canvas";
import type { Workflow } from "@/components/automation/workflow-graph-layout";
import { useFeatureFlags } from "@/lib/use-feature-flags";

const WorkflowGraphCanvas = dynamic(
  () =>
    import("@/components/automation/workflow-graph-canvas").then(
      (m) => m.WorkflowGraphCanvas
    ),
  {
    ssr: false,
    loading: () => <div className="h-96 w-full animate-pulse rounded-lg bg-muted" />,
  }
);

type Rule = AutomationRule;

type RulesOut = {
  rules: Rule[];
  triggers: string[];
  action_types: string[];
};

type WorkflowsOut = {
  workflows: Workflow[];
  triggers: string[];
  node_types: string[];
  condition_fields: string[];
  condition_ops: string[];
};

type ScheduledItem = {
  id: string;
  run_at: string;
  status: string;
  action_type: string | null;
  dedupe_key: string | null;
  rule_key: string | null;
  attempts: number;
  last_error: string | null;
  contact_id: string | null;
  contact_name: string | null;
  created_at: string;
};

type PipelineOut = {
  id: string;
  name: string;
  stages: { id: string; name: string }[];
};

function actionChip(action: { type: string }): string {
  const label = ACTION_TYPE_LABELS[action.type] ?? action.type;
  if (action.type === "schedule") {
    const nested = (action as { action?: { type?: string } }).action;
    if (nested?.type) {
      return `${label} → ${ACTION_TYPE_LABELS[nested.type] ?? nested.type}`;
    }
  }
  return label;
}

function formatRunAt(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export default function AutomationPage() {
  const { flagOn } = useFeatureFlags();
  const branchingEnabled = flagOn("workflows.branching");

  const [view, setView] = useState<"workflows" | "branching" | "upcoming">("workflows");

  const [rules, setRules] = useState<Rule[]>([]);
  const [triggers, setTriggers] = useState<string[]>([]);
  const [loadingRules, setLoadingRules] = useState(true);
  const [rulesError, setRulesError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [wfTriggers, setWfTriggers] = useState<string[]>([]);
  const [loadingWorkflows, setLoadingWorkflows] = useState(false);
  const [workflowsError, setWorkflowsError] = useState<string | null>(null);
  const [savingWorkflows, setSavingWorkflows] = useState(false);
  const [wfSaveError, setWfSaveError] = useState<string | null>(null);

  const [openWorkflowId, setOpenWorkflowId] = useState<string | null>(null);

  const [editor, setEditor] = useState<{ rule: Rule | null } | null>(null);

  const [canvasKey, setCanvasKey] = useState<string | null>(null);

  const [stageOptions, setStageOptions] = useState<StageOption[]>([]);

  const [scheduled, setScheduled] = useState<ScheduledItem[]>([]);
  const [scheduledStatus, setScheduledStatus] = useState("pending");
  const [loadingScheduled, setLoadingScheduled] = useState(false);
  const [scheduledError, setScheduledError] = useState<string | null>(null);

  const loadRules = useCallback(async () => {
    setLoadingRules(true);
    setRulesError(null);
    try {
      const data = await apiFetch<RulesOut>("/api/v1/automations/rules");
      setRules(data.rules);
      setTriggers(data.triggers);
    } catch {
      setRulesError("Couldn't load automation rules.");
      toast.error("Failed to load automation rules");
    } finally {
      setLoadingRules(false);
    }
  }, []);

  const loadStages = useCallback(async () => {
    try {
      const pipelines = await apiFetch<PipelineOut[]>("/api/v1/pipelines");
      const opts: StageOption[] = [];
      for (const p of pipelines) {
        for (const s of p.stages ?? []) {
          opts.push({ pipeline: p.name, name: s.name });
        }
      }
      setStageOptions(opts);
    } catch {

    }
  }, []);

  const loadScheduled = useCallback(async (status: string) => {
    setLoadingScheduled(true);
    setScheduledError(null);
    try {
      const data = await apiFetch<{ items: ScheduledItem[] }>(
        `/api/v1/automations/scheduled?status=${encodeURIComponent(status)}`
      );
      setScheduled(data.items);
    } catch {
      setScheduledError("Couldn't load scheduled actions.");
      toast.error("Failed to load scheduled actions");
    } finally {
      setLoadingScheduled(false);
    }
  }, []);

  const loadWorkflows = useCallback(async () => {
    setLoadingWorkflows(true);
    setWorkflowsError(null);
    try {
      const data = await apiFetch<WorkflowsOut>("/api/v1/automations/workflows");
      setWorkflows(data.workflows);
      setWfTriggers(data.triggers);
    } catch {
      setWorkflowsError("Couldn't load branching workflows.");
      toast.error("Failed to load workflows");
    } finally {
      setLoadingWorkflows(false);
    }
  }, []);

  const rulesState: PageLoadState<Rule[]> = loadingRules
    ? { status: "loading" }
    : rulesError
      ? { status: "error", error: rulesError, retry: () => void loadRules() }
      : rules.length === 0
        ? { status: "empty", retry: () => void loadRules() }
        : { status: "success", data: rules, retry: () => void loadRules() };

  const scheduledState: PageLoadState<ScheduledItem[]> = loadingScheduled
    ? { status: "loading" }
    : scheduledError
      ? { status: "error", error: scheduledError, retry: () => void loadScheduled(scheduledStatus) }
      : scheduled.length === 0
        ? { status: "empty", retry: () => void loadScheduled(scheduledStatus) }
        : { status: "success", data: scheduled, retry: () => void loadScheduled(scheduledStatus) };

  useEffect(() => {
    void loadRules();
    void loadStages();
  }, [loadRules, loadStages]);

  useEffect(() => {
    if (view === "upcoming") void loadScheduled(scheduledStatus);
  }, [view, scheduledStatus, loadScheduled]);

  useEffect(() => {
    if (view === "branching" && branchingEnabled) void loadWorkflows();
  }, [view, branchingEnabled, loadWorkflows]);

  useEffect(() => {
    if (view === "branching" && !branchingEnabled) setView("workflows");
  }, [view, branchingEnabled]);

  const saveRules = useCallback(
    async (next: Rule[]): Promise<Rule[] | null> => {
      setSaving(true);
      try {
        const data = await apiFetch<RulesOut>("/api/v1/automations/rules", {
          method: "PUT",
          body: JSON.stringify({ rules: next }),
        });
        setRules(data.rules);
        return data.rules;
      } catch (err) {
        const msg = err instanceof ApiError ? err.message : "Failed to save rules";
        toast.error(msg);
        return null;
      } finally {
        setSaving(false);
      }
    },
    []
  );

  const toggleRule = async (key: string, enabled: boolean) => {
    const next = rules.map((r) => (r.key === key ? { ...r, enabled } : r));
    setRules(next);
    const confirmed = await saveRules(next);
    if (confirmed === null) {
      void loadRules();
    } else {
      toast.success(enabled ? "Rule enabled" : "Rule disabled");
    }
  };

  const saveRule = async (rule: Rule) => {
    const existingIdx = rules.findIndex((r) => r.key === rule.key);
    let next: Rule[];
    if (editor?.rule && editor.rule.key === rule.key && existingIdx >= 0) {
      next = rules.map((r, i) => (i === existingIdx ? rule : r));
    } else if (existingIdx >= 0) {

      toast.error(`A rule named "${rule.key}" already exists.`);
      return;
    } else {
      next = [...rules, rule];
    }
    const confirmed = await saveRules(next);
    if (confirmed !== null) {
      toast.success("Rule saved");
      setEditor(null);
    }
  };

  const saveRuleFromCanvas = async (rule: Rule) => {
    const idx = rules.findIndex((r) => r.key === rule.key);
    const next = idx >= 0 ? rules.map((r, i) => (i === idx ? rule : r)) : [...rules, rule];
    const confirmed = await saveRules(next);
    if (confirmed !== null) {
      toast.success("Workflow saved");
      setCanvasKey(null);
    }
  };

  const deleteRule = async (key: string) => {
    if (!window.confirm(`Delete the "${key}" automation? This cannot be undone.`)) return;
    const next = rules.filter((r) => r.key !== key);
    const confirmed = await saveRules(next);
    if (confirmed !== null) toast.success("Rule deleted");
    else void loadRules();
  };

  const saveWorkflows = useCallback(
    async (next: Workflow[]): Promise<Workflow[] | null> => {
      setSavingWorkflows(true);
      setWfSaveError(null);
      try {
        const data = await apiFetch<WorkflowsOut>("/api/v1/automations/workflows", {
          method: "PUT",
          body: JSON.stringify({ workflows: next }),
        });
        setWorkflows(data.workflows);
        return data.workflows;
      } catch (err) {

        const msg = err instanceof ApiError ? err.message : "Failed to save workflows";
        setWfSaveError(msg);
        toast.error(msg);
        return null;
      } finally {
        setSavingWorkflows(false);
      }
    },
    []
  );

  const saveWorkflowFromCanvas = async (wf: Workflow) => {
    const idx = workflows.findIndex((w) => w.id === wf.id);
    const next =
      idx >= 0 ? workflows.map((w, i) => (i === idx ? wf : w)) : [...workflows, wf];
    const confirmed = await saveWorkflows(next);
    if (confirmed !== null) {
      toast.success("Workflow saved");
      setOpenWorkflowId(null);
    }
  };

  const deleteWorkflow = async (id: string) => {
    if (!window.confirm("Delete this workflow? This cannot be undone.")) return;
    const next = workflows.filter((w) => w.id !== id);
    const confirmed = await saveWorkflows(next);
    if (confirmed !== null) toast.success("Workflow deleted");
  };

  const toggleWorkflow = async (id: string, enabled: boolean) => {
    const next = workflows.map((w) => (w.id === id ? { ...w, enabled } : w));
    setWorkflows(next);
    const confirmed = await saveWorkflows(next);
    if (confirmed === null) void loadWorkflows();
    else toast.success(enabled ? "Workflow enabled" : "Workflow disabled");
  };

  const newWorkflow = () => {
    const id = `wf_${Date.now().toString(36)}`;
    const draft: Workflow = {
      id,
      name: "New workflow",
      enabled: false,
      trigger: wfTriggers[0] ?? "lead_created",
      entry: undefined,
      nodes: {},
    };
    setWorkflows((prev) => [...prev, draft]);
    setOpenWorkflowId(id);
  };

  const editorTitle = useMemo(
    () => (editor?.rule ? `Edit ${editor.rule.key}` : "New workflow"),
    [editor]
  );

  const canvasRule = useMemo(
    () => (canvasKey ? (rules.find((r) => r.key === canvasKey) ?? null) : null),
    [canvasKey, rules]
  );

  const openWorkflow = useMemo(
    () => (openWorkflowId ? (workflows.find((w) => w.id === openWorkflowId) ?? null) : null),
    [openWorkflowId, workflows]
  );

  const workflowsState: PageLoadState<Workflow[]> = loadingWorkflows
    ? { status: "loading" }
    : workflowsError
      ? { status: "error", error: workflowsError, retry: () => void loadWorkflows() }
      : workflows.length === 0
        ? { status: "empty", retry: () => void loadWorkflows() }
        : { status: "success", data: workflows, retry: () => void loadWorkflows() };

  return (
    <>
      <PageHeader title="Automation" tabs={AUTOMATION_TABS} activeTab="Automation" />

      {!openWorkflow && !canvasRule && (
        <div className="shrink-0 px-3 pt-3 sm:px-5 sm:pt-5">
          <SegmentedControl
            options={[
              { value: "workflows", label: "Workflows" },

              ...(branchingEnabled
                ? [{ value: "branching", label: "Workflows (beta)" }]
                : []),
              { value: "upcoming", label: "Upcoming" },
            ]}
            value={view}
            onValueChange={(v) => {

              if (v === "branching") setOpenWorkflowId(null);
              setView(v as "workflows" | "branching" | "upcoming");
            }}
            aria-label="Automation view"
          />
        </div>
      )}
      <div className="flex-1 overflow-y-auto p-3 sm:p-5">
        {openWorkflow ? (
          <div className="w-full">
            <WorkflowGraphCanvas
              workflow={openWorkflow}
              triggers={wfTriggers.length ? wfTriggers : triggers}
              stageOptions={stageOptions}
              saving={savingWorkflows}
              serverError={wfSaveError}
              onSave={(wf) => void saveWorkflowFromCanvas(wf)}
              onBack={() => {

                setWorkflows((prev) =>
                  prev.filter(
                    (w) => w.id !== openWorkflow.id || Object.keys(w.nodes).length > 0
                  )
                );
                setOpenWorkflowId(null);
                setWfSaveError(null);
              }}
            />
          </div>
        ) : canvasRule ? (
          <div className="w-full max-w-5xl">
            <WorkflowCanvas
              rule={canvasRule}
              triggers={triggers}
              stageOptions={stageOptions}
              saving={saving}
              onSave={(r) => void saveRuleFromCanvas(r)}
              onBack={() => setCanvasKey(null)}
            />
          </div>
        ) : view === "branching" ? (
          <div className="w-full space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1">
                <h2 className="text-lg font-bold text-foreground">
                  Branching workflows{" "}
                  <Badge variant="secondary" className="ml-1 align-middle">
                    beta
                  </Badge>

                </h2>
                <p className="text-xs text-muted-foreground">
                  Node-graph workflows with if/else branches, waits, and jumps - the advanced
                  builder. Runs alongside the linear rules above.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"

                  onClick={() => void loadWorkflows()}
                  disabled={loadingWorkflows}
                >
                  <RefreshCw className="size-4" /> Refresh
                </Button>
                <Button  onClick={newWorkflow}>
                  <Plus className="size-4" /> New workflow
                </Button>
              </div>
            </div>

            <div className="overflow-hidden rounded-xl border border-border bg-card">
              <ContentState
                state={workflowsState}
                variant="table"
                skeletonRows={3}
                empty={{
                  icon: <GitBranch className="size-5" />,
                  title: "No branching workflows yet",
                  description:
                    "Branching workflows are node-graphs (trigger → if/else branches → waits → actions) that re-merge. Click “New workflow” to build one on the visual canvas.",
                }}
              >
                {(list) => (
                  <>

                  <ul className="divide-y divide-border md:hidden">
                    {list.map((wf) => (
                      <li key={wf.id} className="flex flex-col gap-2 p-4">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <button
                              type="button"
                              onClick={() => setOpenWorkflowId(wf.id)}
                              className="truncate text-left text-sm font-semibold text-foreground hover:text-primary hover:underline"
                            >
                              {wf.name || wf.id}
                            </button>
                            <p className="mt-0.5 text-xs text-muted-foreground">
                              {wf.trigger ?? wf.event ?? "No trigger"} · {Object.keys(wf.nodes ?? {}).length} nodes
                            </p>
                          </div>
                          <Switch
                            checked={wf.enabled !== false}
                            onCheckedChange={(checked) =>
                              void toggleWorkflow(wf.id, checked)
                            }
                            disabled={savingWorkflows}
                            aria-label={`Toggle ${wf.name || wf.id}`}
                          />
                        </div>
                        <div className="flex items-center gap-1">
                          <Button
                            type="button"
                            variant="outline"

                            onClick={() => setOpenWorkflowId(wf.id)}
                          >
                            <GitBranch className="size-4" /> Open canvas
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            onClick={() => void deleteWorkflow(wf.id)}
                            aria-label={`Delete ${wf.name || wf.id}`}
                          >
                            <Trash2 className="size-4 text-destructive" />
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                  <div className="hidden md:block">
                  <Table className="w-full">
                    <TableHeader>
                      <TableRow className="hover:bg-transparent">
                        <TableHead className="px-4">Name</TableHead>
                        <TableHead className="px-4">Trigger</TableHead>
                        <TableHead className="px-4">Nodes</TableHead>
                        <TableHead className="px-4">Enabled</TableHead>
                        <TableHead className="px-4 text-right">Edit</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {list.map((wf) => (
                        <TableRow key={wf.id} className="group">
                          <TableCell className="px-4 py-3 font-medium text-foreground">
                            <button
                              type="button"
                              onClick={() => setOpenWorkflowId(wf.id)}
                              className="text-left hover:text-primary hover:underline"
                            >
                              {wf.name || wf.id}
                            </button>
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <Badge variant="secondary">
                              {wf.trigger ?? wf.event ?? " - "}
                            </Badge>
                          </TableCell>
                          <TableCell className="px-4 py-3 text-muted-foreground">
                            {Object.keys(wf.nodes ?? {}).length}
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <Switch
                              checked={wf.enabled !== false}
                              onCheckedChange={(checked) =>
                                void toggleWorkflow(wf.id, checked)
                              }
                              disabled={savingWorkflows}
                              aria-label={`Toggle ${wf.name || wf.id}`}
                            />
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <div className="flex items-center justify-end gap-1 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100 focus-within:opacity-100">
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                onClick={() => setOpenWorkflowId(wf.id)}
                                aria-label={`Open ${wf.name || wf.id} canvas`}
                                title="Open visual canvas"
                              >
                                <GitBranch className="size-4" />
                              </Button>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                onClick={() => void deleteWorkflow(wf.id)}
                                aria-label={`Delete ${wf.name || wf.id}`}
                              >
                                <Trash2 className="size-4 text-destructive" />
                              </Button>
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  </div>
                  </>
                )}
              </ContentState>
            </div>
          </div>
        ) : view === "workflows" ? (
          <div className="w-full space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1">
                <h2 className="text-lg font-bold text-foreground">Workflows list</h2>
                <p className="text-xs text-muted-foreground">
                  Trigger → action rules that run natively in the CRM.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"

                  onClick={() => void loadRules()}
                  disabled={loadingRules}
                >
                  <RefreshCw className="size-4" /> Refresh
                </Button>
                <Button  onClick={() => setEditor({ rule: null })}>
                  <Plus className="size-4" /> New workflow
                </Button>
              </div>
            </div>

            <div className="overflow-hidden rounded-xl border border-border bg-card">
              <ContentState
                state={rulesState}
                variant="table"
                skeletonRows={4}
                empty={{
                  icon: <WorkflowIcon className="size-5" />,
                  title: "No automation rules yet",
                  description:
                    "Rules are trigger → action pairs (tagging, SMS, reminders, webhooks) that run natively in the CRM. Click “New workflow” to build your first one with structured forms.",
                }}
              >
                {(ruleList) => (
                  <>

                  <ul className="divide-y divide-border md:hidden">
                    {ruleList.map((rule) => (
                      <li key={rule.key} className="flex flex-col gap-2 p-4">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <button
                              type="button"
                              onClick={() => setCanvasKey(rule.key)}
                              className="truncate text-left text-sm font-semibold text-foreground hover:text-primary hover:underline"
                            >
                              {rule.key}
                            </button>
                            <p className="mt-0.5 text-xs text-muted-foreground">
                              {rule.trigger ?? rule.event ?? "No trigger"} · {rule.actions.length} action{rule.actions.length === 1 ? "" : "s"}
                            </p>
                          </div>
                          <Switch
                            checked={rule.enabled !== false}
                            onCheckedChange={(checked) =>
                              void toggleRule(rule.key, checked)
                            }
                            disabled={saving}
                            aria-label={`Toggle ${rule.key}`}
                          />
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {rule.actions.map((a, i) => (
                            <Badge key={i} variant="outline">
                              {actionChip(a)}
                            </Badge>
                          ))}
                        </div>
                        <div className="flex items-center gap-1">
                          <Button
                            type="button"
                            variant="outline"

                            onClick={() => setCanvasKey(rule.key)}
                          >
                            <GitBranch className="size-4" /> Canvas
                          </Button>
                          <Button
                            type="button"
                            variant="outline"

                            onClick={() => setEditor({ rule })}
                          >
                            <Pencil className="size-4" /> Form
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            onClick={() => void deleteRule(rule.key)}
                            aria-label={`Delete ${rule.key}`}
                          >
                            <Trash2 className="size-4 text-destructive" />
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                  <div className="hidden md:block">
                  <Table className="w-full">
                    <TableHeader>
                      <TableRow className="hover:bg-transparent">
                        <TableHead className="px-4">Name</TableHead>
                        <TableHead className="px-4">Trigger</TableHead>
                        <TableHead className="px-4">Actions</TableHead>
                        <TableHead className="px-4">Enabled</TableHead>
                        <TableHead className="px-4 text-right">Edit</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {ruleList.map((rule) => (
                        <TableRow key={rule.key} className="group">
                          <TableCell className="px-4 py-3 font-medium text-foreground">
                            <button
                              type="button"
                              onClick={() => setCanvasKey(rule.key)}
                              className="text-left hover:text-primary hover:underline"
                            >
                              {rule.key}
                            </button>
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <Badge variant="secondary">
                              {rule.trigger ?? rule.event ?? " - "}
                            </Badge>
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <div className="flex flex-wrap gap-1.5">
                              {rule.actions.map((a, i) => (
                                <Badge key={i} variant="outline">
                                  {actionChip(a)}
                                </Badge>
                              ))}
                            </div>
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <Switch
                              checked={rule.enabled !== false}
                              onCheckedChange={(checked) =>
                                void toggleRule(rule.key, checked)
                              }
                              disabled={saving}
                              aria-label={`Toggle ${rule.key}`}
                            />
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <div className="flex items-center justify-end gap-1 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100 focus-within:opacity-100">
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                onClick={() => setCanvasKey(rule.key)}
                                aria-label={`Open ${rule.key} canvas`}
                                title="Open visual canvas"
                              >
                                <GitBranch className="size-4" />
                              </Button>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                onClick={() => setEditor({ rule })}
                                aria-label={`Edit ${rule.key}`}
                                title="Edit (form)"
                              >
                                <Pencil className="size-4" />
                              </Button>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                onClick={() => void deleteRule(rule.key)}
                                aria-label={`Delete ${rule.key}`}
                              >
                                <Trash2 className="size-4 text-destructive" />
                              </Button>
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  </div>
                  </>
                )}
              </ContentState>
            </div>
          </div>
        ) : (
          <div className="w-full space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1">
                <h2 className="text-lg font-bold text-foreground">
                  Scheduled actions
                </h2>
                <p className="text-xs text-muted-foreground">
                  Reminders and deferred actions queued before they run.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={scheduledStatus}
                  onChange={(e) => setScheduledStatus(e.target.value)}
                  aria-label="Queue status"
                  className="h-11 rounded-lg border border-input bg-card px-2 text-sm outline-none focus-visible:border-ring"
                >
                  <option value="pending">Pending</option>
                  <option value="done">Done</option>
                  <option value="canceled">Canceled</option>
                  <option value="failed">Failed</option>
                  <option value="all">All</option>
                </select>
                <Button
                  variant="outline"

                  onClick={() => void loadScheduled(scheduledStatus)}
                  disabled={loadingScheduled}
                >
                  <RefreshCw className="size-4" /> Refresh
                </Button>
              </div>
            </div>

            <div className="overflow-hidden rounded-xl border border-border bg-card">
              <ContentState
                state={scheduledState}
                variant="table"
                skeletonRows={4}
                empty={{
                  icon: <AlarmClock className="size-5" />,
                  title: `Nothing ${scheduledStatus === "all" ? "scheduled" : scheduledStatus}`,
                }}
              >
                {(items) => (
                  <>

                  <ul className="divide-y divide-border md:hidden">
                    {items.map((item) => (
                      <li key={item.id} className="flex flex-col gap-1.5 p-4">
                        <div className="flex items-start justify-between gap-2">
                          <p className="text-sm font-semibold text-foreground">
                            {formatRunAt(item.run_at)}
                          </p>
                          <Badge
                            variant={
                              item.status === "pending"
                                ? "secondary"
                                : item.status === "done"
                                  ? "success"
                                  : item.status === "failed"
                                    ? "destructive"
                                    : "outline"
                            }
                          >
                            {item.status}
                          </Badge>
                        </div>
                        <p className="text-xs text-muted-foreground">
                          {[ACTION_TYPE_LABELS[item.action_type ?? ""] ?? item.action_type ?? "Action", item.contact_name ?? null, item.rule_key ?? null].filter(Boolean).join(" · ")}
                        </p>
                        {item.last_error && (
                          <p className="truncate text-xs text-destructive" title={item.last_error}>
                            {item.last_error.slice(0, 60)}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                  <div className="hidden md:block">
                  <Table className="w-full">
                    <TableHeader>
                      <TableRow className="hover:bg-transparent">
                        <TableHead className="px-4">Runs at</TableHead>
                        <TableHead className="px-4">Action</TableHead>
                        <TableHead className="px-4">Contact</TableHead>
                        <TableHead className="px-4">Rule</TableHead>
                        <TableHead className="px-4">Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {items.map((item) => (
                        <TableRow key={item.id}>
                          <TableCell className="px-4 py-3 text-foreground">
                            {formatRunAt(item.run_at)}
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <Badge variant="outline">
                              {ACTION_TYPE_LABELS[item.action_type ?? ""] ??
                                item.action_type ??
                                " - "}
                            </Badge>
                            {item.dedupe_key && (
                              <span className="ml-2 text-xs text-muted-foreground">
                                {item.dedupe_key}
                              </span>
                            )}
                          </TableCell>
                          <TableCell className="px-4 py-3 text-foreground">
                            {item.contact_name ?? " - "}
                          </TableCell>
                          <TableCell className="px-4 py-3 text-muted-foreground">
                            {item.rule_key ?? " - "}
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <Badge
                              variant={
                                item.status === "pending"
                                  ? "secondary"
                                  : item.status === "done"
                                    ? "success"
                                    : item.status === "failed"
                                      ? "destructive"
                                      : "outline"
                              }
                            >
                              {item.status}
                            </Badge>
                            {item.last_error && (
                              <span
                                className="ml-2 text-xs text-destructive"
                                title={item.last_error}
                              >
                                {item.last_error.slice(0, 60)}
                              </span>
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  </div>
                  </>
                )}
              </ContentState>
            </div>
          </div>
        )}
      </div>

      <SlideOverPanel
        open={editor !== null}
        onClose={() => setEditor(null)}
        title={editorTitle}
        subtitle="Trigger → conditions → actions"
        width="lg"
      >
        {editor !== null && (
          <RuleEditor
            rule={editor.rule}
            triggers={triggers}
            stageOptions={stageOptions}
            saving={saving}
            onSave={(r) => void saveRule(r)}
            onCancel={() => setEditor(null)}
          />
        )}
      </SlideOverPanel>
    </>
  );
}
