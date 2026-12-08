"use client";

import { useCallback, useRef, useState } from "react";
import { BookOpen, ChevronRight, Plus, Pencil, Search, Trash2 } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { SALES_TABS } from "@/lib/section-tabs";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { toast } from "@/components/ui/sonner";
import { usePageData } from "@/lib/use-page-data";
import {
  createSubmitGuard,
  salesCanEdit,
  salesCanView,
  SalesIdentityBoundary,
  useSalesCacheScope,
  useSalesMe,
  useSalesTransport,
} from "@/lib/sales-state";
import { ContentState } from "@/components/ui/content-state";
import {
  bpToPercent,
  centsToDollars,
  dollarsToCents,
  formatCents,
  humanizeStatus,
  leanApi,
  leanApiMessage,
  percentToBp,
  PRICE_BOOK_KINDS,
  type PriceBookItem,
  type PriceBookKind,
} from "@/lib/lean-fsm";

interface ItemForm {
  name: string;
  description: string;
  kind: PriceBookKind;
  unit: string;
  unit_price_dollars: string;
  tax_percent: string;
  active: boolean;
}

const BLANK: ItemForm = {
  name: "",
  description: "",
  kind: "service",
  unit: "each",
  unit_price_dollars: "0.00",
  tax_percent: "0",
  active: true,
};

function toForm(p: PriceBookItem): ItemForm {
  return {
    name: p.name,
    description: p.description ?? "",
    kind: p.kind,
    unit: p.unit,
    unit_price_dollars: centsToDollars(p.unit_price_cents),
    tax_percent: bpToPercent(p.tax_rate_bp),
    active: p.active,
  };
}

export default function PriceBookPage() {
  return (
    <SalesIdentityBoundary>
      <PriceBookView />
    </SalesIdentityBoundary>
  );
}

function PriceBookView() {
  const [reloadKey, setReloadKey] = useState(0);
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<PriceBookItem | null>(null);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState<ItemForm>(BLANK);
  const [saving, setSaving] = useState(false);

  const salesScope = useSalesCacheScope();

  const { me: salesMe, loading: salesMeLoading, error: salesMeError, retry: salesMeRetry } = useSalesMe("price-book");

  const canEdit = salesCanEdit(salesMe);
  const canView = salesCanView(salesMe);

  const transport = useSalesTransport("price-book");
  const { lifetime } = transport;
  const generation = lifetime.current();
  const openGenRef = useRef(0);
  const saveGuardRef = useRef(createSubmitGuard());
  const deleteGuardRef = useRef(createSubmitGuard());

  const state = usePageData<PriceBookItem[]>({ cacheKey: "app/dashboard/price-book/page.tsx#1",
    deps: [reloadKey, salesScope],

    fetcher: async (signal) => (await transport.read<{ items: PriceBookItem[] }>(`/api/v1/price-book`, { signal })).items,
    isEmpty: (d) => d.length === 0,
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  if (salesMeError) {
    return (
      <>
        <PageHeader title="Quotes & invoices" tabs={SALES_TABS} activeTab="Price Book" />
        <div className="flex-1 overflow-y-auto p-3 sm:p-5">
          <div className="w-full space-y-6">
            <div className="space-y-1">
              <h2 className="text-lg font-semibold tracking-tight text-foreground">Price Book</h2>
              <p className="text-sm text-muted-foreground">
                Reusable services and materials your quotes and invoices draw from.
              </p>
            </div>
            <ContentState state={{ status: "error", error: salesMeError, retry: salesMeRetry }}>{() => null}</ContentState>
          </div>
        </div>
      </>
    );
  }
  if (salesMeLoading || !salesMe) {
    return (
      <>
        <PageHeader title="Quotes & invoices" tabs={SALES_TABS} activeTab="Price Book" />
        <div className="flex-1 overflow-y-auto p-3 sm:p-5">
          <div className="w-full space-y-6">
            <div className="space-y-1">
              <h2 className="text-lg font-semibold tracking-tight text-foreground">Price Book</h2>
              <p className="text-sm text-muted-foreground">
                Reusable services and materials your quotes and invoices draw from.
              </p>
            </div>
            <div role="status" aria-label="Loading price book" className="h-24 animate-pulse rounded-xl bg-muted" />
          </div>
        </div>
      </>
    );
  }
  if (!canView) {
    return (
      <>
        <PageHeader title="Quotes & invoices" tabs={SALES_TABS} activeTab="Price Book" />
        <div className="flex-1 overflow-y-auto p-3 sm:p-5">
          <div className="w-full space-y-6">
            <div className="space-y-1">
              <h2 className="text-lg font-semibold tracking-tight text-foreground">Price Book</h2>
              <p className="text-sm text-muted-foreground">
                Reusable services and materials your quotes and invoices draw from.
              </p>
            </div>
            <Card>
              <CardContent className="flex items-start gap-3 p-5">
                <span aria-hidden="true" className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-muted text-muted-foreground">
                  <BookOpen className="size-4" />
                </span>
                <div>
                  <p className="text-sm font-semibold text-foreground">Price Book</p>
                  <p className="mt-0.5 text-sm text-muted-foreground">
                    The price book is not shared with your role. Ask an admin for access.
                  </p>
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      </>
    );
  }

  const openNew = () => {
    openGenRef.current += 1;
    setEditing(null);
    setForm(BLANK);
    setCreating(true);
  };
  const openEdit = (p: PriceBookItem) => {
    openGenRef.current += 1;
    setEditing(p);
    setForm(toForm(p));
    setCreating(true);
  };
  const close = () => {
    openGenRef.current += 1;
    setCreating(false);
    setEditing(null);
  };

  const save = async () => {
    if (!canEdit) return;

    if (!saveGuardRef.current.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      saveGuardRef.current.end();
      return;
    }
    if (!form.name.trim()) {
      toast.error("Name is required");
      saveGuardRef.current.end();
      return;
    }

    const myGen = generation;
    const myOpen = openGenRef.current;
    const myEditingId = editing?.id ?? null;
    const wasEditing = Boolean(editing);
    const body = {
      name: form.name.trim(),
      description: form.description.trim() || null,
      kind: form.kind,
      unit: form.unit.trim() || "each",
      unit_price_cents: dollarsToCents(form.unit_price_dollars),
      tax_rate_bp: percentToBp(form.tax_percent),
      active: form.active,
    };
    setSaving(true);
    try {
      if (wasEditing && myEditingId) {
        await transport.request<PriceBookItem>(`/api/v1/price-book/${myEditingId}`, {
          method: "PATCH",
          body: JSON.stringify(body),
        });
        if (!lifetime.isCurrent(myGen) || openGenRef.current !== myOpen) return;
        toast.success("Item updated");
      } else {
        await transport.request<PriceBookItem>(`/api/v1/price-book`, {
          method: "POST",
          body: JSON.stringify(body),
        });
        if (!lifetime.isCurrent(myGen) || openGenRef.current !== myOpen) return;
        toast.success("Item added");
      }
      close();
      reload();
    } catch (err) {

      if (!lifetime.isCurrent(myGen) || openGenRef.current !== myOpen) return;
      toast.error(leanApiMessage(err));
    } finally {
      saveGuardRef.current.end();

      if (lifetime.isCurrent(myGen)) setSaving(false);
    }
  };

  const remove = async (p: PriceBookItem) => {
    if (!canEdit) return;
    if (!deleteGuardRef.current.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      deleteGuardRef.current.end();
      return;
    }
    const myGen = generation;
    if (!window.confirm(`Delete "${p.name}"?`)) {
      deleteGuardRef.current.end();
      return;
    }
    try {
      await transport.request<void>(`/api/v1/price-book/${p.id}`, { method: "DELETE" });
      if (!lifetime.isCurrent(myGen)) return;
      toast.success("Item deleted");
      reload();
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      toast.error(leanApiMessage(err));
    } finally {
      deleteGuardRef.current.end();
    }
  };

  const setField =
    <K extends keyof ItemForm>(key: K) =>
    (value: ItemForm[K]) =>
      setForm((prev) => ({ ...prev, [key]: value }));

  return (
    <>
      <PageHeader title="Quotes & invoices" tabs={SALES_TABS} activeTab="Price Book" />
      <div className="flex-1 overflow-y-auto p-3 sm:p-5">
        <div className="w-full space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <h2 className="text-lg font-semibold tracking-tight text-foreground">Price Book</h2>
              <p className="text-sm text-muted-foreground">
                Reusable services and materials your quotes and invoices draw from. Inactive items stay hidden from the picker.
              </p>
            </div>
            <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:items-center">
              <div className="relative w-full sm:w-[300px]">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  aria-label="Search price book"
                  placeholder="Search catalog…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  className="h-11 bg-card pl-9"
                />
              </div>
              {canEdit && (
                <Button onClick={openNew} className="w-full sm:w-auto">
                  <Plus className="size-4" /> Add item
                </Button>
              )}
            </div>
          </div>
          {!canEdit && (
            <p className="rounded-lg border border-border bg-muted/40 px-4 py-2.5 text-xs text-muted-foreground">
              View only - you can browse the catalog but cannot add or edit items.
            </p>
          )}

          <Card className="overflow-hidden">
            <CardContent className="p-0">
              <ContentState
                state={state}
                variant="table"
                empty={{
                  icon: <BookOpen className="size-5" />,
                  title: "No price-book items yet",
                  description: "Add reusable services and materials to speed up quoting.",
                  action: canEdit ? (
                    <Button size="sm" onClick={openNew}>
                      <Plus className="size-4" /> Add item
                    </Button>
                  ) : undefined,
                }}
              >
                {(allItems) => {
                  const t = query.trim().toLowerCase();
                  const items = t
                    ? allItems.filter(
                        (p) =>
                          p.name.toLowerCase().includes(t) ||
                          (p.description ?? "").toLowerCase().includes(t) ||
                          p.kind.toLowerCase().includes(t),
                      )
                    : allItems;
                  return (
                  <>
                    <ul className="divide-y divide-border md:hidden">
                      {items.map((p) => (
                        <li key={p.id}>
                          <div className="flex w-full flex-col gap-2 p-4">
                            <div className="flex w-full items-start justify-between gap-2">
                              <div className="min-w-0 flex-1">
                                <p className="text-sm font-semibold text-foreground">{p.name}</p>
                                {p.description && (
                                  <p className="mt-0.5 text-xs text-muted-foreground">
                                    {p.description}
                                  </p>
                                )}
                                <p className="mt-1 text-xs text-muted-foreground">
                                  <span className="tabular-nums text-sm font-medium text-foreground">
                                    {formatCents(p.unit_price_cents)}
                                  </span>
                                  {` per ${p.unit}`}
                                </p>
                              </div>
                              {p.active ? (
                                <PillBadge tone="success" size="sm">
                                  Active
                                </PillBadge>
                              ) : (
                                <PillBadge tone="neutral" size="sm">
                                  Inactive
                                </PillBadge>
                              )}
                            </div>
                            <div className="flex flex-wrap items-center gap-2">
                              <PillBadge tone="neutral" size="sm">
                                {humanizeStatus(p.kind)}
                              </PillBadge>
                              <span className="text-xs tabular-nums text-muted-foreground">
                                {(p.tax_rate_bp / 100).toFixed(2)}% tax
                              </span>
                              {canEdit && (
                                <span className="ml-auto inline-flex items-center gap-1">
                                  <Button
                                    variant="ghost"
                                    size="sm"
                                    className="min-h-10"
                                    onClick={() => openEdit(p)}
                                    aria-label={`Edit ${p.name}`}
                                  >
                                    <Pencil className="size-3.5" /> Edit
                                  </Button>
                                  <Button
                                    variant="ghost"
                                    size="icon"
                                    className="size-10"
                                    onClick={() => remove(p)}
                                    aria-label={`Delete ${p.name}`}
                                  >
                                    <Trash2 className="size-4 text-muted-foreground" />
                                  </Button>
                                </span>
                              )}
                            </div>
                          </div>
                        </li>
                      ))}
                    </ul>
                    <div className="hidden md:block">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Item</TableHead>
                            <TableHead>Kind</TableHead>
                            <TableHead>Unit</TableHead>
                            <TableHead className="text-right">Price</TableHead>
                            <TableHead className="text-right">Tax</TableHead>
                            <TableHead>Status</TableHead>
                            <TableHead className="w-20 text-right">Actions</TableHead>
                            <TableHead className="w-10"><span className="sr-only">Open</span></TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {items.map((p) => (
                            <TableRow key={p.id} className={canEdit ? "group h-16 cursor-pointer" : "group h-16"} onClick={canEdit ? () => openEdit(p) : undefined}>
                              <TableCell>
                                <span className="flex items-center gap-3">
                                  <span aria-hidden="true" className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-muted-foreground">
                                    <BookOpen className="size-4" />
                                  </span>
                                  <span className="min-w-0">
                                    <span className="block truncate font-medium text-foreground">{p.name}</span>
                                    {p.description && (
                                      <span className="block truncate text-xs text-muted-foreground">
                                        {p.description}
                                      </span>
                                    )}
                                  </span>
                                </span>
                              </TableCell>
                              <TableCell>
                                <PillBadge tone="neutral" size="sm">
                                  {humanizeStatus(p.kind)}
                                </PillBadge>
                              </TableCell>
                              <TableCell className="text-muted-foreground">{p.unit}</TableCell>
                              <TableCell className="text-right tabular-nums">
                                {formatCents(p.unit_price_cents)}
                              </TableCell>
                              <TableCell className="text-right tabular-nums text-muted-foreground">
                                {(p.tax_rate_bp / 100).toFixed(2)}%
                              </TableCell>
                              <TableCell>
                                {p.active ? (
                                  <PillBadge tone="success" size="sm">
                                    Active
                                  </PillBadge>
                                ) : (
                                  <PillBadge tone="neutral" size="sm">
                                    Inactive
                                  </PillBadge>
                                )}
                              </TableCell>
                              <TableCell onClick={(e) => e.stopPropagation()} className="text-right">
                                {canEdit && (
                                <div className="flex items-center justify-end gap-1 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                                  <button
                                    type="button"
                                    onClick={() => openEdit(p)}
                                    className="flex size-9 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                                    aria-label={`Edit ${p.name}`}
                                  >
                                    <Pencil className="size-3.5" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => remove(p)}
                                    className="flex size-9 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                                    aria-label={`Delete ${p.name}`}
                                  >
                                    <Trash2 className="size-3.5" />
                                  </button>
                                </div>
                                )}
                              </TableCell>
                              <TableCell className="w-10 pr-4" aria-hidden="true">
                                {canEdit ? <ChevronRight className="ml-auto size-4 text-muted-foreground" /> : null}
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
      </div>

      <SlideOverPanel
        open={creating}
        onClose={close}
        title={editing ? "Edit item" : "New price-book item"}
        subtitle={editing ? editing.name : "Add a reusable service or material"}
        footer={
          <>
            <Button variant="outline" onClick={close}>
              Cancel
            </Button>
            <Button disabled={saving} onClick={save}>
              {saving ? "Saving…" : editing ? "Save changes" : "Add item"}
            </Button>
          </>
        }
      >
        <div className="space-y-6">
          <section aria-label="Item details" className="space-y-3">
            <div className="space-y-1">
              <h3 className="text-[15px] font-semibold text-foreground">Item details</h3>
              <p className="text-xs text-muted-foreground">
                A reusable name and optional description for this service or material.
              </p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pb-name">Name</Label>
              <Input
                id="pb-name"
                value={form.name}
                onChange={(e) => setField("name")(e.target.value)}
                placeholder="Paver patio install"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pb-desc">Description</Label>
              <Input
                id="pb-desc"
                value={form.description}
                onChange={(e) => setField("description")(e.target.value)}
                placeholder="Optional"
              />
            </div>
            <div className="space-y-1.5">
              <Label>Kind</Label>
              <SegmentedControl<PriceBookKind>
                aria-label="Item kind"
                options={PRICE_BOOK_KINDS.map((k) => ({ value: k, label: k }))}
                value={form.kind}
                onValueChange={setField("kind")}
              />
            </div>
          </section>
          <section aria-label="Pricing" className="space-y-3 border-t border-border pt-5">
            <div className="space-y-1">
              <h3 className="text-[15px] font-semibold text-foreground">Pricing</h3>
              <p className="text-xs text-muted-foreground">
                Unit, price and tax used when this item is added to a quote or invoice.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="pb-unit">Unit</Label>
                <Input
                  id="pb-unit"
                  value={form.unit}
                  onChange={(e) => setField("unit")(e.target.value)}
                  placeholder="each / hour / sq ft"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pb-price">Unit price ($)</Label>
                <Input
                  id="pb-price"
                  type="number"
                  min={0}
                  step="0.01"
                  value={form.unit_price_dollars}
                  onChange={(e) => setField("unit_price_dollars")(e.target.value)}
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pb-tax">Tax rate (%)</Label>
              <Input
                id="pb-tax"
                type="number"
                min={0}
                step="0.01"
                value={form.tax_percent}
                onChange={(e) => setField("tax_percent")(e.target.value)}
                placeholder="8.25"
              />
            </div>
          </section>
          <section aria-label="Availability" className="space-y-3 border-t border-border pt-5">
            <div className="space-y-1">
              <h3 className="text-[15px] font-semibold text-foreground">Availability</h3>
              <p className="text-xs text-muted-foreground">
                Inactive items stay in the catalog but are hidden from the picker.
              </p>
            </div>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5">
              <div>
                <Label htmlFor="pb-active" className="text-sm font-medium text-foreground">Active</Label>
              </div>
              <Switch id="pb-active" checked={form.active} onCheckedChange={setField("active")} />
            </div>
          </section>
        </div>
      </SlideOverPanel>
    </>
  );
}
