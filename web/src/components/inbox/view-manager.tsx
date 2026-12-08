"use client";

import * as React from "react";
import { ArrowUp, ArrowDown, Pencil, Trash2, Lock, Plus } from "lucide-react";

import { cn } from "@/lib/utils";
import { useConversationTransport } from "@/lib/conversations-state";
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
import { PillBadge } from "@/components/ui/pill-badge";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import {
  inboxViewsApi,
  type InboxView,
  type ViewFilters,
  type ViewMode,
  type ViewDirection,
} from "@/lib/inbox-views";

interface StaffMember {
  user_id: string;
  email: string | null;
}

interface OrgTag {
  id: string;
  name: string;
}

const VIEW_MODES: { value: ViewMode; label: string }[] = [
  { value: "all", label: "All messages" },
  { value: "unread", label: "Unread only" },
  { value: "read", label: "Read only" },
  { value: "starred", label: "Starred only" },
  { value: "recents", label: "Recents (activity order)" },
];

const CHANNELS: { value: string; label: string }[] = [
  { value: "sms", label: "SMS" },
  { value: "email", label: "Email" },
];

const DIRECTIONS: { value: ViewDirection; label: string }[] = [
  { value: "inbound", label: "Inbound" },
  { value: "outbound", label: "Outbound" },
];

const NONE = "__none__";

export function ViewManager({
  open,
  onClose,
  views,
  initialNew,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  views: InboxView[];

  initialNew: boolean;

  onSaved: (views: InboxView[]) => void;
}) {

  const [draft, setDraft] = React.useState<InboxView[]>(views);
  const [editing, setEditing] = React.useState<InboxView | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [staff, setStaff] = React.useState<StaffMember[]>([]);
  const [tags, setTags] = React.useState<OrgTag[]>([]);
  const [tagsAvailable, setTagsAvailable] = React.useState(true);
  const {request:apiFetch,lifetime}=useConversationTransport();
  const [optionsError,setOptionsError]=React.useState(false);
  const [retry,setRetry]=React.useState(0);
  const [loaded,setLoaded]=React.useState(false);

  React.useEffect(() => {
    if (!open) return;
    const sorted = [...views].sort((a, b) => a.position - b.position);
    setDraft(sorted);
    if (initialNew) {
      setEditing(blankView(sorted.length));
    } else {
      setEditing(null);
    }
  }, [open, views, initialNew]);

  React.useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setOptionsError(false); setLoaded(false);
    void (async () => {
      let failed = false;
      try {
        const current = await apiFetch<InboxView[]>("/api/v1/conversations/views");
        if (!cancelled) setDraft([...current].sort((a,b) => a.position - b.position));
        const s = await apiFetch<StaffMember[]>("/api/v1/staff");
        if (!cancelled) setStaff(Array.isArray(s) ? s : []);
      } catch {
        failed = true;
        if (!cancelled) setOptionsError(true);
      }
      try {
        const t = await apiFetch<OrgTag[]>("/api/v1/tags");
        if (!cancelled) {
          setTags(Array.isArray(t) ? t : []);
          setTagsAvailable(true);
        }
      } catch {
        failed = true;
        if (!cancelled) { setTagsAvailable(false); setOptionsError(true); }
      }
      if (!cancelled) setLoaded(!failed);
    })();
    return () => {
      cancelled = true;
    };
  }, [open,retry,apiFetch]);

  const persist = async (next: InboxView[]) => {

    const renumbered = next.map((v, i) => ({ ...v, position: i }));
    if (!loaded || optionsError || !lifetime.lock("save")) return false;
    setSaving(true);
    try {
      const saved = await apiFetch<InboxView[]>("/api/v1/conversations/views",{method:"PUT",body:JSON.stringify(renumbered)});
      const sorted = [...saved].sort((a, b) => a.position - b.position);
      setDraft(sorted);
      onSaved(sorted);
      return true;
    } catch {
      if (lifetime.current()) toast.error("Failed to save views");
      return false;
    } finally {
      lifetime.unlock("save");
      if(lifetime.current())setSaving(false);
    }
  };

  const move = async (index: number, dir: -1 | 1) => {
    const target = index + dir;
    if (target < 0 || target >= draft.length) return;
    const next = [...draft];
    [next[index], next[target]] = [next[target], next[index]];
    await persist(next);
  };

  const remove = async (id: string) => {
    const next = draft.filter((v) => v.id !== id);
    if (await persist(next)) toast.success("View deleted");
  };

  const saveEditing = async () => {
    if (!editing) return;
    if (!editing.name.trim()) {
      toast.error("Name is required");
      return;
    }
    const exists = draft.some((v) => v.id === editing.id);
    const next = exists
      ? draft.map((v) => (v.id === editing.id ? editing : v))
      : [...draft, editing];
    if (await persist(next)) {
      toast.success(exists ? "View updated" : "View created");
      setEditing(null);
    }
  };

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      title="Manage views"
      subtitle="System views can be reordered; custom views are org-shared"
      width="md"
    >
      {optionsError && <p role="alert" className="mb-3 text-sm text-destructive">Staff or tags unavailable. Saving is disabled. <button type="button" onClick={()=>setRetry(n=>n+1)} className="underline hover:text-foreground">Retry options</button></p>}
      {!loaded && !optionsError && <p role="status" className="mb-3 text-sm text-muted-foreground">Loading current views and options…</p>}
      {editing ? (
        <ViewForm
          view={editing}
          staff={staff}
          tags={tags}
          tagsAvailable={tagsAvailable}
          saving={saving || optionsError || !loaded}
          onChange={setEditing}
          onCancel={() => setEditing(null)}
          onSave={saveEditing}
        />
      ) : (
        <div className="flex flex-col gap-3">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="self-start"
            onClick={() => setEditing(blankView(draft.length))}
          >
            <Plus className="size-4" /> New view
          </Button>

          <ul className="flex flex-col divide-y divide-border rounded-lg border border-border">
            {draft.map((v, i) => (
              <li
                key={v.id}
                className="flex min-h-11 items-center gap-2 px-3 py-2 text-sm"
              >
                <div className="flex flex-col gap-0.5">
                  <button
                    type="button"
                    disabled={i === 0 || saving}
                    onClick={() => move(i, -1)}
                    className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-30"
                    aria-label="Move up"
                  >
                    <ArrowUp className="size-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={i === draft.length - 1 || saving}
                    onClick={() => move(i, 1)}
                    className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-30"
                    aria-label="Move down"
                  >
                    <ArrowDown className="size-3.5" />
                  </button>
                </div>
                <span className="flex-1 truncate font-medium text-foreground">
                  {v.name}
                </span>
                {v.system ? (
                  <span className="flex items-center gap-1 text-xs text-muted-foreground">
                    <Lock className="size-3" /> System
                  </span>
                ) : (
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => setEditing({ ...v })}
                      className="flex size-9 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                      aria-label="Edit view"
                    >
                      <Pencil className="size-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => remove(v.id)}
                      className="flex size-9 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-destructive"
                      aria-label="Delete view"
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </SlideOverPanel>
  );
}

function blankView(position: number): InboxView {
  return {
    id: `view_new_${Math.random().toString(36).slice(2, 10)}`,
    name: "",
    icon: "filter",
    filters: { view: "all" },
    position,
    system: false,
  };
}

function ViewForm({
  view,
  staff,
  tags,
  tagsAvailable,
  saving,
  onChange,
  onCancel,
  onSave,
}: {
  view: InboxView;
  staff: StaffMember[];
  tags: OrgTag[];
  tagsAvailable: boolean;
  saving: boolean;
  onChange: (v: InboxView) => void;
  onCancel: () => void;
  onSave: () => void;
}) {
  const f = view.filters;
  const setFilter = (patch: Partial<ViewFilters>) =>
    onChange({ ...view, filters: { ...f, ...patch } });

  const selectedTags = f.tags ?? [];
  const toggleTag = (name: string) => {
    const has = selectedTags.includes(name);
    setFilter({
      tags: has ? selectedTags.filter((t) => t !== name) : [...selectedTags, name],
    });
  };
  const [tagEntry, setTagEntry] = React.useState("");

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="view-name">View name</Label>
        <Input
          id="view-name"
          value={view.name}
          onChange={(e) => onChange({ ...view, name: e.target.value })}
          placeholder="e.g. My unread leads"
        />
      </div>

      <div className="flex flex-col gap-1.5">
        <Label>Messages</Label>
        <Select
          value={f.view ?? "all"}
          onValueChange={(v) => setFilter({ view: v as ViewMode })}
        >
          <SelectTrigger>
            <SelectValue placeholder="All messages" />
          </SelectTrigger>
          <SelectContent>
            {VIEW_MODES.map((m) => (
              <SelectItem key={m.value} value={m.value}>
                {m.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="flex flex-col gap-1.5">
        <Label>Assigned to</Label>
        <Select
          value={f.assigned_to ?? NONE}
          onValueChange={(v) =>
            setFilter({ assigned_to: v === NONE ? null : v })
          }
        >
          <SelectTrigger>
            <SelectValue placeholder="Anyone" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={NONE}>Anyone</SelectItem>
            {staff.map((s) => (
              <SelectItem key={s.user_id} value={s.user_id}>
                {s.email ?? s.user_id}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="flex flex-col gap-1.5">
        <Label>Tags {selectedTags.length > 0 && `(${selectedTags.length})`}</Label>
        {selectedTags.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {selectedTags.map((t) => (
              <PillBadge key={t} tone="primary" onRemove={() => toggleTag(t)}>
                {t}
              </PillBadge>
            ))}
          </div>
        )}
        {tagsAvailable && tags.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {tags
              .filter((t) => !selectedTags.includes(t.name))
              .map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => toggleTag(t.name)}
                  className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground transition-colors hover:bg-primary/10 hover:text-primary"
                >
                  {t.name}
                </button>
              ))}
          </div>
        ) : (
          <div className="flex gap-1.5">
            <Input
              value={tagEntry}
              onChange={(e) => setTagEntry(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  const v = tagEntry.trim();
                  if (v && !selectedTags.includes(v)) toggleTag(v);
                  setTagEntry("");
                }
              }}
              placeholder="Type a tag, press Enter"
              className="h-11 text-xs"
            />
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="flex flex-col gap-1.5">
          <Label>Channel</Label>
          <Select
            value={f.channel ?? NONE}
            onValueChange={(v) => setFilter({ channel: v === NONE ? null : v })}
          >
            <SelectTrigger>
              <SelectValue placeholder="Any" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={NONE}>Any</SelectItem>
              {CHANNELS.map((c) => (
                <SelectItem key={c.value} value={c.value}>
                  {c.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>Last direction</Label>
          <Select
            value={f.direction ?? NONE}
            onValueChange={(v) =>
              setFilter({ direction: v === NONE ? null : (v as ViewDirection) })
            }
          >
            <SelectTrigger>
              <SelectValue placeholder="Any" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={NONE}>Any</SelectItem>
              {DIRECTIONS.map((d) => (
                <SelectItem key={d.value} value={d.value}>
                  {d.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="flex items-center justify-end gap-2 pt-2">
        <Button type="button" variant="outline" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          type="button"
          size="sm"
          onClick={onSave}
          disabled={saving || !view.name.trim()}
          className={cn(saving && "opacity-70")}
        >
          {saving ? "Saving…" : "Save view"}
        </Button>
      </div>
    </div>
  );
}
