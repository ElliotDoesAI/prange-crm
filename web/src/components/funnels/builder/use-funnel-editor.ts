"use client";

import * as React from "react";
import { toast } from "@/components/ui/sonner";
import {
  funnelsApi,
  type FunnelDetail,
  type FunnelStepV2,
  type FunnelRule,
  type StepKind,
  type StepConfigV2,
  type Block,
  type BlockType,
  type FunnelPatchInput,
  type RuleInput,
} from "@/lib/funnels";
import { REGISTRY, isAnswerBlock } from "@/components/funnels/blocks/registry";

export interface Selection {
  stepId: string;
  blockId?: string;
}

interface EditorState {
  funnel: FunnelDetail;
  steps: FunnelStepV2[];
  rules: FunnelRule[];
  selection: Selection | null;
  dirty: string[];
}

type Action =
  | { t: "load"; detail: FunnelDetail }
  | { t: "select"; sel: Selection | null }
  | { t: "patchFunnel"; patch: FunnelPatchInput }
  | { t: "setStep"; step: FunnelStepV2 }
  | { t: "setSteps"; steps: FunnelStepV2[] }
  | { t: "editConfig"; stepId: string; config: StepConfigV2 }
  | { t: "removeStep"; stepId: string }
  | { t: "setRule"; rule: FunnelRule }
  | { t: "editRule"; rule: FunnelRule }
  | { t: "removeRule"; ruleId: string }
  | { t: "clean"; key: string };

function ensureV2(config: unknown): StepConfigV2 {
  const c = (config ?? {}) as Partial<StepConfigV2>;
  return {
    v: 2,
    name: c.name ?? "",
    key: c.key,
    blocks: Array.isArray(c.blocks) ? c.blocks : [],
    settings: c.settings ?? {},
  };
}

function addDirty(dirty: string[], key: string): string[] {
  return dirty.includes(key) ? dirty : [...dirty, key];
}

function reducer(state: EditorState, a: Action): EditorState {
  switch (a.t) {
    case "load":
      return {
        funnel: a.detail,
        steps: a.detail.steps.map((s) => ({ ...s, config: ensureV2(s.config) })),
        rules: a.detail.rules,
        selection:
          a.detail.steps.length > 0 ? { stepId: a.detail.steps[0].id } : null,
        dirty: [],
      };
    case "select":
      return { ...state, selection: a.sel };
    case "patchFunnel":
      return {
        ...state,
        funnel: { ...state.funnel, ...a.patch } as FunnelDetail,
        dirty: addDirty(state.dirty, "funnel"),
      };
    case "editConfig":
      return {
        ...state,
        steps: state.steps.map((s) =>
          s.id === a.stepId ? { ...s, config: a.config } : s
        ),
        dirty: addDirty(state.dirty, `step:${a.stepId}`),
      };
    case "setStep": {
      const exists = state.steps.some((s) => s.id === a.step.id);
      const step = { ...a.step, config: ensureV2(a.step.config) };
      return {
        ...state,
        steps: exists
          ? state.steps.map((s) => (s.id === step.id ? step : s))
          : [...state.steps, step].sort((x, y) => x.order_index - y.order_index),
      };
    }
    case "setSteps":
      return {
        ...state,
        steps: a.steps.map((s) => ({ ...s, config: ensureV2(s.config) })),
      };
    case "removeStep": {
      const steps = state.steps.filter((s) => s.id !== a.stepId);
      const selection =
        state.selection?.stepId === a.stepId
          ? steps.length
            ? { stepId: steps[0].id }
            : null
          : state.selection;
      return {
        ...state,
        steps,
        rules: state.rules.filter(
          (r) => r.from_step_id !== a.stepId && r.target_step_id !== a.stepId
        ),
        selection,
        dirty: state.dirty.filter((k) => k !== `step:${a.stepId}`),
      };
    }
    case "setRule": {
      const exists = state.rules.some((r) => r.id === a.rule.id);
      return {
        ...state,
        rules: exists
          ? state.rules.map((r) => (r.id === a.rule.id ? a.rule : r))
          : [...state.rules, a.rule],
      };
    }
    case "editRule":
      return {
        ...state,
        rules: state.rules.some((r) => r.id === a.rule.id)
          ? state.rules.map((r) => (r.id === a.rule.id ? a.rule : r))
          : [...state.rules, a.rule],
        dirty: addDirty(state.dirty, `rule:${a.rule.id}`),
      };
    case "removeRule":
      return {
        ...state,
        rules: state.rules.filter((r) => r.id !== a.ruleId),
        dirty: state.dirty.filter((k) => k !== `rule:${a.ruleId}`),
      };
    case "clean":
      return { ...state, dirty: state.dirty.filter((k) => k !== a.key) };
    default:
      return state;
  }
}

export function useFunnelEditor(initial: FunnelDetail) {
  const [state, dispatch] = React.useReducer(reducer, null as unknown as EditorState, () =>
    reducer({} as EditorState, { t: "load", detail: initial })
  );
  const [saving, setSaving] = React.useState(false);
  const stateRef = React.useRef(state);
  stateRef.current = state;
  const timers = React.useRef<Record<string, ReturnType<typeof setTimeout>>>({});

  const funnelId = state.funnel.id;

  const flushEntity = React.useCallback(
    async (key: string) => {
      const s = stateRef.current;
      try {
        setSaving(true);
        if (key === "funnel") {
          const f = s.funnel;
          await funnelsApi.patch(funnelId, {
            name: f.name,
            slug: f.slug,
            theme: f.theme,
            meta: f.meta,
            status: f.status,
          });
        } else if (key.startsWith("step:")) {
          const id = key.slice(5);
          const step = s.steps.find((x) => x.id === id);
          if (step) {
            const updated = await funnelsApi.patchStep(funnelId, id, {
              config: step.config,
            });
            dispatch({ t: "setStep", step: updated });
          }
        } else if (key.startsWith("rule:")) {
          const id = key.slice(5);
          const rule = s.rules.find((x) => x.id === id);
          if (rule) {
            await funnelsApi.patchRule(funnelId, id, {
              from_step_id: rule.from_step_id,
              condition: rule.condition,
              action: rule.action,
              target_step_id: rule.target_step_id,
              score_delta: rule.score_delta,
              meta: rule.meta,
            });
          }
        }
        dispatch({ t: "clean", key });
      } catch {
        toast.error("Autosave failed - your edit is kept, retrying on next change");
      } finally {
        setSaving(false);
      }
    },
    [funnelId]
  );

  const scheduleFlush = React.useCallback(
    (key: string, ms = 800) => {
      if (timers.current[key]) clearTimeout(timers.current[key]);
      timers.current[key] = setTimeout(() => {
        delete timers.current[key];
        void flushEntity(key);
      }, ms);
    },
    [flushEntity]
  );

  React.useEffect(() => {
    const t = timers.current;
    return () => {
      Object.values(t).forEach(clearTimeout);
    };
  }, []);

  const select = React.useCallback((sel: Selection | null) => {
    dispatch({ t: "select", sel });
  }, []);

  const editFunnel = React.useCallback(
    (patch: FunnelPatchInput) => {
      dispatch({ t: "patchFunnel", patch });
      scheduleFlush("funnel");
    },
    [scheduleFlush]
  );

  const currentStep = React.useCallback(
    (stepId: string) => stateRef.current.steps.find((s) => s.id === stepId),
    []
  );

  const editConfig = React.useCallback(
    (stepId: string, mutate: (c: StepConfigV2) => StepConfigV2) => {
      const step = currentStep(stepId);
      if (!step) return;
      const next = mutate(step.config);
      dispatch({ t: "editConfig", stepId, config: next });
      scheduleFlush(`step:${stepId}`);
    },
    [currentStep, scheduleFlush]
  );

  const editBlockProp = React.useCallback(
    (stepId: string, blockId: string, key: string, val: unknown) => {
      editConfig(stepId, (c) => ({
        ...c,
        blocks: c.blocks.map((b) =>
          b.id === blockId ? { ...b, props: { ...b.props, [key]: val } } : b
        ),
      }));
    },
    [editConfig]
  );

  const addBlock = React.useCallback(
    (stepId: string, type: BlockType, atIndex?: number) => {
      const def = REGISTRY[type];
      if (!def) return;
      let newId = "";
      editConfig(stepId, (c) => {
        newId = `${c.key || stepId.slice(0, 4)}-b${c.blocks.length}-${Date.now().toString(36)}`;
        const block: Block = {
          id: newId,
          type,
          props: { ...def.defaultProps },
        };
        const blocks = [...c.blocks];
        blocks.splice(atIndex ?? blocks.length, 0, block);
        return { ...c, blocks };
      });
      if (newId) dispatch({ t: "select", sel: { stepId, blockId: newId } });
    },
    [editConfig]
  );

  const deleteBlock = React.useCallback(
    (stepId: string, blockId: string) => {
      editConfig(stepId, (c) => ({
        ...c,
        blocks: c.blocks.filter((b) => b.id !== blockId),
      }));
    },
    [editConfig]
  );

  const moveBlock = React.useCallback(
    (stepId: string, from: number, to: number) => {
      editConfig(stepId, (c) => {
        const blocks = [...c.blocks];
        const [m] = blocks.splice(from, 1);
        blocks.splice(to, 0, m);
        return { ...c, blocks };
      });
    },
    [editConfig]
  );

  const editStepSettings = React.useCallback(
    (stepId: string, patch: Partial<StepConfigV2["settings"]> & { name?: string }) => {
      editConfig(stepId, (c) => ({
        ...c,
        name: patch.name !== undefined ? patch.name : c.name,
        settings: { ...c.settings, ...patch },
      }));
    },
    [editConfig]
  );

  const addStep = React.useCallback(
    async (kind: StepKind = "question") => {
      try {
        const order = stateRef.current.steps.length;
        const config: StepConfigV2 = {
          v: 2,
          name: kind === "result" ? "Thank you" : "New page",
          blocks:
            kind === "result"
              ? [{ id: `p-b0-${Date.now().toString(36)}`, type: "thank_you", props: { ...REGISTRY.thank_you.defaultProps } }]
              : [{ id: `p-b0-${Date.now().toString(36)}`, type: "headline", props: { text: "New page" } }],
          settings: {},
        };
        const step = await funnelsApi.createStep(funnelId, { kind, config, order_index: order });
        dispatch({ t: "setStep", step });
        dispatch({ t: "select", sel: { stepId: step.id } });
        return step;
      } catch {
        toast.error("Could not add page");
      }
    },
    [funnelId]
  );

  const duplicateStep = React.useCallback(
    async (stepId: string) => {
      const step = currentStep(stepId);
      if (!step) return;
      try {
        const order = stateRef.current.steps.length;
        const created = await funnelsApi.createStep(funnelId, {
          kind: step.kind,
          config: { ...step.config, name: `${step.config.name || "Page"} copy` },
          order_index: order,
        });
        dispatch({ t: "setStep", step: created });
        dispatch({ t: "select", sel: { stepId: created.id } });
      } catch {
        toast.error("Could not duplicate page");
      }
    },
    [funnelId, currentStep]
  );

  const deleteStep = React.useCallback(
    async (stepId: string) => {
      if (stateRef.current.steps.length <= 1) {
        toast.error("A funnel needs at least one page");
        return;
      }
      try {
        await funnelsApi.deleteStep(funnelId, stepId);
        dispatch({ t: "removeStep", stepId });
      } catch {
        toast.error("Could not delete page");
      }
    },
    [funnelId]
  );

  const reorderSteps = React.useCallback(
    async (orderedIds: string[]) => {

      const map = new Map(stateRef.current.steps.map((s) => [s.id, s]));
      const optimistic = orderedIds
        .map((id, i) => {
          const s = map.get(id);
          return s ? { ...s, order_index: i } : null;
        })
        .filter(Boolean) as FunnelStepV2[];
      dispatch({ t: "setSteps", steps: optimistic });
      try {
        const { ordered } = await funnelsApi.reorderSteps(funnelId, orderedIds);
        dispatch({ t: "setSteps", steps: ordered });
      } catch {
        toast.error("Reorder failed");
      }
    },
    [funnelId]
  );

  const addRule = React.useCallback(
    async (input: RuleInput) => {
      try {
        const rule = await funnelsApi.createRule(funnelId, input);
        dispatch({ t: "setRule", rule });
        return rule;
      } catch {
        toast.error("Could not add rule");
      }
    },
    [funnelId]
  );

  const editRule = React.useCallback(
    (ruleId: string, patch: Partial<FunnelRule>) => {
      const rule = stateRef.current.rules.find((r) => r.id === ruleId);
      if (!rule) return;
      dispatch({ t: "editRule", rule: { ...rule, ...patch } });
      scheduleFlush(`rule:${ruleId}`);
    },
    [scheduleFlush]
  );

  const deleteRule = React.useCallback(
    async (ruleId: string) => {
      try {
        await funnelsApi.deleteRule(funnelId, ruleId);
        dispatch({ t: "removeRule", ruleId });
      } catch {
        toast.error("Could not delete rule");
      }
    },
    [funnelId]
  );

  const saveNow = React.useCallback(async () => {
    const keys = [...stateRef.current.dirty];
    for (const key of keys) {
      if (timers.current[key]) {
        clearTimeout(timers.current[key]);
        delete timers.current[key];
      }
      await flushEntity(key);
    }
  }, [flushEntity]);

  const setStatus = React.useCallback(
    async (status: "published" | "draft") => {
      await saveNow();
      try {
        setSaving(true);
        const updated = await funnelsApi.patch(funnelId, { status });
        dispatch({ t: "patchFunnel", patch: { status } });
        dispatch({ t: "clean", key: "funnel" });
        toast.success(status === "published" ? "Funnel published" : "Funnel unpublished");
        return updated;
      } catch {
        toast.error("Could not change publish status");
      } finally {
        setSaving(false);
      }
    },
    [funnelId, saveNow]
  );

  return {
    state,
    saving,
    dirty: state.dirty.length > 0,
    select,
    editFunnel,
    editConfig,
    editBlockProp,
    addBlock,
    deleteBlock,
    moveBlock,
    editStepSettings,
    addStep,
    duplicateStep,
    deleteStep,
    reorderSteps,
    addRule,
    editRule,
    deleteRule,
    saveNow,
    publish: () => setStatus("published"),
    unpublish: () => setStatus("draft"),
    isAnswerBlock,
  };
}

export type FunnelEditor = ReturnType<typeof useFunnelEditor>;
