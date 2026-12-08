"use client";
import * as React from "react";
import {
  Boxes,
  Plus,
  X,
  Loader2,
  Trash2,
  Pencil,
  Database,
  ArrowLeft,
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
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { PillBadge } from "@/components/ui/pill-badge";
import { apiFetch, ApiError } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { SettingsHeading } from "@/components/settings-heading";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
const OBJECT_FIELD_TYPES: {
  value: string;
  label: string;
}[] = [
  { value: "TEXT", label: "Short Text" },
  { value: "LARGE_TEXT", label: "Long Text" },
  { value: "NUMBER", label: "Number" },
  { value: "PHONE", label: "Phone" },
  { value: "DATE", label: "Date" },
  { value: "MONETARY", label: "Monetary" },
  { value: "SINGLE_OPTIONS", label: "Single Option" },
];
const OBJECT_TYPE_LABELS: Record<string, string> = Object.fromEntries(
  OBJECT_FIELD_TYPES.map((t) => [t.value, t.label]),
);
interface ObjectField {
  key: string;
  label: string;
  field_type: string;
  required: boolean;
  unique: boolean;
  options: string[] | null;
  position: number;
}
interface CustomObject {
  id: string;
  key: string;
  name: string;
  plural_name: string;
  description: string | null;
  icon: string | null;
  primary_field: string | null;
  fields: ObjectField[];
}
interface ObjectRecord {
  id: string;
  object_id: string;
  contact_id: string | null;
  data: Record<string, unknown>;
  created_at: string | null;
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
interface DraftField {
  label: string;
  key: string;
  field_type: string;
  required: boolean;
}
function NewObjectEditor({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [name, setName] = React.useState("");
  const [plural, setPlural] = React.useState("");
  const [key, setKey] = React.useState("");
  const [keyTouched, setKeyTouched] = React.useState(false);
  const [fields, setFields] = React.useState<DraftField[]>([
    { label: "", key: "", field_type: "TEXT", required: false },
  ]);
  const [saving, setSaving] = React.useState(false);
  React.useEffect(() => {
    if (open) {
      setName("");
      setPlural("");
      setKey("");
      setKeyTouched(false);
      setFields([{ label: "", key: "", field_type: "TEXT", required: false }]);
    }
  }, [open]);
  const setNameAndKey = (v: string) => {
    setName(v);
    if (!keyTouched) setKey(snakeCase(v));
    if (!plural.trim()) setPlural(v ? `${v}s` : "");
  };
  const updateField = (i: number, patch: Partial<DraftField>) =>
    setFields((prev) =>
      prev.map((f, idx) => (idx === i ? { ...f, ...patch } : f)),
    );
  const create = async () => {
    const cleanFields = fields
      .filter((f) => f.label.trim())
      .map((f, i) => ({
        key: (f.key.trim() || snakeCase(f.label)) as string,
        label: f.label.trim(),
        field_type: f.field_type,
        required: f.required,
        position: i,
      }));
    if (!name.trim() || !key.trim()) {
      toast.error("Name and key are required");
      return;
    }
    setSaving(true);
    try {
      await apiFetch<CustomObject>("/api/v1/custom-objects", {
        method: "POST",
        body: JSON.stringify({
          key: key.trim(),
          name: name.trim(),
          plural_name: plural.trim() || `${name.trim()}s`,
          fields: cleanFields,
          primary_field: cleanFields[0]?.key ?? null,
        }),
      });
      toast.success("Object created");
      onCreated();
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to create object"));
    } finally {
      setSaving(false);
    }
  };
  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title="New custom object"
      subtitle="Name + fields. The internal key is locked after creation."
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={create} disabled={saving}>
            {saving ? "Creating…" : "Create object"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="obj-name">Name (singular)</Label>
            <Input
              id="obj-name"
              value={name}
              onChange={(e) => setNameAndKey(e.target.value)}
              placeholder="Property"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="obj-plural">Plural</Label>
            <Input
              id="obj-plural"
              value={plural}
              onChange={(e) => setPlural(e.target.value)}
              placeholder="Properties"
            />
          </div>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="obj-key">Internal key (locked after creation)</Label>
          <Input
            id="obj-key"
            value={key}
            onChange={(e) => {
              setKeyTouched(true);
              setKey(e.target.value);
            }}
            className="font-mono text-xs"
            placeholder="property"
          />
        </div>

        <div className="space-y-2">
          <Label>Fields</Label>
          {fields.map((f, i) => (
            <div
              key={i}
              className="flex items-end gap-2 rounded-lg border border-border/60 p-2"
            >
              <div className="flex-1 space-y-1">
                <Input
                  value={f.label}
                  onChange={(e) => {
                    const label = e.target.value;
                    updateField(i, {
                      label,
                      key: snakeCase(label),
                    });
                  }}
                  placeholder="Field label"
                  className="h-8"
                />
              </div>
              <div className="w-36 space-y-1">
                <Select
                  value={f.field_type}
                  onValueChange={(v) => updateField(i, { field_type: v })}
                >
                  <SelectTrigger className="h-8">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {OBJECT_FIELD_TYPES.map((t) => (
                      <SelectItem key={t.value} value={t.value}>
                        {t.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <label className="flex h-8 items-center gap-1 whitespace-nowrap text-xs text-muted-foreground">
                <input
                  type="checkbox"
                  className="size-3.5 rounded border-input"
                  checked={f.required}
                  onChange={(e) =>
                    updateField(i, { required: e.target.checked })
                  }
                />
                Req
              </label>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                onClick={() =>
                  setFields((prev) => prev.filter((_, idx) => idx !== i))
                }
                aria-label="Remove field"
              >
                <X className="size-4" />
              </Button>
            </div>
          ))}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              setFields((prev) => [
                ...prev,
                { label: "", key: "", field_type: "TEXT", required: false },
              ])
            }
          >
            <Plus className="size-4" /> Add field
          </Button>
        </div>
      </div>
    </SlideOverPanel>
  );
}
function EditObjectDialog({
  object,
  onClose,
  onSaved,
}: {
  object: CustomObject | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = React.useState("");
  const [plural, setPlural] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  React.useEffect(() => {
    if (object) {
      setName(object.name);
      setPlural(object.plural_name);
      setDescription(object.description ?? "");
    }
  }, [object]);
  const save = async () => {
    if (!object) return;
    if (!name.trim() || !plural.trim()) {
      toast.error("Name and plural are required");
      return;
    }
    setSaving(true);
    try {
      await apiFetch<CustomObject>(`/api/v1/custom-objects/${object.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: name.trim(),
          plural_name: plural.trim(),
          description: description.trim() || null,
        }),
      });
      toast.success("Object saved");
      onSaved();
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save object"));
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog open={object !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Edit object</DialogTitle>
        </DialogHeader>
        {object && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="edit-obj-name">Name (singular)</Label>
                <Input
                  id="edit-obj-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="edit-obj-plural">Plural</Label>
                <Input
                  id="edit-obj-plural"
                  value={plural}
                  onChange={(e) => setPlural(e.target.value)}
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edit-obj-description">
                Description (optional)
              </Label>
              <Input
                id="edit-obj-description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Internal key (locked)</Label>
              <code className="block rounded-md bg-muted px-2 py-1.5 font-mono text-xs text-muted-foreground">
                {object.key}
              </code>
            </div>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button
            onClick={save}
            disabled={saving || !name.trim() || !plural.trim()}
            data-testid="object-edit-save"
          >
            {saving ? <Loader2 className="size-4 animate-spin" /> : null}
            {saving ? "Saving…" : "Save"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
function RecordEditor({
  open,
  onClose,
  object,
  record,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  object: CustomObject;
  record: ObjectRecord | null;
  onSaved: () => void;
}) {
  const isNew = record === null;
  const [data, setData] = React.useState<Record<string, string>>({});
  const [saving, setSaving] = React.useState(false);
  React.useEffect(() => {
    if (!open) return;
    const seeded: Record<string, string> = {};
    for (const f of object.fields) {
      const v = record?.data?.[f.key];
      seeded[f.key] = v === null || v === undefined ? "" : String(v);
    }
    setData(seeded);
  }, [open, object, record]);
  const save = async () => {
    setSaving(true);
    try {
      const payload = { data };
      if (isNew) {
        await apiFetch<ObjectRecord>(
          `/api/v1/custom-objects/${object.id}/records`,
          { method: "POST", body: JSON.stringify(payload) },
        );
      } else {
        await apiFetch<ObjectRecord>(
          `/api/v1/custom-objects/${object.id}/records/${record!.id}`,
          { method: "PATCH", body: JSON.stringify(payload) },
        );
      }
      toast.success(isNew ? "Record created" : "Record saved");
      onSaved();
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save record"));
    } finally {
      setSaving(false);
    }
  };
  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      title={isNew ? `New ${object.name}` : `Edit ${object.name}`}
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving…" : isNew ? "Create" : "Save"}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {object.fields.length === 0 && (
          <p className="text-sm text-muted-foreground">
            This object has no fields.
          </p>
        )}
        {object.fields.map((f) => (
          <div key={f.key} className="space-y-1.5">
            <Label htmlFor={`rec-${f.key}`}>
              {f.label}
              {f.required && <span className="ml-1 text-destructive">*</span>}
            </Label>
            {f.field_type === "SINGLE_OPTIONS" && f.options ? (
              <Select
                value={data[f.key] ?? ""}
                onValueChange={(v) => setData((p) => ({ ...p, [f.key]: v }))}
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select…" />
                </SelectTrigger>
                <SelectContent>
                  {f.options.map((o) => (
                    <SelectItem key={o} value={o}>
                      {o}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            ) : (
              <Input
                id={`rec-${f.key}`}
                type={
                  f.field_type === "NUMBER" || f.field_type === "MONETARY"
                    ? "number"
                    : f.field_type === "DATE"
                      ? "date"
                      : "text"
                }
                value={data[f.key] ?? ""}
                onChange={(e) =>
                  setData((p) => ({ ...p, [f.key]: e.target.value }))
                }
              />
            )}
          </div>
        ))}
      </div>
    </SlideOverPanel>
  );
}
function RecordsBrowser({
  object,
  onBack,
}: {
  object: CustomObject;
  onBack: () => void;
}) {
  const [reloadKey, setReloadKey] = React.useState(0);
  const reload = React.useCallback(() => setReloadKey((k) => k + 1), []);
  const [editorOpen, setEditorOpen] = React.useState(false);
  const [editing, setEditing] = React.useState<ObjectRecord | null>(null);
  const state = usePageData<ObjectRecord[]>({
    cacheKey: "app/dashboard/settings/objects/page.tsx#1",
    deps: [reloadKey, object.id],
    fetcher: (signal) =>
      apiFetch<ObjectRecord[]>(`/api/v1/custom-objects/${object.id}/records`, {
        signal,
      }),
  });
  const cols = object.fields.slice(0, 4);
  const remove = async (rec: ObjectRecord) => {
    if (!window.confirm("Delete this record?")) return;
    try {
      await apiFetch<void>(
        `/api/v1/custom-objects/${object.id}/records/${rec.id}`,
        { method: "DELETE" },
      );
      reload();
    } catch {
      toast.error("Failed to delete record");
    }
  };
  return (
    <section className="border-b border-border pb-5 last:border-b-0 last:pb-0">
      <div className="flex flex-row items-start justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
            <button
              type="button"
              onClick={onBack}
              className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label="Back to objects"
            >
              <ArrowLeft className="size-4" />
            </button>
            <Database className="size-4 text-muted-foreground" />
            {object.plural_name}
          </h3>
        </div>
        <Button
          size="sm"
          onClick={() => {
            setEditing(null);
            setEditorOpen(true);
          }}
        >
          <Plus className="size-4" /> New {object.name}
        </Button>
      </div>
      <div className="mt-4">
        <ContentState
          state={state}
          variant="table"
          skeletonRows={3}
          empty={{
            icon: <Database className="size-5" />,
            title: `No ${object.plural_name.toLowerCase()} yet`,
            description: "Create one to get started.",
          }}
        >
          {(records) => (
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  {cols.map((c) => (
                    <TableHead key={c.key}>{c.label}</TableHead>
                  ))}
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {records.map((rec) => (
                  <TableRow key={rec.id}>
                    {cols.map((c) => (
                      <TableCell key={c.key} className="text-foreground">
                        {rec.data?.[c.key] != null
                          ? String(rec.data[c.key])
                          : " - "}
                      </TableCell>
                    ))}
                    <TableCell className="text-right">
                      <div className="flex items-center justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => {
                            setEditing(rec);
                            setEditorOpen(true);
                          }}
                          aria-label="Edit record"
                        >
                          <Pencil className="size-4" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => remove(rec)}
                          aria-label="Delete record"
                        >
                          <Trash2 className="size-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </ContentState>
      </div>

      <RecordEditor
        open={editorOpen}
        onClose={() => setEditorOpen(false)}
        object={object}
        record={editing}
        onSaved={reload}
      />
    </section>
  );
}
export default function CustomObjectsPage() {
  const [reloadKey, setReloadKey] = React.useState(0);
  const reload = React.useCallback(() => setReloadKey((k) => k + 1), []);
  const [newOpen, setNewOpen] = React.useState(false);
  const [editingObject, setEditingObject] = React.useState<CustomObject | null>(
    null,
  );
  const [activeObject, setActiveObject] = React.useState<CustomObject | null>(
    null,
  );
  const state = usePageData<CustomObject[]>({
    cacheKey: "app/dashboard/settings/objects/page.tsx#2",
    deps: [reloadKey],
    fetcher: (signal) =>
      apiFetch<CustomObject[]>("/api/v1/custom-objects", { signal }),
  });
  const deleteObject = async (o: CustomObject) => {
    if (
      !window.confirm(
        `Delete object "${o.name}" and all its records? This cannot be undone.`,
      )
    )
      return;
    try {
      await apiFetch<void>(`/api/v1/custom-objects/${o.id}`, {
        method: "DELETE",
      });
      toast.success("Object deleted");
      reload();
    } catch {
      toast.error("Failed to delete object");
    }
  };
  if (activeObject) {
    return (
      <>
        <SettingsHeading label="Custom Objects" />
        <RecordsBrowser
          object={activeObject}
          onBack={() => setActiveObject(null)}
        />
      </>
    );
  }
  return (
    <>
      <SettingsHeading label="Custom Objects" />
      <section className="border-b border-border pb-5 last:border-b-0 last:pb-0">
        <div className="flex flex-row items-start justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
              <Boxes className="size-4 text-muted-foreground" />
              Objects
            </h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Define your own object types (name + fields) and browse their
              records.
            </p>
          </div>
          <Button size="sm" onClick={() => setNewOpen(true)}>
            <Plus className="size-4" /> New object
          </Button>
        </div>
        <div className="mt-4">
          <ContentState
            state={state}
            variant="table"
            skeletonRows={2}
            empty={{
              icon: <Boxes className="size-5" />,
              title: "No custom objects",
              description: "Create one to model data beyond contacts.",
            }}
          >
            {(objects) => (
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Name</TableHead>
                    <TableHead>Key</TableHead>
                    <TableHead>Fields</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {objects.map((o) => (
                    <TableRow key={o.id}>
                      <TableCell>
                        <button
                          type="button"
                          onClick={() => setActiveObject(o)}
                          className="font-medium text-primary hover:underline"
                        >
                          {o.plural_name}
                        </button>
                        {o.description && (
                          <div className="text-xs text-muted-foreground">
                            {o.description}
                          </div>
                        )}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-muted-foreground">
                        {o.key}
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-wrap gap-1">
                          {o.fields.length === 0 ? (
                            <span className="text-xs text-muted-foreground">
                              No fields
                            </span>
                          ) : (
                            o.fields.slice(0, 5).map((f) => (
                              <PillBadge key={f.key} tone="neutral" size="sm">
                                {f.label}
                                <span className="ml-1 opacity-60">
                                  {OBJECT_TYPE_LABELS[f.field_type] ??
                                    f.field_type}
                                </span>
                              </PillBadge>
                            ))
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex items-center justify-end gap-1">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => setActiveObject(o)}
                          >
                            <Database className="size-3.5" /> Records
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => setEditingObject(o)}
                            aria-label={`Edit ${o.name}`}
                            data-testid={`object-edit-${o.key}`}
                          >
                            <Pencil className="size-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => deleteObject(o)}
                            aria-label={`Delete ${o.name}`}
                          >
                            <Trash2 className="size-4" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </ContentState>
        </div>
      </section>

      <NewObjectEditor
        open={newOpen}
        onClose={() => setNewOpen(false)}
        onCreated={reload}
      />

      <EditObjectDialog
        object={editingObject}
        onClose={() => setEditingObject(null)}
        onSaved={reload}
      />
    </>
  );
}
