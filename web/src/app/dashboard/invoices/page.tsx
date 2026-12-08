"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ChevronRight,
  Receipt,
  Plus,
  Search,
  Send,
  Ban,
  Trash2,
  ExternalLink,
  Landmark,
  ShieldAlert,
} from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { SALES_TABS } from "@/lib/section-tabs";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { DataTableToolbar } from "@/components/ui/data-table-toolbar";
import { SlideOverPanel, SlideOverField } from "@/components/ui/slide-over-panel";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { toast } from "@/components/ui/sonner";
import { useSearchParams } from "next/navigation";
import { ContactPicker } from "@/components/lean/contact-picker";
import {
  createSubmitGuard,
  salesCanEdit,
  salesCanView,
  SalesIdentityBoundary,
  useSalesCacheScope,
  useSalesMe,
  useSalesTransport,
} from "@/lib/sales-state";
import { LineItemsEditor } from "@/components/lean/line-items-editor";
import { formatDate } from "@/lib/format";
import {
  CLIENT_INVOICE_STATUSES,
  formatCents,
  humanizeStatus,
  INVOICE_TONE,
  leanApiMessage,
  type ClientInvoice,
  type ConnectOnboardResult,
  type ContactLite,
  type LineItemInput,
  type PriceBookItem,
} from "@/lib/lean-fsm";

function ConnectPayoutsCard({ canEdit }: { canEdit: boolean }) {
  const [busy, setBusy] = useState(false);

  const transport = useSalesTransport("connect:onboard");
  const { lifetime } = transport;
  const generation = lifetime.current();
  const guardRef = useRef(createSubmitGuard());

  const onboard = async () => {
    if (!canEdit) return;
    if (!guardRef.current.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      guardRef.current.end();
      return;
    }
    const myGen = generation;
    setBusy(true);
    try {
      const res = await transport.request<ConnectOnboardResult>("/api/v1/connect/onboard", {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (!lifetime.isCurrent(myGen)) return;
      if (res.onboarding_url) {
        window.open(res.onboarding_url, "_blank", "noopener,noreferrer");
        toast.success("Opening Stripe onboarding");
      } else {
        toast.success(`Connected account: ${res.account_id}`);
      }
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      toast.error(leanApiMessage(err));
    } finally {
      guardRef.current.end();
      if (lifetime.isCurrent(myGen)) setBusy(false);
    }
  };

  return (
    <section aria-label="Connect payouts" className="space-y-1">
      <div className="flex flex-col gap-4 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <span aria-hidden="true" className="flex size-10 shrink-0 items-center justify-center rounded-full bg-warning-bg text-warning ring-1 ring-inset ring-warning-border">
            <Landmark className="size-4" />
          </span>
          <div>
            <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
              Connect payouts
              <PillBadge tone="warning" size="sm">
                <ShieldAlert className="size-2.5" /> Payouts
              </PillBadge>
            </h3>
            <p className="mt-1 max-w-xl text-sm text-muted-foreground">
              Onboard a Stripe Connect account to collect client invoice payments.
            </p>
            <p className="mt-1 max-w-xl text-sm text-muted-foreground">
              Collection follows your connected payout setup; creating a draft
              never charges anyone.
            </p>
            <p className="mt-1 max-w-xl text-sm text-muted-foreground">
              Test or live payments depend on the configured Stripe account.
            </p>
          </div>
        </div>
        {canEdit && (
        <div className="flex items-center gap-1.5">
          <Button variant="outline" disabled={busy} onClick={onboard}>
            <ExternalLink className="size-4" />
            {busy ? "Opening…" : "Connect payouts"}
          </Button>

        </div>
        )}
      </div>
    </section>
  );
}

function OwnStripeAccountCard() {
  return (
    <section aria-label="Payments" className="space-y-1">
      <div className="flex flex-col gap-4 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <span aria-hidden="true" className="flex size-10 shrink-0 items-center justify-center rounded-full bg-success-bg text-success ring-1 ring-inset ring-success-border">
            <Landmark className="size-4" />
          </span>
          <div>
            <h3 className="text-[15px] font-semibold text-foreground">Payments</h3>
            <p className="mt-1 max-w-xl text-sm text-muted-foreground">
              Sent invoices provide a hosted invoice link for the client.
            </p>
            <p className="mt-1 max-w-xl text-sm text-muted-foreground">
              Test or live payments depend on the configured Stripe account.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}

export default function InvoicesPage() {
  return (
    <SalesIdentityBoundary>
      <InvoicesView />
    </SalesIdentityBoundary>
  );
}

function InvoicesView() {
  const router = useRouter();
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [priceBook, setPriceBook] = useState<PriceBookItem[]>([]);
  const [priceBookFailed, setPriceBookFailed] = useState(false);
  const salesScope = useSalesCacheScope();
  const searchParams = useSearchParams();
  const deepInvoiceId = searchParams.get("invoice");

  const listTransport = useSalesTransport("invoices");
  const createTransport = useSalesTransport("invoice:new");
  const { lifetime: createLifetime } = createTransport;
  const createGen = createLifetime.current();
  const createGuard = useRef(createSubmitGuard());

  const { me: salesMe, loading: salesMeLoading, error: salesMeError, retry: salesMeRetry } = useSalesMe("invoices");
  const ownStripe = salesMe?.org_type === "platform";
  const canEdit = salesCanEdit(salesMe);
  const canView = salesCanView(salesMe);

  const [createOpen, setCreateOpen] = useState(false);
  const [contact, setContact] = useState<ContactLite | null>(null);
  const [items, setItems] = useState<LineItemInput[]>([]);
  const [creating, setCreating] = useState(false);
  const createFieldsRef = useRef({ contactId: contact?.id, items: JSON.stringify(items) });
  createFieldsRef.current = { contactId: contact?.id, items: JSON.stringify(items) };

  const [detail, setDetail] = useState<ClientInvoice | null>(null);
  const [acting, setActing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      setPriceBookFailed(false);
      try {

        const { items: pb } = await listTransport.read<{ items: PriceBookItem[] }>(
          `/api/v1/price-book?active=true`,
        );
        if (!cancelled) setPriceBook(pb);
      } catch {
        if (!cancelled) setPriceBookFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [salesScope, listTransport]);

  const state = usePageData<ClientInvoice[]>({ cacheKey: "app/dashboard/invoices/page.tsx#1",
    deps: [statusFilter, reloadKey, salesScope],
    isEmpty: (d) => d.length === 0,

    fetcher: async (signal) =>
      (
        await listTransport.read<{ items: ClientInvoice[] }>(
          statusFilter === "all" ? `/api/v1/client-invoices` : `/api/v1/client-invoices?status=${encodeURIComponent(statusFilter)}`,
          { signal },
        )
      ).items,
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  const detailTransport = useSalesTransport(detail ? `invoice:${detail.id}` : "invoice:none");
  const { lifetime: detailLifetime } = detailTransport;
  const detailGen = detailLifetime.current();

  const detailRef = useRef<ClientInvoice | null>(null);
  const createOpenRef = useRef(0);
  const detailOpenRef = useRef(0);
  const detailGuard = useRef(createSubmitGuard());

  detailRef.current = detail;

  const deepInvoiceHandled = useRef<string | null>(null);
  const [deepInvoiceMissed, setDeepInvoiceMissed] = useState(false);
  useEffect(() => {
    if (!deepInvoiceId || state.status !== "success") return;
    if (deepInvoiceHandled.current === deepInvoiceId) return;

    if (detailRef.current && detailRef.current.id !== deepInvoiceId) return;
    const found = state.data.find((i) => i.id === deepInvoiceId);
    deepInvoiceHandled.current = deepInvoiceId;
    if (found) {
      setDeepInvoiceMissed(false);

      if (detailRef.current === null) setDetail(found);
    } else {
      setDeepInvoiceMissed(true);
    }
  }, [deepInvoiceId, state]);

  const openCreate = () => {
    createOpenRef.current += 1;
    createGuard.current = createSubmitGuard();
    setCreating(false);
    setCreateOpen(true);
  };
  const closeCreate = () => {
    createOpenRef.current += 1;
    setCreateOpen(false);
  };

  const isCreateDirty = contact !== null || items.length > 0;
  const createDiscard = useDiscardGuard({
    isDirty: isCreateDirty,
    onClose: closeCreate,
    description: "Your draft-invoice details will be lost.",
  });
  const openDetail = (inv: ClientInvoice) => {
    detailOpenRef.current += 1;
    detailGuard.current = createSubmitGuard();
    detailRef.current = inv;
    setActing(false);
    setDetail(inv);
  };
  const closeDetail = () => {
    detailOpenRef.current += 1;
    detailRef.current = null;
    setDetail(null);
  };

  const create = async () => {
    if (!canEdit) return;

    const g = createGuard.current;
    if (!g.tryBegin()) return;
    if (!createLifetime.isCurrent(createGen)) {
      g.end();
      return;
    }
    if (!contact) {

      if (!createLifetime.isCurrent(createGen)) { g.end(); return; }
      toast.error("Pick a contact first");
      g.end();
      return;
    }
    if (items.length === 0) {
      if (!createLifetime.isCurrent(createGen)) { g.end(); return; }
      toast.error("Add at least one line item");
      g.end();
      return;
    }

    const myGen = createGen;
    const myOpen = createOpenRef.current;
    const bodyContact = contact;
    const bodyLines = items.map((l) => ({ ...l }));
    const snapContactId = contact.id;
    const snapItems = JSON.stringify(items);
    setCreating(true);
    try {
      const inv = await createTransport.request<ClientInvoice>(`/api/v1/client-invoices`, {
        method: "POST",
        body: JSON.stringify({
          contact_id: bodyContact.id,
          line_items: bodyLines,
        }),
      });
      if (!createLifetime.isCurrent(myGen) || createOpenRef.current !== myOpen) return;

      toast.success(`Invoice #${inv.number} saved as draft - review before sending`);

      const stillSameFields =
        createFieldsRef.current.contactId === snapContactId && createFieldsRef.current.items === snapItems;
      if (!stillSameFields) return;
      closeCreate();
      setContact(null);
      setItems([]);
      reload();
    } catch (err) {

      if (!createLifetime.isCurrent(myGen) || createOpenRef.current !== myOpen) return;
      toast.error(leanApiMessage(err));
    } finally {
      g.end();

      if (createLifetime.isCurrent(myGen) && createOpenRef.current === myOpen) setCreating(false);
    }
  };

  const canSend = (inv: ClientInvoice) => canEdit && inv.status === "draft";
  const canVoid = (inv: ClientInvoice) => canEdit && inv.status !== "paid" && inv.status !== "void";

  const canDelete = (inv: ClientInvoice) =>
    canEdit && (inv.status === "draft" || inv.status === "void") && !inv.stripe_invoice_id;

  const send = async (inv: ClientInvoice) => {
    if (!canSend(inv)) return;
    const g = detailGuard.current;
    if (!g.tryBegin()) return;
    if (!detailLifetime.isCurrent(detailGen)) {
      g.end();
      return;
    }
    const myGen = detailGen;
    const myOpen = detailOpenRef.current;
    const openId = detailRef.current?.id;
    if (openId !== inv.id) { g.end(); return; }
    setActing(true);
    try {
      const updated = await detailTransport.request<ClientInvoice>(`/api/v1/client-invoices/${inv.id}/send`, { method: "POST" });
      if (!detailLifetime.isCurrent(myGen) || detailOpenRef.current !== myOpen || detailRef.current?.id !== openId) return;

      toast.success(
        updated.hosted_invoice_url
          ? "Invoice submitted (hosted link ready)"
          : "Invoice submitted",
      );
      setDetail(updated);
      reload();
    } catch (err) {
      if (!detailLifetime.isCurrent(myGen) || detailOpenRef.current !== myOpen || detailRef.current?.id !== openId) return;
      toast.error(leanApiMessage(err));
    } finally {
      g.end();
      if (detailLifetime.isCurrent(myGen) && detailOpenRef.current === myOpen) setActing(false);
    }
  };

  const voidInvoice = async (inv: ClientInvoice) => {
    if (!canVoid(inv)) return;
    if (!window.confirm(`Void invoice #${inv.number}?`)) return;
    const g = detailGuard.current;
    if (!g.tryBegin()) return;
    if (!detailLifetime.isCurrent(detailGen)) {
      g.end();
      return;
    }
    const myGen = detailGen;
    const myOpen = detailOpenRef.current;
    const openId = detailRef.current?.id;
    if (openId !== inv.id) { g.end(); return; }
    setActing(true);
    try {
      const updated = await detailTransport.request<ClientInvoice>(`/api/v1/client-invoices/${inv.id}/void`, { method: "POST" });
      if (!detailLifetime.isCurrent(myGen) || detailOpenRef.current !== myOpen || detailRef.current?.id !== openId) return;
      toast.success("Invoice voided");
      setDetail(updated);
      reload();
    } catch (err) {
      if (!detailLifetime.isCurrent(myGen) || detailOpenRef.current !== myOpen || detailRef.current?.id !== openId) return;
      toast.error(leanApiMessage(err));
    } finally {
      g.end();
      if (detailLifetime.isCurrent(myGen) && detailOpenRef.current === myOpen) setActing(false);
    }
  };

  const deleteInvoice = async (inv: ClientInvoice) => {
    if (!canDelete(inv)) return;
    if (!window.confirm(`Delete invoice #${inv.number}? This cannot be undone.`)) return;
    const g = detailGuard.current;
    if (!g.tryBegin()) return;
    if (!detailLifetime.isCurrent(detailGen)) {
      g.end();
      return;
    }
    const myGen = detailGen;
    const myOpen = detailOpenRef.current;
    const openId = detailRef.current?.id;
    if (openId !== inv.id) { g.end(); return; }
    setActing(true);
    try {
      await detailTransport.request<{ deleted: boolean; id: string }>(`/api/v1/client-invoices/${inv.id}`, { method: "DELETE" });
      if (!detailLifetime.isCurrent(myGen) || detailOpenRef.current !== myOpen || detailRef.current?.id !== openId) return;
      toast.success("Invoice deleted");
      closeDetail();
      reload();
    } catch (err) {
      if (!detailLifetime.isCurrent(myGen) || detailOpenRef.current !== myOpen || detailRef.current?.id !== openId) return;
      toast.error(leanApiMessage(err));
    } finally {
      g.end();
      if (detailLifetime.isCurrent(myGen) && detailOpenRef.current === myOpen) setActing(false);
    }
  };

  if (salesMeError) {
    return (
      <>
        <PageHeader title="Invoices" tabs={SALES_TABS} activeTab="Invoices" />
        <div className="flex-1 overflow-y-auto p-6">
          <ContentState state={{ status: "error", error: salesMeError, retry: salesMeRetry }}>{() => null}</ContentState>
        </div>
      </>
    );
  }
  if (salesMeLoading || !salesMe) {
    return (
      <>
        <PageHeader title="Invoices" tabs={SALES_TABS} activeTab="Invoices" />
        <div className="flex-1 overflow-y-auto p-6">
          <div className="h-24 animate-pulse rounded-xl bg-muted" />
        </div>
      </>
    );
  }
  if (!canView) {
    return (
      <>
        <PageHeader title="Invoices" tabs={SALES_TABS} activeTab="Invoices" />
        <div className="flex-1 overflow-y-auto p-6">
          <p className="text-sm text-muted-foreground">
            Invoices are not shared with your role. Ask an admin for access.
          </p>
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Invoices" tabs={SALES_TABS} activeTab="Invoices" />
      <div className="flex-1 overflow-y-auto p-3 sm:p-5">
        <div className="w-full space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <h2 className="text-lg font-semibold tracking-tight text-foreground">Invoices</h2>
              <p className="text-sm text-muted-foreground">
                Draft reviewable invoices, then send them explicitly. Creating a draft never charges anyone.
              </p>
            </div>
            <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:items-center">
              <div className="relative w-full sm:w-[300px]">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  aria-label="Search invoices"
                  placeholder="Search invoices…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  className="h-11 bg-card pl-9"
                />
              </div>
              {canEdit && (
                <Button onClick={openCreate} className="w-full sm:w-auto">
                  <Plus className="size-4" /> New invoice
                </Button>
              )}
            </div>
          </div>
          {ownStripe ? <OwnStripeAccountCard /> : <ConnectPayoutsCard canEdit={canEdit} />}

          {deepInvoiceId && deepInvoiceMissed && (
            <p role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-warning-border bg-warning-bg px-4 py-2.5 text-xs text-warning">
              That invoice is not in this view - it may be forbidden to your role or hidden by the status filter. Try All.
              <button type="button" onClick={() => { deepInvoiceHandled.current = null; setDeepInvoiceMissed(false); reload(); }} className="font-semibold underline">
                Retry
              </button>
            </p>
          )}
          <DataTableToolbar
            leading={
              <div className="w-full overflow-x-auto pb-1 sm:w-auto" role="group" aria-label="Filter invoices by status">
              <SegmentedControl
                options={[
                  { value: "all", label: "All" },
                  ...CLIENT_INVOICE_STATUSES.map((s) => ({
                    value: s,
                    label: humanizeStatus(s),
                  })),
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
                  icon: <Receipt className="size-5" />,
                  title:
                    statusFilter === "all"
                      ? "No invoices yet"
                      : "No invoices in this status",
                  description:
                    statusFilter === "all"
                      ? "Create a draft invoice to collect payment."
                      : undefined,
                  action:
                    statusFilter === "all" && canEdit ? (
                      <Button size="sm" onClick={openCreate}>
                        <Plus className="size-4" /> New invoice
                      </Button>
                    ) : undefined,
                }}
              >
                {(rows) => {
                  const t = query.trim().toLowerCase();
                  const visible = t
                    ? rows.filter(
                        (inv) =>
                          `#${inv.number}`.toLowerCase().includes(t) ||
                          inv.status.toLowerCase().includes(t),
                      )
                    : rows;
                  return (
                  <>
                  <ul className="divide-y divide-border md:hidden">
                    {visible.map((inv) => (
                      <li key={inv.id}>
                        <div className="flex w-full flex-col gap-2 p-4">
                          <div className="flex w-full items-start justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => openDetail(inv)}
                              aria-label={`Open invoice #${inv.number}`}
                              className="min-w-0 flex-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            >
                              <span className="block text-sm font-semibold text-foreground">
                                Invoice #{inv.number}
                              </span>
                              <span className="mt-1 block text-xs text-muted-foreground">
                                <span className="tabular-nums text-sm font-medium text-foreground">
                                  {formatCents(inv.total_cents)}
                                </span>
                                {inv.hosted_invoice_url ? " · Hosted link ready" : " · No link yet"}
                              </span>
                            </button>
                            <PillBadge tone={INVOICE_TONE[inv.status]} size="sm">
                              {humanizeStatus(inv.status)}
                            </PillBadge>
                            <ChevronRight className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                          </div>
                          <div className="flex items-center gap-3">
                            <button
                              type="button"
                              onClick={() =>
                                router.push(`/dashboard/contacts/${inv.contact_id}`)
                              }
                              className="rounded px-1 py-1 text-xs text-muted-foreground hover:text-foreground hover:underline"
                            >
                              View contact
                            </button>
                            {inv.hosted_invoice_url && (
                              <a
                                href={inv.hosted_invoice_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 rounded px-1 py-1 text-xs text-primary hover:underline"
                              >
                                <ExternalLink className="size-3" /> Open link
                              </a>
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
                        <TableHead>Invoice</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead className="text-right">Total</TableHead>
                        <TableHead>Contact</TableHead>
                        <TableHead className="w-10"><span className="sr-only">Open</span></TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {visible.map((inv) => (
                        <TableRow
                          key={inv.id}
                          className="h-16 cursor-pointer"
                          onClick={() => openDetail(inv)}
                        >
                          <TableCell>
                            <span className="flex items-center gap-3">
                              <span aria-hidden="true" className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-muted-foreground">
                                <Receipt className="size-4" />
                              </span>
                              <span className="min-w-0">
                                <span className="block truncate text-sm font-semibold text-foreground">
                                  Invoice #{inv.number}
                                </span>
                                <span className="block truncate text-xs text-muted-foreground">
                                  {inv.hosted_invoice_url ? (
                                    <a
                                      href={inv.hosted_invoice_url}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      onClick={(e) => e.stopPropagation()}
                                      className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
                                    >
                                      <ExternalLink className="size-3" /> Hosted link ready
                                    </a>
                                  ) : (
                                    "No link yet"
                                  )}
                                </span>
                              </span>
                            </span>
                          </TableCell>
                          <TableCell>
                            <PillBadge tone={INVOICE_TONE[inv.status]} size="sm">
                              {humanizeStatus(inv.status)}
                            </PillBadge>
                          </TableCell>
                          <TableCell className="text-right tabular-nums">
                            {formatCents(inv.total_cents)}
                          </TableCell>
                          <TableCell onClick={(e) => e.stopPropagation()}>
                            <button
                              type="button"
                              onClick={() =>
                                router.push(`/dashboard/contacts/${inv.contact_id}`)
                              }
                              className="text-xs text-muted-foreground hover:text-foreground hover:underline"
                            >
                              View contact
                            </button>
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
      </div>

      <SlideOverPanel
        open={createOpen}
        onClose={createDiscard.requestClose}
        width="lg"
        title="New invoice"
        subtitle="Draft a client-facing invoice - review before sending"
        footer={
          <>
            <Button variant="outline" size="sm" onClick={createDiscard.requestClose}>
              Cancel
            </Button>
            <Button size="sm" disabled={creating} onClick={create}>
              {creating ? "Creating…" : "Create draft"}
            </Button>
          </>
        }
      >
        <div className="space-y-6">
          <section aria-label="Invoice recipient" className="space-y-2">
            <h3 className="text-[15px] font-semibold text-foreground">Invoice recipient</h3>
            <p className="text-xs text-muted-foreground">
              Who this invoice is for. Search by name, phone, or email.
            </p>
            <ContactPicker value={contact} onChange={setContact} read={createTransport.read} />
          </section>
          <section aria-label="Invoice lines" className="space-y-2 border-t border-border pt-5">
            <h3 className="text-[15px] font-semibold text-foreground">Invoice lines</h3>
            <p className="text-xs text-muted-foreground">
              Free-entry rows, or pull items from the price book. Totals are recomputed on save.
            </p>
            <LineItemsEditor items={items} onChange={setItems} priceBook={priceBook} resetKey="invoice:new" catalogFailed={priceBookFailed} />
          </section>
        </div>
        <ConfirmDialog {...createDiscard.dialogProps} />
      </SlideOverPanel>

      <SlideOverPanel
        open={detail !== null}
        onClose={closeDetail}
        title={detail ? `Invoice #${detail.number}` : undefined}
        subtitle={
          detail ? (
            <PillBadge tone={INVOICE_TONE[detail.status]} size="sm">
              {humanizeStatus(detail.status)}
            </PillBadge>
          ) : undefined
        }
        footer={
          detail && (
            <>
              {canSend(detail) && (
                <span className="inline-flex items-center gap-1.5">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={acting}
                    onClick={() => send(detail)}
                  >
                    <Send className="size-3.5" /> Send
                  </Button>

                </span>
              )}
              {detail.status === "sent" && detail.hosted_invoice_url && (
                <span className="inline-flex items-center gap-1.5">
                  <a
                    href={detail.hosted_invoice_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-md border border-input px-3 py-1.5 text-sm font-medium text-foreground hover:bg-muted"
                  >
                    <ExternalLink className="size-3.5" /> Open hosted link
                  </a>

                </span>
              )}
              {canVoid(detail) && (
                <span className="inline-flex items-center gap-1.5">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={acting}
                    onClick={() => voidInvoice(detail)}
                  >
                    <Ban className="size-3.5 text-destructive" /> Void
                  </Button>

                </span>
              )}
              {canDelete(detail) && (
                <Button
                  variant="outline"
                  size="sm"
                  disabled={acting}
                  onClick={() => deleteInvoice(detail)}
                >
                  <Trash2 className="size-3.5 text-destructive" /> Delete
                </Button>
              )}
              <Button variant="outline" size="sm" onClick={closeDetail}>
                Close
              </Button>
            </>
          )
        }
      >
        {detail && (
          <div className="space-y-5">
            <section aria-label="Invoice recipient" className="space-y-2">
              <h3 className="text-[15px] font-semibold text-foreground">Invoice recipient</h3>
              <SlideOverField label="Contact">
                <a
                  href={`/dashboard/contacts/${detail.contact_id}`}
                  className="text-muted-foreground hover:text-foreground hover:underline"
                >
                  View contact record
                </a>
              </SlideOverField>
            </section>
            <section aria-label="Invoice lines" className="space-y-2 border-t border-border pt-5">
              <h3 className="text-[15px] font-semibold text-foreground">Invoice lines</h3>
            <div className="overflow-hidden rounded-xl border border-border">
              <table className="w-full text-sm">
                <thead className="bg-panel-2 text-xs text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2.5 text-left font-medium">Item</th>
                    <th className="w-12 px-3 py-2.5 text-right font-medium">Qty</th>
                    <th className="w-24 px-3 py-2.5 text-right font-medium">Line</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.line_items.map((li, i) => (
                    <tr key={i} className="border-t border-border">
                      <td className="break-words px-3 py-2">{li.name}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{li.qty}</td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {formatCents(
                          (li.line_subtotal_cents ?? 0) + (li.line_tax_cents ?? 0),
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            </section>
            <section aria-label="Totals and payment" className="space-y-3 border-t border-border pt-5">
              <h3 className="text-[15px] font-semibold text-foreground">Totals and payment</h3>
            <div className="ml-auto w-full max-w-xs space-y-1 border-t border-border pt-3 text-sm">
              <div className="flex justify-between text-muted-foreground">
                <span>Subtotal</span>
                <span className="tabular-nums">{formatCents(detail.subtotal_cents)}</span>
              </div>
              <div className="flex justify-between text-muted-foreground">
                <span>Tax</span>
                <span className="tabular-nums">{formatCents(detail.tax_cents)}</span>
              </div>
              <div className="flex justify-between border-t border-border pt-1 font-semibold text-foreground">
                <span>Total</span>
                <span className="tabular-nums">{formatCents(detail.total_cents)}</span>
              </div>
            </div>
            {detail.hosted_invoice_url && (
              <a
                href={detail.hosted_invoice_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-sm text-primary hover:underline"
              >
                <ExternalLink className="size-3" /> Open hosted invoice link
              </a>
            )}
            <p className="text-xs text-muted-foreground">
              Provider acceptance with a hosted pay link is not delivery confirmation.
            </p>
            <div className="grid grid-cols-2 gap-x-4 text-xs text-muted-foreground">
              {detail.sent_at && <span>Sent {formatDate(detail.sent_at)}</span>}
              {detail.paid_at && <span>Paid {formatDate(detail.paid_at)}</span>}
            </div>
            </section>
          </div>
        )}
      </SlideOverPanel>
    </>
  );
}
