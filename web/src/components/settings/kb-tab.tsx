"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Plus,
  X,
  Loader2,
  BookOpen,
  Trash2,
  Pencil,
  Upload,
  Globe,
} from "lucide-react";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { apiFetch, apiUpload, ApiError } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
interface KbArticle {
  id: string;
  title: string;
  content: string;
  status: string;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}
interface KbStatus {
  embedding_provider: string;
  articles: number;
  chunks: number;
}
const EMPTY_DRAFT = { id: "", title: "", content: "", status: "active" };
export function KbTab() {
  const [kbRefresh, setKbRefresh] = useState(0);
  const kbState = usePageData<KbArticle[]>({
    cacheKey: "settings/knowledge-base#kb",
    fetcher: (signal) =>
      apiFetch<KbArticle[]>("/api/v1/kb/articles", { signal }),
    deps: [kbRefresh],
  });
  const reloadKb = () => setKbRefresh((n) => n + 1);
  const [kbStatus, setKbStatus] = useState<KbStatus | null>(null);
  const [draft, setDraft] = useState(EMPTY_DRAFT);
  const [savingKb, setSavingKb] = useState(false);
  const [faqs, setFaqs] = useState<
    {
      q: string;
      a: string;
    }[]
  >([]);
  const [uploading, setUploading] = useState(false);
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const loadKbStatus = useCallback(async () => {
    try {
      setKbStatus(await apiFetch<KbStatus>("/api/v1/kb/status"));
    } catch {}
  }, []);
  useEffect(() => {
    void loadKbStatus();
  }, [loadKbStatus]);
  const editArticle = (a: KbArticle) => {
    setDraft({
      id: a.id,
      title: a.title,
      content: a.content,
      status: a.status,
    });
    setFaqs(parseFaqs(a.content));
  };
  const resetDraft = () => {
    setDraft(EMPTY_DRAFT);
    setFaqs([]);
  };
  const composeContent = (): string => {
    const faqBlock = faqs
      .filter((f) => f.q.trim() || f.a.trim())
      .map((f) => `Q: ${f.q.trim()}\nA: ${f.a.trim()}`)
      .join("\n\n");
    if (!faqBlock) return draft.content;
    return draft.content.trim()
      ? `${draft.content.trim()}\n\n${faqBlock}`
      : faqBlock;
  };
  const saveArticle = async () => {
    const title = draft.title.trim();
    if (!title) {
      toast.error("Title is required");
      return;
    }
    setSavingKb(true);
    try {
      const body = JSON.stringify({
        title,
        content: composeContent(),
        status: draft.status,
      });
      if (draft.id) {
        await apiFetch(`/api/v1/kb/articles/${draft.id}`, {
          method: "PUT",
          body,
        });
      } else {
        await apiFetch("/api/v1/kb/articles", { method: "POST", body });
      }
      resetDraft();
      reloadKb();
      void loadKbStatus();
      toast.success("Article saved");
    } catch {
      toast.error("Failed to save article");
    } finally {
      setSavingKb(false);
    }
  };
  const deleteArticle = async (id: string) => {
    try {
      await apiFetch(`/api/v1/kb/articles/${id}`, { method: "DELETE" });
      if (draft.id === id) resetDraft();
      reloadKb();
      void loadKbStatus();
      toast.success("Article deleted");
    } catch {
      toast.error("Failed to delete article");
    }
  };
  const uploadFile = async (file: File) => {
    if (!draft.id) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const updated = await apiUpload<KbArticle>(
        `/api/v1/kb/articles/${draft.id}/upload`,
        form,
      );
      setDraft({
        id: updated.id,
        title: updated.title,
        content: updated.content,
        status: updated.status,
      });
      setFaqs(parseFaqs(updated.content));
      reloadKb();
      void loadKbStatus();
      toast.success("Article body replaced from file");
    } catch (err) {
      toast.error(
        err instanceof ApiError && err.status === 415
          ? "Only .txt / .md files are supported"
          : "Failed to upload file",
      );
    } finally {
      setUploading(false);
    }
  };
  return (
    <div className="w-full">
      <section aria-label="Knowledge base articles">
        <div className="flex items-center justify-between gap-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
            <BookOpen className="size-4" /> Articles
          </h3>
          {kbStatus && (
            <span
              className="text-xs text-muted-foreground"
              data-testid="kb-status-line"
            >
              {kbStatus.articles} article{kbStatus.articles === 1 ? "" : "s"} ·{" "}
              {kbStatus.chunks} chunk
              {kbStatus.chunks === 1 ? "" : "s"} · retrieval:{" "}
              {kbStatus.embedding_provider === "none"
                ? "keyword"
                : `${kbStatus.embedding_provider} vectors`}
            </span>
          )}
        </div>

        <div className="grid gap-0 md:grid-cols-2">
          <div className="border-b border-border md:border-b-0 md:border-r">
            <ContentState
              state={kbState}
              variant="table"
              skeletonRows={3}
              empty={{
                title: "No knowledge yet",
                description: "Add an article to this workspace.",
              }}
            >
              {(articles) => (
                <ul className="divide-y divide-border">
                  {articles.map((a) => (
                    <li
                      key={a.id}
                      className="flex items-start justify-between gap-2 px-4 py-2.5 hover:bg-muted/30"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-sm font-medium text-foreground">
                            {a.title}
                          </span>
                          {a.status !== "active" && (
                            <span className="rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                              {a.status}
                            </span>
                          )}
                        </div>
                        <p className="truncate text-xs text-muted-foreground">
                          {a.chunk_count} chunk{a.chunk_count === 1 ? "" : "s"}{" "}
                          · {a.content.slice(0, 60) || "(empty)"}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          onClick={() => editArticle(a)}
                          aria-label="Edit article"
                        >
                          <Pencil className="size-3.5" />
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          onClick={() => deleteArticle(a.id)}
                          aria-label="Delete article"
                        >
                          <Trash2 className="size-3.5 text-destructive" />
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </ContentState>
          </div>

          <div className="space-y-3 p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground">
                {draft.id ? "Edit article" : "New article"}
              </span>
              {draft.id && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={resetDraft}
                >
                  New
                </Button>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="kb-title">Title</Label>
              <Input
                id="kb-title"
                value={draft.title}
                onChange={(e) =>
                  setDraft((d) => ({ ...d, title: e.target.value }))
                }
                placeholder="e.g. Service areas & pricing"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="kb-content">Content</Label>
              <textarea
                id="kb-content"
                rows={6}
                value={draft.content}
                onChange={(e) =>
                  setDraft((d) => ({ ...d, content: e.target.value }))
                }
                placeholder="Services, pricing, policies…"
                className="w-full resize-y rounded-lg border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              />
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <Label className="text-xs">FAQ pairs</Label>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setFaqs((f) => [...f, { q: "", a: "" }])}
                >
                  <Plus className="size-3.5" /> Add Q&amp;A
                </Button>
              </div>
              {faqs.map((f, i) => (
                <div
                  key={i}
                  className="space-y-1 rounded-md border border-border p-2"
                >
                  <div className="flex items-center gap-1.5">
                    <Input
                      value={f.q}
                      onChange={(e) =>
                        setFaqs((arr) =>
                          arr.map((x, idx) =>
                            idx === i ? { ...x, q: e.target.value } : x,
                          ),
                        )
                      }
                      placeholder="Question"
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      onClick={() =>
                        setFaqs((arr) => arr.filter((_, idx) => idx !== i))
                      }
                      aria-label="Remove FAQ"
                    >
                      <X className="size-3.5" />
                    </Button>
                  </div>
                  <Input
                    value={f.a}
                    onChange={(e) =>
                      setFaqs((arr) =>
                        arr.map((x, idx) =>
                          idx === i ? { ...x, a: e.target.value } : x,
                        ),
                      )
                    }
                    placeholder="Answer"
                  />
                </div>
              ))}
            </div>

            {draft.id && (
              <div className="flex flex-wrap items-center gap-2 rounded-md border border-dashed border-border p-2">
                <input
                  ref={uploadInputRef}
                  type="file"
                  accept=".txt,.md,.markdown,.text"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void uploadFile(f);
                    e.target.value = "";
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => uploadInputRef.current?.click()}
                  disabled={uploading}
                >
                  {uploading ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <Upload className="size-3.5" />
                  )}
                  {uploading ? "Uploading…" : "Replace body from file"}
                </Button>
                <span className="text-xs text-muted-foreground">
                  .txt or .md - overwrites this article&apos;s content.
                </span>
              </div>
            )}

            <div className="flex flex-col gap-3 border-t border-border pt-4 sm:flex-row sm:items-center sm:justify-between">
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <Switch
                  checked={draft.status === "active"}
                  onCheckedChange={(v) =>
                    setDraft((d) => ({
                      ...d,
                      status: v ? "active" : "archived",
                    }))
                  }
                />
                {draft.status === "active"
                  ? "Active (retrievable)"
                  : "Archived"}
              </label>
              <Button
                onClick={saveArticle}
                disabled={savingKb}
                data-testid="kb-save"
              >
                {savingKb ? <Loader2 className="size-4 animate-spin" /> : null}
                {savingKb ? "Saving…" : draft.id ? "Update" : "Add article"}
              </Button>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
function parseFaqs(content: string): {
  q: string;
  a: string;
}[] {
  const out: {
    q: string;
    a: string;
  }[] = [];
  const blocks = content.split(/\n\s*\n/);
  for (const b of blocks) {
    const m = b.match(/^Q:\s*([\s\S]*?)\nA:\s*([\s\S]*)$/);
    if (m) out.push({ q: m[1].trim(), a: m[2].trim() });
  }
  return out;
}
