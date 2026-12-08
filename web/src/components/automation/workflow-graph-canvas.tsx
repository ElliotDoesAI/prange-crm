"use client";

import * as React from "react";
import {
  ArrowLeft,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  Clock,
  Copy,
  CornerDownRight,
  FileText,
  PieChart,
  Hand,
  Maximize2,
  MessageSquare,
  Pencil,
  Plus,
  Redo2,
  Search,
  Settings2,
  Sparkles,
  Trash2,
  Undo2,
  Zap,
  ZoomIn,
  ZoomOut,
} from "lucide-react";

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
  TRIGGER_LABELS,
  actionSummary,
  type AutomationAction,
  type StageOption,
} from "@/components/automation/rule-editor";
import {
  CANVAS_ACTION_ICONS as NODE_ICONS,
  CANVAS_ACTION_TINT as ACTION_TINT,
  InsertPlus,
  PaletteButton,
} from "@/components/automation/canvas-primitives";
import {
  computeLayout,
  outgoingEdges,
  orphanNodeIds,
  type GraphLayout,
  type Workflow,
  type WorkflowNode,
  type WorkflowSegment,
  type WorkflowCondition,
} from "@/components/automation/workflow-graph-layout";

const PALETTE_ACTION_TYPES = [
  "add_tag",
  "send_email",
  "move_stage",
  "webhook",
  "http_request",
] as const;

const NODE_TINTS: Record<string, string> = {
  if_else: "bg-panel-3 text-muted-foreground",
  wait: "bg-warning-bg text-warning-text",
  goto: "bg-panel-2 text-muted-foreground",
};

const COL_WIDTH = 260;
const COL_GAP = 64;
const NODE_HEIGHT = 60;
const NODE_FOOTER = 30;
const CARD_HEIGHT = NODE_HEIGHT + NODE_FOOTER;
const ROW_GAP = 76;
const ROW_HEIGHT = CARD_HEIGHT + ROW_GAP;

function nodeLabel(node: WorkflowNode): string {
  if (node.name && node.name.trim()) return node.name;
  if (node.type === "if_else") return "If / Else";
  if (node.type === "wait") return "Wait";
  if (node.type === "goto") return "Go to";
  return ACTION_TYPE_LABELS[node.type] ?? node.type;
}

function waitSummary(node: WorkflowNode): string {
  if (node.before_start_minutes != null)
    return `${node.before_start_minutes} min before appointment`;
  if (node.at != null && node.at !== "") return `at ${node.at}`;
  return `after ${node.delay_minutes ?? 0} min`;
}

function nodeSummary(node: WorkflowNode, nodes: Record<string, WorkflowNode>): string {
  if (node.type === "if_else") {
    const n = (node.segments ?? []).length;
    return `${n} branch${n === 1 ? "" : "es"}${node.default_next ? " + else" : ""}`;
  }
  if (node.type === "wait") return waitSummary(node);
  if (node.type === "goto") {
    const target = node.target ? nodes[node.target] : undefined;
    return target ? `→ ${nodeLabel(target)}` : "→ (no target)";
  }
  return actionSummary(node as AutomationAction);
}

function GraphNodeCard({
  node,
  nodes,
  selected,
  disabled,
  isMerge,
  onClick,
  onRemove,
  onDuplicate,
}: {
  node: WorkflowNode;
  nodes: Record<string, WorkflowNode>;
  selected?: boolean;
  disabled?: boolean;
  isMerge?: boolean;
  onClick?: () => void;
  onRemove?: () => void;
  onDuplicate?: () => void;
}) {
  const Icon = NODE_ICONS[node.type] ?? Settings2;
  const tint = NODE_TINTS[node.type] ?? ACTION_TINT;

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onClick}
      onKeyDown={(e) => {
        if (onClick && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          onClick();
        }
      }}
      className={cn(

        "group relative w-full overflow-hidden rounded-xl border bg-card text-left transition-all",
        "cursor-pointer",
        selected
          ? "border-primary ring-2 ring-primary/30"
          : "border-border hover:border-primary/40"
      )}
    >
      <div className="flex items-start gap-3 px-3.5 py-3" style={{ minHeight: NODE_HEIGHT }}>
        <div className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", tint)}>
          <Icon className="size-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-1.5">

            <span className="text-sm font-semibold leading-snug text-foreground line-clamp-2">
              {nodeLabel(node)}
            </span>
            {isMerge && (
              <span className="rounded bg-panel-3 px-1 py-px text-xs font-medium text-muted-foreground">
                merge
              </span>
            )}
          </div>
          <div className="truncate text-xs text-muted-foreground">
            {nodeSummary(node, nodes)}
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between border-t border-border/70 bg-muted/30 px-3 py-1.5 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100 focus-within:opacity-100">
        <div className="flex items-center gap-1">
          {onDuplicate && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onDuplicate();
              }}
              aria-label={`Duplicate ${nodeLabel(node)}`}
              className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <Copy className="size-3.5" />
            </button>
          )}
          {onRemove && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onRemove();
              }}
              aria-label={`Remove ${nodeLabel(node)}`}
              className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-destructive"
            >
              <Trash2 className="size-3.5" />
            </button>
          )}
        </div>
        <span className="inline-flex items-center gap-1 text-xs font-medium text-primary">
          <BarChart3 className="size-3.5" /> Stats
        </span>
      </div>
    </div>
  );
}

function cellX(column: number): number {
  return column * (COL_WIDTH + COL_GAP);
}
function cellCenterX(column: number): number {
  return cellX(column) + COL_WIDTH / 2;
}
function rowTopY(depth: number): number {
  return depth * ROW_HEIGHT;
}

function GraphGrid({
  workflow,
  layout,
  selectedId,
  onSelectNode,
  onRemoveNode,
  onInsertAfter,
}: {
  workflow: Workflow;
  layout: GraphLayout;
  selectedId: string | null;
  onSelectNode: (id: string) => void;
  onRemoveNode: (id: string) => void;
  onInsertAfter: (afterId: string, edgeLabel?: string) => void;
}) {
  const enabled = workflow.enabled !== false;
  const colByDepth = new Map<string, { depth: number; column: number }>();
  for (const p of layout.placed) {
    colByDepth.set(p.node.id, { depth: p.depth, column: p.column });
  }

  const height = rowTopY(layout.maxDepth) + CARD_HEIGHT + ROW_GAP + 8;
  const width = cellX(layout.maxColumn) + COL_WIDTH;

  const entryCol = colByDepth.get(workflow.entry ?? "")?.column ?? 0;
  const trunkCenter = cellCenterX(entryCol);

  const connectors = layout.edges
    .filter((e) => colByDepth.has(e.from) && colByDepth.has(e.to))
    .map((e) => {
      const a = colByDepth.get(e.from)!;
      const b = colByDepth.get(e.to)!;
      const x1 = cellCenterX(a.column);
      const y1 = rowTopY(a.depth) + CARD_HEIGHT;
      const x2 = cellCenterX(b.column);
      const y2 = rowTopY(b.depth);
      return { e, x1, y1, x2, y2 };
    });

  return (

    <div className="relative flex w-full justify-center pb-2">
      <div
        className="relative"
        style={{
          width,
          height,

          transform: `translateX(${width / 2 - trunkCenter}px)`,
        }}
      >

        <svg
          className="pointer-events-none absolute inset-0"
          width={width}
          height={height}
          aria-hidden
        >
          {connectors.map(({ e, x1, y1, x2, y2 }, i) => {

            const midY = y1 + (y2 - y1) / 2;
            const path =
              x1 === x2
                ? `M ${x1} ${y1} L ${x1} ${y2}`
                : `M ${x1} ${y1} L ${x1} ${midY} L ${x2} ${midY} L ${x2} ${y2}`;
            const isBranch = e.kind === "branch" || e.kind === "default";
            return (
              <g key={`${e.from}-${e.to}-${i}`}>
                <path
                  d={path}
                  fill="none"
                  stroke="hsl(215 16% 60%)"
                  strokeWidth={2.5}
                  strokeDasharray={e.kind === "default" ? "4 4" : undefined}
                />
                {isBranch && e.label && (
                  <foreignObject
                    x={(x1 + x2) / 2 - 44}
                    y={midY - 26}
                    width={88}
                    height={22}
                  >
                    <div className="flex justify-center">
                      <span className="max-w-full truncate rounded-full border border-border bg-card px-2 py-0.5 text-xs font-medium text-muted-foreground">
                        {e.label}
                      </span>
                    </div>
                  </foreignObject>
                )}
              </g>
            );
          })}
        </svg>

        {connectors.map(({ e, x1, y1, x2, y2 }, i) => {
          const midY = y1 + (y2 - y1) / 2;
          const cx = e.kind === "branch" || e.kind === "default" ? (x1 + x2) / 2 : x1;
          return (
            <InsertPlus
              key={`ins-${e.from}-${e.to}-${i}`}
              onClick={() => onInsertAfter(e.from, e.label)}
              style={{ left: cx, top: midY }}
              className="group/ins absolute z-10 -translate-x-1/2 -translate-y-1/2 hover:border-primary hover:bg-primary hover:text-white"
            />
          );
        })}

        {layout.placed.map((p) => {
          const node = p.node;
          const outs = outgoingEdges(node);
          const isTerminalAction =
            node.type !== "if_else" && node.type !== "goto" && outs.length === 0;
          return (
            <div
              key={node.id}
              className="absolute"
              style={{
                left: cellX(p.column),
                top: rowTopY(p.depth),
                width: COL_WIDTH,
              }}
            >
              <GraphNodeCard
                node={node}
                nodes={workflow.nodes}
                selected={selectedId === node.id}
                disabled={!enabled}
                isMerge={layout.mergeIds.has(node.id)}
                onClick={() => onSelectNode(node.id)}
                onRemove={node.id === workflow.entry ? undefined : () => onRemoveNode(node.id)}
              />

              {isTerminalAction && (
                <div className="flex flex-col items-center">
                  <span className="h-3 w-px bg-slate-400" />
                  <InsertPlus
                    onClick={() => onInsertAfter(node.id)}
                    className="hover:border-primary hover:bg-primary hover:text-white"
                  />
                  <span className="h-3 w-px bg-slate-400" />
                  <span className="rounded-full bg-muted px-3 py-0.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    End
                  </span>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

type PaletteKind = "if_else" | "wait" | "goto" | (typeof PALETTE_ACTION_TYPES)[number];

type Panel =
  | { kind: "settings" }
  | { kind: "node"; id: string }
  | { kind: "add"; afterId: string | null; edgeLabel?: string }
  | null;

let nodeSeq = 0;
function freshNodeId(existing: Record<string, WorkflowNode>): string {
  let id: string;
  do {
    nodeSeq += 1;
    id = `n${Date.now().toString(36)}${nodeSeq}`;
  } while (existing[id]);
  return id;
}

function defaultNodeFor(kind: PaletteKind, id: string): WorkflowNode {
  switch (kind) {
    case "if_else":
      return {
        id,
        type: "if_else",
        name: "If / Else",
        segments: [
          { label: "Branch 1", logic: "and", conditions: [], next: null },
        ],
        default_next: null,
      };
    case "wait":
      return { id, type: "wait", delay_minutes: 60, next: null };
    case "goto":
      return { id, type: "goto", target: undefined, next: null };
    case "add_tag":
      return { id, type: "add_tag", tag: "", next: null };
    case "send_email":
      return { id, type: "send_email", subject_template: "", body_template: "", next: null };
    case "move_stage":
      return { id, type: "move_stage", stage_name: "", next: null };
    case "webhook":
      return { id, type: "webhook", url: "", next: null };
    case "http_request":
      return { id, type: "http_request", url: "", method: "POST", next: null };
  }
}

export function WorkflowGraphCanvas({
  workflow: initial,
  triggers,
  stageOptions,
  saving,
  serverError,
  onSave,
  onBack,
}: {
  workflow: Workflow;
  triggers: string[];
  stageOptions: StageOption[];
  saving: boolean;

  serverError: string | null;
  onSave: (workflow: Workflow) => void;
  onBack: () => void;
}) {
  const [workflow, setWorkflow] = React.useState<Workflow>(() => deepClone(initial));
  const [panel, setPanel] = React.useState<Panel>(null);
  const [localError, setLocalError] = React.useState<string | null>(null);

  React.useEffect(() => {
    setWorkflow(deepClone(initial));
    setPanel(null);
    setLocalError(null);
  }, [initial.id]);

  const layout = React.useMemo<GraphLayout>(() => computeLayout(workflow), [workflow]);
  const orphans = React.useMemo(() => orphanNodeIds(workflow, layout), [workflow, layout]);

  const enabled = workflow.enabled !== false;
  const setNodes = (nodes: Record<string, WorkflowNode>) =>
    setWorkflow((w) => ({ ...w, nodes }));

  const updateNode = (id: string, patch: Partial<WorkflowNode>) =>
    setNodes({ ...workflow.nodes, [id]: { ...workflow.nodes[id], ...patch, id } });

  const replaceNode = (id: string, next: WorkflowNode) =>
    setNodes({ ...workflow.nodes, [id]: { ...next, id } });

  const removeNode = (id: string) => {
    if (id === workflow.entry) return;
    const removed = workflow.nodes[id];
    const fallthrough = removed?.next ?? null;
    const nodes: Record<string, WorkflowNode> = {};
    for (const [nid, node] of Object.entries(workflow.nodes)) {
      if (nid === id) continue;
      nodes[nid] = repairEdges(node, id, fallthrough);
    }
    setNodes(nodes);
    if (panel?.kind === "node" && panel.id === id) setPanel(null);
  };

  const insertNode = (kind: PaletteKind, afterId: string | null, edgeLabel?: string) => {
    const id = freshNodeId(workflow.nodes);
    const fresh = defaultNodeFor(kind, id);
    const nodes = { ...workflow.nodes };

    if (afterId == null) {

      if (edgeLabel === "__before_entry__" && workflow.entry && nodes[workflow.entry]) {
        fresh.next = workflow.entry;
      }
      nodes[id] = fresh;
      setNodes(nodes);
      setWorkflow((w) => ({ ...w, entry: id }));
      setPanel({ kind: "node", id });
      return;
    }

    const anchor = { ...nodes[afterId] };
    if (anchor.type === "if_else" && edgeLabel) {

      if (edgeLabel === "__default__") {
        fresh.next = anchor.default_next ?? null;
        anchor.default_next = id;
      } else {

        anchor.segments = (anchor.segments ?? []).map((s) => {
          if ((s.label ?? "") !== edgeLabel) return s;
          fresh.next = s.next ?? null;
          return { ...s, next: id };
        });
      }
    } else {

      fresh.next = anchor.next ?? null;
      anchor.next = id;
    }
    nodes[afterId] = anchor;
    nodes[id] = fresh;
    setNodes(nodes);
    setPanel({ kind: "node", id });
  };

  const validateBeforeSave = (): string | null => {
    if (!workflow.trigger) return "Pick a trigger for this workflow.";
    if (!workflow.entry || !workflow.nodes[workflow.entry])
      return "Add at least one step (the entry node).";
    for (const node of Object.values(workflow.nodes)) {
      if (node.type === "goto" && (!node.target || !workflow.nodes[node.target]))
        return `A "Go to" node has no valid target.`;
      if (node.type === "wait") {
        const timings = ["delay_minutes", "at", "before_start_minutes"].filter(
          (k) => node[k as keyof WorkflowNode] != null && node[k as keyof WorkflowNode] !== ""
        );
        if (timings.length !== 1)
          return "A Wait node needs exactly one timing (delay, before-appointment, or fixed time).";
      }
      if (node.type === "if_else") {
        if (!(node.segments ?? []).length) return "An If/Else node needs at least one branch.";
      }
    }
    return null;
  };

  const handleSave = () => {
    const err = validateBeforeSave();
    if (err) {
      setLocalError(err);
      return;
    }
    setLocalError(null);
    onSave(workflow);
  };

  const triggerLabel = workflow.trigger
    ? TRIGGER_LABELS[workflow.trigger] ?? workflow.trigger
    : "(no trigger)";
  const error = localError ?? serverError;

  return (
    <div className="space-y-3">

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card px-3 py-2">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm font-medium text-foreground transition-colors hover:bg-muted"
        >
          <ArrowLeft className="size-4" /> Workflows list
        </button>
        <div className="flex min-w-0 flex-1 items-center justify-center gap-2">
          <span className="truncate text-sm font-semibold text-foreground">
            {workflow.name || workflow.id}
          </span>
          <button
            type="button"
            onClick={() => setPanel({ kind: "settings" })}
            aria-label="Edit workflow settings"
            className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <Pencil className="size-3.5" />
          </button>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="hidden items-center gap-1 rounded-md px-1.5 py-1 text-muted-foreground sm:inline-flex">
            <Undo2 className="size-4" />
            <Redo2 className="size-4" />
          </span>
          <span className="hidden items-center gap-1 text-xs font-medium text-muted-foreground sm:inline-flex">
            {saving ? "Saving…" : "Saved"}
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={handleSave}
            disabled={saving}
            className="text-primary"
          >
            Test workflow
          </Button>

          <div className="flex items-center gap-2 rounded-md border border-border px-2 py-1">
            <span
              className={cn(
                "text-xs font-medium",
                !enabled ? "text-foreground" : "text-muted-foreground"
              )}
            >
              Draft
            </span>
            <Switch
              checked={enabled}
              onCheckedChange={(v) => setWorkflow((w) => ({ ...w, enabled: v }))}
            />
            <span
              className={cn(
                "text-xs font-medium",
                enabled ? "text-foreground" : "text-muted-foreground"
              )}
            >
              Publish
            </span>
          </div>
        </div>
      </div>

      <div className="flex items-center gap-5 overflow-x-auto rounded-xl border border-border bg-card px-3 py-2">
        <span className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1 text-xs font-medium text-foreground">
          Standard builder
          <ChevronDown className="size-3.5 text-muted-foreground" />
        </span>
        <nav className="flex items-center gap-5 text-sm">
          <span className="rounded-md border border-rule-strong bg-panel-3 px-2.5 py-1.5 font-semibold text-foreground">
            Builder
          </span>
          <button
            type="button"
            onClick={() => setPanel({ kind: "settings" })}
            className="rounded-md px-2.5 py-1.5 font-medium text-muted-foreground transition-colors hover:text-foreground"
          >
            Settings
          </button>
          <span className="px-1 py-1.5 font-medium text-muted-foreground/60">Enrollment history</span>
          <span className="px-1 py-1.5 font-medium text-muted-foreground/60">Execution logs</span>
        </nav>
      </div>

      {error && <p className="px-1 text-xs font-medium text-destructive">{error}</p>}

      <div className="relative flex h-[calc(100vh-13rem)] min-h-[560px] overflow-hidden rounded-xl border border-border bg-panel-2">

        <div className="flex w-12 shrink-0 flex-col items-center gap-1 border-r border-border bg-card py-3">
          {[MessageSquare, CheckCircle2, PieChart, FileText, Search, Clock].map((Ico, i) => (
            <span
              key={i}
              className="flex size-8 items-center justify-center rounded-md text-muted-foreground"
            >
              <Ico className="size-4" />
            </span>
          ))}
          <span className="mt-1 flex size-8 items-center justify-center rounded-md text-primary">
            <Sparkles className="size-4" />
          </span>
        </div>

        <div
          className="relative flex-1 overflow-auto"
          style={{
            backgroundImage: "radial-gradient(hsl(215 16% 80%) 1.1px, transparent 1.1px)",
            backgroundSize: "20px 20px",
          }}
        >

          <button
            type="button"
            onClick={() => setPanel({ kind: "add", afterId: null })}
            className="absolute right-4 top-4 z-10 inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-sm font-medium text-foreground transition-colors hover:border-primary hover:text-primary"
          >
            <Plus className="size-4" /> Add
          </button>
          <div className="flex min-h-full flex-col items-center justify-center px-6 py-12">

            <div className="w-[260px]">
              <button
                type="button"
                onClick={() => setPanel({ kind: "settings" })}
                className="group relative w-full overflow-hidden rounded-xl border border-border bg-card text-left transition-all hover:border-primary/40"
              >
                <div className="flex items-start gap-3 px-3.5 py-3">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-warning-bg text-warning-text">
                    <Zap className="size-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-semibold leading-snug text-foreground line-clamp-2">
                      {triggerLabel === "(no trigger)" ? "Add new trigger" : triggerLabel}
                    </div>
                    <div className="truncate text-xs text-muted-foreground">
                      {workflow.trigger_conditions &&
                      Object.keys(workflow.trigger_conditions).length > 0
                        ? Object.entries(workflow.trigger_conditions)
                            .map(([k, v]) => `${k}=${String(v)}`)
                            .join(", ")
                        : "Workflow trigger"}
                    </div>
                  </div>
                  <Pencil className="size-4 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
                </div>
              </button>

              {workflow.entry && workflow.nodes[workflow.entry] ? (
                <div className="flex flex-col items-center">
                  <span className="h-[26px] w-px bg-slate-400" />
                  <InsertPlus
                    onClick={() => setPanel({ kind: "add", afterId: null, edgeLabel: "__before_entry__" })}
                    className="hover:border-primary hover:bg-primary hover:text-white"
                  />
                  <span className="h-[26px] w-px bg-slate-400" />
                </div>
              ) : null}
            </div>
            {workflow.entry && workflow.nodes[workflow.entry] ? (
              <GraphGrid
                workflow={workflow}
                layout={layout}
                selectedId={panel?.kind === "node" ? panel.id : null}
                onSelectNode={(id) => setPanel({ kind: "node", id })}
                onRemoveNode={removeNode}
                onInsertAfter={(afterId, edgeLabel) =>
                  setPanel({ kind: "add", afterId, edgeLabel })
                }
              />
            ) : (
              <button
                type="button"
                onClick={() => setPanel({ kind: "add", afterId: null })}
                className="mx-auto flex w-full max-w-sm items-center justify-center gap-2 rounded-xl border border-dashed border-border bg-card px-3.5 py-5 text-sm font-medium text-muted-foreground transition-colors hover:border-primary hover:text-primary"
              >
                <Plus className="size-4" /> Add the first step
              </button>
            )}
          </div>

          <div className="pointer-events-none absolute bottom-4 left-4 flex flex-col overflow-hidden rounded-lg border border-border bg-card shadow-sm">
            <span className="flex size-9 items-center justify-center border-b border-border text-muted-foreground">
              <Hand className="size-4" />
            </span>
            <span className="flex size-9 items-center justify-center border-b border-border text-muted-foreground">
              <ZoomIn className="size-4" />
            </span>
            <span className="flex h-9 w-9 items-center justify-center border-b border-border text-xs font-semibold text-muted-foreground">
              100%
            </span>
            <span className="flex size-9 items-center justify-center border-b border-border text-muted-foreground">
              <ZoomOut className="size-4" />
            </span>
            <span className="flex size-9 items-center justify-center text-muted-foreground">
              <Maximize2 className="size-4" />
            </span>
          </div>

          <div className="pointer-events-none absolute bottom-4 right-4 hidden h-20 w-28 rounded-md border border-border bg-card p-2 shadow-sm sm:block">
            <div className="mx-auto h-2.5 w-10 rounded-sm bg-muted" />
            <div className="mx-auto mt-1.5 h-1.5 w-6 rounded-sm bg-muted/70" />
            <div className="mx-auto mt-1.5 h-1.5 w-8 rounded-sm bg-muted/70" />
          </div>
        </div>
      </div>

      {orphans.length > 0 && (
        <div className="rounded-xl border border-dashed border-warning-border bg-warning-bg px-4 py-3">
          <p className="mb-2 text-xs font-medium text-warning-text">
            {orphans.length} unreachable node{orphans.length === 1 ? "" : "s"} (not wired into
            the flow) - edit or remove:
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            {orphans.map((id) => (
              <GraphNodeCard
                key={id}
                node={workflow.nodes[id]}
                nodes={workflow.nodes}
                selected={panel?.kind === "node" && panel.id === id}
                onClick={() => setPanel({ kind: "node", id })}
                onRemove={() => removeNode(id)}
              />
            ))}
          </div>
        </div>
      )}

      <SlideOverPanel
        open={panel !== null}
        onClose={() => setPanel(null)}
        title={panelTitle(panel, workflow)}
        subtitle={panelSubtitle(panel)}
        width="lg"
        footer={
          panel?.kind !== "add" ? (
            <Button size="sm" onClick={() => setPanel(null)}>
              Done
            </Button>
          ) : undefined
        }
      >
        {panel?.kind === "settings" && (
          <WorkflowSettingsEditor
            workflow={workflow}
            triggers={triggers}
            onChange={(patch) => setWorkflow((w) => ({ ...w, ...patch }))}
          />
        )}

        {panel?.kind === "node" && workflow.nodes[panel.id] && (
          <NodeEditor
            node={workflow.nodes[panel.id]}
            nodes={workflow.nodes}
            stageOptions={stageOptions}
            onUpdate={(patch) => updateNode(panel.id, patch)}
            onReplace={(next) => replaceNode(panel.id, next)}
            onAddBranchStep={(edgeLabel) =>
              setPanel({ kind: "add", afterId: panel.id, edgeLabel })
            }
          />
        )}

        {panel?.kind === "add" && (
          <NodePalette
            anchor={panel.afterId ? workflow.nodes[panel.afterId] : null}
            onPick={(kind) => insertNode(kind, panel.afterId, panel.edgeLabel)}
          />
        )}
      </SlideOverPanel>
    </div>
  );
}

function NodePalette({
  anchor,
  onPick,
}: {
  anchor: WorkflowNode | null;
  onPick: (kind: PaletteKind) => void;
}) {
  const control: { kind: PaletteKind; label: string; desc: string }[] = [
    { kind: "if_else", label: "If / Else", desc: "Branch on conditions" },
    { kind: "wait", label: "Wait", desc: "Delay before continuing" },
    { kind: "goto", label: "Go to", desc: "Jump to another node" },
  ];
  return (
    <div className="space-y-4">
      <div>
        <p className="mb-2 text-xs font-medium text-muted-foreground">Control</p>
        <div className="grid grid-cols-1 gap-2">
          {control.map((c) => {
            const Icon = NODE_ICONS[c.kind] ?? Settings2;
            return (
              <button
                key={c.kind}
                type="button"
                onClick={() => onPick(c.kind)}
                className="flex items-center gap-2.5 rounded-lg border border-border bg-card px-3 py-2.5 text-left transition-colors hover:border-primary hover:bg-muted/40"
              >
                <span className="flex size-8 items-center justify-center rounded-md bg-muted text-muted-foreground">
                  <Icon className="size-4" />
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-foreground">{c.label}</span>
                  <span className="block text-xs text-muted-foreground">{c.desc}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>
      <div>
        <p className="mb-2 text-xs font-medium text-muted-foreground">Actions</p>
        <div className="grid grid-cols-2 gap-2">
          {PALETTE_ACTION_TYPES.map((t) => {
            const Icon = NODE_ICONS[t] ?? Settings2;
            return (
              <PaletteButton
                key={t}
                icon={Icon}
                label={ACTION_TYPE_LABELS[t] ?? t}
                onClick={() => onPick(t)}
              />
            );
          })}
        </div>
      </div>
      {anchor && (
        <p className="text-xs text-muted-foreground">
          Inserts after <span className="font-medium">{nodeLabel(anchor)}</span>.
        </p>
      )}
    </div>
  );
}

function NodeEditor({
  node,
  nodes,
  stageOptions,
  onUpdate,
  onReplace,
  onAddBranchStep,
}: {
  node: WorkflowNode;
  nodes: Record<string, WorkflowNode>;
  stageOptions: StageOption[];
  onUpdate: (patch: Partial<WorkflowNode>) => void;
  onReplace: (next: WorkflowNode) => void;
  onAddBranchStep: (edgeLabel: string) => void;
}) {
  const targetOptions = Object.values(nodes).filter((n) => n.id !== node.id);

  if (node.type === "if_else") {
    return (
      <IfElseEditor
        node={node}
        targets={targetOptions}
        onUpdate={onUpdate}
        onAddBranchStep={onAddBranchStep}
      />
    );
  }
  if (node.type === "wait") {
    return <WaitEditor node={node} targets={targetOptions} onUpdate={onUpdate} />;
  }
  if (node.type === "goto") {
    return <GotoEditor node={node} targets={targetOptions} onUpdate={onUpdate} />;
  }

  return (
    <div className="space-y-3">
      <NodeNameField node={node} onUpdate={onUpdate} />
      <ActionForm
        action={stripGraphKeys(node)}
        onChange={(next) =>
          onReplace({ ...(next as WorkflowNode), id: node.id, next: node.next ?? null })
        }
        stageOptions={stageOptions}
      />
      <NextField node={node} targets={targetOptions} onUpdate={onUpdate} />
    </div>
  );
}

function NodeNameField({
  node,
  onUpdate,
}: {
  node: WorkflowNode;
  onUpdate: (patch: Partial<WorkflowNode>) => void;
}) {
  return (
    <div className="space-y-1">
      <Label className="text-xs">Node label (optional)</Label>
      <Input
        value={node.name ?? ""}
        onChange={(e) => onUpdate({ name: e.target.value })}
        placeholder="e.g. Tag VIP"
      />
    </div>
  );
}

const END_SENTINEL = "__end__";

function NextField({
  node,
  targets,
  onUpdate,
  label = "Then go to",
}: {
  node: WorkflowNode;
  targets: WorkflowNode[];
  onUpdate: (patch: Partial<WorkflowNode>) => void;
  label?: string;
}) {
  return (
    <div className="space-y-1">
      <Label className="text-xs">{label}</Label>
      <Select
        value={node.next ?? END_SENTINEL}
        onValueChange={(v) => onUpdate({ next: v === END_SENTINEL ? null : v })}
      >
        <SelectTrigger className="h-8">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={END_SENTINEL}>End workflow</SelectItem>
          {targets.map((t) => (
            <SelectItem key={t.id} value={t.id}>
              {nodeLabel(t)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <p className="text-xs text-muted-foreground">
        Use “Add step” on the canvas to create a new node here instead.
      </p>
    </div>
  );
}

function WaitEditor({
  node,
  targets,
  onUpdate,
}: {
  node: WorkflowNode;
  targets: WorkflowNode[];
  onUpdate: (patch: Partial<WorkflowNode>) => void;
}) {
  type Timing = "delay_minutes" | "before_start_minutes" | "at";
  const timing: Timing =
    node.before_start_minutes != null
      ? "before_start_minutes"
      : node.at != null
        ? "at"
        : "delay_minutes";

  const setTiming = (next: Timing) => {

    const patch: Partial<WorkflowNode> = {
      delay_minutes: undefined,
      before_start_minutes: undefined,
      at: undefined,
    };
    if (next === "delay_minutes") patch.delay_minutes = 60;
    else if (next === "before_start_minutes") patch.before_start_minutes = 60;
    else patch.at = "";
    onUpdate(patch);
  };

  return (
    <div className="space-y-3">
      <NodeNameField node={node} onUpdate={onUpdate} />
      <div className="flex gap-2">
        <div className="w-44 space-y-1">
          <Label className="text-xs">Timing</Label>
          <Select value={timing} onValueChange={(v) => setTiming(v as Timing)}>
            <SelectTrigger className="h-8">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="delay_minutes">After a delay</SelectItem>
              <SelectItem value="before_start_minutes">Before appointment</SelectItem>
              <SelectItem value="at">At a fixed time</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="flex-1 space-y-1">
          {timing === "at" ? (
            <>
              <Label className="text-xs">Run at (ISO 8601)</Label>
              <Input
                value={String(node.at ?? "")}
                onChange={(e) => onUpdate({ at: e.target.value })}
                placeholder="2026-07-01T15:00:00Z"
              />
            </>
          ) : (
            <>
              <Label className="text-xs">Minutes</Label>
              <Input
                type="number"
                min={0}
                value={Number(
                  timing === "delay_minutes"
                    ? node.delay_minutes ?? 0
                    : node.before_start_minutes ?? 0
                )}
                onChange={(e) =>
                  onUpdate({ [timing]: Number(e.target.value) || 0 } as Partial<WorkflowNode>)
                }
              />
            </>
          )}
        </div>
      </div>
      <NextField node={node} targets={targets} onUpdate={onUpdate} label="After the wait, go to" />
    </div>
  );
}

function GotoEditor({
  node,
  targets,
  onUpdate,
}: {
  node: WorkflowNode;
  targets: WorkflowNode[];
  onUpdate: (patch: Partial<WorkflowNode>) => void;
}) {
  return (
    <div className="space-y-3">
      <NodeNameField node={node} onUpdate={onUpdate} />
      <div className="space-y-1">
        <Label className="text-xs">Jump to node</Label>
        {targets.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            No other nodes to jump to yet - add more steps first.
          </p>
        ) : (
          <Select
            value={node.target ?? ""}
            onValueChange={(v) => onUpdate({ target: v })}
          >
            <SelectTrigger className="h-8">
              <SelectValue placeholder="Select a target node" />
            </SelectTrigger>
            <SelectContent>
              {targets.map((t) => (
                <SelectItem key={t.id} value={t.id}>
                  {nodeLabel(t)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        <p className="text-xs text-muted-foreground">
          A “Go to” jumps the flow to another node (loops / re-merge). The engine guards against
          infinite loops.
        </p>
      </div>
    </div>
  );
}

function IfElseEditor({
  node,
  targets,
  onUpdate,
  onAddBranchStep,
}: {
  node: WorkflowNode;
  targets: WorkflowNode[];
  onUpdate: (patch: Partial<WorkflowNode>) => void;
  onAddBranchStep: (edgeLabel: string) => void;
}) {
  const segments = node.segments ?? [];

  const setSegment = (i: number, patch: Partial<WorkflowSegment>) =>
    onUpdate({
      segments: segments.map((s, idx) => (idx === i ? { ...s, ...patch } : s)),
    });
  const addSegment = () =>
    onUpdate({
      segments: [
        ...segments,
        { label: `Branch ${segments.length + 1}`, logic: "and", conditions: [], next: null },
      ],
    });
  const removeSegment = (i: number) =>
    onUpdate({ segments: segments.filter((_, idx) => idx !== i) });

  return (
    <div className="space-y-4">
      <NodeNameField node={node} onUpdate={onUpdate} />
      <p className="text-xs text-muted-foreground">
        Branches are evaluated top-to-bottom; the FIRST branch whose conditions match wins. If
        none match, the “Else” path runs.
      </p>

      {segments.map((seg, i) => (
        <div key={i} className="space-y-2.5 rounded-lg border border-border bg-card p-3">
          <div className="flex items-center gap-2">
            <Input
              value={seg.label ?? ""}
              onChange={(e) => setSegment(i, { label: e.target.value })}
              placeholder={`Branch ${i + 1}`}
              className="flex-1"
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={() => removeSegment(i)}
              aria-label="Remove branch"
              disabled={segments.length <= 1}
            >
              <Trash2 className="size-4 text-destructive" />
            </Button>
          </div>

          <ConditionListEditor
            conditions={seg.conditions ?? []}
            logic={seg.logic ?? "and"}
            onLogicChange={(logic) => setSegment(i, { logic })}
            onChange={(conditions) => setSegment(i, { conditions })}
          />

          <BranchNextField
            seg={seg}
            targets={targets}
            onChange={(next) => setSegment(i, { next })}
            onAddStep={() => onAddBranchStep(seg.label ?? `Branch ${i + 1}`)}
          />
        </div>
      ))}

      <Button type="button" variant="outline" size="sm" onClick={addSegment}>
        <Plus className="size-3.5" /> Add branch
      </Button>

      <div className="space-y-1.5 rounded-lg border border-dashed border-border bg-muted/20 p-3">
        <Label className="text-xs font-semibold">Else (no branch matched)</Label>
        <Select
          value={node.default_next ?? END_SENTINEL}
          onValueChange={(v) => onUpdate({ default_next: v === END_SENTINEL ? null : v })}
        >
          <SelectTrigger className="h-8">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={END_SENTINEL}>End workflow</SelectItem>
            {targets.map((t) => (
              <SelectItem key={t.id} value={t.id}>
                {nodeLabel(t)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <button
          type="button"
          onClick={() => onAddBranchStep("__default__")}
          className="mt-1 flex items-center gap-1 text-xs font-medium text-primary hover:underline"
        >
          <Plus className="size-3" /> Add a step on the Else path
        </button>
      </div>
    </div>
  );
}

function BranchNextField({
  seg,
  targets,
  onChange,
  onAddStep,
}: {
  seg: WorkflowSegment;
  targets: WorkflowNode[];
  onChange: (next: string | null) => void;
  onAddStep: () => void;
}) {
  return (
    <div className="space-y-1">
      <Label className="text-xs">If matched, go to</Label>
      <Select
        value={seg.next ?? END_SENTINEL}
        onValueChange={(v) => onChange(v === END_SENTINEL ? null : v)}
      >
        <SelectTrigger className="h-8">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={END_SENTINEL}>End workflow</SelectItem>
          {targets.map((t) => (
            <SelectItem key={t.id} value={t.id}>
              {nodeLabel(t)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <button
        type="button"
        onClick={onAddStep}
        className="flex items-center gap-1 text-xs font-medium text-primary hover:underline"
      >
        <Plus className="size-3" /> Add a step on this branch
      </button>
    </div>
  );
}

const CONDITION_FIELDS: { value: string; label: string; keyed?: boolean }[] = [
  { value: "tag", label: "Tag" },
  { value: "pipeline_stage", label: "Pipeline stage" },
  { value: "custom_field", label: "Custom field", keyed: true },
  { value: "business_hours", label: "Business hours" },
  { value: "event_data", label: "Event data", keyed: true },
];
const CONDITION_OPS: { value: string; label: string }[] = [
  { value: "eq", label: "equals" },
  { value: "neq", label: "not equals" },
  { value: "contains", label: "contains" },
  { value: "not_contains", label: "does not contain" },
  { value: "has", label: "has" },
  { value: "not_has", label: "does not have" },
  { value: "exists", label: "exists" },
  { value: "not_exists", label: "does not exist" },
];

function ConditionListEditor({
  conditions,
  logic,
  onLogicChange,
  onChange,
}: {
  conditions: WorkflowCondition[];
  logic: "and" | "or";
  onLogicChange: (logic: "and" | "or") => void;
  onChange: (conditions: WorkflowCondition[]) => void;
}) {
  const setRow = (i: number, patch: Partial<WorkflowCondition>) =>
    onChange(conditions.map((c, idx) => (idx === i ? { ...c, ...patch } : c)));
  const add = () =>
    onChange([...conditions, { field: "tag", op: "has", value: "" }]);
  const remove = (i: number) => onChange(conditions.filter((_, idx) => idx !== i));

  const fieldMeta = (field: string) => CONDITION_FIELDS.find((f) => f.value === field);
  const opNeedsValue = (op: string) => op !== "exists" && op !== "not_exists";

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <Label className="text-xs">Conditions</Label>
        {conditions.length > 1 && (
          <div className="flex items-center gap-1 text-xs text-muted-foreground">
            Match
            <Select value={logic} onValueChange={(v) => onLogicChange(v as "and" | "or")}>
              <SelectTrigger className="h-6 w-20 px-2 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="and">ALL</SelectItem>
                <SelectItem value="or">ANY</SelectItem>
              </SelectContent>
            </Select>
          </div>
        )}
      </div>

      {conditions.length === 0 && (
        <p className="text-xs text-muted-foreground">
          No conditions - this branch always matches (a catch-all).
        </p>
      )}

      {conditions.map((c, i) => {
        const meta = fieldMeta(c.field);
        return (
          <div key={i} className="space-y-1.5 rounded-md border border-border bg-muted/20 p-2">
            <div className="flex items-center gap-1.5">
              <Select value={c.field} onValueChange={(v) => setRow(i, { field: v })}>
                <SelectTrigger className="h-7 flex-1 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {CONDITION_FIELDS.map((f) => (
                    <SelectItem key={f.value} value={f.value}>
                      {f.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select value={c.op} onValueChange={(v) => setRow(i, { op: v })}>
                <SelectTrigger className="h-7 w-32 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {CONDITION_OPS.map((o) => (
                    <SelectItem key={o.value} value={o.value}>
                      {o.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-7"
                onClick={() => remove(i)}
                aria-label="Remove condition"
              >
                <Trash2 className="size-3.5 text-destructive" />
              </Button>
            </div>
            <div className="flex items-center gap-1.5">
              {meta?.keyed && (
                <Input
                  value={String(c.key ?? "")}
                  onChange={(e) => setRow(i, { key: e.target.value })}
                  placeholder="field key"
                  className="h-7 flex-1 text-xs"
                />
              )}
              {opNeedsValue(c.op) && (
                <Input
                  value={c.value == null ? "" : String(c.value)}
                  onChange={(e) => setRow(i, { value: e.target.value })}
                  placeholder="value"
                  className="h-7 flex-1 text-xs"
                />
              )}
            </div>
          </div>
        );
      })}

      <Button type="button" variant="outline" size="sm" onClick={add}>
        <Plus className="size-3.5" /> Add condition
      </Button>
    </div>
  );
}

function WorkflowSettingsEditor({
  workflow,
  triggers,
  onChange,
}: {
  workflow: Workflow;
  triggers: string[];
  onChange: (patch: Partial<Workflow>) => void;
}) {
  const conds = Object.entries(workflow.trigger_conditions ?? {}).map(([key, value]) => ({
    key,
    value: String(value),
  }));

  const setConds = (rows: { key: string; value: string }[]) => {
    const next: Record<string, unknown> = {};
    for (const r of rows) {
      const k = r.key.trim();
      if (k) next[k] = r.value;
    }
    onChange({ trigger_conditions: Object.keys(next).length ? next : undefined });
  };

  return (
    <div className="space-y-4">
      <div className="space-y-1.5">
        <Label>Workflow name</Label>
        <Input
          value={workflow.name ?? ""}
          onChange={(e) => onChange({ name: e.target.value })}
          placeholder="Welcome + branch by source"
        />
      </div>

      <div className="space-y-1.5">
        <Label>Trigger</Label>
        <Select
          value={workflow.trigger ?? ""}
          onValueChange={(v) => onChange({ trigger: v })}
        >
          <SelectTrigger className="h-8">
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

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <Label>Trigger conditions (optional)</Label>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setConds([...conds, { key: "", value: "" }])}
          >
            <Plus className="size-3.5" /> Add
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">
          An entry gate (field=value, case-insensitive) on the trigger event. Leave empty to run on
          every event.
        </p>
        {conds.length === 0 && (
          <p className="text-xs text-muted-foreground">No conditions - runs on every event.</p>
        )}
        {conds.map((c, i) => (
          <div key={i} className="flex items-center gap-2">
            <Input
              value={c.key}
              onChange={(e) =>
                setConds(conds.map((r, idx) => (idx === i ? { ...r, key: e.target.value } : r)))
              }
              placeholder="field (e.g. source)"
              className="flex-1"
            />
            <span className="text-xs text-muted-foreground">=</span>
            <Input
              value={c.value}
              onChange={(e) =>
                setConds(conds.map((r, idx) => (idx === i ? { ...r, value: e.target.value } : r)))
              }
              placeholder="value"
              className="flex-1"
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={() => setConds(conds.filter((_, idx) => idx !== i))}
              aria-label="Remove condition"
            >
              <Trash2 className="size-4 text-destructive" />
            </Button>
          </div>
        ))}
      </div>
    </div>
  );
}

function panelTitle(panel: Panel, workflow: Workflow): string {
  if (!panel) return "";
  switch (panel.kind) {
    case "settings":
      return "Workflow settings";
    case "node": {
      const node = workflow.nodes[panel.id];
      return node ? `Edit ${nodeLabel(node)}` : "Edit node";
    }
    case "add":
      return "Add a step";
  }
}

function panelSubtitle(panel: Panel): string {
  if (!panel) return "";
  switch (panel.kind) {
    case "settings":
      return "Name, trigger, and entry conditions";
    case "node":
      return "Configure this step";
    case "add":
      return "Pick a node type to insert";
  }
}

function stripGraphKeys(node: WorkflowNode): AutomationAction {
  const { next: _next, name: _name, segments: _s, default_next: _d, target: _t, ...rest } = node;
  return rest as AutomationAction;
}

function repairEdges(
  node: WorkflowNode,
  removedId: string,
  fallthrough: string | null
): WorkflowNode {
  const fix = (target: string | null | undefined) =>
    target === removedId ? fallthrough : target ?? null;
  if (node.type === "if_else") {
    return {
      ...node,
      segments: (node.segments ?? []).map((s) => ({ ...s, next: fix(s.next) })),
      default_next: fix(node.default_next),
    };
  }
  if (node.type === "goto") {

    return { ...node, target: node.target === removedId ? undefined : node.target };
  }
  return { ...node, next: fix(node.next) };
}

function deepClone<T>(v: T): T {
  return JSON.parse(JSON.stringify(v)) as T;
}
