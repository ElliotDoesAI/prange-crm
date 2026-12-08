"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  CalendarPlus,
  CalendarRange,
  MapPin,
  FileText,
} from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { EmptyState } from "@/components/ui/empty-state";
import { toast } from "@/components/ui/sonner";
import { apiFetch } from "@/lib/api";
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
import type { StaffMember } from "@/lib/inbox-views";
import {
  formatCents,
  humanizeStatus,
  JOB_STATUSES,
  JOB_TONE,
  JOB_VISIT_STATUSES,
  leanApi,
  leanApiMessage,
  RECUR_FREQS,
  VISIT_TONE,
  type ClientInvoice,
  type Job,
  type JobVisit,
  type JobVisitStatus,
  type LineItemInput,
  type Quote,
  type RecurFreq,
} from "@/lib/lean-fsm";
import { LineItemsEditor } from "@/components/lean/line-items-editor";
import { JobCostPanel } from "./job-cost-panel";

function fmtDateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function fmtDay(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

function fmtTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });
}

function durationMin(start: string, end: string): number {
  return Math.max(
    0,
    Math.round((new Date(end).getTime() - new Date(start).getTime()) / 60000),
  );
}

const UNASSIGNED_MEMBER = "__unassigned__";

function JobInvoiceDraft({ job, canEdit }: { job: Job; canEdit: boolean }) {

  const transport = useSalesTransport(`invoice:${job.id}`);
  const { lifetime } = transport;
  const generation = lifetime.current();
  const [open, setOpen] = useState(false);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [quoteState, setQuoteState] = useState<"idle" | "loading" | "ready" | "failed" | "mismatched">("idle");
  const [quoteError, setQuoteError] = useState<string | null>(null);
  const [lines, setLines] = useState<LineItemInput[]>([]);
  const [currency, setCurrency] = useState("USD");
  const [existing, setExisting] = useState<ClientInvoice[]>([]);
  const [existingState, setExistingState] = useState<"idle" | "loading" | "ready" | "failed">("idle");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createdId, setCreatedId] = useState<string | null>(null);

  const submitRef = useRef(createSubmitGuard());

  const load = useCallback(async () => {
    if (!lifetime.isCurrent(generation)) return;
    const myGen = generation;
    setQuoteState(job.quote_id ? "loading" : "ready");
    setExistingState("loading");
    setQuoteError(null);
    try {
      if (job.quote_id) {
        const q = await transport.read<Quote>(`/api/v1/quotes/${job.quote_id}`);
        if (!lifetime.isCurrent(myGen)) return;
        if (q.contact_id !== job.contact_id) {
          setQuote(null);
          setQuoteState("mismatched");
        } else {
          setQuote(q);
          setQuoteState("ready");
          setLines(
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
          setCurrency(q.currency ?? "USD");
        }
      } else {
        setQuote(null);
        setQuoteState("ready");
      }
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      setQuote(null);
      setQuoteState("failed");
      setQuoteError(leanApiMessage(err));
    }
    try {

      const { items } = await transport.read<{ items: ClientInvoice[] }>(
        `/api/v1/client-invoices?contact_id=${encodeURIComponent(job.contact_id)}`,
      );
      if (!lifetime.isCurrent(myGen)) return;
      setExisting(items.filter((i) => i.job_id === job.id));
      setExistingState("ready");
    } catch {
      if (!lifetime.isCurrent(myGen)) return;
      setExistingState("failed");
    }
  }, [job, transport, lifetime, generation]);

  const create = async () => {
    if (!canEdit) return;
    const g = submitRef.current;
    if (!g.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      g.end();
      return;
    }
    const myGen = generation;

    const bodyLines = lines.map((l) => ({ ...l }));
    const bodyCurrency = currency;
    setCreating(true);
    setCreateError(null);
    try {
      const inv = await transport.request<ClientInvoice>(`/api/v1/client-invoices`, {
        method: "POST",
        body: JSON.stringify({
          contact_id: job.contact_id,
          job_id: job.id,
          quote_id: quote?.id ?? null,
          line_items: bodyLines,
          currency: bodyCurrency,
        }),
      });
      if (!lifetime.isCurrent(myGen)) return;
      setCreatedId(inv.id);
      setExisting((prev) => [inv, ...prev]);

      toast.success(`Draft invoice #${inv.number} created - review before sending`);
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      const msg = leanApiMessage(err);
      setCreateError(msg);
      toast.error(msg);
    } finally {
      g.end();
      if (lifetime.isCurrent(myGen)) setCreating(false);
    }
  };

  const drafts = existing.filter((i) => i.status === "draft");

  return (
    <section aria-label="Invoice this job" className="border-t border-border pt-6">
      <div className="space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <h3 className="text-sm font-semibold text-foreground">Invoice this job</h3>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Explicit draft from this job - reviewable before anything is sent.
              Creating a draft never sends it.
            </p>
          </div>
          {canEdit && (
            <Button
              variant="outline"
              onClick={() => {
                const next = !open;
                setOpen(next);
                if (next && quoteState === "idle") void load();
              }}
            >
              <FileText className="size-4" /> {open ? "Hide invoice draft" : "Create invoice"}
            </Button>
          )}
        </div>
        <section aria-label="Linked records" className="space-y-2 border-t border-border pt-4">
          <p className="text-[13px] font-semibold text-foreground">
            Linked records
          </p>
          <div className="flex flex-wrap gap-x-4 gap-y-2 text-xs">
          <button
            type="button"
            onClick={() => router_push_contact(job.contact_id)}
            className="text-muted-foreground hover:text-foreground hover:underline"
            data-testid="job-contact-link"
          >
            View contact record
          </button>
          {job.quote_id && (
            <a
              href={`/dashboard/quotes?quote=${job.quote_id}`}
              className="text-primary hover:underline"
            >
              Open source quote
            </a>
          )}
          <a href="/dashboard/invoices" className="text-primary hover:underline">
            Open invoices
          </a>
          </div>
        </section>
        {existingState === "ready" && drafts.length > 0 && (
          <p className="rounded-md border border-border px-3 py-2 text-xs text-muted-foreground">
            {drafts.length} existing draft{drafts.length === 1 ? "" : "s"} for this job:
            {drafts.map((d) => (
              <a
                key={d.id}
                href={`/dashboard/invoices?invoice=${d.id}`}
                className="ml-2 text-primary hover:underline"
              >
                #{d.number}
              </a>
            ))} - review before creating another.
          </p>
        )}
        {existingState === "failed" && (
          <p role="alert" className="text-xs text-amber-600">
            Could not load existing invoices.{" "}
            <button type="button" onClick={() => void load()} className="underline">Retry</button>
          </p>
        )}
        {open && (
          <section aria-label="New draft invoice" className="space-y-4 border-t border-border pt-5">
            {quoteState === "loading" && (
              <div className="h-20 animate-pulse rounded-lg bg-muted" />
            )}
            {quoteState === "failed" && (
              <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                Linked quote failed to load ({quoteError ?? "unknown error"}) - draft refused.{" "}
                <button type="button" onClick={() => void load()} className="underline">Retry</button>
              </p>
            )}
            {quoteState === "mismatched" && (
              <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                Linked quote belongs to a different contact - draft refused to avoid cross-contact billing.
              </p>
            )}
            {quoteState === "ready" && (
              <div className="space-y-4">
                <div className="space-y-1">
                  <h4 className="text-[15px] font-semibold text-foreground">Review the draft lines</h4>
                {quote && (
                  <p className="text-xs text-muted-foreground">
                    Source: quote #{quote.number} ({formatCents(quote.total_cents)} {quote.currency}) -
                    lines copied for review; server totals stay authoritative.
                  </p>
                )}
                {!job.quote_id && (
                  <p className="text-xs text-muted-foreground">
                    No linked quote - build the draft from free-entry rows.
                  </p>
                )}
                </div>
                <LineItemsEditor items={lines} onChange={setLines} priceBook={[]} resetKey={job.id} />
                <div className="flex flex-wrap items-center gap-2">
                  <Label htmlFor="job-inv-currency" className="text-xs">Currency</Label>
                  <Input
                    id="job-inv-currency"
                    value={currency}
                    onChange={(e) => setCurrency(e.target.value.toUpperCase().slice(0, 3))}
                    className="h-11 w-28"
                    maxLength={3}
                  />
                </div>
                {createError && (
                  <p role="alert" className="text-xs text-destructive">
                    Draft failed - your lines are kept: {createError}
                  </p>
                )}
                {createdId && (
                  <p className="text-xs text-success">
                    Draft created -{" "}
                    <a href={`/dashboard/invoices?invoice=${createdId}`} className="underline">
                      Review draft
                    </a>
                  </p>
                )}
                <div className="flex gap-2 border-t border-border pt-4">
                  <Button disabled={creating || quoteState !== "ready"} onClick={() => void create()}>
                    {creating ? "Creating…" : "Create draft invoice"}
                  </Button>
                </div>
                <p className="text-xs text-muted-foreground">
                  Draft creation never sends. Sending happens explicitly from Invoices.
                </p>
              </div>
            )}
          </section>
        )}
      </div>
    </section>
  );
}

function router_push_contact(contactId: string) {
  window.location.assign(`/dashboard/contacts/${contactId}`);
}

export default function JobDetailPage() {
  const params = useParams<{ id: string }>();

  return (
    <SalesIdentityBoundary>
      <JobDetailView key={params.id} />
    </SalesIdentityBoundary>
  );
}

function JobDetailView() {
  const router = useRouter();
  const params = useParams<{ id: string }>();
  const id = params.id;

  const [reloadKey, setReloadKey] = useState(0);
  const [job, setJob] = useState<Job | null>(null);
  const [savingStatus, setSavingStatus] = useState(false);

  const [recurring, setRecurring] = useState(false);
  const [freq, setFreq] = useState<RecurFreq>("weekly");
  const [count, setCount] = useState("");
  const recurrenceDraftRef = useRef("");
  recurrenceDraftRef.current = JSON.stringify({ recurring, freq, count });
  const recurrenceBaselineRef = useRef<string | null>(null);

  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [start, setStart] = useState("");
  const [duration, setDuration] = useState("60");
  const [memberId, setMemberId] = useState("");
  const [scheduling, setScheduling] = useState(false);

  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [staffFailed, setStaffFailed] = useState(false);
  const salesScope = useSalesCacheScope();

  const { me: salesMe, loading: salesMeLoading, error: salesMeError, retry: salesMeRetry } = useSalesMe("job");

  const canEdit = salesCanEdit(salesMe);
  const canView = salesCanView(salesMe);

  const transport = useSalesTransport(`job:${id}`);
  const { lifetime } = transport;
  const generation = lifetime.current();
  const statusGuard = useRef(createSubmitGuard());

  const recurGuard = useRef(createSubmitGuard());
  const scheduleGuard = useRef(createSubmitGuard());
  const visitGuard = useRef(createSubmitGuard());

  const scheduleOpenRef = useRef(0);
  const scheduleFields = JSON.stringify({ s: start, d: duration, m: memberId });
  const scheduleFieldsRef = useRef(scheduleFields);
  scheduleFieldsRef.current = scheduleFields;
  const openSchedulePanel = () => {
    scheduleOpenRef.current += 1;
    scheduleGuard.current = createSubmitGuard();
    setScheduling(false);
    setScheduleOpen(true);
  };
  const closeSchedulePanel = () => {
    scheduleOpenRef.current += 1;
    setScheduleOpen(false);
  };

  const jobState = usePageData<Job>({ cacheKey: "app/dashboard/jobs/[id]/page.tsx#1",
    deps: [id, reloadKey, salesScope],

    fetcher: (signal) => transport.read<Job>(`/api/v1/jobs/${id}`, { signal }),
  });

  useEffect(() => {
    if (jobState.status === "success") {
      setJob(jobState.data);
      const rec = jobState.data.recurrence;
      const incoming = { recurring: Boolean(rec?.freq), freq: rec?.freq ?? "weekly", count: rec?.count ? String(rec.count) : "" };

      if (recurrenceBaselineRef.current === null || recurrenceDraftRef.current === recurrenceBaselineRef.current) {
        setRecurring(incoming.recurring);
        setFreq(incoming.freq);
        setCount(incoming.count);
      }
      recurrenceBaselineRef.current = JSON.stringify(incoming);
    }
  }, [jobState]);

  const visitsState = usePageData<JobVisit[]>({ cacheKey: "app/dashboard/jobs/[id]/page.tsx#2",
    deps: [id, reloadKey, salesScope],
    isEmpty: (d) => d.length === 0,

    fetcher: async (signal) => (await transport.read<{ items: JobVisit[] }>(`/api/v1/jobs/${id}/visits`, { signal })).items,
  });

  const loadStaff = useCallback(async () => {
    const myGen = lifetime.current();
    setStaffFailed(false);
    try {

      const s = await transport.read<StaffMember[]>(`/api/v1/staff`);

      if (!lifetime.isCurrent(myGen)) return;
      setStaff(Array.isArray(s) ? s : []);
    } catch {
      if (!lifetime.isCurrent(myGen)) return;
      setStaffFailed(true);
    }
  }, [transport, lifetime]);

  useEffect(() => {
    void loadStaff();
  }, [loadStaff, salesScope]);

  const memberName = (id: string | null): string => {
    if (!id) return "Unassigned";
    return staff.find((s) => s.user_id === id)?.email ?? `Member ${id.slice(0, 8)}`;
  };

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  const setStatus = async (status: string) => {
    if (!canEdit) return;
    if (!job) return;
    const g = statusGuard.current;
    if (!g.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      g.end();
      return;
    }
    const myGen = generation;
    const jobId = job.id;
    setSavingStatus(true);
    try {
      const updated = await transport.request<Job>(`/api/v1/jobs/${jobId}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      if (!lifetime.isCurrent(myGen)) return;
      setJob(updated);
      toast.success("Status updated");
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      toast.error(leanApiMessage(err));
    } finally {
      g.end();
      if (lifetime.isCurrent(myGen)) setSavingStatus(false);
    }
  };

  const openSchedule = async () => {
    if (!canEdit) return;
    if (!job) return;
    const g = recurGuard.current;
    if (!g.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      g.end();
      return;
    }
    const myGen = generation;

    const snapRecurring = recurring;
    const snapFreq = freq;
    const snapCount = count;
    try {
      const recurrence = snapRecurring
        ? { freq: snapFreq, ...(snapCount ? { count: parseInt(snapCount, 10) } : {}) }
        : null;

      const cur = job.recurrence ?? null;
      const changed =
        JSON.stringify(cur) !== JSON.stringify(recurrence);
      if (changed) {
        const updated = await transport.request<Job>(`/api/v1/jobs/${job.id}`, {
          method: "PATCH",
          body: JSON.stringify({ recurrence }),
        });
        if (!lifetime.isCurrent(myGen)) return;
        setJob(updated);
        recurrenceBaselineRef.current = JSON.stringify({ recurring: snapRecurring, freq: snapFreq, count: snapCount });
      }
      if (!lifetime.isCurrent(myGen)) return;
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      toast.error(leanApiMessage(err));
      return;
    } finally {
      g.end();
    }
    if (!lifetime.isCurrent(myGen)) return;
    openSchedulePanel();
  };

  const schedule = async () => {
    if (!canEdit) return;
    const g = scheduleGuard.current;
    if (!g.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      g.end();
      return;
    }
    if (!start) {
      if (!lifetime.isCurrent(generation)) { g.end(); return; }
      toast.error("Pick a start time");
      g.end();
      return;
    }
    const myGen = generation;
    const myOpen = scheduleOpenRef.current;

    const bodyStart = start;
    const bodyDuration = duration;
    const bodyMember = memberId.trim() || null;
    const snap = scheduleFieldsRef.current;
    setScheduling(true);
    try {
      const res = await transport.request<{ created: number; skipped_existing: number; skipped_conflict: number }>(`/api/v1/jobs/${id}/visits`, {
        method: "POST",
        body: JSON.stringify({
          start: new Date(bodyStart).toISOString(),
          duration_min: parseInt(bodyDuration, 10) || 60,
          assigned_member_user_id: bodyMember,
        }),
      });
      if (!lifetime.isCurrent(myGen) || scheduleOpenRef.current !== myOpen) return;
      const parts = [`${res.created} created`];
      if (res.skipped_existing) parts.push(`${res.skipped_existing} already existed`);
      if (res.skipped_conflict)
        parts.push(`${res.skipped_conflict} skipped (double-booked)`);
      toast.success(parts.join(" · "));

      const untouched = scheduleFieldsRef.current === snap;
      if (!untouched) return;
      closeSchedulePanel();
      reload();
    } catch (err) {
      if (!lifetime.isCurrent(myGen) || scheduleOpenRef.current !== myOpen) return;
      toast.error(leanApiMessage(err));
    } finally {
      g.end();
      if (lifetime.isCurrent(myGen) && scheduleOpenRef.current === myOpen) setScheduling(false);
    }
  };

  const updateVisitStatus = async (visit: JobVisit, status: JobVisitStatus) => {
    if (!canEdit) return;
    const g = visitGuard.current;
    if (!g.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      g.end();
      return;
    }
    const myGen = generation;
    const visitId = visit.id;
    try {
      await transport.request<JobVisit>(`/api/v1/jobs/${id}/visits/${visitId}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      if (!lifetime.isCurrent(myGen)) return;
      toast.success("Visit updated");
      reload();
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return;
      toast.error(leanApiMessage(err));
    } finally {
      g.end();
    }
  };

  if (salesMeError) {
    return (
      <>
        <PageHeader title="Job" />
        <div className="flex-1 overflow-y-auto p-3 sm:p-5">
          <ContentState state={{ status: "error", error: salesMeError, retry: salesMeRetry }}>{() => null}</ContentState>
        </div>
      </>
    );
  }
  if (salesMeLoading || !salesMe) {
    return (
      <>
        <PageHeader title="Job" />
        <div className="flex-1 overflow-y-auto p-3 sm:p-5">
          <div className="h-40 animate-pulse rounded-xl bg-muted" />
        </div>
      </>
    );
  }
  if (!canView) {
    return (
      <>
        <PageHeader title="Job" />
        <div className="flex-1 overflow-y-auto p-3 sm:p-5">
          <p className="text-sm text-muted-foreground">
            This job is not shared with your role. Ask an admin for access.
          </p>
        </div>
      </>
    );
  }
  if (jobState.status === "error") {
    return (
      <>
        <PageHeader title="Job" />
        <div className="flex-1 overflow-y-auto p-3 sm:p-5">
          <button
            type="button"
            onClick={() => router.push("/dashboard/jobs")}
            className="mb-4 flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="size-4" /> Jobs
          </button>
          <p className="text-sm text-destructive">{jobState.error}</p>
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Jobs" />
      <div className="flex-1 overflow-y-auto p-3 sm:p-5">
        <div className="w-full space-y-6">
        <button
          type="button"
          onClick={() => router.push("/dashboard/jobs")}
          className="mb-4 flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-4" /> Jobs
        </button>

        {job && (
          <div className="space-y-6">

            <section aria-label="Job details" className="space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-lg font-semibold tracking-tight text-foreground">
                      {job.title}
                    </h2>
                    <PillBadge tone={JOB_TONE[job.status]} size="sm">
                      {humanizeStatus(job.status)}
                    </PillBadge>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
                    {job.address && (
                      <span className="flex items-center gap-1">
                        <MapPin className="size-3.5" /> {job.address}
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => router.push(`/dashboard/contacts/${job.contact_id}`)}
                      className="text-muted-foreground hover:text-foreground hover:underline"
                    >
                      View contact
                    </button>
                    {job.quote_id && (
                      <a
                        href={`/dashboard/quotes?quote=${job.quote_id}`}
                        className="flex items-center gap-1 text-primary hover:underline"
                      >
                        <FileText className="size-3.5" /> Open source quote
                      </a>
                    )}
                  </div>
                  {job.notes && (
                    <p className="mt-2 max-w-2xl text-sm text-muted-foreground">
                      {job.notes}
                    </p>
                  )}
                </div>
                <div className="w-full space-y-1.5 border-t border-border pt-4 sm:w-52 sm:border-t-0 sm:pt-0">
                  <Label className="text-xs">Job status</Label>
                  <Select value={job.status} onValueChange={setStatus}>
                    <SelectTrigger disabled={savingStatus || !canEdit}>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {JOB_STATUSES.map((s) => (
                        <SelectItem key={s} value={s}>
                          {humanizeStatus(s)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <p className="text-xs text-muted-foreground">
                    Invoiced is a label only - it does not create a financial document. Use Create invoice below.
                  </p>
                </div>
              </div>
            </section>

            <section aria-label="Recurrence and visits" className="space-y-5 border-t border-border pt-6">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <CalendarRange className="size-4 text-muted-foreground" />
                  <h3 className="text-[15px] font-semibold text-foreground">Recurrence and visits</h3>
                </div>
                <p className="text-xs text-muted-foreground">
                  Repeat this job on a schedule, then place each visit on the crew calendar.
                </p>
              </div>
                <div className="border-t border-border pt-4">
                  <label className="flex cursor-pointer items-start gap-3">
                    <input
                      type="checkbox"
                      aria-label="Recurring job"
                      checked={recurring}
                      disabled={!canEdit}
                      onChange={(e) => setRecurring(e.target.checked)}
                      className="mt-0.5 size-4 rounded border-input accent-[var(--primary)]"
                    />
                    <span>
                      <span className="block text-sm font-medium text-foreground">Recurring job</span>
                      <span className="block text-xs text-muted-foreground">
                        Schedule a repeating series instead of a single visit.
                      </span>
                    </span>
                  </label>
                </div>
                {recurring && (
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label>Frequency</Label>
                      <div className="flex flex-wrap gap-1" role="group" aria-label="Visit frequency">
                        {RECUR_FREQS.map((f) => (
                          <button
                            key={f}
                            type="button"
                            disabled={!canEdit}
                            onClick={() => setFreq(f)}
                            aria-pressed={freq === f}
                            className={freq === f ? "min-h-[44px] shrink-0 rounded-[8px] border border-rule-strong bg-panel-3 px-3 py-2 text-sm font-medium text-foreground disabled:opacity-60" : "min-h-[44px] shrink-0 rounded-[8px] border border-transparent px-3 py-2 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-60"}
                          >
                            {humanizeStatus(f)}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="rec-count">Occurrences</Label>
                      <Input
                        id="rec-count"
                        type="number"
                        min={1}
                        value={count}
                        disabled={!canEdit}
                        onChange={(e) => setCount(e.target.value)}
                        placeholder="e.g. 12"
                      />
                      <p className="text-xs text-muted-foreground">
                        Leave blank for an ongoing 8-week horizon.
                      </p>
                    </div>
                  </div>
                )}
                {canEdit && (
                <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
                  <Button onClick={openSchedule}>
                    <CalendarPlus className="size-4" /> Schedule visits
                  </Button>
                  <p className="text-xs text-muted-foreground">
                    Saves the recurrence above, then opens visit scheduling.
                  </p>
                </div>
                )}
            </section>

            <section aria-label="Visits" className="border-t border-border pt-6">
              <div className="space-y-0.5 pb-4">
                <h3 className="text-[15px] font-semibold text-foreground">Visits</h3>
                <p className="text-xs text-muted-foreground">
                  Each visit is one crew stop. Status changes save immediately.
                </p>
              </div>
                <ContentState
                  state={visitsState}
                  variant="table"
                  empty={{
                    icon: <CalendarPlus className="size-5" />,
                    title: "No visits yet",
                    description: "Schedule visits to put this job on the dispatch board.",
                  }}
                >
                  {(visits) =>
                    visits.length === 0 ? (
                      <EmptyState
                        compact
                        icon={<CalendarPlus className="size-5" />}
                        title="No visits yet"
                      />
                    ) : (
                      <ul className="divide-y divide-border">
                        {visits.map((v) => (
                          <li
                            key={v.id}
                            className="flex min-h-[72px] items-center gap-4 px-5 py-3.5"
                          >
                            <div className="w-[92px] shrink-0">
                              <p className="text-sm font-bold tabular-nums text-foreground">
                                {fmtTime(v.start)}
                              </p>
                              <p className="text-xs text-muted-foreground">
                                {durationMin(v.start, v.end)} min
                              </p>
                            </div>
                            <div className="min-w-0 flex-1 space-y-0.5">
                              <p className="text-sm font-medium text-foreground">
                                {fmtDay(v.start)} · until {fmtTime(v.end)}
                              </p>
                              <p className="text-xs text-muted-foreground">
                                {memberName(v.assigned_member_user_id)}
                                {v.occurrence_key ? ` · ${v.occurrence_key}` : ""}
                              </p>
                            </div>
                            <div className="flex items-center gap-2">
                              <PillBadge tone={VISIT_TONE[v.status]} size="sm">
                                {humanizeStatus(v.status)}
                              </PillBadge>
                              <Select
                                value={v.status}
                                onValueChange={(s) =>
                                  updateVisitStatus(v, s as JobVisitStatus)
                                }
                              >
                                <SelectTrigger className="h-11 w-36" aria-label={`Visit status for ${fmtDateTime(v.start)}`} disabled={!canEdit}>
                                  <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                  {JOB_VISIT_STATUSES.map((s) => (
                                    <SelectItem key={s} value={s}>
                                      {humanizeStatus(s)}
                                    </SelectItem>
                                  ))}
                                </SelectContent>
                              </Select>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )
                  }
                </ContentState>
            </section>

            {staffFailed && (
              <p role="alert" className="rounded-xl border border-warning-border bg-warning-bg px-4 py-3 text-xs text-warning">
                Staff list failed to load - member names may show as ids.{" "}
                <button type="button" onClick={() => void loadStaff()} className="font-semibold underline">
                  Retry
                </button>
              </p>
            )}

            <JobInvoiceDraft job={job} canEdit={canEdit} />

            <JobCostPanel jobId={id} canEdit={canEdit} />
          </div>
        )}
        {!job && jobState.status === "loading" && (
          <div className="h-40 animate-pulse rounded-xl bg-muted" />
        )}
        </div>
      </div>

      <SlideOverPanel
        open={scheduleOpen}
        onClose={closeSchedulePanel}
        title="Schedule visits"
        subtitle={
          recurring
            ? `${humanizeStatus(freq)} visits${count ? ` × ${count}` : " (8-week horizon)"}`
            : "Single visit"
        }
        footer={
          <>
            <Button variant="outline" onClick={closeSchedulePanel}>
              Cancel
            </Button>
            <Button disabled={scheduling} onClick={schedule}>
              {scheduling ? "Scheduling…" : "Schedule"}
            </Button>
          </>
        }
      >
        <div className="space-y-6">
          <p className="rounded-lg border border-border p-3 text-xs text-muted-foreground">
            Visits are generated from this job&apos;s recurrence. Re-running only adds
            new occurrences; double-booked slots for the assigned member are skipped
            and reported.
          </p>
          <section className="space-y-4">
            <div className="space-y-1">
              <h4 className="text-sm font-semibold text-foreground">First visit</h4>
              <p className="text-xs text-muted-foreground">
                When the first visit starts and how long it runs.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="v-start">First visit start</Label>
                <Input
                  id="v-start"
                  type="datetime-local"
                  value={start}
                  onChange={(e) => setStart(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="v-duration">Duration (minutes)</Label>
                <Input
                  id="v-duration"
                  type="number"
                  min={1}
                  value={duration}
                  onChange={(e) => setDuration(e.target.value)}
                />
              </div>
            </div>
          </section>
          <section className="space-y-4 border-t border-border pt-5">
            <div className="space-y-1">
              <h4 className="text-sm font-semibold text-foreground">Crew</h4>
              <p className="text-xs text-muted-foreground">Who takes the visits.</p>
            </div>
          <div className="space-y-1.5">
            <Label htmlFor="v-member" className="flex items-center gap-1.5">
              Assigned member (optional)
            </Label>
            <Select
              value={memberId || UNASSIGNED_MEMBER}
              onValueChange={(v) =>
                setMemberId(v === UNASSIGNED_MEMBER ? "" : v)
              }
            >
              <SelectTrigger id="v-member">
                <SelectValue placeholder="Unassigned" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={UNASSIGNED_MEMBER}>Unassigned</SelectItem>
                {staff.map((s) => (
                  <SelectItem key={s.user_id} value={s.user_id}>
                    {s.email ?? s.user_id}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">
              Unassigned visits land in the dispatch board&apos;s Unassigned column.
            </p>
          </div>
          </section>
        </div>
      </SlideOverPanel>
    </>
  );
}
