import { apiFetch, getActiveOrgId } from "@/lib/api";
export function checkoutPinnedHeaders(): Record<string, string> | undefined {
  const org = getActiveOrgId();
  return org ? { "X-Org-Id": org } : undefined;
}
export type BillingMode =
  | "monthly"
  | "every_four_weeks"
  | "quarterly"
  | "trial"
  | "ach"
  | "annual"
  | "partial"
  | "one_time";
export interface CheckoutOffer {
  id: string;
  key: string;
  name: string;
  summary: string | null;
  monthly_cents: number;
  currency: string;
  billing_modes: BillingMode[];
  default_billing_mode?: BillingMode | null;
  funnel_key: string | null;
  guarantee: string | null;
  value_stack: {
    label: string;
    detail: string;
  }[];
  active: boolean;
  pricing_summary?: string | null;
  pricing_display?: string;
  bank_discount_percent: number;
  annual_price_multiplier: number;
}
export interface CheckoutAddon {
  key: string;
  name: string;
  summary: string;
  monthly_cents: number;
  currency: string;
  allowed_modes: BillingMode[];
}
export interface CheckoutOneTimeAddon {
  key: string;
  name: string;
  summary: string;
  amount_cents: number;
  prepay_amount_cents: number;
  prepay_modes: BillingMode[];
  currency: string;
}
export interface CheckoutLink {
  id: string;
  token: string;
  url: string | null;
  offer_id: string;
  offer_name: string | null;
  offer_key: string | null;
  billing_mode: BillingMode;
  custom_amount_cents: number | null;
  addons: string[];
  onetime_addons: string[];
  status: "active" | "opened" | "paid" | "expired" | "void";
  client_ref: string | null;
  prefill_email: string | null;
  contact_id: string | null;
  contact_name: string | null;
  created_by: string | null;
  provisioned_org_id: string | null;
  expires_at: string | null;
  created_at: string | null;
}
export const BILLING_MODE_LABELS: Record<BillingMode, string> = {
  monthly: "Monthly",
  every_four_weeks: "Every four weeks",
  quarterly: "Quarterly prepayment",
  trial: "Trial",
  ach: "Bank transfer",
  annual: "Annual",
  partial: "Partial / down payment",
  one_time: "One time",
};
export const STATUS_TONE: Record<CheckoutLink["status"], string> = {
  active: "success",
  opened: "neutral",
  paid: "success",
  expired: "warning",
  void: "warning",
};
export interface CreateLinkBody {
  offer_id: string;
  billing_mode: BillingMode;
  custom_amount_cents?: number | null;
  addons?: string[] | null;
  onetime_addons?: string[] | null;
  client_ref?: string | null;
  prefill_email?: string | null;
  contact_id?: string | null;
  opportunity_id?: string | null;
  expires_in_days?: number | null;
}
export interface OffersEnvelope {
  offers: CheckoutOffer[];
  addons: CheckoutAddon[];
  onetime_addons: CheckoutOneTimeAddon[];
  mode?: "live" | "test";
  live?: boolean;
}
export function stripeModeIsLive(
  env: Pick<OffersEnvelope, "mode" | "live"> | null | undefined,
): boolean | null {
  return env?.live ?? (env?.mode ? env.mode === "live" : null);
}
export function onetimePriceCents(
  addon: Pick<
    CheckoutOneTimeAddon,
    "amount_cents" | "prepay_amount_cents" | "prepay_modes"
  >,
  mode: BillingMode,
): number {
  return addon.prepay_modes.includes(mode)
    ? addon.prepay_amount_cents
    : addon.amount_cents;
}
function roundCents(value: number): number {
  const lower = Math.floor(value);
  return value - lower === 0.5 && lower % 2 === 0 ? lower : Math.round(value);
}
export function chargePreviewCents(
  offer:
    | Pick<
        CheckoutOffer,
        "monthly_cents" | "bank_discount_percent" | "annual_price_multiplier"
      >
    | null
    | undefined,
  mode: BillingMode,
  addonCents: number,
  onetimeCents: number,
  customDollars: string,
): number {
  const baseCents = offer?.monthly_cents ?? 0;
  const coreDueCents =
    mode === "monthly"
      ? baseCents + addonCents
      : mode === "every_four_weeks"
        ? baseCents
        : mode === "quarterly"
          ? baseCents * 3 + addonCents
          : mode === "ach"
            ? roundCents(
                ((baseCents + addonCents) *
                  (100 - (offer?.bank_discount_percent ?? 0))) /
                  100,
              )
            : mode === "annual"
              ? baseCents * (offer?.annual_price_multiplier ?? 12)
              : mode === "partial"
                ? Math.round(Number(customDollars || 0) * 100)
                : mode === "trial"
                  ? 0
                  : baseCents;
  return coreDueCents + onetimeCents;
}
export type CheckoutRequestOpts = {
  signal?: AbortSignal;
  headers?: Record<string, string>;
};
export const checkoutApi = {
  getOffers: (opts?: CheckoutRequestOpts) =>
    apiFetch<OffersEnvelope>("/api/v1/checkout/offers", opts),
  listLinks: (status?: string, opts?: CheckoutRequestOpts) =>
    apiFetch<{
      links: CheckoutLink[];
    }>(
      `/api/v1/checkout/links${status ? `?status=${encodeURIComponent(status)}` : ""}`,
      opts,
    ),
  createLink: (body: CreateLinkBody, opts?: CheckoutRequestOpts) =>
    apiFetch<CheckoutLink>("/api/v1/checkout/links", {
      method: "POST",
      body: JSON.stringify(body),
      signal: opts?.signal,
      headers: { ...checkoutPinnedHeaders(), ...opts?.headers },
    }),
  voidLink: (id: string, opts?: CheckoutRequestOpts) =>
    apiFetch<CheckoutLink>(`/api/v1/checkout/links/${id}/void`, {
      method: "POST",
      signal: opts?.signal,
      headers: { ...checkoutPinnedHeaders(), ...opts?.headers },
    }),
};
