import { apiFetch, ApiError } from "@/lib/api";

export const PRICE_BOOK_KINDS = ["service", "material"] as const;
export type PriceBookKind = (typeof PRICE_BOOK_KINDS)[number];

export const QUOTE_STATUSES = [
  "draft",
  "sent",
  "approved",
  "declined",
  "converted",
] as const;
export type QuoteStatus = (typeof QUOTE_STATUSES)[number];

export const JOB_STATUSES = [
  "scheduled",
  "in_progress",
  "done",
  "cancelled",
  "invoiced",
] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];

export const JOB_VISIT_STATUSES = [
  "scheduled",
  "in_progress",
  "done",
  "cancelled",
] as const;
export type JobVisitStatus = (typeof JOB_VISIT_STATUSES)[number];

export const CLIENT_INVOICE_STATUSES = ["draft", "sent", "paid", "void"] as const;
export type ClientInvoiceStatus = (typeof CLIENT_INVOICE_STATUSES)[number];

export const RECUR_FREQS = ["weekly", "biweekly", "monthly"] as const;
export type RecurFreq = (typeof RECUR_FREQS)[number];

export interface PriceBookItem {
  id: string;
  name: string;
  description: string | null;
  kind: PriceBookKind;
  unit: string;
  unit_price_cents: number;
  currency: string;
  tax_rate_bp: number;
  active: boolean;
}

export interface LineItem {
  price_book_item_id?: string;
  name: string;
  qty: number;
  unit_price_cents: number;
  tax_rate_bp: number;
  description?: string;
  unit?: string;
  line_subtotal_cents?: number;
  line_tax_cents?: number;
}

export interface LineItemInput {
  price_book_item_id?: string | null;
  name: string;
  qty: number;
  unit_price_cents: number;
  tax_rate_bp: number;
  description?: string | null;
  unit?: string | null;
}

export interface Quote {
  id: string;
  contact_id: string;
  opportunity_id: string | null;
  number: number;
  title: string | null;
  status: QuoteStatus;
  line_items: LineItem[];
  subtotal_cents: number;
  tax_cents: number;
  total_cents: number;
  currency: string;
  valid_until: string | null;
  sent_at: string | null;
  approved_at: string | null;
  declined_at: string | null;
  docuseal_submission_id: number | null;
  docuseal_slug: string | null;
  meta: Record<string, unknown> | null;
}

export interface Job {
  id: string;
  contact_id: string;
  quote_id: string | null;
  title: string;
  status: JobStatus;
  address: string | null;
  notes: string | null;
  recurrence: { freq?: RecurFreq; count?: number } | null;
}

export interface JobVisit {
  id: string;
  job_id: string;
  assigned_member_user_id: string | null;
  booking_id: string | null;
  title: string | null;
  status: JobVisitStatus;
  start: string;
  end: string;
  timezone: string;
  occurrence_key: string | null;
  notes: string | null;
}

export interface DispatchVisit {
  id: string;
  job_id: string;
  title: string | null;
  status: JobVisitStatus;
  start: string;
  end: string;
  timezone: string;

  seq: number;

  lat: number | null;
  lng: number | null;

  leg_km: number | null;
}

export interface DispatchMember {
  member_user_id: string | null;
  visits: DispatchVisit[];

  route_distance_km: number | null;

  naive_distance_km: number | null;

  optimized: boolean;
}

export interface DispatchFeed {
  date: string;
  members: DispatchMember[];

  geocoded?: number;
  stops_missing_coords?: number;
}

export interface MaterializeResult {
  created: number;
  skipped_existing: number;
  skipped_conflict: number;
  visit_ids: string[];
}

export interface ClientInvoice {
  id: string;
  contact_id: string;
  job_id: string | null;
  quote_id: string | null;
  number: number;
  status: ClientInvoiceStatus;
  line_items: LineItem[];
  subtotal_cents: number;
  tax_cents: number;
  total_cents: number;
  currency: string;
  application_fee_cents: number | null;
  stripe_invoice_id: string | null;
  hosted_invoice_url: string | null;
  connected_account_id: string | null;
  sent_at: string | null;
  paid_at: string | null;
}

export interface ConnectOnboardResult {
  account_id: string;
  onboarding_url: string | null;
}

export const PO_STATUSES = ["ordered", "received", "void"] as const;
export type PurchaseOrderStatus = (typeof PO_STATUSES)[number];

export interface JobLaborEntry {
  id: string;
  job_id: string;
  worker_user_id: string | null;
  minutes: number;
  rate_cents: number;
  total_cents: number;
  supersedes_id: string | null;
  created_at: string;
}

export interface JobMaterialEntry {
  id: string;
  job_id: string;
  price_book_item_id: string | null;
  description: string;
  qty: number;
  unit_cost_cents: number;
  total_cents: number;
  supersedes_id: string | null;
  created_at: string;
}

export interface JobPurchaseOrder {
  id: string;
  job_id: string;
  vendor: string;
  amount_cents: number;
  status: PurchaseOrderStatus;
  received_at: string | null;
  supersedes_id: string | null;
  created_at: string;
}

export interface JobCostSummary {
  labor: JobLaborEntry[];
  materials: JobMaterialEntry[];
  purchase_orders: JobPurchaseOrder[];
  cost_cents: number;
}

export interface JobMargin {
  revenue_cents: number;
  cost_cents: number;
  margin_cents: number;
  margin_bp: number | null;
  margin?: number | null;
}

function lineSubtotal(item: { qty: number; unit_price_cents: number }): number {
  return Math.max(item.qty, 0) * Math.max(item.unit_price_cents, 0);
}

function lineTax(item: {
  qty: number;
  unit_price_cents: number;
  tax_rate_bp: number;
}): number {
  const bp = Math.max(item.tax_rate_bp, 0);
  if (bp <= 0) return 0;

  return Math.round((lineSubtotal(item) * bp) / 10000);
}

export function previewTotals(
  items: { qty: number; unit_price_cents: number; tax_rate_bp: number }[],
): { subtotal_cents: number; tax_cents: number; total_cents: number } {
  let subtotal = 0;
  let tax = 0;
  for (const item of items) {
    subtotal += lineSubtotal(item);
    tax += lineTax(item);
  }
  return { subtotal_cents: subtotal, tax_cents: tax, total_cents: subtotal + tax };
}

export function formatCents(cents: number | null | undefined): string {
  if (cents === null || cents === undefined || Number.isNaN(cents)) return " - ";
  return (cents / 100).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function dollarsToCents(value: string): number {
  const n = Number.parseFloat(value);
  if (Number.isNaN(n)) return 0;
  return Math.round(n * 100);
}

export function centsToDollars(cents: number): string {
  return (cents / 100).toFixed(2);
}

export function bpToPercent(bp: number): string {
  return (bp / 100).toString();
}

export function percentToBp(value: string): number {
  const n = Number.parseFloat(value);
  if (Number.isNaN(n)) return 0;
  return Math.round(n * 100);
}

export type PillTone =
  | "neutral"
  | "primary"
  | "success"
  | "warning"
  | "danger"
  | "violet"
  | "outline";

export const QUOTE_TONE: Record<QuoteStatus, PillTone> = {
  draft: "neutral",
  sent: "neutral",
  approved: "success",
  declined: "warning",
  converted: "neutral",
};

export const JOB_TONE: Record<JobStatus, PillTone> = {
  scheduled: "neutral",
  in_progress: "neutral",
  done: "success",
  cancelled: "warning",
  invoiced: "neutral",
};

export const VISIT_TONE: Record<JobVisitStatus, PillTone> = {
  scheduled: "neutral",
  in_progress: "neutral",
  done: "success",
  cancelled: "warning",
};

export const INVOICE_TONE: Record<ClientInvoiceStatus, PillTone> = {
  draft: "neutral",
  sent: "neutral",
  paid: "success",
  void: "warning",
};

export function humanizeStatus(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");
}

export function leanApiMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String((parsed as { detail: unknown }).detail);
      }
    } catch {

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

function qs(params: Record<string, string | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") sp.set(k, v);
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const leanApi = {

  listPriceBook: (active?: boolean, signal?: AbortSignal) =>
    apiFetch<{ items: PriceBookItem[] }>(
      `/api/v1/price-book${qs({ active: active === undefined ? undefined : String(active) })}`,
      { signal },
    ),
  createPriceBookItem: (body: Partial<PriceBookItem>) =>
    apiFetch<PriceBookItem>("/api/v1/price-book", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updatePriceBookItem: (id: string, body: Partial<PriceBookItem>) =>
    apiFetch<PriceBookItem>(`/api/v1/price-book/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deletePriceBookItem: (id: string) =>
    apiFetch<void>(`/api/v1/price-book/${id}`, { method: "DELETE" }),

  listQuotes: (
    opts: { status?: string; contact_id?: string } = {},
    signal?: AbortSignal,
  ) =>
    apiFetch<{ items: Quote[] }>(
      `/api/v1/quotes${qs({ status: opts.status, contact_id: opts.contact_id })}`,
      { signal },
    ),
  getQuote: (id: string, signal?: AbortSignal) =>
    apiFetch<Quote>(`/api/v1/quotes/${id}`, { signal }),
  createQuote: (body: {
    contact_id: string;
    opportunity_id?: string | null;
    title?: string | null;
    line_items: LineItemInput[];
    valid_until?: string | null;
    currency?: string;
  }) =>
    apiFetch<Quote>("/api/v1/quotes", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateQuote: (
    id: string,
    body: {
      title?: string | null;
      line_items?: LineItemInput[];
      valid_until?: string | null;
    },
  ) =>
    apiFetch<Quote>(`/api/v1/quotes/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  sendQuote: (id: string) =>
    apiFetch<Quote>(`/api/v1/quotes/${id}/send`, { method: "POST" }),
  approveQuote: (id: string) =>
    apiFetch<Quote>(`/api/v1/quotes/${id}/approve`, { method: "POST" }),
  declineQuote: (id: string) =>
    apiFetch<Quote>(`/api/v1/quotes/${id}/decline`, { method: "POST" }),
  convertQuote: (
    id: string,
    body: { title?: string | null; address?: string | null; notes?: string | null } = {},
  ) =>
    apiFetch<Job>(`/api/v1/quotes/${id}/convert`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listJobs: (
    opts: { status?: string; contact_id?: string } = {},
    signal?: AbortSignal,
  ) =>
    apiFetch<{ items: Job[] }>(
      `/api/v1/jobs${qs({ status: opts.status, contact_id: opts.contact_id })}`,
      { signal },
    ),
  getJob: (id: string, signal?: AbortSignal) =>
    apiFetch<Job>(`/api/v1/jobs/${id}`, { signal }),
  createJob: (body: {
    contact_id: string;
    quote_id?: string | null;
    title: string;
    address?: string | null;
    notes?: string | null;
    recurrence?: { freq?: RecurFreq; count?: number } | null;
  }) =>
    apiFetch<Job>("/api/v1/jobs", { method: "POST", body: JSON.stringify(body) }),
  updateJob: (
    id: string,
    body: {
      title?: string;
      status?: JobStatus;
      address?: string | null;
      notes?: string | null;
      recurrence?: { freq?: RecurFreq; count?: number } | null;
    },
  ) =>
    apiFetch<Job>(`/api/v1/jobs/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  listVisits: (jobId: string, signal?: AbortSignal) =>
    apiFetch<{ items: JobVisit[] }>(`/api/v1/jobs/${jobId}/visits`, { signal }),
  scheduleVisits: (
    jobId: string,
    body: {
      start: string;
      duration_min?: number;
      assigned_member_user_id?: string | null;
      timezone?: string;
      horizon_days?: number;
    },
  ) =>
    apiFetch<MaterializeResult>(`/api/v1/jobs/${jobId}/visits`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateVisit: (
    jobId: string,
    visitId: string,
    body: {
      status?: JobVisitStatus;
      notes?: string | null;
      assigned_member_user_id?: string | null;
    },
  ) =>
    apiFetch<JobVisit>(`/api/v1/jobs/${jobId}/visits/${visitId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  dispatch: (date: string, signal?: AbortSignal) =>
    apiFetch<DispatchFeed>(`/api/v1/jobs/dispatch${qs({ date })}`, { signal }),
  optimizeDispatch: (date: string, signal?: AbortSignal) =>
    apiFetch<DispatchFeed>(`/api/v1/jobs/dispatch/optimize${qs({ date })}`, {
      method: "POST",
      signal,
    }),

  listInvoices: (
    opts: { status?: string; contact_id?: string } = {},
    signal?: AbortSignal,
  ) =>
    apiFetch<{ items: ClientInvoice[] }>(
      `/api/v1/client-invoices${qs({ status: opts.status, contact_id: opts.contact_id })}`,
      { signal },
    ),
  createInvoice: (body: {
    contact_id: string;
    job_id?: string | null;
    quote_id?: string | null;
    line_items: LineItemInput[];
    currency?: string;
    application_fee_cents?: number | null;
  }) =>
    apiFetch<ClientInvoice>("/api/v1/client-invoices", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  sendInvoice: (id: string) =>
    apiFetch<ClientInvoice>(`/api/v1/client-invoices/${id}/send`, {
      method: "POST",
    }),
  voidInvoice: (id: string) =>
    apiFetch<ClientInvoice>(`/api/v1/client-invoices/${id}/void`, {
      method: "POST",
    }),

  deleteInvoice: (id: string) =>
    apiFetch<{ deleted: boolean; id: string }>(`/api/v1/client-invoices/${id}`, {
      method: "DELETE",
    }),

  connectOnboard: (body: { return_url?: string; refresh_url?: string } = {}) =>
    apiFetch<ConnectOnboardResult>("/api/v1/connect/onboard", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listJobCosts: (jobId: string, signal?: AbortSignal) =>
    apiFetch<JobCostSummary>(`/api/v1/jobs/${jobId}/costs`, { signal }),
  getJobMargin: (jobId: string, signal?: AbortSignal) =>
    apiFetch<JobMargin>(`/api/v1/jobs/${jobId}/margin`, { signal }),
  addJobLabor: (
    jobId: string,
    body: {
      minutes: number;
      rate_cents: number;
      worker_user_id?: string | null;
      supersedes_id?: string | null;
    },
  ) =>
    apiFetch<JobLaborEntry>(`/api/v1/jobs/${jobId}/costs/labor`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  addJobMaterial: (
    jobId: string,
    body: {
      description: string;
      qty: number;
      unit_cost_cents: number;
      price_book_item_id?: string | null;
      supersedes_id?: string | null;
    },
  ) =>
    apiFetch<JobMaterialEntry>(`/api/v1/jobs/${jobId}/costs/materials`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  addJobPurchaseOrder: (
    jobId: string,
    body: { vendor: string; amount_cents: number },
  ) =>
    apiFetch<JobPurchaseOrder>(`/api/v1/jobs/${jobId}/costs/purchase-orders`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  receiveJobPurchaseOrder: (jobId: string, poId: string) =>
    apiFetch<JobPurchaseOrder>(
      `/api/v1/jobs/${jobId}/costs/purchase-orders/${poId}/receive`,
      { method: "POST" },
    ),
  voidJobPurchaseOrder: (jobId: string, poId: string) =>
    apiFetch<JobPurchaseOrder>(
      `/api/v1/jobs/${jobId}/costs/purchase-orders/${poId}/void`,
      { method: "POST" },
    ),
};

export interface ContactLite {
  id: string;
  full_name: string | null;
  first_name: string | null;
  last_name: string | null;
  phone: string | null;
  email: string | null;
  company: string | null;
}

export function contactName(c: ContactLite): string {
  return (
    c.full_name?.trim() ||
    [c.first_name, c.last_name].filter(Boolean).join(" ").trim() ||
    c.phone ||
    c.email ||
    "Unnamed contact"
  );
}

export interface RebillingPolicy {
  enabled: boolean;
  mode: string;
  percent_bps: number;
  flat_cents: number;
  min_cents: number;
  max_cents: number | null;
}

export interface RebillingPolicyResponse extends RebillingPolicy {
  stored: boolean;
}

export async function fetchRebillingPolicy(
  orgId: string,
  init?: RequestInit,
): Promise<RebillingPolicyResponse> {
  return apiFetch<RebillingPolicyResponse>(`/api/v1/orgs/${orgId}/rebilling`, init);
}

export async function putRebillingPolicy(
  orgId: string,
  policy: RebillingPolicy,
  init?: RequestInit,
): Promise<RebillingPolicyResponse> {
  return apiFetch<RebillingPolicyResponse>(`/api/v1/orgs/${orgId}/rebilling`, {
    ...init,
    method: "PUT",
    body: JSON.stringify(policy),
  });
}

export function previewRebillingFeeCents(
  policy: RebillingPolicy,
  totalCents: number
): number {
  if (!policy.enabled || totalCents <= 0) return 0;
  let fee =
    policy.mode === "flat"
      ? policy.flat_cents
      : Math.floor((totalCents * policy.percent_bps + 5000) / 10000);
  if (policy.min_cents) fee = Math.max(fee, policy.min_cents);
  if (policy.max_cents !== null && policy.max_cents !== undefined) {
    fee = Math.min(fee, policy.max_cents);
  }
  return Math.max(0, Math.min(fee, totalCents));
}
