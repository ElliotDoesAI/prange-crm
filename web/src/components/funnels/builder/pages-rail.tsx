"use client";

import * as React from "react";
import {
  GripVertical,
  Plus,
  Copy,
  Trash2,
  FileText,
  Flag,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { FunnelStepV2 } from "@/lib/funnels";
import type { FunnelEditor } from "./use-funnel-editor";

function stepLabel(s: FunnelStepV2, i: number): string {
  return s.config.name?.trim() || `Page ${i + 1}`;
}

export function PagesRail({ editor }: { editor: FunnelEditor }) {
  const { state } = editor;
  const dragIndex = React.useRef<number | null>(null);
  const [dragOver, setDragOver] = React.useState<number | null>(null);

  const ordered = [...state.steps].sort((a, b) => a.order_index - b.order_index);
  const pages = ordered.filter((s) => s.kind !== "result");
  const results = ordered.filter((s) => s.kind === "result");

  const handleDrop = (dropIdx: number) => {
    const from = dragIndex.current;
    dragIndex.current = null;
    setDragOver(null);
    if (from === null || from === dropIdx) return;
    const ids = ordered.map((s) => s.id);
    const [moved] = ids.splice(from, 1);
    ids.splice(dropIdx, 0, moved);
    void editor.reorderSteps(ids);
  };

  const Row = ({ step, idx }: { step: FunnelStepV2; idx: number }) => {
    const selected =
      state.selection?.stepId === step.id && !state.selection?.blockId;
    return (
      <div
        onDragOver={(e) => {
          e.preventDefault();
          e.dataTransfer.dropEffect = "move";
          if (dragOver !== idx) setDragOver(idx);
        }}
        onDragLeave={() => setDragOver((c) => (c === idx ? null : c))}
        onDrop={(e) => {
          e.preventDefault();
          handleDrop(idx);
        }}
        onClick={() => editor.select({ stepId: step.id })}
        data-testid={`page-row-${idx}`}
        className={cn(
          "group flex cursor-pointer items-center gap-1.5 rounded-lg border px-2 py-2 text-sm transition",
          selected
            ? "border-primary bg-primary/5"
            : "border-transparent hover:bg-muted",
          dragOver === idx && dragIndex.current !== idx && "ring-2 ring-inset ring-primary"
        )}
      >
        <span
          draggable
          onDragStart={(e) => {
            dragIndex.current = idx;
            e.dataTransfer.effectAllowed = "move";
            e.dataTransfer.setData("text/plain", step.id);
          }}
          onDragEnd={() => {
            dragIndex.current = null;
            setDragOver(null);
          }}
          onClick={(e) => e.stopPropagation()}
          className="inline-flex cursor-grab text-muted-foreground active:cursor-grabbing"
        >
          <GripVertical className="size-4" />
        </span>
        {step.kind === "result" ? (
          <Flag className="size-4 shrink-0 text-muted-foreground" />
        ) : (
          <FileText className="size-4 shrink-0 text-muted-foreground" />
        )}
        <span className="flex-1 truncate">{stepLabel(step, idx)}</span>
        <span className="hidden items-center gap-0.5 group-hover:flex">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              void editor.duplicateStep(step.id);
            }}
            className="grid size-6 place-items-center rounded text-muted-foreground hover:bg-background"
            aria-label="Duplicate page"
          >
            <Copy className="size-3.5" />
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              void editor.deleteStep(step.id);
            }}
            className="grid size-6 place-items-center rounded text-muted-foreground hover:bg-background hover:text-destructive"
            aria-label="Delete page"
          >
            <Trash2 className="size-3.5" />
          </button>
        </span>
      </div>
    );
  };

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto p-3" data-testid="pages-rail">
      <section>
        <div className="mb-1.5 flex items-center justify-between px-1">
          <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Pages
          </span>
          <button
            type="button"
            onClick={() => void editor.addStep("question")}
            className="grid size-6 place-items-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-label="Add page"
            data-testid="add-page"
          >
            <Plus className="size-4" />
          </button>
        </div>
        <div className="space-y-1">
          {pages.map((s) => (
            <Row key={s.id} step={s} idx={ordered.indexOf(s)} />
          ))}
        </div>
      </section>

      <section>
        <div className="mb-1.5 flex items-center justify-between px-1">
          <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Results
          </span>
          <button
            type="button"
            onClick={() => void editor.addStep("result")}
            className="grid size-6 place-items-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-label="Add result page"
            data-testid="add-result"
          >
            <Plus className="size-4" />
          </button>
        </div>
        <div className="space-y-1">
          {results.length === 0 && (
            <p className="px-1 text-xs text-muted-foreground">
              No result pages yet
            </p>
          )}
          {results.map((s) => (
            <Row key={s.id} step={s} idx={ordered.indexOf(s)} />
          ))}
        </div>
      </section>
    </div>
  );
}
