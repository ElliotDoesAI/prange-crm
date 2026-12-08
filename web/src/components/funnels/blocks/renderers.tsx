"use client";

import type { RenderEntry } from "./shared";
import { CONTENT_RENDERERS } from "./content-blocks";
import { INPUT_RENDERERS } from "./input-blocks";
import { PROOF_RENDERERS } from "./proof-blocks";

export const RENDERERS: Record<string, RenderEntry> = {
  ...CONTENT_RENDERERS,
  ...INPUT_RENDERERS,
  ...PROOF_RENDERERS,
};

export function isAnswerBlock(
  type: string,
  props?: Record<string, unknown>
): boolean {
  const def = RENDERERS[type];
  if (!def?.isAnswerBlock) return false;
  if ((type === "text_input" || type === "long_text") && props?.contact_field) {
    return false;
  }
  return true;
}

export { themeVars } from "./shared";
export type { BlockTheme, RenderEntry } from "./shared";
