"use client";

import * as React from "react";
import { Switch } from "@/components/ui/switch";
import { Input } from "@/components/ui/input";
import type { FunnelStepV2 } from "@/lib/funnels";
import type { FunnelEditor } from "./use-funnel-editor";
import { InspectorRow } from "@/components/funnels/blocks/shared";

export function PageSettings({
  editor,
  step,
}: {
  editor: FunnelEditor;
  step: FunnelStepV2;
}) {
  const s = step.config.settings ?? {};
  return (
    <div className="space-y-4 p-4" data-testid="page-settings">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold">Page settings</h3>
        <p className="text-xs text-muted-foreground">
          {step.kind === "result" ? "Result page" : "Question / content page"} - name it, key it for logic, tune the chrome.
        </p>
      </div>

      <section aria-label="Identity" className="space-y-3 rounded-xl border border-border bg-card p-3">

      <InspectorRow label="Page name">
        <Input
          value={step.config.name ?? ""}
          data-testid="page-name-input"
          onChange={(e) =>
            editor.editStepSettings(step.id, { name: e.target.value })
          }
          placeholder="e.g. Property type"
        />
      </InspectorRow>

      <InspectorRow label="Page key (for logic)">
        <Input
          value={step.config.key ?? ""}
          onChange={(e) =>
            editor.editConfig(step.id, (c) => ({ ...c, key: e.target.value }))
          }
          placeholder="e.g. property_type"
        />
      </InspectorRow>
      </section>

      <section aria-label="Page chrome" className="space-y-3 rounded-xl border border-border bg-card p-3">
      <label className="flex items-center justify-between">
        <span className="text-sm">Show progress bar</span>
        <Switch
          checked={s.show_progress !== false}
          onCheckedChange={(v: boolean) =>
            editor.editStepSettings(step.id, { show_progress: v })
          }
        />
      </label>

      <label className="flex items-center justify-between">
        <span className="text-sm">Show back button</span>
        <Switch
          checked={s.show_back !== false}
          onCheckedChange={(v: boolean) =>
            editor.editStepSettings(step.id, { show_back: v })
          }
        />
      </label>

      <InspectorRow label="Next button label">
        <Input
          value={s.next_label ?? ""}
          onChange={(e) =>
            editor.editStepSettings(step.id, { next_label: e.target.value })
          }
          placeholder="Continue"
        />
      </InspectorRow>
      </section>
    </div>
  );
}
