"use client";

import * as React from "react";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import {
  type ThemeV2,
  type ThemeFont,
  type ThemeRadius,
  type ThemeColors,
  isThemeV2,
} from "@/lib/funnels";
import { InspectorRow } from "@/components/funnels/blocks/shared";
import type { FunnelEditor } from "./use-funnel-editor";

const PRESETS: { name: string; colors: ThemeColors }[] = [
  { name: "Cobalt", colors: { primary: "#334155", bg: "#fafafa", text: "#0b1220", button_text: "#fafafa" } },
  { name: "Emerald", colors: { primary: "#059669", bg: "#fafafa", text: "#0b1220", button_text: "#fafafa" } },
  { name: "Sunset", colors: { primary: "#ea580c", bg: "#fffaf5", text: "#1c1917", button_text: "#fafafa" } },
  { name: "Ink", colors: { primary: "#111827", bg: "#f9fafb", text: "#111827", button_text: "#fafafa" } },
  { name: "Violet", colors: { primary: "#7c3aed", bg: "#fafafa", text: "#1e1b4b", button_text: "#fafafa" } },
  { name: "Midnight", colors: { primary: "#38bdf8", bg: "#0b1220", text: "#e5e7eb", button_text: "#0b1220" } },
];

const FONTS: { value: ThemeFont; label: string }[] = [
  { value: "inter", label: "Inter" },
  { value: "manrope", label: "Manrope" },
  { value: "space-grotesk", label: "Space Grotesk" },
  { value: "lora", label: "Lora (serif)" },
  { value: "dm-serif", label: "DM Serif (serif)" },
];

const RADII: { value: ThemeRadius; label: string }[] = [
  { value: "md", label: "Subtle" },
  { value: "lg", label: "Rounded" },
  { value: "full", label: "Pill" },
];

const DEFAULT_THEME: ThemeV2 = {
  v: 2,
  colors: PRESETS[0].colors,
  font: "inter",
  logo_url: null,
  radius: "lg",
};

export function ThemePanel({ editor }: { editor: FunnelEditor }) {
  const raw = editor.state.funnel.theme;
  const theme: ThemeV2 = isThemeV2(raw)
    ? (raw as ThemeV2)
    : { ...DEFAULT_THEME, ...(raw as Partial<ThemeV2>), v: 2, colors: { ...DEFAULT_THEME.colors, ...(raw as { colors?: ThemeColors })?.colors } };

  const setTheme = (patch: Partial<ThemeV2>) =>
    editor.editFunnel({ theme: { ...theme, ...patch, v: 2 } });
  const setColor = (key: keyof ThemeColors, val: string) =>
    setTheme({ colors: { ...theme.colors, [key]: val } });

  const colorRow = (key: keyof ThemeColors, label: string) => (
    <div className="flex items-center justify-between gap-2">
      <span className="text-sm">{label}</span>
      <div className="flex items-center gap-2">
        <input
          type="color"
          value={theme.colors[key]}
          onChange={(e) => setColor(key, e.target.value)}
          className="size-7 cursor-pointer rounded border border-input bg-transparent"
          aria-label={label}
        />
        <Input
          value={theme.colors[key]}
          onChange={(e) => setColor(key, e.target.value)}
          className="w-24 font-mono text-xs"
        />
      </div>
    </div>
  );

  return (
    <div className="space-y-4 p-4" data-testid="theme-panel">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold">Theme</h3>
        <p className="text-xs text-muted-foreground">
          Colors, font and shape for the whole funnel. Preview updates live.
        </p>
      </div>

      <section aria-label="Presets" className="space-y-2 rounded-xl border border-border bg-card p-3">
        <span className="mb-2 block text-xs font-medium text-muted-foreground">
          Presets
        </span>
        <div className="grid grid-cols-3 gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.name}
              type="button"
              onClick={() => setTheme({ colors: p.colors })}
              className={cn(
                "flex flex-col items-center gap-1 rounded-lg border p-2 transition hover:border-primary",
                theme.colors.primary === p.colors.primary
                  ? "border-primary"
                  : "border-border"
              )}
            >
              <span
                className="h-6 w-full rounded"
                style={{ background: p.colors.primary }}
              />
              <span className="text-xs">{p.name}</span>
            </button>
          ))}
        </div>
      </section>

      <section aria-label="Colors" className="space-y-2 rounded-xl border border-border bg-card p-3">
        <h3 className="text-xs font-semibold text-foreground">Colors</h3>
      <div className="space-y-2">
        {colorRow("primary", "Primary")}
        {colorRow("bg", "Background")}
        {colorRow("text", "Text")}
        {colorRow("button_text", "Button text")}
      </div>
      </section>

      <section aria-label="Type and shape" className="space-y-3 rounded-xl border border-border bg-card p-3">

      <InspectorRow label="Font">
        <select
          value={theme.font}
          onChange={(e) => setTheme({ font: e.target.value as ThemeFont })}
          className="w-full rounded-md border border-input bg-background px-2.5 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
        >
          {FONTS.map((f) => (
            <option key={f.value} value={f.value}>
              {f.label}
            </option>
          ))}
        </select>
      </InspectorRow>

      <InspectorRow label="Corner radius">
        <div className="grid grid-cols-3 gap-1.5">
          {RADII.map((r) => (
            <button
              key={r.value}
              type="button"
              onClick={() => setTheme({ radius: r.value })}
              className={cn(
                "rounded-md border px-2 py-1.5 text-xs transition",
                theme.radius === r.value
                  ? "border-primary bg-primary/5 text-foreground"
                  : "border-border text-muted-foreground hover:bg-muted"
              )}
            >
              {r.label}
            </button>
          ))}
        </div>
      </InspectorRow>

      <InspectorRow label="Logo URL">
        <Input
          value={theme.logo_url ?? ""}
          onChange={(e) => setTheme({ logo_url: e.target.value || null })}
          placeholder="https://.../logo.png"
        />
      </InspectorRow>
      </section>
    </div>
  );
}
