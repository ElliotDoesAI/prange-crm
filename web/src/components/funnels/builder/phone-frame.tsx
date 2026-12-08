"use client";

import * as React from "react";
import { SlideRenderer } from "@/components/funnels/slide-renderer";
import { themeVars, type BlockTheme } from "@/components/funnels/blocks/registry";
import type { FunnelStepV2, BlockType } from "@/lib/funnels";
import { BlockPicker } from "./block-picker";
import type { FunnelEditor } from "./use-funnel-editor";

const FRAME_WIDTH = 390;
const FRAME_HEIGHT = 844;
const FRAME_SCALE = 0.6;

export function PhoneFrame({
  editor,
  theme,
}: {
  editor: FunnelEditor;
  theme: BlockTheme;
}) {
  const { state } = editor;
  const step = state.steps.find((s) => s.id === state.selection?.stepId) ?? null;
  const [pickerAt, setPickerAt] = React.useState<number | null>(null);

  const stepIndex = step
    ? state.steps.findIndex((s) => s.id === step.id)
    : 0;
  const total = Math.max(state.steps.length, 1);
  const showProgress = step?.config.settings?.show_progress !== false;
  const progress = ((stepIndex + 1) / total) * 100;

  return (
    <div className="flex h-full flex-col items-center justify-start gap-3 overflow-y-auto py-6">

      <div
        className="relative shrink-0"
        style={{ width: FRAME_WIDTH * FRAME_SCALE, height: FRAME_HEIGHT * FRAME_SCALE }}
      >
        <div
          className="absolute left-0 top-0 overflow-hidden rounded-[44px] border-[10px] border-neutral-900 shadow-2xl"
          style={{
            width: FRAME_WIDTH,
            height: FRAME_HEIGHT,
            transform: `scale(${FRAME_SCALE})`,
            transformOrigin: "top left",
            ...themeVars(theme),
          }}
          data-testid="phone-frame"
        >

          <div className="absolute left-1/2 top-2 z-20 h-5 w-28 -translate-x-1/2 rounded-full bg-neutral-900" />

          <div className="flex h-full flex-col overflow-y-auto">

            <div className="flex items-center justify-center px-5 pb-2 pt-10">
              {theme.logo_url ? (

                <img src={theme.logo_url as string} alt="" className="h-7 object-contain" />
              ) : (
                <div className="h-7" />
              )}
            </div>

            {showProgress && (
              <div className="px-5">
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-current/10">
                  <div
                    className="h-full rounded-full transition-all"
                    style={{ width: `${progress}%`, background: "var(--funnel-primary)" }}
                  />
                </div>
              </div>
            )}

            {step ? (
              <SlideRenderer
                blocks={step.config.blocks}
                mode="edit"
                theme={theme}
                selectedBlockId={state.selection?.blockId}
                onSelectBlock={(blockId) =>
                  editor.select({ stepId: step.id, blockId })
                }
                onEditProp={(blockId, key, val) =>
                  editor.editBlockProp(step.id, blockId, key, val)
                }
                onDeleteBlock={(blockId) => {
                  editor.deleteBlock(step.id, blockId);
                  editor.select({ stepId: step.id });
                }}
                onAddBlockAt={(index) => setPickerAt(index)}
              />
            ) : (
              <p className="p-8 text-center text-sm opacity-50">
                Add a page to start building
              </p>
            )}
          </div>
        </div>
      </div>

      {step && (
        <BlockPicker
          open={pickerAt !== null}
          onOpenChange={(o) => !o && setPickerAt(null)}
          onPick={(type: BlockType) => {
            if (pickerAt !== null) editor.addBlock(step.id, type, pickerAt);
            setPickerAt(null);
          }}
        />
      )}
    </div>
  );
}
