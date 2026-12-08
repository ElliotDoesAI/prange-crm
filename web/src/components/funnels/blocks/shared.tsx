"use client";

import * as React from "react";
import type { LucideIcon } from "lucide-react";
import type { TokenContext } from "@/lib/funnels-public";

export interface BlockTheme {
  colors?: {
    primary?: string;
    bg?: string;
    text?: string;
    button_text?: string;
  };
  font?: string;
  logo_url?: string | null;
  radius?: string;
  [k: string]: unknown;
}

export type BlockMode = "edit" | "live";

export interface BlockRenderProps {
  props: Record<string, unknown>;
  mode: BlockMode;
  theme: BlockTheme;

  value?: string | string[];
  onChange?: (v: string | string[]) => void;

  onAction?: (action: string) => void;

  tokens?: TokenContext;

  onEditProp?: (key: string, val: unknown) => void;
  selected?: boolean;
}

export interface InspectorProps {
  props: Record<string, unknown>;
  onChange: (key: string, val: unknown) => void;
}

export interface BlockDef {
  type: string;
  label: string;
  icon: LucideIcon;
  category: "content" | "input" | "media" | "social_proof" | "ending";
  isAnswerBlock?: boolean;
  defaultProps: Record<string, unknown>;
  Render: React.FC<BlockRenderProps>;
  Inspector: React.FC<InspectorProps>;
}

export interface RenderEntry {
  Render: React.FC<BlockRenderProps>;
  category: "content" | "input" | "media" | "social_proof" | "ending";
  isAnswerBlock?: boolean;
}

const FONT_STACK: Record<string, string> = {
  inter: "var(--funnel-font-inter, 'Inter', system-ui, sans-serif)",
  lora: "var(--funnel-font-lora, 'Lora', Georgia, serif)",
  manrope: "var(--funnel-font-manrope, 'Manrope', system-ui, sans-serif)",
  "space-grotesk":
    "var(--funnel-font-space-grotesk, 'Space Grotesk', system-ui, sans-serif)",
  "dm-serif": "var(--funnel-font-dm-serif, 'DM Serif Display', Georgia, serif)",
};

const RADIUS_PX: Record<string, string> = {
  md: "10px",
  lg: "16px",
  full: "9999px",
};

export function themeVars(theme: BlockTheme): React.CSSProperties {
  const c = theme.colors ?? {};
  return {

    ["--funnel-primary" as string]: c.primary ?? "#334155",
    ["--funnel-bg" as string]: c.bg ?? "#fafafa",
    ["--funnel-text" as string]: c.text ?? "#0b1220",
    ["--funnel-button-text" as string]: c.button_text ?? "#fafafa",
    ["--funnel-radius" as string]: RADIUS_PX[theme.radius ?? "lg"] ?? "16px",
    fontFamily: FONT_STACK[theme.font ?? "inter"] ?? FONT_STACK.inter,
    color: "var(--funnel-text)",
    background: "var(--funnel-bg)",
  };
}

export function buttonRadius(theme: BlockTheme): string {
  return theme.radius === "full" ? "9999px" : "var(--funnel-radius)";
}

export function EditableText({
  value,
  mode,
  onCommit,
  className,
  style,
  as = "div",
  placeholder,
}: {
  value: string;
  mode: BlockMode;
  onCommit?: (v: string) => void;
  className?: string;
  style?: React.CSSProperties;
  as?: "div" | "span" | "h1" | "h2" | "p";
  placeholder?: string;
}) {
  const Tag = as as React.ElementType;
  if (mode === "live") {
    return (
      <Tag className={className} style={style}>
        {value || ""}
      </Tag>
    );
  }

  return (
    <Tag
      className={className}
      style={style}
      contentEditable
      suppressContentEditableWarning
      data-placeholder={placeholder}
      onBlur={(e: React.FocusEvent<HTMLElement>) => {
        const next = e.currentTarget.textContent ?? "";
        if (next !== value) onCommit?.(next);
      }}
    >
      {value}
    </Tag>
  );
}

export function InspectorRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}

export function TextField({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
}) {
  return (
    <input
      type="text"
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      className="w-full rounded-md border border-input bg-background px-2.5 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
    />
  );
}

export function resolveText(
  raw: unknown,
  mode: BlockMode,
  tokens?: TokenContext,
  substitute?: (t: string, c: TokenContext) => string
): string {
  const s = typeof raw === "string" ? raw : "";
  if (mode === "live" && tokens && substitute) return substitute(s, tokens);
  return s;
}
