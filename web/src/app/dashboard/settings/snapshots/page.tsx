"use client";
import { useCallback, useState } from "react";
import { Camera, Plus, Loader2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { SettingsHeading } from "@/components/settings-heading";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { apiFetch } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { formatDate } from "@/lib/format";
import type { Snapshot, Org } from "@/lib/types";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
interface SnapshotsDto {
  snapshots: Snapshot[];
  orgs: Org[];
}
export default function SnapshotsPage() {
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [applyTarget, setApplyTarget] = useState<Snapshot | null>(null);
  const [targetOrgId, setTargetOrgId] = useState<string>("");
  const [applying, setApplying] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [toDelete, setToDelete] = useState<Snapshot | null>(null);
  const state = usePageData<SnapshotsDto>({
    cacheKey: "app/dashboard/settings/snapshots/page.tsx#1",
    deps: [reloadKey],
    isEmpty: (d) => d.snapshots.length === 0,
    fetcher: async (signal) => {
      const [snaps, orgList] = await Promise.allSettled([
        apiFetch<Snapshot[]>("/api/v1/snapshots", { signal }),
        apiFetch<Org[]>("/api/v1/orgs", { signal }),
      ]);
      return {
        snapshots: snaps.status === "fulfilled" ? snaps.value : [],
        orgs: orgList.status === "fulfilled" ? orgList.value : [],
      };
    },
  });
  const orgs = state.status === "success" ? state.data.orgs : [];
  const load = useCallback(async () => setReloadKey((k) => k + 1), []);
  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    setCreating(true);
    try {
      await apiFetch<Snapshot>("/api/v1/snapshots", {
        method: "POST",
        body: JSON.stringify({ name: trimmed }),
      });
      setName("");
      setCreateOpen(false);
      toast.success("Snapshot created");
      await load();
    } catch {
      toast.error("Failed to create snapshot");
    } finally {
      setCreating(false);
    }
  };
  const handleApply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!applyTarget || !targetOrgId) return;
    setApplying(true);
    try {
      await apiFetch(`/api/v1/snapshots/${applyTarget.id}/apply`, {
        method: "POST",
        body: JSON.stringify({ target_org_id: targetOrgId }),
      });
      toast.success("Snapshot applied");
      setApplyTarget(null);
      setTargetOrgId("");
    } catch {
      toast.error("Failed to apply snapshot");
    } finally {
      setApplying(false);
    }
  };
  return (
    <div className="w-full space-y-6">
      <SettingsHeading
        label="Snapshots"
        description="Capture one client account setup and apply it to another. Create and apply stay explicit."
      />
      <section aria-label="Snapshots">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
              <Camera className="size-4 text-muted-foreground" />
              Snapshots
            </h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Capture this client account&apos;s pipelines, stages, tags, and
              custom fields, then apply them to another client account.
            </p>
          </div>
          <Dialog open={createOpen} onOpenChange={setCreateOpen}>
            <DialogTrigger asChild>
              <Button size="sm">
                <Plus className="size-4" /> Create snapshot
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Create snapshot</DialogTitle>
                <DialogDescription>
                  Captures the current client account&apos;s setup.
                </DialogDescription>
              </DialogHeader>
              <form onSubmit={handleCreate} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="snap-name">Name</Label>
                  <Input
                    id="snap-name"
                    placeholder="Roofing starter"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </div>
                <DialogFooter>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setCreateOpen(false)}
                  >
                    Cancel
                  </Button>
                  <Button type="submit" disabled={creating || !name.trim()}>
                    {creating ? "Creating…" : "Create"}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        </div>
        <div className="mt-4">
          <ContentState
            state={state}
            variant="table"
            skeletonRows={2}
            empty={{ title: "No snapshots yet" }}
          >
            {({ snapshots }) => (
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Name</TableHead>
                    <TableHead>Created</TableHead>
                    <TableHead className="text-right" />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {snapshots.map((snap) => (
                    <TableRow key={snap.id}>
                      <TableCell>
                        <div className="flex items-center gap-3">
                          <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                            <Camera className="size-4" />
                          </span>
                          <span className="font-medium text-foreground">
                            {snap.name}
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {snap.created_at ? formatDate(snap.created_at) : " - "}
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex items-center justify-end gap-1">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              setApplyTarget(snap);
                              setTargetOrgId("");
                            }}
                          >
                            Apply to…
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={`Delete ${snap.name}`}
                            onClick={() => setToDelete(snap)}
                          >
                            <Trash2 className="size-4 text-muted-foreground" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </ContentState>

          <Dialog
            open={applyTarget !== null}
            onOpenChange={(v) => !v && setApplyTarget(null)}
          >
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Apply snapshot</DialogTitle>
                <DialogDescription>
                  Clone &quot;{applyTarget?.name}&quot; into another client
                  account.
                </DialogDescription>
              </DialogHeader>
              <form onSubmit={handleApply} className="space-y-4">
                <div className="space-y-1.5">
                  <Label>Target client account</Label>
                  <Select value={targetOrgId} onValueChange={setTargetOrgId}>
                    <SelectTrigger>
                      <SelectValue placeholder="Select client account" />
                    </SelectTrigger>
                    <SelectContent>
                      {orgs.map((org) => (
                        <SelectItem key={org.id} value={org.id}>
                          {org.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <DialogFooter>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setApplyTarget(null)}
                  >
                    Cancel
                  </Button>
                  <Button type="submit" disabled={applying || !targetOrgId}>
                    {applying ? (
                      <Loader2 className="size-4 animate-spin" />
                    ) : null}
                    {applying ? "Applying…" : "Apply"}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        </div>
      </section>

      <ConfirmDialog
        open={!!toDelete}
        onOpenChange={(o) => !o && setToDelete(null)}
        title="Delete snapshot"
        description={
          toDelete
            ? `Permanently delete "${toDelete.name}". This cannot be undone.`
            : ""
        }
        destructive
        onConfirm={async () => {
          if (!toDelete) return;
          try {
            await apiFetch(`/api/v1/snapshots/${toDelete.id}`, {
              method: "DELETE",
            });
            toast.success("Deleted");
            setToDelete(null);
            await load();
          } catch (err) {
            toast.error(
              err instanceof Error
                ? err.message.slice(0, 160)
                : "Failed to delete",
            );
            throw err;
          }
        }}
      />
    </div>
  );
}
