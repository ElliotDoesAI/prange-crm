"use client";

import * as React from "react";
import { Plus, Trash2 } from "lucide-react";
import { cx } from "@/lib/cx";
import type { TokenContext } from "@/lib/funnels-public";
import {
  RENDERERS,
  themeVars,
  type BlockTheme,
} from "@/components/funnels/blocks/renderers";

export interface RenderBlock {
  id: string;
  type: string;
  props: Record<string, unknown>;
}

interface SlideRendererProps {
  blocks: RenderBlock[];
  mode: "edit" | "live";
  theme: BlockTheme;
  className?: string;

  values?: Record<string, string | string[]>;
  onAnswer?: (block: RenderBlock, v: string | string[]) => void;
  onAction?: (action: string) => void;
  tokens?: TokenContext;

  selectedBlockId?: string;
  onSelectBlock?: (blockId: string) => void;
  onEditProp?: (blockId: string, key: string, val: unknown) => void;
  onDeleteBlock?: (blockId: string) => void;
  onAddBlockAt?: (index: number) => void;

  renderCalendar?: (block: RenderBlock) => React.ReactNode;
}

export function SlideRenderer({
  blocks,
  mode,
  theme,
  className,
  values,
  onAnswer,
  onAction,
  tokens,
  selectedBlockId,
  onSelectBlock,
  onEditProp,
  onDeleteBlock,
  onAddBlockAt,
  renderCalendar,
}: SlideRendererProps) {
  return (
    <div
      style={themeVars(theme)}
      className={cx("flex flex-col gap-4 px-5 py-6", className)}
    >
      {mode === "edit" && onAddBlockAt && (
        <AddBar onClick={() => onAddBlockAt(0)} />
      )}
      {blocks.map((block, i) => {
        const def = RENDERERS[block.type];
        if (!def)
          return (
            <div
              key={block.id}
              className="rounded-md border border-dashed border-current/20 p-3 text-xs opacity-60"
            >
              Unknown block: {block.type}
            </div>
          );

        let body: React.ReactNode;
        if (mode === "live" && block.type === "calendar" && renderCalendar) {
          body = renderCalendar(block);
        } else {
          body = (
            <def.Render
              props={block.props}
              mode={mode}
              theme={theme}
              value={values?.[block.id]}
              onChange={(v) => onAnswer?.(block, v)}
              onAction={onAction}
              tokens={tokens}
              onEditProp={(key, val) => onEditProp?.(block.id, key, val)}
              selected={selectedBlockId === block.id}
            />
          );
        }

        if (mode === "live") {
          return <React.Fragment key={block.id}>{body}</React.Fragment>;
        }

        const selected = selectedBlockId === block.id;
        return (
          <React.Fragment key={block.id}>
            <div
              role="button"
              tabIndex={0}
              onClick={(e) => {
                e.stopPropagation();
                onSelectBlock?.(block.id);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") onSelectBlock?.(block.id);
              }}
              className={cx(
                "group relative rounded-lg outline-none transition",
                selected
                  ? "ring-2 ring-[var(--funnel-primary)]"
                  : "ring-1 ring-transparent hover:ring-current/15"
              )}
              data-testid={`block-${block.type}`}
            >
              {body}
              {selected && onDeleteBlock && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteBlock(block.id);
                  }}
                  className="absolute -right-2 -top-2 z-10 grid size-6 place-items-center rounded-full bg-destructive text-destructive-foreground shadow"
                  aria-label="Delete block"
                >
                  <Trash2 className="size-3.5" />
                </button>
              )}
            </div>
            {onAddBlockAt && <AddBar onClick={() => onAddBlockAt(i + 1)} />}
          </React.Fragment>
        );
      })}
      {blocks.length === 0 && mode === "edit" && (
        <p className="py-8 text-center text-sm opacity-50">
          Empty page - add a block to get started
        </p>
      )}
    </div>
  );
}

function AddBar({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="group flex h-6 min-h-[24px] items-center justify-center gap-1 rounded text-xs font-medium text-current/30 opacity-0 transition hover:text-[var(--funnel-primary)] hover:opacity-100 focus:opacity-100"
      data-testid="add-block-affordance"
    >
      <span className="h-px flex-1 bg-current/15" />
      <Plus className="size-3.5" /> Add block
      <span className="h-px flex-1 bg-current/15" />
    </button>
  );
}
