"use client";

import { useEffect, useRef, useState } from "react";
import {
  Loader2,
  Plus,
  Trash2,
  GripVertical,
  ChevronUp,
  ChevronDown,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { toast } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import {
  pipelineApi,
  pipelineErrorMessage,
  type Pipeline,
  type StageInput,
} from "@/lib/pipeline";

interface DraftStage {

  id: string | null;

  key: string;
  name: string;
}

let localStageCounter = 0;
function newDraftStage(name = ""): DraftStage {
  localStageCounter += 1;
  return { id: null, key: `new-${localStageCounter}`, name };
}

export function PipelineEditor({
  open,
  onOpenChange,

  pipeline,

  isOnlyPipeline,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pipeline: Pipeline | null;
  isOnlyPipeline: boolean;
  onSaved: () => void;
}) {
  const editing = pipeline !== null;

  const [name, setName] = useState("");
  const [isDefault, setIsDefault] = useState(false);
  const [stages, setStages] = useState<DraftStage[]>([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (pipeline) {
      setName(pipeline.name);
      setIsDefault(pipeline.is_default);
      setStages(
        [...pipeline.stages]
          .sort((a, b) => a.position - b.position)
          .map((s) => ({ id: s.id, key: s.id, name: s.name }))
      );
    } else {
      setName("");
      setIsDefault(isOnlyPipeline);
      setStages([
        newDraftStage("New"),
        newDraftStage("Qualified"),
        newDraftStage("Won"),
        newDraftStage("Lost"),
      ]);
    }
  }, [open, pipeline, isOnlyPipeline]);

  const setStageName = (key: string, value: string) =>
    setStages((prev) => prev.map((s) => (s.key === key ? { ...s, name: value } : s)));

  const addStage = () => setStages((prev) => [...prev, newDraftStage("")]);

  const removeStage = (key: string) =>
    setStages((prev) => prev.filter((s) => s.key !== key));

  const moveStage = (key: string, dir: -1 | 1) =>
    setStages((prev) => {
      const idx = prev.findIndex((s) => s.key === key);
      const target = idx + dir;
      if (idx < 0 || target < 0 || target >= prev.length) return prev;
      const next = [...prev];
      [next[idx], next[target]] = [next[target], next[idx]];
      return next;
    });

  const dragIndex = useRef<number | null>(null);
  const [dragOverIdx, setDragOverIdx] = useState<number | null>(null);

  const reorderStage = (from: number, to: number) =>
    setStages((prev) => {
      if (from === to || from < 0 || to < 0 || from >= prev.length || to >= prev.length) {
        return prev;
      }
      const next = [...prev];
      const [moved] = next.splice(from, 1);
      next.splice(to, 0, moved);
      return next;
    });

  const handleStageDrop = (targetIdx: number) => {
    const from = dragIndex.current;
    dragIndex.current = null;
    setDragOverIdx(null);
    if (from === null) return;
    reorderStage(from, targetIdx);
  };

  const cleanStages = stages
    .map((s) => ({ ...s, name: s.name.trim() }))
    .filter((s) => s.name.length > 0);

  const canSave = name.trim().length > 0 && cleanStages.length > 0 && !saving;

  const handleSave = async () => {
    if (!canSave) return;
    setSaving(true);
    try {
      if (editing && pipeline) {
        const payload: StageInput[] = cleanStages.map((s) => ({
          id: s.id ?? undefined,
          name: s.name,
        }));
        await pipelineApi.update(pipeline.id, {
          name: name.trim(),
          is_default: isDefault,
          stages: payload,
        });
        toast.success("Pipeline updated");
      } else {
        await pipelineApi.create({
          name: name.trim(),
          stages: cleanStages.map((s) => s.name),
          is_default: isDefault,
        });
        toast.success("Pipeline created");
      }
      onOpenChange(false);
      onSaved();
    } catch (err) {
      toast.error(pipelineErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const defaultLocked = isDefault && isOnlyPipeline;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{editing ? "Edit pipeline" : "Create pipeline"}</DialogTitle>
        </DialogHeader>

        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="pipeline-name">Pipeline name</Label>
            <Input
              id="pipeline-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Sales Pipeline"
            />
          </div>

          <div className="space-y-2">
            <Label>Stages</Label>
            <div className="space-y-2">
              {stages.map((stage, idx) => (
                <div
                  key={stage.key}
                  onDragOver={(e) => {
                    e.preventDefault();
                    e.dataTransfer.dropEffect = "move";
                    if (dragOverIdx !== idx) setDragOverIdx(idx);
                  }}
                  onDragLeave={() => {
                    setDragOverIdx((cur) => (cur === idx ? null : cur));
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    handleStageDrop(idx);
                  }}
                  className={cn(
                    "flex items-center gap-2 rounded-md transition-colors",
                    dragOverIdx === idx &&
                      dragIndex.current !== idx &&
                      "ring-2 ring-primary ring-offset-1"
                  )}
                >

                  <span
                    draggable
                    onDragStart={(e) => {
                      dragIndex.current = idx;
                      e.dataTransfer.effectAllowed = "move";

                      e.dataTransfer.setData("text/plain", stage.key);
                    }}
                    onDragEnd={() => {
                      dragIndex.current = null;
                      setDragOverIdx(null);
                    }}
                    aria-label="Drag to reorder stage"
                    title="Drag to reorder"
                    className="shrink-0 cursor-grab text-muted-foreground/60 transition-colors hover:text-foreground active:cursor-grabbing"
                  >
                    <GripVertical className="size-4" />
                  </span>
                  <span className="w-5 shrink-0 text-center text-xs font-medium text-muted-foreground">
                    {idx + 1}
                  </span>
                  <Input
                    value={stage.name}
                    onChange={(e) => setStageName(stage.key, e.target.value)}
                    placeholder="Stage name"
                    className="flex-1"
                  />
                  <div className="flex shrink-0 items-center">
                    <button
                      type="button"
                      onClick={() => moveStage(stage.key, -1)}
                      disabled={idx === 0}
                      aria-label="Move stage up"
                      className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:pointer-events-none disabled:opacity-30"
                    >
                      <ChevronUp className="size-4" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveStage(stage.key, 1)}
                      disabled={idx === stages.length - 1}
                      aria-label="Move stage down"
                      className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:pointer-events-none disabled:opacity-30"
                    >
                      <ChevronDown className="size-4" />
                    </button>
                    <button
                      type="button"
                      onClick={() => removeStage(stage.key)}
                      disabled={stages.length === 1}
                      aria-label="Delete stage"
                      className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive disabled:pointer-events-none disabled:opacity-30"
                    >
                      <Trash2 className="size-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
            <Button type="button" variant="outline" size="sm" onClick={addStage}>
              <Plus className="size-4" /> Add stage
            </Button>
            {editing && (
              <p className="text-xs text-muted-foreground">
                Removing a stage also deletes its opportunities.
              </p>
            )}
          </div>

          <div className="flex items-center justify-between rounded-lg border border-border px-3 py-2.5">
            <div>
              <p className="text-sm font-medium text-foreground">Default pipeline</p>
              <p className="text-xs text-muted-foreground">
                The pipeline opened first on the board.
              </p>
            </div>
            <Switch
              checked={isDefault}
              onCheckedChange={setIsDefault}
              disabled={defaultLocked}
              aria-label="Default pipeline"
            />
          </div>
        </div>

        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={saving}
          >
            Cancel
          </Button>
          <Button type="button" onClick={handleSave} disabled={!canSave}>
            {saving ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <Plus className="size-4" />
            )}
            {saving
              ? "Saving…"
              : editing
                ? "Save changes"
                : "Create pipeline"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
