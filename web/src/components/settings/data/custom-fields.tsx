"use client";
import * as React from "react";
import {
  SlidersHorizontal,
  Plus,
  X,
  Loader2,
  Folder,
  FolderPlus,
  Pencil,
  ChevronUp,
  ChevronDown,
  Trash2,
} from "lucide-react";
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
  DialogFooter,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { PillBadge } from "@/components/ui/pill-badge";
import { apiFetch, ApiError } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { SettingsHeading } from "@/components/settings-heading";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
const FIELD_TYPES: {
  value: string;
  label: string;
  hasOptions?: boolean;
}[] = [
  { value: "TEXT", label: "Short Text" },
  { value: "LARGE_TEXT", label: "Long Text" },
  { value: "SINGLE_OPTIONS", label: "Single Option", hasOptions: true },
  { value: "MULTIPLE_OPTIONS", label: "Multiple Options", hasOptions: true },
  { value: "RADIO", label: "Radio", hasOptions: true },
  { value: "DATE", label: "Date" },
  { value: "MONETARY", label: "Monetary" },
  { value: "NUMERICAL", label: "Number" },
  { value: "PHONE", label: "Phone" },
  { value: "CHECKBOX", label: "Checkbox" },
];
const TYPE_LABELS: Record<string, string> = Object.fromEntries(
  FIELD_TYPES.map((t) => [t.value, t.label]),
);
const TYPE_HAS_OPTIONS = new Set(
  FIELD_TYPES.filter((t) => t.hasOptions).map((t) => t.value),
);
type Entity = "contact" | "opportunity";
interface CustomField {
  id: string;
  key: string;
  label: string;
  field_type: string;
  entity: string;
  options: string[] | null;
  folder_id: string | null;
  position: number;
}
interface Folder {
  id: string;
  name: string;
  entity: string;
  parent_id: string | null;
  position: number;
}
function snakeCase(input: string): string {
  return input
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}
function apiMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String(
          (
            parsed as {
              detail: unknown;
            }
          ).detail,
        );
      }
    } catch {}
    return body || fallback;
  }
  return fallback;
}
function RowCheckbox({
  checked,
  indeterminate,
  onChange,
  ariaLabel,
}: {
  checked: boolean;
  indeterminate?: boolean;
  onChange: (checked: boolean) => void;
  ariaLabel: string;
}) {
  const ref = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => {
    if (ref.current) ref.current.indeterminate = !!indeterminate && !checked;
  }, [indeterminate, checked]);
  return (
    <input
      ref={ref}
      type="checkbox"
      checked={checked}
      onChange={(e) => onChange(e.target.checked)}
      aria-label={ariaLabel}
      className="size-4 cursor-pointer rounded border border-input accent-primary"
    />
  );
}
export default function CustomFieldsPage() {
  const [entity, setEntity] = React.useState<Entity>("contact");
  const [reloadKey, setReloadKey] = React.useState(0);
  const reload = React.useCallback(() => setReloadKey((k) => k + 1), []);
  const [label, setLabel] = React.useState("");
  const [key, setKey] = React.useState("");
  const [keyTouched, setKeyTouched] = React.useState(false);
  const [fieldType, setFieldType] = React.useState<string>("TEXT");
  const [optionsText, setOptionsText] = React.useState("");
  const [folderId, setFolderId] = React.useState<string>("none");
  const [adding, setAdding] = React.useState(false);
  const [newFolder, setNewFolder] = React.useState("");
  const [addingFolder, setAddingFolder] = React.useState(false);
  const [selectedIds, setSelectedIds] = React.useState<Set<string>>(new Set());
  const [confirmPruneOpen, setConfirmPruneOpen] = React.useState(false);
  const [pruning, setPruning] = React.useState(false);
  const fieldsState = usePageData<CustomField[]>({
    cacheKey: "app/dashboard/settings/custom-fields/page.tsx#1",
    deps: [reloadKey, entity],
    fetcher: (signal) =>
      apiFetch<CustomField[]>(`/api/v1/custom-fields?entity=${entity}`, {
        signal,
      }),
  });
  const foldersState = usePageData<Folder[]>({
    cacheKey: "app/dashboard/settings/custom-fields/page.tsx#2",
    deps: [reloadKey, entity],
    fetcher: (signal) =>
      apiFetch<Folder[]>(`/api/v1/custom-field-folders?entity=${entity}`, {
        signal,
      }),
  });
  const folders: Folder[] =
    foldersState.status === "success" ? foldersState.data : [];
  const handleLabelChange = (value: string) => {
    setLabel(value);
    if (!keyTouched) setKey(snakeCase(value));
  };
  const handleAddField = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedLabel = label.trim();
    const trimmedKey = key.trim();
    if (!trimmedLabel || !trimmedKey) return;
    const options = TYPE_HAS_OPTIONS.has(fieldType)
      ? optionsText
          .split(/[\n,]/)
          .map((s) => s.trim())
          .filter(Boolean)
      : null;
    if (TYPE_HAS_OPTIONS.has(fieldType) && (!options || options.length === 0)) {
      toast.error("Add at least one option for this field type");
      return;
    }
    setAdding(true);
    try {
      await apiFetch<CustomField>("/api/v1/custom-fields", {
        method: "POST",
        body: JSON.stringify({
          key: trimmedKey,
          label: trimmedLabel,
          field_type: fieldType,
          entity,
          options,
          folder_id: folderId === "none" ? null : folderId,
        }),
      });
      setLabel("");
      setKey("");
      setKeyTouched(false);
      setFieldType("TEXT");
      setOptionsText("");
      setFolderId("none");
      reload();
    } catch (err) {
      toast.error(
        err instanceof ApiError && err.status === 409
          ? "Field key already exists"
          : apiMessage(err, "Failed to add custom field"),
      );
    } finally {
      setAdding(false);
    }
  };
  const handleDeleteField = async (field: CustomField) => {
    if (!window.confirm(`Delete custom field "${field.label}"?`)) return;
    try {
      await apiFetch<void>(`/api/v1/custom-fields/${field.id}`, {
        method: "DELETE",
      });
      reload();
    } catch {
      toast.error("Failed to delete field");
    }
  };
  const allFields: CustomField[] =
    fieldsState.status === "success" ? fieldsState.data : [];
  React.useEffect(() => {
    setSelectedIds((prev) => {
      if (prev.size === 0) return prev;
      const live = new Set(allFields.map((f) => f.id));
      const next = new Set([...prev].filter((id) => live.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [allFields]);
  const toggleSelected = (id: string, checked: boolean) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  };
  const allSelected =
    allFields.length > 0 && allFields.every((f) => selectedIds.has(f.id));
  const someSelected = selectedIds.size > 0;
  const toggleSelectAll = (checked: boolean) => {
    setSelectedIds(checked ? new Set(allFields.map((f) => f.id)) : new Set());
  };
  const handleBulkDelete = async () => {
    if (selectedIds.size === 0) return;
    setPruning(true);
    try {
      const { deleted } = await apiFetch<{
        deleted: number;
      }>("/api/v1/custom-fields/bulk-delete", {
        method: "POST",
        body: JSON.stringify({ ids: [...selectedIds] }),
      });
      toast.success(
        `Deleted ${deleted} custom field${deleted === 1 ? "" : "s"}`,
      );
      setSelectedIds(new Set());
      setConfirmPruneOpen(false);
      reload();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to delete selected fields"));
    } finally {
      setPruning(false);
    }
  };
  const moveField = async (field: CustomField, dir: -1 | 1) => {
    try {
      await apiFetch<CustomField>(`/api/v1/custom-fields/${field.id}`, {
        method: "PATCH",
        body: JSON.stringify({ position: Math.max(0, field.position + dir) }),
      });
      reload();
    } catch {
      toast.error("Failed to reorder");
    }
  };
  const setFieldFolder = async (field: CustomField, fid: string) => {
    try {
      await apiFetch<CustomField>(`/api/v1/custom-fields/${field.id}`, {
        method: "PATCH",
        body: JSON.stringify({ folder_id: fid === "none" ? null : fid }),
      });
      reload();
    } catch {
      toast.error("Failed to move field");
    }
  };
  const handleAddFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = newFolder.trim();
    if (!name) return;
    setAddingFolder(true);
    try {
      await apiFetch<Folder>("/api/v1/custom-field-folders", {
        method: "POST",
        body: JSON.stringify({ name, entity }),
      });
      setNewFolder("");
      reload();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to add folder"));
    } finally {
      setAddingFolder(false);
    }
  };
  const renameFolder = async (folder: Folder) => {
    const name = window.prompt("Rename folder", folder.name);
    if (!name?.trim() || name.trim() === folder.name) return;
    try {
      await apiFetch<Folder>(`/api/v1/custom-field-folders/${folder.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: name.trim() }),
      });
      reload();
    } catch {
      toast.error("Failed to rename folder");
    }
  };
  const moveFolder = async (folder: Folder, dir: -1 | 1) => {
    try {
      await apiFetch<Folder>(`/api/v1/custom-field-folders/${folder.id}`, {
        method: "PATCH",
        body: JSON.stringify({ position: Math.max(0, folder.position + dir) }),
      });
      reload();
    } catch {
      toast.error("Failed to reorder folder");
    }
  };
  const deleteFolder = async (folder: Folder) => {
    if (
      !window.confirm(
        `Delete folder "${folder.name}"? Its fields stay but become unfiled.`,
      )
    )
      return;
    try {
      await apiFetch<void>(`/api/v1/custom-field-folders/${folder.id}`, {
        method: "DELETE",
      });
      reload();
    } catch {
      toast.error("Failed to delete folder");
    }
  };
  const grouped = React.useMemo(() => {
    const fields =
      fieldsState.status === "success"
        ? fieldsState.data
        : ([] as CustomField[]);
    const byFolder = new Map<string | null, CustomField[]>();
    for (const f of fields) {
      const k = f.folder_id ?? null;
      if (!byFolder.has(k)) byFolder.set(k, []);
      byFolder.get(k)!.push(f);
    }
    for (const arr of byFolder.values())
      arr.sort(
        (a, b) => a.position - b.position || a.label.localeCompare(b.label),
      );
    return byFolder;
  }, [fieldsState]);
  const folderOptions = [
    { id: "none", name: "Unfiled" },
    ...folders.map((f) => ({ id: f.id, name: f.name })),
  ];
  const renderFieldRow = (field: CustomField) => (
    <TableRow
      key={field.id}
      data-state={selectedIds.has(field.id) ? "selected" : undefined}
    >
      <TableCell className="w-10">
        <RowCheckbox
          checked={selectedIds.has(field.id)}
          onChange={(c) => toggleSelected(field.id, c)}
          ariaLabel={`Select ${field.label}`}
        />
      </TableCell>
      <TableCell className="font-mono text-xs text-foreground">
        {field.key}
      </TableCell>
      <TableCell className="text-foreground">{field.label}</TableCell>
      <TableCell>
        <PillBadge tone="neutral" size="sm">
          {TYPE_LABELS[field.field_type] ?? field.field_type}
        </PillBadge>
      </TableCell>
      <TableCell>
        <div className="w-40">
          <Select
            value={field.folder_id ?? "none"}
            onValueChange={(v) => setFieldFolder(field, v)}
          >
            <SelectTrigger className="h-8">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {folderOptions.map((f) => (
                <SelectItem key={f.id} value={f.id}>
                  {f.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </TableCell>
      <TableCell className="text-right">
        <div className="flex items-center justify-end gap-0.5">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => moveField(field, -1)}
            aria-label={`Move ${field.label} up`}
          >
            <ChevronUp className="size-4" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            onClick={() => moveField(field, 1)}
            aria-label={`Move ${field.label} down`}
          >
            <ChevronDown className="size-4" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            onClick={() => handleDeleteField(field)}
            aria-label={`Delete ${field.label}`}
          >
            <X className="size-4" />
          </Button>
        </div>
      </TableCell>
    </TableRow>
  );
  const showOptions = TYPE_HAS_OPTIONS.has(fieldType);
  return (
    <>
      <SettingsHeading label="Custom Fields" />

      <div className="mb-5 flex items-center justify-between">
        <SegmentedControl<Entity>
          size="default"
          value={entity}
          onValueChange={setEntity}
          options={[
            { value: "contact", label: "Contact" },
            { value: "opportunity", label: "Opportunity" },
          ]}
          aria-label="Field entity"
        />
      </div>

      <section className="border-b border-border pb-5 last:border-b-0 last:pb-0">
        <div>
          <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
            <Folder className="size-4 text-muted-foreground" />
            Folders
          </h3>
          <p className="mt-1 text-sm text-muted-foreground">
            Group fields into record-layout sections.
          </p>
        </div>
        <div className="mt-4">
          <ContentState
            state={foldersState}
            variant="table"
            skeletonRows={2}
            empty={{
              icon: <Folder className="size-5" />,
              title: "No folders yet",
              description: "Add a folder to organize your fields.",
            }}
          >
            {(rows) => (
              <div className="rounded-lg border border-border/60">
                <Table>
                  <TableBody>
                    {[...rows]
                      .sort((a, b) => a.position - b.position)
                      .map((folder) => (
                        <TableRow key={folder.id}>
                          <TableCell className="text-foreground">
                            <span className="flex items-center gap-2">
                              <Folder className="size-4 text-muted-foreground" />
                              {folder.name}
                            </span>
                          </TableCell>
                          <TableCell className="text-right">
                            <div className="flex items-center justify-end gap-0.5">
                              <Button
                                variant="ghost"
                                size="icon"
                                onClick={() => moveFolder(folder, -1)}
                                aria-label={`Move ${folder.name} up`}
                              >
                                <ChevronUp className="size-4" />
                              </Button>
                              <Button
                                variant="ghost"
                                size="icon"
                                onClick={() => moveFolder(folder, 1)}
                                aria-label={`Move ${folder.name} down`}
                              >
                                <ChevronDown className="size-4" />
                              </Button>
                              <Button
                                variant="ghost"
                                size="icon"
                                onClick={() => renameFolder(folder)}
                                aria-label={`Rename ${folder.name}`}
                              >
                                <Pencil className="size-4" />
                              </Button>
                              <Button
                                variant="ghost"
                                size="icon"
                                onClick={() => deleteFolder(folder)}
                                aria-label={`Delete ${folder.name}`}
                              >
                                <X className="size-4" />
                              </Button>
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </ContentState>

          <form
            onSubmit={handleAddFolder}
            className="mt-4 flex items-end gap-2"
          >
            <div className="flex-1 space-y-1.5">
              <Label htmlFor="folder-name">New folder</Label>
              <Input
                id="folder-name"
                placeholder="Property details"
                value={newFolder}
                onChange={(e) => setNewFolder(e.target.value)}
              />
            </div>
            <Button type="submit" disabled={addingFolder || !newFolder.trim()}>
              {addingFolder ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <FolderPlus className="size-4" />
              )}
              Add folder
            </Button>
          </form>
        </div>
      </section>

      <section className="border-b border-border pb-5 last:border-b-0 last:pb-0">
        <div>
          <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
            <SlidersHorizontal className="size-4 text-muted-foreground" />
            {entity === "contact" ? "Contact" : "Opportunity"} fields
          </h3>
        </div>
        <div className="mt-4">
          {allFields.length > 0 && (
            <div className="mb-3 flex items-center justify-between gap-3 rounded-lg border border-border/60 bg-muted/40 px-3 py-2">
              <label className="flex cursor-pointer items-center gap-2 text-sm text-muted-foreground">
                <RowCheckbox
                  checked={allSelected}
                  indeterminate={someSelected}
                  onChange={toggleSelectAll}
                  ariaLabel="Select all custom fields"
                />
                {someSelected ? `${selectedIds.size} selected` : "Select all"}
              </label>
              <Button
                variant="destructive"
                size="sm"
                disabled={!someSelected}
                onClick={() => setConfirmPruneOpen(true)}
              >
                <Trash2 className="size-4" />
                Delete selected ({selectedIds.size})
              </Button>
            </div>
          )}
          <ContentState
            state={fieldsState}
            variant="table"
            skeletonRows={3}
            empty={{
              icon: <SlidersHorizontal className="size-5" />,
              title: "No custom fields defined",
            }}
          >
            {(fields) => {
              const sections: {
                label: string | null;
                items: CustomField[];
              }[] = [];
              const unfiled = grouped.get(null);
              if (unfiled && unfiled.length)
                sections.push({ label: null, items: unfiled });
              for (const folder of [...folders].sort(
                (a, b) => a.position - b.position,
              )) {
                const items = grouped.get(folder.id);
                if (items && items.length)
                  sections.push({ label: folder.name, items });
              }
              if (sections.length === 0 && fields.length) {
                sections.push({ label: null, items: fields });
              }
              return (
                <div className="space-y-5">
                  {sections.map((section) => (
                    <div key={section.label ?? "__unfiled"}>
                      <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        {section.label ? (
                          <>
                            <Folder className="size-3.5" />
                            {section.label}
                          </>
                        ) : (
                          "Unfiled"
                        )}
                      </p>
                      <div className="rounded-lg border border-border/60">
                        <Table>
                          <TableHeader>
                            <TableRow className="hover:bg-transparent">
                              <TableHead className="w-10" />
                              <TableHead>Key</TableHead>
                              <TableHead>Label</TableHead>
                              <TableHead>Type</TableHead>
                              <TableHead className="w-44">Folder</TableHead>
                              <TableHead />
                            </TableRow>
                          </TableHeader>
                          <TableBody>
                            {section.items.map(renderFieldRow)}
                          </TableBody>
                        </Table>
                      </div>
                    </div>
                  ))}
                </div>
              );
            }}
          </ContentState>

          <form onSubmit={handleAddField} className="mt-5 space-y-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
              <div className="flex-1 space-y-1.5">
                <Label htmlFor="cf-label">Label</Label>
                <Input
                  id="cf-label"
                  placeholder="Roof Square Footage"
                  value={label}
                  onChange={(e) => handleLabelChange(e.target.value)}
                />
              </div>
              <div className="flex-1 space-y-1.5">
                <Label htmlFor="cf-key">Key</Label>
                <Input
                  id="cf-key"
                  placeholder="roof_square_footage"
                  value={key}
                  onChange={(e) => {
                    setKeyTouched(true);
                    setKey(e.target.value);
                  }}
                  className="font-mono text-xs"
                />
              </div>
            </div>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
              <div className="space-y-1.5 sm:w-48">
                <Label>Type</Label>
                <Select value={fieldType} onValueChange={setFieldType}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {FIELD_TYPES.map((t) => (
                      <SelectItem key={t.value} value={t.value}>
                        {t.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5 sm:w-48">
                <Label>Folder</Label>
                <Select value={folderId} onValueChange={setFolderId}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {folderOptions.map((f) => (
                      <SelectItem key={f.id} value={f.id}>
                        {f.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {showOptions && (
                <div className="flex-1 space-y-1.5">
                  <Label htmlFor="cf-options">Options (comma or newline)</Label>
                  <Input
                    id="cf-options"
                    placeholder="Asphalt, Metal, Tile"
                    value={optionsText}
                    onChange={(e) => setOptionsText(e.target.value)}
                  />
                </div>
              )}
              <Button
                type="submit"
                disabled={adding || !label.trim() || !key.trim()}
              >
                {adding ? (
                  <Loader2 className="size-4 animate-spin" />
                ) : (
                  <Plus className="size-4" />
                )}
                {adding ? "Adding…" : "Add field"}
              </Button>
            </div>
          </form>
        </div>
      </section>

      <Dialog open={confirmPruneOpen} onOpenChange={setConfirmPruneOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              Delete {selectedIds.size} custom field
              {selectedIds.size === 1 ? "" : "s"}?
            </DialogTitle>
            <DialogDescription>
              This removes the field definitions; values already stored on
              contacts are not scrubbed.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setConfirmPruneOpen(false)}
              disabled={pruning}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={handleBulkDelete}
              disabled={pruning}
            >
              {pruning ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <Trash2 className="size-4" />
              )}
              {pruning ? "Deleting…" : "Delete fields"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
