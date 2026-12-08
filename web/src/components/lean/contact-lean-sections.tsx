"use client";

import * as React from "react";
import Link from "next/link";
import { FileText, Briefcase, Receipt, ChevronRight } from "lucide-react";

import { PillBadge } from "@/components/ui/pill-badge";
import {
  formatCents,
  humanizeStatus,
  INVOICE_TONE,
  JOB_TONE,
  leanApi,
  QUOTE_TONE,
  type ClientInvoice,
  type Job,
  type Quote,
} from "@/lib/lean-fsm";

export function ContactLeanSections({
  contactId,
  read,
}: {
  contactId: string;
  read?: <T>(path: string, init?: RequestInit) => Promise<T>;
}) {
  const [quotes, setQuotes] = React.useState<Quote[] | null>(null);
  const [jobs, setJobs] = React.useState<Job[] | null>(null);
  const [invoices, setInvoices] = React.useState<ClientInvoice[] | null>(null);
  const [failed, setFailed] = React.useState({ quotes: false, jobs: false, invoices: false });
  const [retryKey, setRetryKey] = React.useState(0);
  const readRef = React.useRef(read);
  readRef.current = read;

  React.useEffect(() => {
    let cancelled = false;
    setQuotes(null);
    setJobs(null);
    setInvoices(null);
    setFailed({ quotes: false, jobs: false, invoices: false });
    const scoped = readRef.current;
    const enc = encodeURIComponent(contactId);
    const get = <T,>(kind: "quotes" | "jobs" | "invoices"): Promise<T> => {
      if (scoped) {
        const path =
          kind === "quotes"
            ? `/api/v1/quotes?contact_id=${enc}`
            : kind === "jobs"
              ? `/api/v1/jobs?contact_id=${enc}`
              : `/api/v1/client-invoices?contact_id=${enc}`;
        return scoped<T>(path);
      }
      if (kind === "quotes") return leanApi.listQuotes({ contact_id: contactId }) as unknown as Promise<T>;
      if (kind === "jobs") return leanApi.listJobs({ contact_id: contactId }) as unknown as Promise<T>;
      return leanApi.listInvoices({ contact_id: contactId }) as unknown as Promise<T>;
    };
    void (async () => {
      try {
        const { items } = await get<{ items: Quote[] }>("quotes");
        if (!cancelled) setQuotes(items);
      } catch {
        if (!cancelled) {
          setQuotes([]);
          setFailed((f) => ({ ...f, quotes: true }));
        }
      }
    })();
    void (async () => {
      try {
        const { items } = await get<{ items: Job[] }>("jobs");
        if (!cancelled) setJobs(items);
      } catch {
        if (!cancelled) {
          setJobs([]);
          setFailed((f) => ({ ...f, jobs: true }));
        }
      }
    })();
    void (async () => {
      try {
        const { items } = await get<{ items: ClientInvoice[] }>("invoices");
        if (!cancelled) setInvoices(items);
      } catch {
        if (!cancelled) {
          setInvoices([]);
          setFailed((f) => ({ ...f, invoices: true }));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [contactId, retryKey]);

  const retry = () => setRetryKey((k) => k + 1);

  const pending = quotes === null && jobs === null && invoices === null;
  if (pending) return null;
  const empty =
    (quotes?.length ?? 0) === 0 &&
    (jobs?.length ?? 0) === 0 &&
    (invoices?.length ?? 0) === 0 &&
    !failed.quotes && !failed.jobs && !failed.invoices;
  if (empty) return null;

  return (
    <div className="space-y-3 border-t border-border p-4">
      {failed.quotes ? (
        <p role="alert" className="flex items-center justify-between gap-2 text-xs text-destructive">
          Quotes failed to load.
          <button type="button" onClick={retry} className="font-semibold underline">Retry</button>
        </p>
      ) : ((quotes?.length ?? 0) > 0 && (
        <Section
          icon={<FileText className="size-3.5" />}
          title="Quotes"
          href="/dashboard/quotes"
          count={quotes!.length}
        >
          {quotes!.slice(0, 3).map((q) => (
            <Row
              key={q.id}
              label={`#${q.number} ${q.title || "Quote"}`}
              right={formatCents(q.total_cents)}
              badge={
                <PillBadge tone={QUOTE_TONE[q.status]} size="sm">
                  {humanizeStatus(q.status)}
                </PillBadge>
              }
            />
          ))}
        </Section>
      ))}
      {failed.jobs ? (
        <p role="alert" className="flex items-center justify-between gap-2 text-xs text-destructive">
          Jobs failed to load.
          <button type="button" onClick={retry} className="font-semibold underline">Retry</button>
        </p>
      ) : ((jobs?.length ?? 0) > 0 && (
        <Section
          icon={<Briefcase className="size-3.5" />}
          title="Jobs"
          href="/dashboard/jobs"
          count={jobs!.length}
        >
          {jobs!.slice(0, 3).map((j) => (
            <Link
              key={j.id}
              href={`/dashboard/jobs/${j.id}`}
              className="flex items-center justify-between gap-2 rounded-md px-1 py-1 hover:bg-muted"
            >
              <span className="min-w-0 flex-1 truncate text-xs text-foreground">
                {j.title}
              </span>
              <PillBadge tone={JOB_TONE[j.status]} size="sm">
                {humanizeStatus(j.status)}
              </PillBadge>
            </Link>
          ))}
        </Section>
      ))}
      {failed.invoices ? (
        <p role="alert" className="flex items-center justify-between gap-2 text-xs text-destructive">
          Invoices failed to load.
          <button type="button" onClick={retry} className="font-semibold underline">Retry</button>
        </p>
      ) : ((invoices?.length ?? 0) > 0 && (
        <Section
          icon={<Receipt className="size-3.5" />}
          title="Invoices"
          href="/dashboard/invoices"
          count={invoices!.length}
        >
          {invoices!.slice(0, 3).map((inv) => (
            <Row
              key={inv.id}
              label={`#${inv.number}`}
              right={formatCents(inv.total_cents)}
              badge={
                <PillBadge tone={INVOICE_TONE[inv.status]} size="sm">
                  {humanizeStatus(inv.status)}
                </PillBadge>
              }
            />
          ))}
        </Section>
      ))}
    </div>
  );
}

function Section({
  icon,
  title,
  href,
  count,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  href: string;
  count: number;
  children: React.ReactNode;
}) {
  return (
    <div>
      <Link
        href={href}
        className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-foreground hover:text-primary"
      >
        <span className="text-muted-foreground">{icon}</span>
        {title} ({count})
        <ChevronRight className="ml-auto size-3.5 text-muted-foreground" />
      </Link>
      <div className="space-y-0.5">{children}</div>
    </div>
  );
}

function Row({
  label,
  right,
  badge,
}: {
  label: string;
  right: string;
  badge: React.ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-2 px-1 py-1">
      <span className="min-w-0 flex-1 truncate text-xs text-foreground">{label}</span>
      {badge}
      <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{right}</span>
    </div>
  );
}
