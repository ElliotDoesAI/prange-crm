"use client";

import * as React from "react";
import { Trash2 } from "lucide-react";
import { REGISTRY } from "@/components/funnels/blocks/registry";
import type { FunnelStepV2 } from "@/lib/funnels";
import type { FunnelEditor } from "./use-funnel-editor";
import { PageSettings } from "./page-settings";

export function BlockInspector({ editor }: { editor: FunnelEditor }) {
  const { state } = editor;
  const step = state.steps.find(
    (s) => s.id === state.selection?.stepId
  ) as FunnelStepV2 | undefined;

  if (!step)
    return (
      <div className="p-4 text-sm text-muted-foreground">
        Select a page to edit.
      </div>
    );

  const blockId = state.selection?.blockId;
  if (!blockId) return <PageSettings editor={editor} step={step} />;

  const block = step.config.blocks.find((b) => b.id === blockId);
  if (!block) return <PageSettings editor={editor} step={step} />;

  const def = REGISTRY[block.type];
  if (!def)
    return (
      <div className="p-4 text-sm text-muted-foreground">
        Unknown block type.
      </div>
    );

  return (
    <div className="space-y-4 p-4" data-testid="block-inspector">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">{def.label}</h3>
        </div>
        <button
          type="button"
          onClick={() => {
            editor.deleteBlock(step.id, block.id);
            editor.select({ stepId: step.id });
          }}
          className="grid size-7 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-destructive"
          aria-label="Delete block"
        >
          <Trash2 className="size-4" />
        </button>
      </div>
      <section aria-label={`${def.label} settings`} className="space-y-3 rounded-xl border border-border bg-card p-3">
        <def.Inspector
          props={block.props}
          onChange={(key, val) =>
            editor.editBlockProp(step.id, block.id, key, val)
          }
        />
      </section>
    </div>
  );
}
