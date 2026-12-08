"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Plus,
  Copy,
  BarChart3,
  Trash2,
  Sparkles,
  ArrowUpRight,
  Search,
} from "lucide-react";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { EmptyState } from "@/components/ui/empty-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PillBadge } from "@/components/ui/pill-badge";
import { PageHeader } from "@/components/page-header";
import { MARKETING_TABS } from "@/lib/section-tabs";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { toast } from "@/components/ui/sonner";
import { useMe } from "@/lib/use-me";
import { useFeatureFlags } from "@/lib/use-feature-flags";
import {
  funnelsApi,
  type FunnelListItem,
  type FunnelSummaryRow,
  type FunnelTemplate,
} from "@/lib/funnels";

function statusTone(s: string): "success" | "warning" | "neutral" {
  if (s === "published") return "success";
  if (s === "draft") return "warning";
  return "neutral";
}

export default function FunnelsPage() {
  const router = useRouter();
  const { me } = useMe();
  const { flagOn, loading: flagsLoading } = useFeatureFlags();
  const isClient = !!me?.is_client;
  const enabled = flagOn("funnels.mobile_builder");

  const [nonce, setNonce] = React.useState(0);
  const [newOpen, setNewOpen] = React.useState(false);
  const [query, setQuery] = React.useState("");
  const [toDelete, setToDelete] = React.useState<FunnelListItem | null>(null);
  const refresh = React.useCallback(() => setNonce((n) => n + 1), []);

  const state = usePageData<{
    funnels: FunnelListItem[];
    summary: Record<string, FunnelSummaryRow>;
  }>({
    cacheKey: "app/dashboard/funnels/page.tsx#list",
    deps: [nonce],
    fetcher: async () => {
      const [funnels, summaryRows] = await Promise.all([
        funnelsApi.list(),
        funnelsApi.metricsSummary(30).catch(() => [] as FunnelSummaryRow[]),
      ]);
      const summary: Record<string, FunnelSummaryRow> = {};
      for (const r of summaryRows) summary[r.funnel_id] = r;
      return { funnels, summary };
    },
    isEmpty: (d) => !d || d.funnels.length === 0,
  });

  const origin =
    typeof window !== "undefined" ? window.location.origin : "";

  return (
    <>
      <PageHeader title="Marketing" tabs={MARKETING_TABS} activeTab="Funnels" />

      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="w-full space-y-6">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div className="space-y-1">
              <h2 className="text-lg font-bold text-foreground">Qualify, score, and book</h2>
              <p className="text-sm text-muted-foreground">
                Perspective-style phone funnels. Build once, share the link, watch leads land in the pipeline.
              </p>
            </div>
            {!isClient && enabled ? (
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search funnels…"
                    aria-label="Search funnels"
                    className="h-11 w-60 rounded-[10px] pl-9"
                  />
                </div>
                <Button onClick={() => setNewOpen(true)} data-testid="new-funnel">
                  <Plus className="mr-1.5 size-4" /> New funnel
                </Button>
              </div>
            ) : null}
          </div>

        {!enabled && !flagsLoading ? (
        <EmptyState
          icon={<Sparkles className="size-6" />}
          title="Funnel builder is off"
          description="The mobile funnel builder isn't enabled for this workspace yet. Contact your workspace administrator to enable the mobile builder."
        />
      ) : (
        <ContentState
          state={state}
          variant="card"
          empty={{
            title: "No funnels yet",
            description:
              "Create a Perspective-style funnel to qualify, score and book leads on their phone.",
            action:
              !isClient && enabled ? (
                <Button onClick={() => setNewOpen(true)}>
                  <Plus className="mr-1.5 size-4" /> New funnel
                </Button>
              ) : undefined,
          }}
        >
          {(d) => {
            const q = query.trim().toLowerCase();
            const funnels = q
              ? d.funnels.filter((f) => f.name.toLowerCase().includes(q) || f.slug.toLowerCase().includes(q))
              : d.funnels;
            return (
            <div
              className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"
              data-testid="funnel-card-list"
            >
              {funnels.map((f) => {
                const m = d.summary[f.id];
                const url = `${origin}/f/${f.id}`;
                return (
                  <div
                    key={f.id}
                    data-testid={`funnel-card-${f.slug}`}
                    className="group flex flex-col rounded-xl border border-border bg-card p-4"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="truncate text-[15px] font-semibold text-foreground">
                          {f.name}
                        </h3>
                        <p className="truncate text-xs text-muted-foreground">
                          /{f.slug}
                        </p>
                      </div>
                      <PillBadge tone={statusTone(f.status)}>{f.status}</PillBadge>
                    </div>

                    <div className="mt-4 grid grid-cols-3 gap-2 text-center">
                      <Stat label="Views" value={m?.views ?? 0} />
                      <Stat label="Leads" value={m?.leads ?? 0} />
                      <Stat
                        label="CR"
                        value={`${Math.round((m?.capture_rate ?? 0) * 100)}%`}
                      />
                    </div>

                    <div className="mt-4 flex items-center gap-1.5 border-t border-border pt-3">
                      {isClient ? (
                        <Button
                          variant="outline"
                          size="sm"
                          className="flex-1"
                          onClick={() =>
                            router.push(`/dashboard/funnels/${f.id}?tab=metrics`)
                          }
                        >
                          <BarChart3 className="mr-1.5 size-4" /> Metrics
                        </Button>
                      ) : (
                        <Link
                          href={`/dashboard/funnels/${f.id}`}
                          className="flex-1"
                        >
                          <Button variant="outline" size="sm" className="w-full">
                            Open builder
                            <ArrowUpRight className="ml-1.5 size-4" />
                          </Button>
                        </Link>
                      )}
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label="Copy public link"
                        data-testid={`copy-url-${f.slug}`}
                        onClick={() => {
                          navigator.clipboard
                            ?.writeText(url)
                            .then(() => toast.success("Public link copied"));
                        }}
                      >
                        <Copy className="size-4" />
                      </Button>
                      {!isClient && (
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Delete ${f.name}`}
                          onClick={() => setToDelete(f)}
                        >
                          <Trash2 className="size-4 text-muted-foreground" />
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })}
              {funnels.length === 0 && (
                <p className="col-span-full py-8 text-center text-sm text-muted-foreground">
                  No funnels match “{query}”.
                </p>
              )}
            </div>
            );
          }}
        </ContentState>
      )}

      <NewFunnelDialog
        open={newOpen}
        onClose={() => setNewOpen(false)}
        onCreated={(id) => {
          setNewOpen(false);
          router.push(`/dashboard/funnels/${id}`);
        }}
      />

      <ConfirmDialog
        open={!!toDelete}
        onOpenChange={(o) => !o && setToDelete(null)}
        title="Delete funnel"
        description={
          toDelete
            ? `Permanently delete "${toDelete.name}" and all its pages, rules and sessions. This cannot be undone.`
            : ""
        }
        destructive
        onConfirm={async () => {
          if (!toDelete) return;
          await funnelsApi.remove(toDelete.id);
          toast.success("Funnel deleted");
          setToDelete(null);
          refresh();
        }}
      />
        </div>
      </div>
    </>
  );
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-card py-2">
      <div className="text-base font-semibold tabular-nums">{value}</div>
      <div className="text-xs text-muted-foreground">{label}</div>
    </div>
  );
}

function NewFunnelDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const [templates, setTemplates] = React.useState<FunnelTemplate[] | null>(null);
  const [busy, setBusy] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!open) return;
    let alive = true;
    funnelsApi
      .templates()
      .then((t) => alive && setTemplates(t))
      .catch(() => alive && setTemplates([]));
    return () => {
      alive = false;
    };
  }, [open]);

  const create = async (template_key: string) => {
    setBusy(template_key);
    try {
      const f = await funnelsApi.fromTemplate({ template_key });
      toast.success("Funnel created");
      onCreated(f.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message.slice(0, 160) : "Failed");
    } finally {
      setBusy(null);
    }
  };

  const createBlank = async () => {
    setBusy("__blank__");
    try {
      const slug = `funnel-${Date.now().toString(36)}`;
      const f = await funnelsApi.create({ name: "Untitled funnel", slug });
      toast.success("Funnel created");
      onCreated(f.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message.slice(0, 160) : "Failed");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Start a funnel</DialogTitle>
        </DialogHeader>
        <div className="space-y-4" data-testid="template-gallery">
          <button
            type="button"
            onClick={createBlank}
            disabled={!!busy}
            data-testid="template-blank"
            className="flex w-full items-center gap-3 rounded-lg border border-dashed border-border p-3 text-left transition hover:border-primary hover:bg-primary/5"
          >
            <span className="grid size-10 place-items-center rounded-lg bg-muted">
              <Plus className="size-5 text-muted-foreground" />
            </span>
            <span>
              <span className="block text-sm font-medium">Blank funnel</span>
              <span className="block text-xs text-muted-foreground">
                Start from scratch
              </span>
            </span>
          </button>

          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Home-service templates
            </p>
            {templates === null ? (
              <p className="text-sm text-muted-foreground">Loading templates...</p>
            ) : templates.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No templates available - start blank above.
              </p>
            ) : (
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {templates.map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => create(t.key)}
                    disabled={!!busy}
                    data-testid={`template-${t.key}`}
                    className="flex flex-col items-start gap-1 rounded-lg border border-border p-3 text-left transition hover:border-primary hover:bg-primary/5 disabled:opacity-60"
                  >
                    <span className="text-sm font-medium">{t.name}</span>
                    <span className="text-xs capitalize text-muted-foreground">
                      {t.vertical}
                    </span>
                    {busy === t.key && (
                      <span className="text-xs text-primary">Creating...</span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
