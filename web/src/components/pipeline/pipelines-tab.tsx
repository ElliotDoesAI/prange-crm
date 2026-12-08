"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Plus,
  MoreVertical,
  Pencil,
  Copy,
  Trash2,
  GripVertical,
  Star,
  Layers,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { ContentState } from "@/components/ui/content-state";
import { toast } from "@/components/ui/sonner";
import { usePageData } from "@/lib/use-page-data";
import { pipelineApi, pipelineErrorMessage, type Pipeline } from "@/lib/pipeline";
import { PipelineEditor } from "@/components/pipeline/pipeline-editor";

function formatUpdated(iso: string | null | undefined): string {
  if (!iso) return " - ";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return " - ";
  return d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function PipelinesTab({

  onChanged,
}: {
  onChanged?: () => void;
}) {
  const [reloadKey, setReloadKey] = useState(0);
  const reload = useCallback(() => {
    setReloadKey((k) => k + 1);
    onChanged?.();
  }, [onChanged]);

  const state = usePageData<Pipeline[]>({ cacheKey: "components/pipeline/pipelines-tab.tsx#1",
    deps: [reloadKey],
    fetcher: (signal) => pipelineApi.list(signal),
  });
  const pipelines = state.status === "success" ? state.data : [];

  const [localOrder, setLocalOrder] = useState<Pipeline[] | null>(null);
  const displayPipelines = localOrder ?? pipelines;

  useEffect(() => setLocalOrder(null), [reloadKey]);

  const dragIndex = useRef<number | null>(null);
  const [dragOverIdx, setDragOverIdx] = useState<number | null>(null);

  const handleDrop = async (targetIdx: number) => {
    const from = dragIndex.current;
    dragIndex.current = null;
    setDragOverIdx(null);
    if (from === null || from === targetIdx) return;

    const base = localOrder ?? pipelines;
    if (targetIdx < 0 || targetIdx >= base.length || from >= base.length) return;
    const next = [...base];
    const [moved] = next.splice(from, 1);
    next.splice(targetIdx, 0, moved);
    setLocalOrder(next);

    try {
      const persisted = await pipelineApi.reorder(next.map((p) => p.id));
      setLocalOrder(persisted);
    } catch (err) {
      toast.error(pipelineErrorMessage(err));
      setLocalOrder(null);
      reload();
    }
  };

  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<Pipeline | null>(null);

  const [toDelete, setToDelete] = useState<Pipeline | null>(null);
  const [deleting, setDeleting] = useState(false);

  const openCreate = () => {
    setEditing(null);
    setEditorOpen(true);
  };
  const openEdit = (p: Pipeline) => {
    setEditing(p);
    setEditorOpen(true);
  };

  const handleDuplicate = async (p: Pipeline) => {
    try {
      await pipelineApi.duplicate(p.id);
      toast.success(`Duplicated "${p.name}"`);
      reload();
    } catch (err) {
      toast.error(pipelineErrorMessage(err));
    }
  };

  const confirmDelete = async () => {
    if (!toDelete) return;
    setDeleting(true);
    try {
      await pipelineApi.remove(toDelete.id);
      toast.success(`Deleted "${toDelete.name}"`);
      setToDelete(null);
      reload();
    } catch (err) {
      toast.error(pipelineErrorMessage(err));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm font-semibold text-foreground">Pipelines</p>
        </div>
        <Button onClick={openCreate}>
          <Plus className="size-4" /> Create Pipeline
        </Button>
      </div>

      <div className="overflow-hidden rounded-xl border border-border bg-white">
        <ContentState
          state={state}
          variant="table"
          empty={{
            icon: <Layers className="size-5" />,
            title: "No pipelines yet",
          }}
        >
          {() => (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-16">Order</TableHead>
                  <TableHead className="w-12">#</TableHead>
                  <TableHead>Pipeline name</TableHead>
                  <TableHead>No. of Stages</TableHead>
                  <TableHead>Updated on</TableHead>
                  <TableHead className="w-16 text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {displayPipelines.map((p, idx) => (
                  <TableRow
                    key={p.id}
                    onDragOver={(e) => {
                      e.preventDefault();
                      e.dataTransfer.dropEffect = "move";
                      if (dragOverIdx !== idx) setDragOverIdx(idx);
                    }}
                    onDragLeave={() => setDragOverIdx((cur) => (cur === idx ? null : cur))}
                    onDrop={(e) => {
                      e.preventDefault();
                      void handleDrop(idx);
                    }}
                    className={cn(
                      dragOverIdx === idx &&
                        dragIndex.current !== idx &&
                        "ring-2 ring-inset ring-primary"
                    )}
                  >
                    <TableCell className="text-muted-foreground/60">
                      <span
                        draggable
                        onDragStart={(e) => {
                          dragIndex.current = idx;
                          e.dataTransfer.effectAllowed = "move";
                          e.dataTransfer.setData("text/plain", p.id);
                        }}
                        onDragEnd={() => {
                          dragIndex.current = null;
                          setDragOverIdx(null);
                        }}
                        aria-label="Drag to reorder pipeline"
                        title="Drag to reorder"
                        className="inline-flex cursor-grab text-muted-foreground/60 transition-colors hover:text-foreground active:cursor-grabbing"
                      >
                        <GripVertical className="size-4" aria-hidden />
                      </span>
                    </TableCell>
                    <TableCell className="text-muted-foreground">{idx + 1}</TableCell>
                    <TableCell>
                      <button
                        type="button"
                        onClick={() => openEdit(p)}
                        className="flex items-center gap-2 text-left font-medium text-foreground hover:text-primary hover:underline"
                      >
                        {p.name}
                        {p.is_default && (
                          <span className="inline-flex items-center gap-1 rounded-md bg-amber-500/10 px-1.5 py-0.5 text-xs font-semibold text-amber-700 ring-1 ring-amber-600/30">
                            <Star className="size-2.5 fill-amber-500 text-amber-500" />
                            Default
                          </span>
                        )}
                      </button>
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      {p.stages.length}
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      {formatUpdated(p.created_at)}
                    </TableCell>
                    <TableCell className="text-right">
                      <DropdownMenu>
                        <DropdownMenuTrigger>
                          <button
                            type="button"
                            aria-label={`Actions for ${p.name}`}
                            className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                          >
                            <MoreVertical className="size-4" />
                          </button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem onClick={() => openEdit(p)}>
                            <Pencil className="size-4" /> Edit
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => void handleDuplicate(p)}>
                            <Copy className="size-4" /> Duplicate
                          </DropdownMenuItem>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem
                            onClick={() => setToDelete(p)}
                            className="text-destructive hover:bg-destructive/10"
                          >
                            <Trash2 className="size-4" /> Delete
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </ContentState>
      </div>

      <PipelineEditor
        open={editorOpen}
        onOpenChange={setEditorOpen}
        pipeline={editing}
        isOnlyPipeline={pipelines.length <= (editing ? 1 : 0)}
        onSaved={reload}
      />

      <Dialog open={toDelete !== null} onOpenChange={(o) => !o && setToDelete(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete pipeline</DialogTitle>
            <DialogDescription>
              {toDelete
                ? `Delete "${toDelete.name}"? Its ${toDelete.stages.length} stage${toDelete.stages.length === 1 ? "" : "s"} and all opportunities on this pipeline will be permanently removed.`
                : ""}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setToDelete(null)}
              disabled={deleting}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={() => void confirmDelete()}
              disabled={deleting}
            >
              {deleting ? "Deleting…" : "Delete"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
