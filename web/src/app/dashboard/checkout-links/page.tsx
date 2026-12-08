"use client";
import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ChevronRight,
  Copy,
  Plus,
  Ban,
  CheckCircle2,
  Link2,
  Search,
} from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { SALES_TABS } from "@/lib/section-tabs";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ContentState } from "@/components/ui/content-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageToolbar } from "@/components/ui/page-toolbar";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { toast } from "@/components/ui/sonner";
import { ContactPicker } from "@/components/lean/contact-picker";
import { OfferSelect } from "@/components/checkout/offer-select";
import { BillingModeSelect } from "@/components/checkout/billing-mode-select";
import { AddonsPicker } from "@/components/checkout/addons-picker";
import { DownPaymentField } from "@/components/checkout/down-payment-field";
import { DueNowLine } from "@/components/checkout/due-now-line";
import { usePageData } from "@/lib/use-page-data";
import { isAgencyOrg, useOrgs } from "@/lib/use-orgs";
import { formatCurrency, formatDate } from "@/lib/format";
import { contactName, humanizeStatus, type ContactLite } from "@/lib/lean-fsm";
import {
  BILLING_MODE_LABELS,
  STATUS_TONE,
  chargePreviewCents,
  checkoutApi,
  checkoutPinnedHeaders,
  onetimePriceCents,
  stripeModeIsLive,
  type BillingMode,
  type CheckoutAddon,
  type CheckoutLink,
  type CheckoutOffer,
  type CheckoutOneTimeAddon,
} from "@/lib/checkout-links";
const STATUS_FILTERS = [
  { label: "All", value: "all" },
  { label: "Active", value: "active" },
  { label: "Opened", value: "opened" },
  { label: "Paid", value: "paid" },
  { label: "Expired", value: "expired" },
  { label: "Void", value: "void" },
];
function dollars(cents: number | null | undefined): string {
  return formatCurrency((cents ?? 0) / 100);
}
function copy(text: string) {
  void navigator.clipboard
    ?.writeText(text)
    .then(() => toast.success("Link copied to clipboard"))
    .catch(() => toast.error("Couldn't copy - select and copy manually"));
}
function StripeModeBadge({ live }: { live: boolean | null }) {
  if (live === null) return null;
  return (
    <PillBadge
      tone={live ? "success" : "warning"}
      size="sm"
      data-testid="stripe-mode-badge"
    >
      Stripe {live ? "LIVE" : "TEST"} mode
    </PillBadge>
  );
}
function MintForm({
  offers,
  addons,
  onetimeAddons,
  live,
  onCreated,
}: {
  offers: CheckoutOffer[];
  addons: CheckoutAddon[];
  onetimeAddons: CheckoutOneTimeAddon[];
  live: boolean | null;
  onCreated: () => void;
}) {
  const fieldId = React.useId();
  const [offerId, setOfferId] = React.useState<string>(offers[0]?.id ?? "");
  const offerIdRef = React.useRef(offerId);
  offerIdRef.current = offerId;
  const mintSeq = React.useRef(0);
  const mintInFlight = React.useRef(false);
  const disposedRef = React.useRef(false);
  React.useEffect(() => {
    disposedRef.current = false;
    return () => {
      disposedRef.current = true;
      mintSeq.current += 1;
      mintInFlight.current = false;
    };
  }, []);
  const offer = offers.find((o) => o.id === offerId) ?? offers[0];
  const [mode, setMode] = React.useState<BillingMode>(
    offer?.billing_modes[0] ?? "monthly",
  );
  const [selectedAddons, setSelectedAddons] = React.useState<string[]>([]);
  const [selectedOnetime, setSelectedOnetime] = React.useState<string[]>([]);
  const [customDollars, setCustomDollars] = React.useState("");
  const [contact, setContact] = React.useState<ContactLite | null>(null);
  const contactRef = React.useRef(contact);
  contactRef.current = contact;
  const [clientRef, setClientRef] = React.useState("");
  const [prefillEmail, setPrefillEmail] = React.useState("");
  const [expiresDays, setExpiresDays] = React.useState("14");
  const [creating, setCreating] = React.useState(false);
  const [lastLink, setLastLink] = React.useState<CheckoutLink | null>(null);
  const addonMonthlyCents = addons
    .filter((a) => selectedAddons.includes(a.key))
    .reduce((s, a) => s + a.monthly_cents, 0);
  const baseCents = offer?.monthly_cents ?? 0;
  const onetimeCents = onetimeAddons
    .filter((a) => selectedOnetime.includes(a.key))
    .reduce((s, a) => s + onetimePriceCents(a, mode), 0);
  const dueNowCents = chargePreviewCents(
    offer,
    mode,
    addonMonthlyCents,
    onetimeCents,
    customDollars,
  );
  async function generate() {
    if (!offer) return;
    const body: Parameters<typeof checkoutApi.createLink>[0] = {
      offer_id: offer.id,
      billing_mode: mode,
      addons: selectedAddons.length ? selectedAddons : null,
      onetime_addons: selectedOnetime.length ? selectedOnetime : null,
      contact_id: contact?.id ?? null,
      client_ref: clientRef.trim() || null,
      prefill_email: prefillEmail.trim() || null,
      expires_in_days: expiresDays ? Number(expiresDays) : null,
    };
    if (mode === "partial") {
      const cents = Math.round(Number(customDollars) * 100);
      if (!cents || cents <= 0) {
        toast.error("Enter a down-payment amount for a partial link");
        return;
      }
      body.custom_amount_cents = cents;
    }
    if (mintInFlight.current) return;
    mintInFlight.current = true;
    setCreating(true);
    const targetOfferId = offer.id;
    const targetContactId = contact?.id ?? null;
    const seq = ++mintSeq.current;
    const pinnedHeaders = checkoutPinnedHeaders();
    try {
      const link = await checkoutApi.createLink(body, {
        headers: pinnedHeaders,
      });
      if (
        disposedRef.current ||
        seq !== mintSeq.current ||
        offerIdRef.current !== targetOfferId ||
        (contactRef.current?.id ?? null) !== targetContactId
      ) {
        return;
      }
      setLastLink(link);
      if (link.url) {
        void navigator.clipboard
          ?.writeText(link.url)
          .then(() => {
            if (!disposedRef.current && seq === mintSeq.current)
              toast.success("Link copied to clipboard");
          })
          .catch(() => {
            if (!disposedRef.current && seq === mintSeq.current)
              toast.error("Couldn't copy - select and copy manually");
          });
      }
      toast.success("Checkout link generated");
      setContact(null);
      setClientRef("");
      setPrefillEmail("");
      setSelectedOnetime([]);
      onCreated();
    } catch (err) {
      if (disposedRef.current || seq !== mintSeq.current) return;
      toast.error(
        err instanceof Error
          ? err.message.slice(0, 160)
          : "Failed to generate link",
      );
    } finally {
      if (seq === mintSeq.current) {
        mintInFlight.current = false;
        setCreating(false);
      }
    }
  }
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">
          Each link is single-use and creates the client&apos;s account +
          charges + provisions their workspace on completion.
        </p>
        <StripeModeBadge live={live} />
      </div>

      <fieldset disabled={creating} className="space-y-6">
        <section aria-label="Offer" className="space-y-3">
          <div className="space-y-1">
            <h3 className="text-[15px] font-semibold text-foreground">Offer</h3>
            <p className="text-xs text-muted-foreground">
              Pick the offer the client agreed to and how they pay.
            </p>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <OfferSelect
              label="Offer"
              placeholder="Pick an offer"
              offers={offers}
              value={offerId}
              onChange={setOfferId}
            />
            <BillingModeSelect offer={offer} value={mode} onChange={setMode} />
            {mode === "partial" && (
              <DownPaymentField
                offer={offer}
                value={customDollars}
                onChange={setCustomDollars}
              />
            )}
          </div>
        </section>

        <section aria-label="Client" className="space-y-3">
          <div className="space-y-1">
            <h3 className="text-[15px] font-semibold text-foreground">
              Client
            </h3>
            <p className="text-xs text-muted-foreground">
              Who this checkout is for.
            </p>
          </div>
          <div className="space-y-1.5">
            <Label>Lead</Label>
            <ContactPicker
              value={contact}
              onChange={setContact}
              disabled={creating}
            />
            <p className="text-xs text-muted-foreground">
              {contact
                ? `Ties this link to ${contactName(contact)}${contact.email ? ` (${contact.email})` : ""} - name & email auto-fill from the lead.`
                : "Pick the CRM lead this checkout is for. Name & email auto-fill from the lead; the fields below override them."}
            </p>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor={`${fieldId}-client`}>
                Client name {contact ? "(override)" : "(optional)"}
              </Label>
              <Input
                id={`${fieldId}-client`}
                placeholder={
                  contact
                    ? contact.company || contactName(contact)
                    : "e.g. Example Services"
                }
                value={clientRef}
                onChange={(e) => setClientRef(e.target.value)}
                disabled={creating}
                data-testid="mint-client-ref"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor={`${fieldId}-email`}>
                Prefill email {contact ? "(override)" : "(optional)"}
              </Label>
              <Input
                id={`${fieldId}-email`}
                type="email"
                placeholder={contact?.email || "client@example.com"}
                value={prefillEmail}
                onChange={(e) => setPrefillEmail(e.target.value)}
                disabled={creating}
                data-testid="mint-prefill-email"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor={`${fieldId}-expires`}>Expires in (days)</Label>
              <Input
                id={`${fieldId}-expires`}
                type="number"
                min="1"
                max="365"
                value={expiresDays}
                onChange={(e) => setExpiresDays(e.target.value)}
                data-testid="mint-expires-days"
              />
            </div>
          </div>
        </section>
      </fieldset>

      <fieldset disabled={creating}>
        <section aria-label="Extras" className="space-y-3">
          <div className="space-y-1">
            <h3 className="text-[15px] font-semibold text-foreground">
              Extras
            </h3>
            <p className="text-xs text-muted-foreground">
              Optional add-ons and one-time add-ons for this link.
            </p>
          </div>
          <AddonsPicker
            addons={addons}
            onetimeAddons={onetimeAddons}
            mode={mode}
            selectedAddons={selectedAddons}
            onSelectedAddonsChange={setSelectedAddons}
            selectedOnetime={selectedOnetime}
            onSelectedOnetimeChange={setSelectedOnetime}
          />
        </section>
      </fieldset>

      <section aria-label="Generate" className="space-y-3">
        <DueNowLine
          dueNowCents={dueNowCents}
          mode={mode}
          baseCents={baseCents}
          addonCents={addonMonthlyCents}
          addonCount={selectedAddons.length}
          onetimeCents={onetimeCents}
          onetimeCount={selectedOnetime.length}
        />

        <div className="flex flex-wrap items-center gap-3">
          <Button
            onClick={generate}
            disabled={creating || !offer}
            data-testid="mint-generate"
          >
            <Plus className="mr-1 size-4" />
            {creating ? "Generating…" : "Generate link"}
          </Button>
          {offer?.guarantee && (
            <span className="text-xs text-muted-foreground">
              {offer.guarantee}
            </span>
          )}
        </div>

        {lastLink?.url && (
          <div className="flex items-center gap-2 rounded-lg border border-success-border bg-success-bg p-3">
            <CheckCircle2 className="size-4 shrink-0 text-success" />
            <code className="flex-1 truncate text-xs text-foreground">
              {lastLink.url}
            </code>
            <Button
              size="sm"
              variant="outline"
              onClick={() => copy(lastLink.url!)}
            >
              <Copy className="mr-1 size-3.5" /> Copy
            </Button>
          </div>
        )}
      </section>
    </div>
  );
}
function modeSummary(l: CheckoutLink): string {
  const base = `${BILLING_MODE_LABELS[l.billing_mode] ?? l.billing_mode}${l.custom_amount_cents ? ` (${dollars(l.custom_amount_cents)} down)` : ""}`;
  const extras = [
    l.addons?.length
      ? `${l.addons.length} add-on${l.addons.length > 1 ? "s" : ""}`
      : "",
    l.onetime_addons?.length
      ? `${l.onetime_addons.length} add-on${l.onetime_addons.length > 1 ? "s" : ""}`
      : "",
  ]
    .filter(Boolean)
    .join(" + ");
  return extras ? `${base} + ${extras}` : base;
}
function LinksBoard({
  links,
  onVoid,
  onRowClick,
}: {
  links: CheckoutLink[];
  onVoid: (id: string) => void;
  onRowClick: (link: CheckoutLink) => void;
}) {
  return (
    <>
      <ul className="divide-y divide-border md:hidden">
        {links.map((l) => (
          <li
            key={l.id}
            data-testid="checkout-link-card"
            className="flex flex-col gap-2 p-4"
          >
            <div className="flex items-start justify-between gap-2">
              <button
                type="button"
                onClick={() => onRowClick(l)}
                aria-label={`Open checkout link for ${l.offer_name ?? l.offer_key ?? "client"}`}
                className="min-w-0 flex-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span className="block break-words text-sm font-semibold text-foreground">
                  {l.offer_name ?? l.offer_key}
                </span>
                <span className="mt-1 block break-words text-sm leading-relaxed text-muted-foreground">
                  {modeSummary(l)}
                </span>
              </button>
              <PillBadge tone={STATUS_TONE[l.status] as never}>
                {humanizeStatus(l.status)}
              </PillBadge>
              <ChevronRight
                className="mt-1 size-4 shrink-0 text-muted-foreground"
                aria-hidden="true"
              />
            </div>
            <p className="text-xs text-muted-foreground">
              {l.contact_id ? (
                <Link
                  href={`/dashboard/contacts/${l.contact_id}`}
                  className="text-muted-foreground hover:text-foreground hover:underline"
                >
                  {l.contact_name ?? l.client_ref ?? "View contact"}
                </Link>
              ) : (
                "No lead"
              )}
              {" · "}
              {l.client_ref ?? "No client"} ·{" "}
              {l.created_at
                ? new Date(l.created_at).toLocaleDateString()
                : " - "}
            </p>
            <div className="flex items-center gap-1">
              {l.url && (
                <Button
                  size="icon"
                  variant="ghost"
                  title="Copy link"
                  aria-label="Copy link"
                  onClick={() => copy(l.url!)}
                >
                  <Copy className="size-4" />
                </Button>
              )}
              {(l.status === "active" || l.status === "opened") && (
                <Button
                  size="icon"
                  variant="ghost"
                  title="Void link"
                  aria-label="Void link"
                  onClick={() => onVoid(l.id)}
                >
                  <Ban className="size-4 text-destructive" />
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      <div className="hidden overflow-x-auto md:block">
        <Table className="min-w-[880px]">
          <TableHeader>
            <TableRow>
              <TableHead>Offer</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Lead</TableHead>
              <TableHead>Client</TableHead>
              <TableHead>Created</TableHead>
              <TableHead className="text-right">Actions</TableHead>
              <TableHead className="w-10">
                <span className="sr-only">Open</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {links.map((l) => (
              <TableRow
                key={l.id}
                data-testid="checkout-link-row"
                className="group cursor-pointer"
                onClick={() => onRowClick(l)}
              >
                <TableCell>
                  <span className="flex items-center gap-3">
                    <span
                      aria-hidden="true"
                      className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-muted-foreground"
                    >
                      <Link2 className="size-4" />
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-semibold text-foreground">
                        {l.offer_name ?? l.offer_key}
                      </span>
                      <span className="block truncate text-xs text-muted-foreground">
                        {modeSummary(l)}
                      </span>
                    </span>
                  </span>
                </TableCell>
                <TableCell>
                  <PillBadge tone={STATUS_TONE[l.status] as never}>
                    {humanizeStatus(l.status)}
                  </PillBadge>
                </TableCell>
                <TableCell
                  className="text-sm"
                  onClick={(e) => e.stopPropagation()}
                >
                  {l.contact_id ? (
                    <Link
                      href={`/dashboard/contacts/${l.contact_id}`}
                      className="text-muted-foreground hover:text-foreground hover:underline"
                    >
                      {l.contact_name ?? l.client_ref ?? "View contact"}
                    </Link>
                  ) : (
                    <span className="text-muted-foreground"> - </span>
                  )}
                </TableCell>
                <TableCell className="text-sm">
                  {l.client_ref ?? " - "}
                </TableCell>
                <TableCell className="text-sm text-muted-foreground">
                  {l.created_at
                    ? new Date(l.created_at).toLocaleDateString()
                    : " - "}
                </TableCell>
                <TableCell className="text-right">
                  <div className="flex justify-end gap-1.5 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                    {l.url && (
                      <Button
                        size="sm"
                        variant="ghost"
                        title="Copy link"
                        onClick={(e) => {
                          e.stopPropagation();
                          copy(l.url!);
                        }}
                      >
                        <Copy className="size-3.5" />
                      </Button>
                    )}
                    {(l.status === "active" || l.status === "opened") && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={(e) => {
                          e.stopPropagation();
                          onVoid(l.id);
                        }}
                        title="Void link"
                      >
                        <Ban className="size-3.5 text-destructive" />
                      </Button>
                    )}
                  </div>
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
}
function DetailRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-start gap-3 text-sm">
      <span className="w-28 shrink-0 pt-0.5 text-xs font-medium text-muted-foreground">
        {label}
      </span>
      <span className="min-w-0 flex-1">{children}</span>
    </div>
  );
}
function LinkDetail({
  link,
  onVoid,
}: {
  link: CheckoutLink;
  onVoid: (id: string) => void;
}) {
  return (
    <div className="space-y-5" data-testid="checkout-link-detail">
      <div className="flex flex-wrap items-center gap-2">
        <PillBadge tone={STATUS_TONE[link.status] as never}>
          {humanizeStatus(link.status)}
        </PillBadge>
        {link.provisioned_org_id && (
          <PillBadge tone="success">Workspace provisioned</PillBadge>
        )}
      </div>

      <section aria-label="Link details" className="space-y-2">
        <h3 className="text-[15px] font-semibold text-foreground">Details</h3>
        <div className="space-y-2 border-t border-border pt-3">
          <DetailRow label="Offer">
            {link.offer_name ?? link.offer_key ?? " - "}
          </DetailRow>
          <DetailRow label="Payment">
            {BILLING_MODE_LABELS[link.billing_mode] ?? link.billing_mode}
            {link.custom_amount_cents
              ? ` (${dollars(link.custom_amount_cents)} down)`
              : ""}
          </DetailRow>
          {link.addons?.length ? (
            <DetailRow label="Add-ons">{link.addons.join(", ")}</DetailRow>
          ) : null}
          {link.onetime_addons?.length ? (
            <DetailRow label="Add-ons">
              {link.onetime_addons.join(", ")}
            </DetailRow>
          ) : null}
          <DetailRow label="Lead">
            {link.contact_name ?? (link.contact_id ? "Lead" : " - ")}
          </DetailRow>
          <DetailRow label="Client">{link.client_ref ?? " - "}</DetailRow>
          {link.prefill_email && (
            <DetailRow label="Prefill email">{link.prefill_email}</DetailRow>
          )}
          <DetailRow label="Created">
            {link.created_at ? formatDate(link.created_at) : " - "}
          </DetailRow>
          <DetailRow label="Expires">
            {link.expires_at ? formatDate(link.expires_at) : "Never"}
          </DetailRow>
        </div>
      </section>

      {link.url && (
        <section aria-label="Checkout link" className="space-y-2">
          <h3 className="text-[15px] font-semibold text-foreground">
            Checkout link
          </h3>
          <div className="flex items-center gap-2">
            <Input
              readOnly
              value={link.url}
              aria-label="Checkout link"
              className="min-w-0 text-sm"
            />
            <Button
              type="button"
              variant="outline"
              onClick={() => copy(link.url!)}
            >
              <Copy className="size-4" /> Copy
            </Button>
          </div>
        </section>
      )}

      {(link.status === "active" || link.status === "opened") && (
        <Button
          type="button"
          variant="outline"
          onClick={() => onVoid(link.id)}
          data-testid="detail-void-link"
        >
          <Ban className="size-4 text-destructive" /> Void link
        </Button>
      )}
    </div>
  );
}
function CheckoutLinksPageInner() {
  const requestScope = useOrgs().activeOrgId;
  const { activeOrg, loading } = useOrgs();
  const isAgency = isAgencyOrg(activeOrg);
  const [linksNonce, setLinksNonce] = React.useState(0);
  const [statusFilter, setStatusFilter] = React.useState("all");
  const [query, setQuery] = React.useState("");
  const [mintOpen, setMintOpen] = React.useState(false);
  const [detail, setDetail] = React.useState<CheckoutLink | null>(null);
  const offersState = usePageData<{
    offers: CheckoutOffer[];
    addons: CheckoutAddon[];
    onetimeAddons: CheckoutOneTimeAddon[];
    live: boolean | null;
  }>({
    cacheKey: `app/dashboard/checkout-links/page.tsx#1:${requestScope}`,
    deps: [isAgency],
    fetcher: async () => {
      if (!isAgency)
        return { offers: [], addons: [], onetimeAddons: [], live: null };
      const r = await checkoutApi.getOffers({
        headers: checkoutPinnedHeaders(),
      });
      return {
        offers: r.offers,
        addons: r.addons ?? [],
        onetimeAddons: r.onetime_addons ?? [],
        live: stripeModeIsLive(r),
      };
    },
  });
  const linksState = usePageData<CheckoutLink[]>({
    cacheKey: `app/dashboard/checkout-links/page.tsx#2:${requestScope}`,
    deps: [linksNonce, isAgency],
    isEmpty: (d) => d.length === 0,
    pollMs: 8000,
    fetcher: async () => {
      if (!isAgency) return [];
      const r = await checkoutApi.listLinks(undefined, {
        headers: checkoutPinnedHeaders(),
      });
      return r.links;
    },
  });
  const links = linksState.status === "success" ? linksState.data : [];
  const linksLoaded =
    linksState.status === "success" || linksState.status === "empty";
  const filtered = React.useMemo(() => {
    const byStatus =
      statusFilter === "all"
        ? links
        : links.filter((l) => l.status === statusFilter);
    const t = query.trim().toLowerCase();
    if (!t) return byStatus;
    return byStatus.filter(
      (l) =>
        (l.offer_name ?? l.offer_key ?? "").toLowerCase().includes(t) ||
        (l.contact_name ?? "").toLowerCase().includes(t) ||
        (l.client_ref ?? "").toLowerCase().includes(t) ||
        l.status.toLowerCase().includes(t),
    );
  }, [links, statusFilter, query]);
  const metrics = React.useMemo(
    () => ({
      issued: links.length,
      opened: links.filter((l) => l.status === "opened" || l.status === "paid")
        .length,
      paid: links.filter((l) => l.status === "paid").length,
    }),
    [links],
  );
  const voidSeq = React.useRef(0);
  const voidPending = React.useRef(new Set<string>());
  const voidDisposed = React.useRef(false);
  React.useEffect(() => {
    voidDisposed.current = false;
    return () => {
      voidDisposed.current = true;
      voidSeq.current += 1;
    };
  }, []);
  async function handleVoid(id: string) {
    if (voidPending.current.has(id)) return;
    voidPending.current.add(id);
    const seq = ++voidSeq.current;
    const targetId = id;
    const pinnedHeaders = checkoutPinnedHeaders();
    try {
      await checkoutApi.voidLink(id, { headers: pinnedHeaders });
      if (voidDisposed.current || seq !== voidSeq.current) return;
      toast.success("Link voided");
      setDetail((current) => (current?.id === targetId ? null : current));
      setLinksNonce((n) => n + 1);
    } catch {
      if (voidDisposed.current || seq !== voidSeq.current) return;
      toast.error("Couldn't void link");
    } finally {
      voidPending.current.delete(id);
    }
  }
  return (
    <>
      <PageHeader
        title="Checkout links"
        tabs={SALES_TABS}
        activeTab="Checkout links"
      />
      <div className="flex-1 overflow-y-auto p-3 sm:p-5">
        <div className="w-full space-y-6">
          {loading ? (
            <div className="h-24 animate-pulse rounded-xl bg-muted" />
          ) : !isAgency ? (
            <div className="flex flex-col items-center justify-center gap-2.5 rounded-xl border border-dashed border-border px-6 py-20 text-center">
              <AlertTriangle className="size-6 text-muted-foreground" />
              <p className="text-sm font-semibold text-foreground">
                Managing workspace required
              </p>
              <p className="max-w-sm text-sm text-muted-foreground">
                To generate checkout links, open the managing
                org to issue checkout links.
              </p>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-1">
                  <h2 className="text-lg font-semibold tracking-tight text-foreground">
                    Checkout links
                  </h2>
                  <p className="text-sm text-muted-foreground">
                    Single-use payment links. Pick the offer the client agreed
                    to, copy the link, and their account, charge and workspace
                    follow on completion.
                  </p>
                </div>
                <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:items-center">
                  <div className="relative w-full sm:w-[300px]">
                    <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                    <Input
                      aria-label="Search checkout links"
                      placeholder="Search links…"
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      className="h-11 bg-card pl-9"
                    />
                  </div>
                  <Button
                    onClick={() => setMintOpen(true)}
                    data-testid="new-checkout-link"
                    className="w-full sm:w-auto"
                  >
                    <Plus className="size-4" /> New checkout link
                  </Button>
                </div>
              </div>
              <dl
                aria-label="Checkout links in this view"
                className="grid grid-cols-2 overflow-hidden rounded-xl border border-border bg-card sm:grid-cols-3"
              >
                <div className="space-y-1 border-r border-border p-3 sm:p-4">
                  <dt className="text-xs text-muted-foreground">
                    Links issued
                  </dt>
                  <dd className="text-xl font-semibold tabular-nums">
                    {linksLoaded ? String(metrics.issued) : " - "}
                  </dd>
                </div>
                <div className="space-y-1 p-3 sm:border-r sm:border-border sm:p-4">
                  <dt className="text-xs text-muted-foreground">Opened</dt>
                  <dd className="text-xl font-semibold tabular-nums">
                    {linksLoaded ? String(metrics.opened) : " - "}
                  </dd>
                  <p className="text-xs text-muted-foreground">
                    Includes paid links
                  </p>
                </div>
                <div className="col-span-2 flex items-center justify-between gap-3 border-t border-border p-3 sm:col-span-1 sm:block sm:space-y-1 sm:border-t-0 sm:p-4">
                  <dt className="text-xs text-muted-foreground">Paid</dt>
                  <dd className="shrink-0 text-xl font-semibold tabular-nums">
                    {linksLoaded ? String(metrics.paid) : " - "}
                  </dd>
                </div>
              </dl>

              <PageToolbar
                left={
                  <div
                    className="w-full overflow-x-auto pb-1 sm:w-auto"
                    role="group"
                    aria-label="Filter links by status"
                  >
                    <SegmentedControl
                      options={STATUS_FILTERS}
                      value={statusFilter}
                      onValueChange={setStatusFilter}
                      aria-label="Filter links by status"
                    />
                  </div>
                }
                right={
                  <>
                    {offersState.status === "success" && (
                      <StripeModeBadge live={offersState.data.live} />
                    )}
                  </>
                }
              />

              <Card className="overflow-hidden">
                <div className="border-b border-border px-4 py-3">
                  <h3 className="text-[15px] font-semibold text-foreground">
                    Issued links
                  </h3>
                </div>
                <CardContent className="p-0">
                  <ContentState
                    state={linksState}
                    variant="table"
                    empty={{
                      title: "No links issued yet",
                      description: "Generate a single-use link to get paid.",
                    }}
                  >
                    {() =>
                      filtered.length === 0 ? (
                        <p className="py-8 text-center text-sm text-muted-foreground">
                          No {statusFilter === "all" ? "" : statusFilter} links
                        </p>
                      ) : (
                        <LinksBoard
                          links={filtered}
                          onVoid={handleVoid}
                          onRowClick={setDetail}
                        />
                      )
                    }
                  </ContentState>
                </CardContent>
              </Card>

              <SlideOverPanel
                open={mintOpen}
                onClose={() => setMintOpen(false)}
                title="New checkout link"
                subtitle="Pick the offer the client agreed to and how they're paying, then copy the link"
                width="lg"
              >
                <ContentState state={offersState} variant="card">
                  {({ offers, addons, onetimeAddons, live }) =>
                    offers.length === 0 ? (
                      <div className="flex flex-col items-center gap-2 py-10 text-center text-sm text-muted-foreground">
                        <StripeModeBadge live={live} />
                        <span>No catalog items are available.</span>
                      </div>
                    ) : (
                      <MintForm
                        offers={offers}
                        addons={addons}
                        onetimeAddons={onetimeAddons}
                        live={live}
                        onCreated={() => setLinksNonce((n) => n + 1)}
                      />
                    )
                  }
                </ContentState>
              </SlideOverPanel>

              <SlideOverPanel
                open={detail !== null}
                onClose={() => setDetail(null)}
                title="Checkout link"
                subtitle={
                  detail
                    ? (detail.offer_name ?? detail.offer_key ?? undefined)
                    : undefined
                }
                width="md"
              >
                {detail && <LinkDetail link={detail} onVoid={handleVoid} />}
              </SlideOverPanel>
            </>
          )}
        </div>
      </div>
    </>
  );
}
export default function CheckoutLinksPage() {
  return <CheckoutLinksPageInner />;
}
