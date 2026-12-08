"use client";

import * as React from "react";
import {
  CheckCircle2,
  Send,
  XCircle,
  Briefcase,
  ExternalLink,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import { SlideOverPanel, SlideOverField } from "@/components/ui/slide-over-panel";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { toast } from "@/components/ui/sonner";
import { ContactPicker } from "@/components/lean/contact-picker";
import { LineItemsEditor } from "@/components/lean/line-items-editor";
import { formatDate } from "@/lib/format";
import {
  formatCents,
  humanizeStatus,
  leanApiMessage,
  QUOTE_TONE,
  type ContactLite,
  type Job,
  type LineItemInput,
  type PriceBookItem,
  type Quote,
} from "@/lib/lean-fsm";
import {
  createSubmitGuard,
  useSalesTransport,
} from "@/lib/sales-state";

interface BuilderBaseline {
  contactId: string | null;
  title: string;
  validUntil: string;
  items: LineItemInput[];
}
function baselineOfQuote(q: Quote | null, preset: ContactLite | null | undefined): BuilderBaseline {
  if (q) {
    return {
      contactId: q.contact_id,
      title: q.title ?? "",
      validUntil: q.valid_until ?? "",
      items: q.line_items.map((li) => ({
        price_book_item_id: li.price_book_item_id,
        name: li.name,
        qty: li.qty,
        unit_price_cents: li.unit_price_cents,
        tax_rate_bp: li.tax_rate_bp,
        description: li.description,
        unit: li.unit,
      })),
    };
  }
  return { contactId: preset?.id ?? null, title: "", validUntil: "", items: [] };
}

function QuoteBuilderBody({
  open,
  quote,
  editorSession,
  priceBook,
  presetContact,
  canEdit,
  catalogFailed,
  onClose,
  onSaved,
  onConverted,
}: {
  open: boolean;
  quote: Quote | null;

  editorSession?: number;
  priceBook: PriceBookItem[];
  presetContact?: ContactLite | null;

  canEdit: boolean;

  catalogFailed?: boolean;
  onClose: () => void;
  onSaved: (q: Quote) => void;
  onConverted?: (job: Job) => void;
}) {
  const [contact, setContact] = React.useState<ContactLite | null>(null);
  const [title, setTitle] = React.useState("");
  const [validUntil, setValidUntil] = React.useState("");
  const [items, setItems] = React.useState<LineItemInput[]>([]);
  const [busy, setBusy] = React.useState(false);
  const [saveError, setSaveError] = React.useState<string | null>(null);
  const fieldsRef = React.useRef({ contact, title, validUntil, items });
  fieldsRef.current = { contact, title, validUntil, items };

  const [baseline, setBaseline] = React.useState<BuilderBaseline>(() =>
    baselineOfQuote(quote, presetContact),
  );
  const baselineRef = React.useRef(baseline);
  baselineRef.current = baseline;

  const guardRef = React.useRef(createSubmitGuard());

  const hasSession = editorSession !== undefined;
  const targetId = hasSession
    ? `quote-sess-${editorSession}`
    : open
      ? (quote?.id ?? "new")
      : "closed";
  const transport = useSalesTransport(targetId);
  const { lifetime } = transport;
  const generation = lifetime.current();
  const resetKey = hasSession
    ? `${open ? "open" : "closed"}:sess-${editorSession}`
    : `${open ? "open" : "closed"}:${quote?.id ?? "new"}`;

  const adoptedIdRef = React.useRef<string | null>(null);
  const initializedKeyRef = React.useRef<string | null>(null);

  const quoteRef = React.useRef(quote);
  quoteRef.current = quote;
  const presetRef = React.useRef(presetContact);
  presetRef.current = presetContact;

  React.useEffect(() => {
    if (!open) return;
    if (initializedKeyRef.current === resetKey) return;
    const q = quoteRef.current;
    if (q && adoptedIdRef.current === q.id) return;
    const base = baselineOfQuote(q, presetRef.current);
    baselineRef.current = base;
    setBaseline(base);
    if (q) {
      setContact(null);
      setTitle(q.title ?? "");
      setValidUntil(q.valid_until ?? "");
      setItems(
        q.line_items.map((li) => ({
          price_book_item_id: li.price_book_item_id,
          name: li.name,
          qty: li.qty,
          unit_price_cents: li.unit_price_cents,
          tax_rate_bp: li.tax_rate_bp,
          description: li.description,
          unit: li.unit,
        })),
      );
    } else {
      setContact(presetRef.current ?? null);
      setTitle("");
      setValidUntil("");
      setItems([]);
    }
    initializedKeyRef.current = resetKey;

  }, [resetKey]);

  const editable = canEdit && (quote === null || quote.status === "draft");

  const effectiveContactId = quote?.contact_id ?? contact?.id ?? null;
  const dirty =
    effectiveContactId !== baseline.contactId ||
    title !== baseline.title ||
    validUntil !== baseline.validUntil ||
    JSON.stringify(items) !== JSON.stringify(baseline.items);

  const discard = useDiscardGuard({
    isDirty: dirty && editable,
    onClose,
    description: "Your quote edits will be lost.",
  });

  const save = async () => {
    if (!guardRef.current.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      guardRef.current.end();
      return;
    }
    const myGen = generation;
    setBusy(true);
    setSaveError(null);

    const bodyItems = items.map((i) => ({ ...i }));
    const bodyTitle = title;
    const bodyValid = validUntil;
    const bodyContact = contact;
    try {
      let saved: Quote;
      if (quote) {
        saved = await transport.request<Quote>(`/api/v1/quotes/${quote.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            title: bodyTitle.trim() || null,
            valid_until: bodyValid || null,
            line_items: bodyItems,
          }),
        });
        if (!lifetime.isCurrent(myGen)) return;

        const reconciled: BuilderBaseline = {
          contactId: bodyContact?.id ?? quote.contact_id,
          title: bodyTitle,
          validUntil: bodyValid,
          items: bodyItems,
        };
        baselineRef.current = reconciled;
        setBaseline(reconciled);
        toast.success("Quote saved");
      } else {
        if (!bodyContact) {
          toast.error("Pick a contact first");
          return;
        }
        saved = await transport.request<Quote>(`/api/v1/quotes`, {
          method: "POST",
          body: JSON.stringify({
            contact_id: bodyContact.id,
            title: bodyTitle.trim() || null,
            valid_until: bodyValid || null,
            line_items: bodyItems,
          }),
        });
        if (!lifetime.isCurrent(myGen)) return;

        adoptedIdRef.current = saved.id;
        const current = fieldsRef.current;
        const untouched = current.contact === bodyContact && current.title === bodyTitle &&
          current.validUntil === bodyValid && current.items === items;
        const created: BuilderBaseline = untouched ? baselineOfQuote(saved, null) : {
          contactId: bodyContact.id,
          title: bodyTitle,
          validUntil: bodyValid,
          items: bodyItems,
        };

        if (untouched) {
          setTitle(created.title);
          setValidUntil(created.validUntil);
          setItems(created.items);
        }
        baselineRef.current = created;
        setBaseline(created);
        toast.success(`Quote #${saved.number} created`);
      }
      onSaved(saved);
    } catch (err) {

      if (!lifetime.isCurrent(myGen)) return;
      const msg = leanApiMessage(err);
      setSaveError(msg);
      toast.error(msg);
    } finally {
      guardRef.current.end();
      if (lifetime.isCurrent(myGen)) setBusy(false);
    }
  };

  const runAction = async (
    fn: () => Promise<Quote>,
    okMsg: string,
  ) => {

    if (dirty) {
      toast.error("Save changes first - this action applies to the saved quote, not unsaved edits");
      return;
    }
    if (!guardRef.current.tryBegin()) return;
    const myGen = generation;
    setBusy(true);
    try {
      const updated = await fn();
      if (!lifetime.isCurrent(myGen)) return;
      toast.success(okMsg);
      onSaved(updated);
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      const msg = leanApiMessage(err);
      setSaveError(msg);
      toast.error(msg);
    } finally {
      guardRef.current.end();
      if (lifetime.isCurrent(myGen)) setBusy(false);
    }
  };

  const convert = async () => {
    if (!quote) return;
    if (dirty) {
      toast.error("Save changes first - converting uses the saved quote, not unsaved edits");
      return;
    }
    if (!guardRef.current.tryBegin()) return;
    const myGen = generation;
    const quoteId = quote.id;
    const quoteTitle = quote.title;
    setBusy(true);
    try {
      const job = await transport.request<Job>(`/api/v1/quotes/${quoteId}/convert`, {
        method: "POST",
        body: JSON.stringify({ title: quoteTitle }),
      });
      if (!lifetime.isCurrent(myGen)) return;
      toast.success("Converted to job");
      onConverted?.(job);
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      const msg = leanApiMessage(err);
      setSaveError(msg);
      toast.error(msg);
    } finally {
      guardRef.current.end();
      if (lifetime.isCurrent(myGen)) setBusy(false);
    }
  };

  const sendCurrent = (id: string) =>
    transport.request<Quote>(`/api/v1/quotes/${id}/send`, { method: "POST" });
  const approveCurrent = (id: string) =>
    transport.request<Quote>(`/api/v1/quotes/${id}/approve`, { method: "POST" });
  const declineCurrent = (id: string) =>
    transport.request<Quote>(`/api/v1/quotes/${id}/decline`, { method: "POST" });
  const signingUrl =
    (quote?.meta?.docuseal_signing_url as string | undefined) ?? null;

  return (
    <SlideOverPanel
      open={open}
      onClose={discard.requestClose}
      width="lg"
      title={quote ? `Quote #${quote.number}` : "New quote"}
      subtitle={
        quote ? (
          <span className="flex items-center gap-2">
            <PillBadge tone={QUOTE_TONE[quote.status]} size="sm">
              {humanizeStatus(quote.status)}
            </PillBadge>
            {formatCents(quote.total_cents)}
          </span>
        ) : undefined
      }
      footer={
        editable ? (
          <>
            <Button variant="ghost" onClick={discard.requestClose}>
              Cancel
            </Button>
            <Button disabled={busy} onClick={save}>
              {busy ? "Saving…" : quote ? "Save changes" : "Create quote"}
            </Button>
          </>
        ) : (
          <Button variant="ghost" onClick={discard.requestClose}>
            Close
          </Button>
        )
      }
    >
      <div className="space-y-6">
        {saveError && (
          <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
            Save failed - your edits are kept: {saveError}
          </p>
        )}
        {quote && quote.status !== "draft" && (
          <p className="rounded-md border border-border px-3 py-2 text-sm text-muted-foreground">
            {quote.status === "sent"
              ? "Sent quotes are locked - decline and create a new one to change it."
              : "This quote is locked - create a new quote to change it."}
          </p>
        )}

        {quote ? (
          <section aria-label="Contact" className="space-y-2">
            <h3 className="text-[15px] font-semibold text-foreground">Contact</h3>
          <SlideOverField label="Contact">
            <a
              href={`/dashboard/contacts/${quote.contact_id}`}
              className="text-muted-foreground hover:text-foreground hover:underline"
            >
              View contact record
            </a>
          </SlideOverField>
          </section>
        ) : (
          <section aria-label="Contact" className="space-y-2">
            <h3 className="text-[15px] font-semibold text-foreground">Contact</h3>
            <p className="text-xs text-muted-foreground">
              Who this quote is for. Search by name, phone, or email.
            </p>
            <ContactPicker value={contact} onChange={setContact} read={transport.read} />
          </section>
        )}

        <section aria-label="Quote details" className="space-y-3 border-t border-border pt-5">
          <div className="space-y-1">
            <h3 className="text-[15px] font-semibold text-foreground">Quote details</h3>
            <p className="text-xs text-muted-foreground">
              Title and how long this price stays valid.
            </p>
          </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="q-title">Title</Label>
            <Input
              id="q-title"
              value={title}
              disabled={!editable}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Backyard hardscape"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="q-valid">Valid until</Label>
            <Input
              id="q-valid"
              type="date"
              value={validUntil}
              disabled={!editable}
              onChange={(e) => setValidUntil(e.target.value)}
            />
          </div>
        </div>
        </section>

        <section aria-label="Line items" className="space-y-2 border-t border-border pt-5">
          <h3 className="text-[15px] font-semibold text-foreground">Line items</h3>
          <p className="text-xs text-muted-foreground">
            Free-entry rows, or pull items from the price book. Totals are recomputed on save.
          </p>
          <LineItemsEditor
            items={items}
            onChange={setItems}
            priceBook={priceBook}
            resetKey={resetKey}
            catalogFailed={catalogFailed}
            disabled={!editable}
          />
        </section>

        {quote && canEdit && (
          <section aria-label="Quote actions" className="space-y-3 border-t border-border pt-5">
            <div className="space-y-1">
              <h3 className="text-[15px] font-semibold text-foreground">
                Actions
              </h3>
              <p className="text-xs text-muted-foreground">
                Send, approve, decline, or convert the saved quote. Saving comes first; nothing here sends silently.
              </p>
            </div>
            {quote && dirty && (
              <p role="note" className="rounded-md border border-warning-border bg-warning-bg px-3 py-2 text-xs text-warning">
                Unsaved edits - Save changes first. Send, Approve, Decline and Convert act on the saved quote, not on what is typed above.
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              {(quote.status === "draft" || quote.status === "sent") && (
                <Button
                  variant="secondary"
                  disabled={busy || dirty}
                  onClick={() => runAction(() => sendCurrent(quote.id), "Quote sent - provider acceptance is not delivery confirmation")}
                >
                  <Send className="size-3.5" /> {quote.status === "sent" ? "Resend" : "Send"}
                </Button>
              )}
              {(quote.status === "sent" || quote.status === "draft") && (
                <>
                  <Button
                    variant="secondary"
                    disabled={busy || dirty}
                    onClick={() =>
                      runAction(() => approveCurrent(quote.id), "Quote approved")
                    }
                  >
                    <CheckCircle2 className="size-3.5 text-success" /> Approve
                  </Button>
                  <Button
                    variant="secondary"
                    disabled={busy || dirty}
                    onClick={() =>
                      runAction(() => declineCurrent(quote.id), "Quote declined")
                    }
                  >
                    <XCircle className="size-3.5 text-destructive" /> Decline
                  </Button>
                </>
              )}
              {quote.status === "approved" && (
                <span className="inline-flex items-center gap-1.5">
                  <Button disabled={busy || dirty} onClick={convert}>
                    <Briefcase className="size-3.5" /> Convert to job
                  </Button>
                </span>
              )}
            </div>
            {signingUrl && (
              <a
                href={signingUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
              >
                <ExternalLink className="size-3" /> DocuSeal signing link
              </a>
            )}
            <div className="grid grid-cols-2 gap-x-4 text-xs text-muted-foreground">
              {quote.sent_at && <span>Sent {formatDate(quote.sent_at)}</span>}
              {quote.approved_at && <span>Approved {formatDate(quote.approved_at)}</span>}
              {quote.declined_at && <span>Declined {formatDate(quote.declined_at)}</span>}
            </div>
          </section>
        )}
      </div>
      <ConfirmDialog {...discard.dialogProps} />
    </SlideOverPanel>
  );
}

export function QuoteBuilder(props: {
  open: boolean;
  quote: Quote | null;
  editorSession?: number;
  priceBook: PriceBookItem[];
  presetContact?: ContactLite | null;
  canEdit: boolean;
  catalogFailed?: boolean;
  onClose: () => void;
  onSaved: (q: Quote) => void;
  onConverted?: (job: Job) => void;
}) {

  const key =
    props.editorSession !== undefined
      ? `${props.open ? "open" : "closed"}:sess-${props.editorSession}`
      : `${props.open ? "open" : "closed"}:${props.quote?.id ?? "new"}`;
  return <QuoteBuilderBody key={key} {...props} />;
}
