"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  ChevronRight,
  FileText,
  Plus,
  Search,
  Trash2,
} from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { SALES_TABS } from "@/lib/section-tabs";
import { apiFetch } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { DataTableToolbar } from "@/components/ui/data-table-toolbar";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { usePageData } from "@/lib/use-page-data";
import { SalesIdentityBoundary, salesCanEdit, salesCanView, useSalesCacheScope, useSalesMe, useSalesTransport } from "@/lib/sales-state";
import { ContentState } from "@/components/ui/content-state";
import { formatDate } from "@/lib/format";
import { QuoteBuilder } from "@/components/lean/quote-builder";
import {
  formatCents,
  humanizeStatus,
  leanApi,
  QUOTE_STATUSES,
  QUOTE_TONE,
  type PriceBookItem,
  type Quote,
} from "@/lib/lean-fsm";

export default function QuotesPage() {
  return (
    <SalesIdentityBoundary>
      <QuotesView />
    </SalesIdentityBoundary>
  );
}

function QuotesView() {
  const router = useRouter();
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [builderOpen, setBuilderOpen] = useState(false);
  const [active, setActive] = useState<Quote | null>(null);

  const [priceBook, setPriceBook] = useState<PriceBookItem[]>([]);
  const [priceBookFailed, setPriceBookFailed] = useState(false);
  const [editorSession, setEditorSession] = useState(0);
  const salesScope = useSalesCacheScope();

  const transport = useSalesTransport("quotes");

  const { me: salesMe, loading: salesMeLoading, error: salesMeError, retry: salesMeRetry } = useSalesMe("quotes");

  const canEdit = salesCanEdit(salesMe);
  const canView = salesCanView(salesMe);
  const [toDelete, setToDelete] = useState<Quote | null>(null);

  const loadPriceBook = useCallback(async () => {
    setPriceBookFailed(false);
    try {
      const { items } = await transport.read<{ items: PriceBookItem[] }>(
        `/api/v1/price-book?active=true`,
      );
      setPriceBook(items);
    } catch {
      setPriceBookFailed(true);
    }
  }, [transport]);
  useEffect(() => {
    void loadPriceBook();
  }, [loadPriceBook, salesScope]);

  const state = usePageData<Quote[]>({ cacheKey: "app/dashboard/quotes/page.tsx#1",
    deps: [statusFilter, reloadKey, salesScope],
    isEmpty: (d) => d.length === 0,

    fetcher: async (signal) =>
      (
        await transport.read<{ items: Quote[] }>(
          statusFilter === "all" ? `/api/v1/quotes` : `/api/v1/quotes?status=${encodeURIComponent(statusFilter)}`,
          { signal },
        )
      ).items,
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  const searchParams = useSearchParams();
  const deepQuoteId = searchParams.get("quote");
  const deepQuoteHandled = useRef<string | null>(null);
  const [deepQuoteError, setDeepQuoteError] = useState<string | null>(null);
  useEffect(() => {
    if (!deepQuoteId || state.status !== "success") return;
    if (builderOpen || deepQuoteHandled.current === deepQuoteId) return;
    if (!/^[0-9a-fA-F-]{8,36}$/.test(deepQuoteId)) {
      deepQuoteHandled.current = deepQuoteId;
      setDeepQuoteError("That quote link is not a valid quote id.");
      return;
    }
    const found = state.data.find((q) => q.id === deepQuoteId);
    deepQuoteHandled.current = deepQuoteId;
    if (found) {
      setDeepQuoteError(null);
      setActive(found);
      setEditorSession((s) => s + 1);
      setBuilderOpen(true);
    } else {

      setDeepQuoteError(
        "That quote is not in this view - it may belong to another contact, be forbidden to your role, or be hidden by the status filter. Try All.",
      );
    }
  }, [deepQuoteId, state, builderOpen]);

  const quotes = state.status === "success" ? state.data : [];
  const stats = useMemo(() => {
    const open = quotes.filter((q) => q.status === "sent").length;
    const approved = quotes.filter((q) => q.status === "approved").length;
    const openValue = quotes
      .filter((q) => q.status === "sent")
      .reduce((s, q) => s + q.total_cents, 0);
    return { open, approved, openValue };
  }, [quotes]);

  const openNew = () => {
    setActive(null);
    setEditorSession((s) => s + 1);
    setBuilderOpen(true);
  };
  const openQuote = (q: Quote) => {
    setActive(q);
    setEditorSession((s) => s + 1);
    setBuilderOpen(true);
  };

  const openQuoteGuarded = (q: Quote) => {
    if (!canEdit && q.status !== "draft") {
      setActive(q);
      setEditorSession((s) => s + 1);
      setBuilderOpen(true);
      return;
    }
    openQuote(q);
  };

  if (salesMeError) {
    return (
      <div className="flex-1 overflow-y-auto p-6">
        <ContentState state={{ status: "error", error: salesMeError, retry: salesMeRetry }}>{() => null}</ContentState>
      </div>
    );
  }
  if (salesMeLoading || !salesMe) {
    return (
      <div className="flex-1 overflow-y-auto p-6">
        <div className="h-24 animate-pulse rounded-xl bg-muted" />
      </div>
    );
  }

  if (!canView) {
    return (
      <div className="flex-1 overflow-y-auto p-6">
        <p className="text-sm text-muted-foreground">
          Quotes are not shared with your role. Ask an admin for access.
        </p>
      </div>
    );
  }

  return (
    <>
      <PageHeader title="Quotes" tabs={SALES_TABS} activeTab="Quotes" />
      <div className="flex-1 overflow-y-auto p-3 sm:p-5">
      <div className="w-full space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <h2 className="text-lg font-semibold tracking-tight text-foreground">Quotes</h2>
            <p className="text-sm text-muted-foreground">
              Build estimates, send them for approval, and convert approved quotes into jobs.
            </p>
          </div>
          <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:items-center">
            <div className="relative w-full sm:w-[300px]">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                aria-label="Search quotes"
                placeholder="Search quotes…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="h-11 bg-card pl-9"
              />
            </div>
            {canEdit && (
              <Button onClick={openNew} className="w-full sm:w-auto">
                <Plus className="size-4" /> New quote
              </Button>
            )}
          </div>
        </div>
        <dl aria-label="Quotes in this view" className="grid grid-cols-2 overflow-hidden rounded-xl border border-border bg-card sm:grid-cols-3">
          <div className="space-y-1 border-r border-border p-3 sm:p-4">
            <dt className="text-xs text-muted-foreground">Open (sent) · on this page</dt>
            <dd className="text-xl font-semibold tabular-nums">{state.status === "success" ? stats.open : " - "}</dd>
          </div>
          <div className="space-y-1 p-3 sm:border-r sm:border-border sm:p-4">
            <dt className="text-xs text-muted-foreground">Approved · on this page</dt>
            <dd className="text-xl font-semibold tabular-nums">{state.status === "success" ? stats.approved : " - "}</dd>
          </div>
          <div className="col-span-2 flex items-center justify-between gap-3 border-t border-border p-3 sm:col-span-1 sm:block sm:space-y-1 sm:border-t-0 sm:p-4">
            <dt className="text-xs text-muted-foreground">Open value · sum of sent quotes</dt>
            <dd className="shrink-0 text-xl font-semibold tabular-nums">{state.status === "success" ? formatCents(stats.openValue) : " - "}</dd>
          </div>
        </dl>



        {priceBookFailed && (
          <p role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-warning-border bg-warning-bg px-4 py-2.5 text-xs text-warning">
            Price-book load failed - the builder still allows free-entry rows.
            <button type="button" onClick={() => void loadPriceBook()} className="font-semibold underline">
              Retry
            </button>
          </p>
        )}
        {deepQuoteError && (
          <p role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-warning-border bg-warning-bg px-4 py-2.5 text-xs text-warning">
            {deepQuoteError}
            <button type="button" onClick={() => { deepQuoteHandled.current = null; setDeepQuoteError(null); reload(); }} className="font-semibold underline">
              Retry
            </button>
          </p>
        )}
        <DataTableToolbar
          leading={
            <div className="w-full overflow-x-auto pb-1 sm:w-auto" role="group" aria-label="Filter quotes by status">
            <SegmentedControl
              options={[
                { value: "all", label: "All" },
                ...QUOTE_STATUSES.map((s) => ({ value: s, label: humanizeStatus(s) })),
              ]}
              value={statusFilter}
              onValueChange={setStatusFilter}
              size="sm"
            />
            </div>
          }
        />

        <Card className="overflow-hidden">
          <CardContent className="p-0">
            <ContentState
              state={state}
              variant="table"
              empty={{
                icon: <FileText className="size-5" />,
                title:
                  statusFilter === "all" ? "No quotes yet" : "No quotes in this status",
                description:
                  statusFilter === "all"
                    ? "Build your first estimate to send for e-signature."
                    : undefined,
                action:
                  statusFilter === "all" && canEdit ? (
                    <Button size="sm" onClick={openNew}>
                      <Plus className="size-4" /> New quote
                    </Button>
                  ) : undefined,
              }}
            >
              {(rows) => {
                const t = query.trim().toLowerCase();
                const visible = t
                  ? rows.filter(
                      (q) =>
                        `#${q.number}`.toLowerCase().includes(t) ||
                        (q.title ?? "").toLowerCase().includes(t) ||
                        q.status.toLowerCase().includes(t),
                    )
                  : rows;
                return (
                <>
                <ul className="divide-y divide-border md:hidden">
                  {visible.map((q) => (
                    <li key={q.id}>
                      <div className="flex w-full flex-col gap-2 p-4">
                        <div className="flex w-full items-start justify-between gap-2">
                          <button
                            type="button"
                            onClick={() => openQuoteGuarded(q)}
                            aria-label={`Open quote #${q.number}`}
                            className="min-w-0 flex-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          >
                            <span className="block truncate text-sm font-semibold text-foreground">
                              #{q.number} · {q.title || "Untitled quote"}
                            </span>
                            <span className="mt-1 block text-xs text-muted-foreground">
                              <span className="tabular-nums text-sm font-medium text-foreground">
                                {formatCents(q.total_cents)}
                              </span>
                              {" · "}Valid {q.valid_until ? formatDate(q.valid_until) : " - "}
                            </span>
                          </button>
                          <PillBadge tone={QUOTE_TONE[q.status]} size="sm">
                            {humanizeStatus(q.status)}
                          </PillBadge>
                          <ChevronRight className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                        </div>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() =>
                              router.push(`/dashboard/contacts/${q.contact_id}`)
                            }
                            className="rounded px-1 py-1 text-xs text-muted-foreground hover:text-foreground hover:underline"
                          >
                            View contact
                          </button>
                          {q.status === "draft" && canEdit && (
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={`Delete ${q.title || "quote"}`}
                              onClick={() => setToDelete(q)}
                            >
                              <Trash2 className="size-4 text-muted-foreground" />
                            </Button>
                          )}
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
                <div className="hidden md:block">
                <Table>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Quote</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Total</TableHead>
                      <TableHead>Valid until</TableHead>
                      <TableHead>Contact</TableHead>
                      <TableHead className="text-right"></TableHead>
                      <TableHead className="w-10"><span className="sr-only">Open</span></TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {visible.map((q) => (
                      <TableRow
                        key={q.id}
                        className="group h-16 cursor-pointer"
                        onClick={() => openQuoteGuarded(q)}
                      >
                        <TableCell>
                          <span className="flex items-center gap-3">
                            <span aria-hidden="true" className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-muted-foreground">
                              <FileText className="size-4" />
                            </span>
                            <span className="min-w-0">
                              <span className="block truncate text-sm font-semibold text-foreground">
                                {q.title || "Untitled quote"}
                              </span>
                              <span className="block truncate text-xs text-muted-foreground">
                                Quote #{q.number}
                              </span>
                            </span>
                          </span>
                        </TableCell>
                        <TableCell>
                          <PillBadge tone={QUOTE_TONE[q.status]} size="sm">
                            {humanizeStatus(q.status)}
                          </PillBadge>
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {formatCents(q.total_cents)}
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {q.valid_until ? formatDate(q.valid_until) : " - "}
                        </TableCell>
                        <TableCell onClick={(e) => e.stopPropagation()}>
                          <button
                            type="button"
                            onClick={() =>
                              router.push(`/dashboard/contacts/${q.contact_id}`)
                            }
                            className="text-xs text-muted-foreground hover:text-foreground hover:underline"
                          >
                            View contact
                          </button>
                        </TableCell>
                        <TableCell
                          className="text-right"
                          onClick={(e) => e.stopPropagation()}
                        >
                          {q.status === "draft" && canEdit && (
                          <Button
                            variant="ghost"
                            size="icon"
                            className="opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 group-focus-within:opacity-100"
                            aria-label={`Delete ${q.title || "quote"}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              setToDelete(q);
                            }}
                          >
                            <Trash2 className="size-4 text-muted-foreground" />
                          </Button>
                          )}
                        </TableCell>
                        <TableCell className="w-10 pr-4" aria-hidden="true">
                          <ChevronRight className="ml-auto size-4 text-muted-foreground" />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                </div>
                </>
                );
              }}
            </ContentState>
          </CardContent>
        </Card>
      </div>

      <QuoteBuilder
        open={builderOpen}
        quote={active}
        editorSession={editorSession}
        priceBook={priceBook}
        canEdit={canEdit}
        catalogFailed={priceBookFailed}
        onClose={() => setBuilderOpen(false)}
        onSaved={(q) => {
          setActive(q);
          reload();
        }}
        onConverted={(job) => {
          setBuilderOpen(false);
          router.push(`/dashboard/jobs/${job.id}`);
        }}
      />

      <ConfirmDialog
        open={!!toDelete}
        onOpenChange={(o) => !o && setToDelete(null)}
        title="Delete quote"
        description={
          toDelete
            ? `Permanently delete "${toDelete.title || `Quote #${toDelete.number}`}". This cannot be undone.`
            : ""
        }
        destructive
        onConfirm={async () => {
          if (!toDelete) return;
          try {
            await transport.request(`/api/v1/quotes/${toDelete.id}`, { method: "DELETE" });
            toast.success("Deleted");
            setToDelete(null);
            reload();
          } catch (err) {
            toast.error(err instanceof Error ? err.message.slice(0, 160) : "Failed to delete");
            throw err;
          }
        }}
      />
      </div>
    </>
  );
}
