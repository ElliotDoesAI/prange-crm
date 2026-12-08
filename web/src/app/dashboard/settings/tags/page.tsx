"use client";

import { useCallback, useEffect, useState } from "react";
import { Tag as TagIcon, Plus, X, Loader2, Check } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { apiFetch, ApiError } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { SettingsHeading } from "@/components/settings-heading";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";

interface TagDef {
  id: string;
  name: string;
  color: string | null;
  description: string | null;
  created_at: string | null;
}
interface SystemTag {
  name: string;
  definition: string;
  group: string;
}
interface DefinedTag {
  name: string;
  definition: string;
  source: string;
}
interface Inventory {
  system: SystemTag[];
  workflow: DefinedTag[];
  contacts: DefinedTag[];
}
interface TagsData {
  inventory: Inventory;
  tags: TagDef[];
}

function DefinitionRow({ name, definition }: { name: string; definition: string }) {
  return (
    <div
      data-testid={`tag-def-row-${name}`}
      className="flex flex-col gap-0.5 border-b border-border/60 py-2 last:border-b-0 sm:flex-row sm:items-baseline sm:gap-3"
    >
      <code className="shrink-0 font-mono text-sm font-medium text-foreground sm:w-52">{name}</code>
      <span className="text-sm text-muted-foreground">{definition}</span>
    </div>
  );
}

function groupSystem(system: SystemTag[]): { group: string; tags: SystemTag[] }[] {
  const out: { group: string; tags: SystemTag[] }[] = [];
  for (const t of system) {
    const last = out[out.length - 1];
    if (last && last.group === t.group) last.tags.push(t);
    else out.push({ group: t.group, tags: [t] });
  }
  return out;
}

export default function TagsSettingsPage() {
  const [name, setName] = useState("");
  const [color, setColor] = useState("");
  const [adding, setAdding] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [savingId, setSavingId] = useState<string | null>(null);

  const state = usePageData<TagsData>({
    cacheKey: "app/dashboard/settings/tags/page.tsx#inventory",
    deps: [reloadKey],
    fetcher: async (signal) => {
      const [inventory, tags] = await Promise.all([
        apiFetch<Inventory>("/api/v1/tags/inventory", { signal }),
        apiFetch<TagDef[]>("/api/v1/tags", { signal }),
      ]);
      return { inventory, tags };
    },
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  useEffect(() => {
    if (state.status === "success") {
      const seed: Record<string, string> = {};
      for (const t of state.data.tags) seed[t.id] = t.description ?? "";
      setDrafts(seed);
    }
  }, [state]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    setAdding(true);
    try {
      const body: { name: string; color?: string } = { name: trimmed };
      const c = color.trim();
      if (c) body.color = c;
      await apiFetch<TagDef>("/api/v1/tags", { method: "POST", body: JSON.stringify(body) });
      setName("");
      setColor("");
      reload();
    } catch (err) {
      toast.error(
        err instanceof ApiError && err.status === 409 ? "Tag already exists" : "Failed to add tag"
      );
    } finally {
      setAdding(false);
    }
  };

  const handleDelete = async (tag: TagDef) => {
    if (!window.confirm(`Delete tag "${tag.name}"?`)) return;
    try {
      await apiFetch<void>(`/api/v1/tags/${tag.id}`, { method: "DELETE" });
      reload();
    } catch {
      toast.error("Failed to delete tag");
    }
  };

  const handleSaveDescription = async (tag: TagDef) => {
    setSavingId(tag.id);
    try {
      await apiFetch<TagDef>(`/api/v1/tags/${tag.id}`, {
        method: "PUT",
        body: JSON.stringify({ description: drafts[tag.id] ?? "" }),
      });
      toast.success("Description saved");
      reload();
    } catch {
      toast.error("Failed to save description");
    } finally {
      setSavingId(null);
    }
  };

  return (
    <div data-testid="tags-page" className="w-full space-y-6">
      <SettingsHeading
        label="Tags"
        description="One inventory for contact tags. Create, color, and describe each tag once here."
      />

      <ContentState state={state} variant="plain" skeletonRows={6}>
        {({ inventory, tags }) => (
          <>

            <section aria-label="Your tags" className="border-b border-border pb-5" data-testid="tag-manager">
              <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
                <TagIcon className="size-4 text-muted-foreground" />
                Your tags
              </h3>
              <p className="mt-1 text-sm text-muted-foreground">
                Create, color, and describe the tags your team applies to contacts. Type a plain
                description so everyone knows what a tag means.
              </p>
              <div className="mt-4 space-y-4">
                {tags.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No tags created yet.</p>
                ) : (
                  <div className="space-y-2">
                    {tags.map((tag) => {
                      const draft = drafts[tag.id] ?? "";
                      const dirty = draft !== (tag.description ?? "");
                      return (
                        <div
                          key={tag.id}
                          data-testid={`tag-row-${tag.name}`}
                          className="flex flex-col gap-2 rounded-lg border border-border/60 p-2.5 sm:flex-row sm:items-center"
                        >
                          <Badge
                            variant="outline"
                            className="w-fit shrink-0 gap-1.5 sm:w-44"
                            style={
                              tag.color ? { borderColor: tag.color, color: tag.color } : undefined
                            }
                          >
                            {tag.color && (
                              <span
                                className="size-2 rounded-full"
                                style={{ backgroundColor: tag.color }}
                              />
                            )}
                            {tag.name}
                          </Badge>
                          <Input
                            data-testid={`tag-desc-${tag.name}`}
                            placeholder="Add a description..."
                            value={draft}
                            onChange={(e) =>
                              setDrafts((d) => ({ ...d, [tag.id]: e.target.value }))
                            }
                            className="flex-1"
                          />
                          {dirty && (
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              data-testid={`tag-desc-save-${tag.name}`}
                              disabled={savingId === tag.id}
                              onClick={() => handleSaveDescription(tag)}
                            >
                              {savingId === tag.id ? (
                                <Loader2 className="size-4 animate-spin" />
                              ) : (
                                <Check className="size-4" />
                              )}
                              Save
                            </Button>
                          )}
                          <button
                            type="button"
                            data-testid={`tag-delete-${tag.name}`}
                            onClick={() => handleDelete(tag)}
                            className="rounded-sm p-1 text-muted-foreground opacity-70 transition-opacity hover:opacity-100"
                            aria-label={`Delete ${tag.name}`}
                          >
                            <X className="size-4" />
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}

                <form
                  onSubmit={handleAdd}
                  className="flex flex-col gap-2 border-t border-border pt-4 sm:flex-row sm:items-end"
                >
                  <div className="flex-1 space-y-1.5">
                    <Label htmlFor="new-tag-name">Tag name</Label>
                    <Input
                      id="new-tag-name"
                      data-testid="new-tag-name"
                      placeholder="hot-lead"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1.5 sm:w-36">
                    <Label htmlFor="new-tag-color">Color (optional)</Label>
                    <Input
                      id="new-tag-color"
                      data-testid="new-tag-color"
                      placeholder="#22c55e"
                      value={color}
                      onChange={(e) => setColor(e.target.value)}
                    />
                  </div>
                  <Button type="submit" data-testid="new-tag-add" disabled={adding || !name.trim()}>
                    {adding ? <Loader2 className="size-4 animate-spin" /> : <Plus className="size-4" />}
                    {adding ? "Adding..." : "Add"}
                  </Button>
                </form>
              </div>
            </section>

            <section aria-label="Built-in system tags" className="border-b border-border pb-5" data-testid="tag-section-system">
              <h3 className="text-[15px] font-semibold text-foreground">Built-in system tags</h3>
              <p className="mt-1 text-sm text-muted-foreground">
                Tags the CRM applies automatically. These are set by the system - you don&apos;t
                create them.
              </p>
              <div className="mt-4 space-y-5">
                {groupSystem(inventory.system).map(({ group, tags: rows }) => (
                  <div key={group}>
                    <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {group}
                    </p>
                    <div>
                      {rows.map((t) => (
                        <DefinitionRow key={t.name} name={t.name} definition={t.definition} />
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <section aria-label="Workflow tags" className="border-b border-border pb-5" data-testid="tag-section-workflow">
              <h3 className="text-[15px] font-semibold text-foreground">Workflow tags</h3>
              <p className="mt-1 text-sm text-muted-foreground">
                Tags added by your automations, funnels, and forms.
              </p>
              <div className="mt-4">
                {inventory.workflow.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No automations, funnels, or forms add tags yet.
                  </p>
                ) : (
                  <div>
                    {inventory.workflow.map((t) => (
                      <DefinitionRow key={t.name} name={t.name} definition={t.definition} />
                    ))}
                  </div>
                )}
              </div>
            </section>

            <section aria-label="Tags on contacts" data-testid="tag-section-contacts">
              <h3 className="text-[15px] font-semibold text-foreground">Tags on contacts</h3>
              <p className="mt-1 text-sm text-muted-foreground">
                Every tag applied to a contact right now, with what it means.
              </p>
              <div className="mt-4">
                {inventory.contacts.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No tags are on any contact yet.</p>
                ) : (
                  <div>
                    {inventory.contacts.map((t) => (
                      <DefinitionRow key={t.name} name={t.name} definition={t.definition} />
                    ))}
                  </div>
                )}
              </div>
            </section>
          </>
        )}
      </ContentState>
    </div>
  );
}
