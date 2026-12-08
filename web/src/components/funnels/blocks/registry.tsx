"use client";

import type { BlockDef } from "./shared";
import { CONTENT_BLOCKS } from "./content-blocks";
import { INPUT_BLOCKS } from "./input-blocks";
import { PROOF_BLOCKS } from "./proof-blocks";

export type {
  BlockDef,
  BlockRenderProps,
  InspectorProps,
  BlockMode,
  BlockTheme,
} from "./shared";
export { themeVars } from "./shared";

const ALL: BlockDef[] = [...CONTENT_BLOCKS, ...INPUT_BLOCKS, ...PROOF_BLOCKS];

export const REGISTRY: Record<string, BlockDef> = Object.fromEntries(
  ALL.map((b) => [b.type, b])
);

export const BLOCK_LIST: BlockDef[] = ALL;

export type BlockCategory =
  | "content"
  | "input"
  | "media"
  | "social_proof"
  | "ending";

export const CATEGORY_ORDER: BlockCategory[] = [
  "content",
  "input",
  "media",
  "social_proof",
  "ending",
];

export const CATEGORY_LABEL: Record<BlockCategory, string> = {
  content: "Content",
  input: "Questions & inputs",
  media: "Media",
  social_proof: "Social proof",
  ending: "Endings",
};

export function blocksByCategory(): Record<BlockCategory, BlockDef[]> {
  const out = {
    content: [],
    input: [],
    media: [],
    social_proof: [],
    ending: [],
  } as Record<BlockCategory, BlockDef[]>;
  for (const b of ALL) out[b.category as BlockCategory].push(b);
  return out;
}

export function getBlockDef(type: string): BlockDef | undefined {
  return REGISTRY[type];
}

export function isAnswerBlock(type: string, props?: Record<string, unknown>): boolean {
  const def = REGISTRY[type];
  if (!def?.isAnswerBlock) return false;
  if ((type === "text_input" || type === "long_text") && props?.contact_field) {
    return false;
  }
  return true;
}

export function newBlockId(pageKey: string, existing: number): string {
  return `${pageKey || "b"}-b${existing}-${existing.toString(36)}`;
}
