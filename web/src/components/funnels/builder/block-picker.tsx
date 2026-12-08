"use client";

import * as React from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  blocksByCategory,
  CATEGORY_ORDER,
  CATEGORY_LABEL,
  type BlockCategory,
} from "@/components/funnels/blocks/registry";
import type { BlockType } from "@/lib/funnels";

export function BlockPicker({
  open,
  onOpenChange,
  onPick,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onPick: (type: BlockType) => void;
}) {
  const groups = React.useMemo(() => blocksByCategory(), []);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Add a block</DialogTitle>
        </DialogHeader>
        <div className="max-h-[60vh] space-y-4 overflow-y-auto pr-1">
          {CATEGORY_ORDER.map((cat) => {
            const list = groups[cat as BlockCategory];
            if (!list?.length) return null;
            return (
              <div key={cat}>
                <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  {CATEGORY_LABEL[cat as BlockCategory]}
                </p>
                <div className="grid grid-cols-3 gap-2">
                  {list.map((def) => {
                    const Icon = def.icon;
                    return (
                      <button
                        key={def.type}
                        type="button"
                        data-testid={`pick-block-${def.type}`}
                        onClick={() => {
                          onPick(def.type as BlockType);
                          onOpenChange(false);
                        }}
                        className="flex flex-col items-center gap-1.5 rounded-lg border border-border p-3 text-center transition hover:border-primary hover:bg-primary/5"
                      >
                        <Icon className="size-5 text-muted-foreground" />
                        <span className="text-xs font-medium">{def.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </DialogContent>
    </Dialog>
  );
}
