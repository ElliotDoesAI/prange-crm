"use client";

import * as React from "react";
import { Pencil, Trash2, Plus, MessageSquareText } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { EmptyState } from "@/components/ui/empty-state";
import { toast } from "@/components/ui/sonner";
import { type Snippet } from "@/lib/snippets";
import { useConversationTransport } from "@/lib/conversations-state";

export function SnippetsManager({
  open,
  onClose,
  snippets: initialSnippets,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;

  snippets: Snippet[];

  onSaved: (saved: Snippet[]) => void;
}) {

  const [editing, setEditing] = React.useState<Snippet | { id: null } | null>(
    null
  );
  const [title, setTitle] = React.useState("");
  const [body, setBody] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const { request, lifetime } = useConversationTransport();
  const [snippets, setSnippets] = React.useState(initialSnippets);
  const [loadStatus, setLoadStatus] = React.useState("loading");
  const [retry, setRetry] = React.useState(0);
  React.useEffect(() => {
    if (!open) return;
    let live = true; setLoadStatus("loading");
    void request<Snippet[]>("/api/v1/conversations/snippets").then(rows => { if (live) { setSnippets(rows); setLoadStatus("ready"); } }).catch(() => { if (live) setLoadStatus("error"); });
    return () => { live = false; };
  }, [open, request, retry]);

  React.useEffect(() => {
    if (open) setEditing(null);
  }, [open]);

  const startNew = () => {
    setEditing({ id: null });
    setTitle("");
    setBody("");
  };
  const startEdit = (s: Snippet) => {
    setEditing(s);
    setTitle(s.title);
    setBody(s.body);
  };

  const persist = async (next: { id?: string; title: string; body: string }[]) => {
    if (loadStatus !== "ready" || !lifetime.lock("save")) return null;
    setSaving(true);
    try {
      const saved = await request<Snippet[]>("/api/v1/conversations/snippets", {method:"PUT",body:JSON.stringify(next)});
      setSnippets(saved); onSaved(saved);
      return saved;
    } catch {
      if (lifetime.current()) toast.error("Could not save snippets. Draft kept.");
      return null;
    } finally {
      lifetime.unlock("save");
      if (lifetime.current()) setSaving(false);
    }
  };

  const saveEditing = async () => {
    const t = title.trim();
    const b = body.trim();
    if (!t || !b) {
      toast.error("A snippet needs both a title and a body.");
      return;
    }
    const editingId =
      editing && "id" in editing && editing.id ? editing.id : null;

    const base = snippets.map((s) => ({ id: s.id, title: s.title, body: s.body }));
    const next = editingId
      ? base.map((s) => (s.id === editingId ? { id: s.id, title: t, body: b } : s))
      : [...base, { title: t, body: b }];
    const saved = await persist(next);
    if (saved) setEditing(null);
  };

  const removeSnippet = async (id: string) => {
    const next = snippets
      .filter((s) => s.id !== id)
      .map((s) => ({ id: s.id, title: s.title, body: s.body }));
    await persist(next);
  };

  const isEditing = editing !== null;

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      title={isEditing ? (editing && "id" in editing && editing.id ? "Edit snippet" : "New snippet") : "Snippets"}
      subtitle={
        isEditing
          ? "A saved reply your team can insert into the composer."
          : "Reusable saved replies for the inbox composer."
      }
    >
      {loadStatus !== "ready" ? (
        <div role="status" className="flex flex-col items-center gap-3 px-4 py-10 text-center">
          <span className="flex size-10 items-center justify-center rounded-full bg-muted">
            <MessageSquareText className="size-5 text-muted-foreground" aria-hidden />
          </span>
          <p className="text-sm text-muted-foreground">
            {loadStatus === "loading" ? "Loading current snippets…" : "Snippets unavailable. Saving is disabled until the library loads."}
          </p>
          {loadStatus === "error" && (
            <Button variant="outline" size="sm" className="min-h-[40px] sm:min-h-0" onClick={() => setRetry(n => n + 1)}>
              Retry library
            </Button>
          )}
        </div>
      ) : isEditing ? (
        <div className="flex flex-col gap-6">
          <section aria-labelledby="snippet-details-heading" className="flex flex-col gap-3">
            <div className="border-b border-border/60 pb-2">
              <h3 id="snippet-details-heading" className="text-sm font-semibold text-foreground">Details</h3>
              <p className="mt-0.5 text-xs text-muted-foreground">Name this reply so your team can find it in the composer.</p>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="snippet-title">Title</Label>
              <Input
                id="snippet-title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Booking confirmation"
                maxLength={120}
              />
            </div>
          </section>
          <section aria-labelledby="snippet-message-heading" className="flex flex-col gap-3">
            <div className="border-b border-border/60 pb-2">
              <h3 id="snippet-message-heading" className="text-sm font-semibold text-foreground">Message</h3>
              <p className="mt-0.5 text-xs text-muted-foreground">The text inserted at the composer caret. Nothing is sent from here.</p>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="snippet-body">Message</Label>
              <textarea
                id="snippet-body"
                value={body}
                onChange={(e) => setBody(e.target.value)}
                placeholder="Hi {{contact.first_name}}, …"
                rows={6}
                maxLength={5000}
                className="min-h-[8rem] resize-y rounded-lg border border-input bg-card px-3 py-2 text-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              />
              <p className="text-xs text-muted-foreground">
                Merge tokens like{" "}
                <code className="rounded bg-muted px-1 py-0.5 text-xs">
                  {"{{contact.first_name}}"}
                </code>{" "}
                are filled in when you send.
              </p>
            </div>
          </section>
          <div className="flex items-center justify-end gap-2 border-t border-border/60 pt-4">
            <Button variant="ghost" className="min-h-[40px] sm:min-h-0" onClick={() => setEditing(null)} disabled={saving}>
              Cancel
            </Button>
            <Button className="min-h-[40px] sm:min-h-0" onClick={saveEditing} disabled={saving}>
              {saving ? "Saving…" : "Save snippet"}
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground" role="status">
              {snippets.length === 0 ? "No saved replies" : `${snippets.length} saved ${snippets.length === 1 ? "reply" : "replies"}`}
            </p>
            <Button size="sm" className="min-h-[40px] sm:min-h-0" onClick={startNew}>
              <Plus className="size-4" /> New snippet
            </Button>
          </div>
          {snippets.length === 0 ? (
            <EmptyState
              icon={<MessageSquareText className="size-5" />}
              title="No snippets yet"
              description="Create a saved reply your team can drop into any conversation."
            />
          ) : (
            <ul className="flex flex-col divide-y divide-border rounded-lg border border-border">
              {snippets.map((s) => (
                <li
                  key={s.id}
                  className="flex items-start justify-between gap-3 px-3 py-2.5"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-foreground">
                      {s.title}
                    </p>
                    <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">
                      {s.body}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Edit ${s.title}`}
                      onClick={() => startEdit(s)}
                      className="min-h-[40px] min-w-[40px] sm:min-h-0 sm:min-w-0"
                    >
                      <Pencil className="size-4" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete ${s.title}`}
                      onClick={() => void removeSnippet(s.id)}
                      disabled={saving}
                      className="min-h-[40px] min-w-[40px] sm:min-h-0 sm:min-w-0"
                    >
                      <Trash2 className="size-4 text-destructive" />
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </SlideOverPanel>
  );
}
