"use client";
import { useCallback, useMemo, useState } from "react";
import {
  Plus,
  FolderPlus,
  Copy,
  Search,
  Pencil,
  Trash2,
  MoreVertical,
  Loader2,
  Folder,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from "@/components/ui/dropdown-menu";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { apiFetch } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { SettingsHeading } from "@/components/settings-heading";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
interface CustomValue {
  id: string;
  name: string;
  key: string;
  value: string;
  folder: string | null;
  token?: string;
}
function tokenFor(cv: CustomValue): string {
  return cv.token ?? `{{custom_values.${cv.key}}}`;
}
function keyFromName(name: string): string {
  return name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .replace(/^([0-9])/, "_$1")
    .slice(0, 100);
}
type Tab = "all" | "folders";
interface EditState {
  originalKey: string | null;
  name: string;
  value: string;
  folder: string;
}
const EMPTY_EDIT: EditState = {
  originalKey: null,
  name: "",
  value: "",
  folder: "",
};
export default function CustomValuesPage() {
  const [tab, setTab] = useState<Tab>("all");
  const [search, setSearch] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [edit, setEdit] = useState<EditState | null>(null);
  const [folderDialog, setFolderDialog] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const state = usePageData<CustomValue[]>({
    cacheKey: "app/dashboard/settings/custom-values/page.tsx#1",
    deps: [reloadKey],
    fetcher: (signal) =>
      apiFetch<CustomValue[]>("/api/v1/custom-values", { signal }),
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  const copyToken = async (cv: CustomValue) => {
    const token = tokenFor(cv);
    try {
      await navigator.clipboard.writeText(token);
      toast.success(`Copied ${token}`);
    } catch {
      toast.error("Couldn't copy to clipboard");
    }
  };
  const saveValue = async () => {
    if (!edit) return;
    const name = edit.name.trim();
    if (!name) {
      toast.error("Name is required");
      return;
    }
    const key = edit.originalKey ?? keyFromName(name);
    if (!key) {
      toast.error("Couldn't derive a merge key from that name");
      return;
    }
    setSaving(true);
    try {
      await apiFetch<CustomValue>(
        `/api/v1/custom-values/${encodeURIComponent(key)}`,
        {
          method: "PUT",
          body: JSON.stringify({
            name,
            value: edit.value,
            folder: edit.folder.trim() || null,
          }),
        },
      );
      setEdit(null);
      reload();
    } catch {
      toast.error("Failed to save value");
    } finally {
      setSaving(false);
    }
  };
  const handleDelete = async (cv: CustomValue) => {
    if (!window.confirm(`Delete custom value "${cv.name}"?`)) return;
    try {
      await apiFetch<void>(
        `/api/v1/custom-values/${encodeURIComponent(cv.key)}`,
        {
          method: "DELETE",
        },
      );
      reload();
    } catch {
      toast.error("Failed to delete value");
    }
  };
  return (
    <>
      <SettingsHeading label="Custom Values" />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-lg font-bold text-foreground">Custom values</h2>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Button variant="outline" onClick={() => setFolderDialog("")}>
            <FolderPlus className="size-4" /> Add folder
          </Button>
          <Button onClick={() => setEdit({ ...EMPTY_EDIT })}>
            <Plus className="size-4" /> Add custom value
          </Button>
        </div>
      </div>

      <div className="mb-3 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <SegmentedControl<Tab>
          size="default"
          value={tab}
          onValueChange={setTab}
          options={[
            { value: "all", label: "All values" },
            { value: "folders", label: "Folders" },
          ]}
        />
        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search values"
            className="h-9 pl-8"
          />
        </div>
      </div>

      <ContentState
        state={state}
        variant="table"
        skeletonRows={4}
        empty={{ title: "No custom values set" }}
      >
        {(values) => (
          <CustomValuesBody
            values={values}
            tab={tab}
            search={search}
            onEdit={(cv) =>
              setEdit({
                originalKey: cv.key,
                name: cv.name,
                value: cv.value,
                folder: cv.folder ?? "",
              })
            }
            onDelete={handleDelete}
            onCopy={copyToken}
            onAddToFolder={(folder) => setEdit({ ...EMPTY_EDIT, folder })}
          />
        )}
      </ContentState>

      <Dialog open={edit !== null} onOpenChange={(o) => !o && setEdit(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>
              {edit?.originalKey ? "Edit custom value" : "Add custom value"}
            </DialogTitle>
          </DialogHeader>
          {edit && (
            <div className="space-y-3">
              <div className="space-y-1.5">
                <Label htmlFor="cv-name">Name</Label>
                <Input
                  id="cv-name"
                  placeholder="Company name"
                  value={edit.name}
                  onChange={(e) => setEdit({ ...edit, name: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="cv-folder">Folder (optional)</Label>
                <Input
                  id="cv-folder"
                  placeholder="e.g. Calendar links"
                  value={edit.folder}
                  onChange={(e) => setEdit({ ...edit, folder: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Merge key</Label>
                <code className="block rounded-md bg-muted px-2 py-1.5 font-mono text-xs text-muted-foreground">
                  {`{{custom_values.${edit.originalKey ?? (keyFromName(edit.name) || "your_key")}}}`}
                </code>
                {!edit.originalKey && (
                  <p className="text-xs text-muted-foreground">
                    The merge key is generated from the name and can&apos;t be
                    changed later.
                  </p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="cv-value">Value</Label>
                <Input
                  id="cv-value"
                  placeholder="Your Company"
                  value={edit.value}
                  onChange={(e) => setEdit({ ...edit, value: e.target.value })}
                />
              </div>
            </div>
          )}
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setEdit(null)}
              disabled={saving}
            >
              Cancel
            </Button>
            <Button onClick={saveValue} disabled={saving || !edit?.name.trim()}>
              {saving ? <Loader2 className="size-4 animate-spin" /> : null}
              {saving ? "Saving…" : "Save"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={folderDialog !== null}
        onOpenChange={(o) => !o && setFolderDialog(null)}
      >
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Add folder</DialogTitle>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label htmlFor="folder-name">Folder name</Label>
            <Input
              id="folder-name"
              placeholder="Calendar links"
              value={folderDialog ?? ""}
              onChange={(e) => setFolderDialog(e.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              A folder appears once it has at least one custom value.
            </p>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setFolderDialog(null)}>
              Cancel
            </Button>
            <Button
              disabled={!folderDialog?.trim()}
              onClick={() => {
                setEdit({ ...EMPTY_EDIT, folder: (folderDialog ?? "").trim() });
                setFolderDialog(null);
              }}
            >
              Add value to folder
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
function CustomValuesBody({
  values,
  tab,
  search,
  onEdit,
  onDelete,
  onCopy,
  onAddToFolder,
}: {
  values: CustomValue[];
  tab: Tab;
  search: string;
  onEdit: (cv: CustomValue) => void;
  onDelete: (cv: CustomValue) => void;
  onCopy: (cv: CustomValue) => void;
  onAddToFolder: (folder: string) => void;
}) {
  const q = search.trim().toLowerCase();
  const filtered = useMemo(() => {
    if (!q) return values;
    return values.filter(
      (cv) =>
        cv.name.toLowerCase().includes(q) ||
        cv.key.toLowerCase().includes(q) ||
        cv.value.toLowerCase().includes(q) ||
        (cv.folder ?? "").toLowerCase().includes(q),
    );
  }, [values, q]);
  const folders = useMemo(() => {
    const map = new Map<string, CustomValue[]>();
    for (const cv of filtered) {
      const f = cv.folder?.trim();
      if (!f) continue;
      if (!map.has(f)) map.set(f, []);
      map.get(f)!.push(cv);
    }
    return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [filtered]);
  if (tab === "folders") {
    if (folders.length === 0) {
      return (
        <div className="rounded-lg border border-dashed border-border/60 px-4 py-10 text-center text-sm text-muted-foreground">
          No folders yet. Add a folder to a custom value to group it.
        </div>
      );
    }
    return (
      <div className="space-y-4">
        {folders.map(([folder, items]) => (
          <div key={folder} className="rounded-lg border border-border/60">
            <div className="flex items-center justify-between border-b border-border/60 px-4 py-2.5">
              <span className="flex items-center gap-2 text-sm font-medium text-foreground">
                <Folder className="size-4 text-muted-foreground" />
                {folder}
                <span className="text-xs font-normal text-muted-foreground">
                  ({items.length})
                </span>
              </span>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onAddToFolder(folder)}
              >
                <Plus className="size-3.5" /> Add
              </Button>
            </div>
            <ValuesTable
              values={items}
              showFolder={false}
              onEdit={onEdit}
              onDelete={onDelete}
              onCopy={onCopy}
            />
          </div>
        ))}
      </div>
    );
  }
  if (filtered.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-border/60 px-4 py-10 text-center text-sm text-muted-foreground">
        No matching custom values.
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-border/60">
      <ValuesTable
        values={filtered}
        showFolder
        onEdit={onEdit}
        onDelete={onDelete}
        onCopy={onCopy}
      />
    </div>
  );
}
function ValuesTable({
  values,
  showFolder,
  onEdit,
  onDelete,
  onCopy,
}: {
  values: CustomValue[];
  showFolder: boolean;
  onEdit: (cv: CustomValue) => void;
  onDelete: (cv: CustomValue) => void;
  onCopy: (cv: CustomValue) => void;
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead>Name</TableHead>
          {showFolder && <TableHead>Folder</TableHead>}
          <TableHead>Key</TableHead>
          <TableHead>Value</TableHead>
          <TableHead className="w-10" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {values.map((cv) => (
          <TableRow key={cv.id}>
            <TableCell className="font-medium text-foreground">
              {cv.name}
            </TableCell>
            {showFolder && (
              <TableCell className="text-muted-foreground">
                {cv.folder || " - "}
              </TableCell>
            )}
            <TableCell>
              <button
                type="button"
                onClick={() => onCopy(cv)}
                className="inline-flex max-w-[16rem] items-center gap-1.5 rounded-md bg-muted px-2 py-1 font-mono text-xs text-muted-foreground transition-colors hover:bg-muted/70 hover:text-foreground"
                title="Copy merge token"
              >
                <span className="truncate">{tokenFor(cv)}</span>
                <Copy className="size-3 shrink-0" />
              </button>
            </TableCell>
            <TableCell
              className="max-w-[20rem] truncate text-foreground"
              title={cv.value}
            >
              {cv.value || " - "}
            </TableCell>
            <TableCell className="text-right">
              <DropdownMenu>
                <DropdownMenuTrigger>
                  <button
                    type="button"
                    className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                    aria-label={`Actions for ${cv.name}`}
                  >
                    <MoreVertical className="size-4" />
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-36">
                  <DropdownMenuItem onClick={() => onEdit(cv)}>
                    <Pencil className="size-4" /> Edit
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => onCopy(cv)}>
                    <Copy className="size-4" /> Copy token
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() => onDelete(cv)}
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
  );
}
