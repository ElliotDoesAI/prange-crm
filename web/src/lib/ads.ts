import { apiFetch, ApiError } from "@/lib/api";
export const AD_PROVIDERS = ["meta", "google"] as const;
export type AdProvider = (typeof AD_PROVIDERS)[number];
export const AD_LAUNCH_STATUSES = [
  "draft",
  "launching",
  "paused_live",
  "active",
  "failed",
] as const;
export type AdLaunchStatus = (typeof AD_LAUNCH_STATUSES)[number];
export const SOCIAL_POST_STATUSES = [
  "draft",
  "scheduled",
  "posted",
  "failed",
] as const;
export type SocialPostStatus = (typeof SOCIAL_POST_STATUSES)[number];
export interface AdConnection {
  id: string;
  provider: AdProvider;
  name: string | null;
  ad_account_id: string | null;
  page_id: string | null;
  pixel_id: string | null;
  instagram_id: string | null;
  customer_id: string | null;
  has_token: boolean;
  has_conversions_key?: boolean;
  status: string;
  config: Record<string, unknown> | null;
  created_at: string | null;
}
export interface AdTemplate {
  id: string;
  org_id: string | null;
  shared: boolean;
  name: string;
  vertical: string | null;
  provider: AdProvider;
  description: string | null;
  structure: Record<string, unknown>;
  active: boolean;
  is_seed: boolean;
}
export interface AdLaunch {
  id: string;
  connection_id: string | null;
  template_id: string | null;
  provider: AdProvider;
  name: string | null;
  status: AdLaunchStatus;
  budget_cents: number;
  answers: Record<string, unknown>;
  external_ids: Record<string, unknown>;
  error: string | null;
  created_at: string | null;
}
export interface SocialChannel {
  platform: string;
  integration_id?: string;
}
export interface SocialPost {
  id: string;
  title: string | null;
  body: string;
  channels: SocialChannel[];
  media_urls: string[] | null;
  scheduled_at: string | null;
  status: SocialPostStatus;
  provider_refs: Record<string, unknown> | null;
  error: string | null;
  created_at: string | null;
}
export interface SocialAccount {
  id: string;
  integration_id: string;
  platform: string;
  name: string | null;
  avatar_url: string | null;
  active: boolean;
}
export interface SocialAccountsResponse {
  accounts: SocialAccount[];
  configured: boolean;
  connect_url: string | null;
}
export function formatCents(cents: number | null | undefined): string {
  if (cents === null || cents === undefined || Number.isNaN(cents))
    return " - ";
  return (cents / 100).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: cents % 100 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  });
}
export function dollarsToCents(value: string | number): number {
  const n = typeof value === "number" ? value : Number.parseFloat(value);
  if (Number.isNaN(n)) return 0;
  return Math.round(n * 100);
}
export function centsToDollars(cents: number): number {
  return Math.round(cents) / 100;
}
export type PillTone =
  | "neutral"
  | "primary"
  | "success"
  | "warning"
  | "danger"
  | "violet"
  | "outline";
export const LAUNCH_TONE: Record<AdLaunchStatus, PillTone> = {
  draft: "neutral",
  launching: "warning",
  paused_live: "violet",
  active: "success",
  failed: "danger",
};
export const SOCIAL_TONE: Record<SocialPostStatus, PillTone> = {
  draft: "neutral",
  scheduled: "primary",
  posted: "success",
  failed: "danger",
};
export const PROVIDER_LABEL: Record<AdProvider, string> = {
  meta: "Meta",
  google: "Google",
};
export function humanizeLaunchStatus(s: AdLaunchStatus): string {
  switch (s) {
    case "paused_live":
      return "Paused (live)";
    case "draft":
      return "Draft";
    case "launching":
      return "Launching";
    case "active":
      return "Active";
    case "failed":
      return "Failed";
  }
}
export function humanizeStatus(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");
}
export function isLaunchPending(s: AdLaunchStatus): boolean {
  return s === "draft" || s === "launching";
}
const TOKEN_RE = /\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}/g;
export function extractMergeFields(structure: unknown): string[] {
  const found = new Set<string>();
  const walk = (v: unknown): void => {
    if (typeof v === "string") {
      let m: RegExpExecArray | null;
      TOKEN_RE.lastIndex = 0;
      while ((m = TOKEN_RE.exec(v)) !== null) found.add(m[1]);
    } else if (Array.isArray(v)) {
      v.forEach(walk);
    } else if (v && typeof v === "object") {
      Object.values(v as Record<string, unknown>).forEach(walk);
    }
  };
  walk(structure);
  return [...found];
}
export function resolveTokens(
  value: string,
  answers: Record<string, unknown>,
): string {
  return value.replace(TOKEN_RE, (whole, key: string) => {
    const v = answers[key];
    return v === undefined || v === null || v === "" ? whole : String(v);
  });
}
export function templateCopy(structure: Record<string, unknown> | undefined): {
  headline?: string;
  primary?: string;
  description?: string;
} {
  if (!structure) return {};
  const creative = structure.creative as Record<string, unknown> | undefined;
  if (creative) {
    if (creative.type === "chat_card") {
      return {
        headline: creative.title as string | undefined,
        primary: creative.body as string | undefined,
        description: undefined,
      };
    }
    return {
      headline: creative.headline as string | undefined,
      primary: creative.primary_text as string | undefined,
      description: creative.description as string | undefined,
    };
  }
  const rsa = structure.rsa as Record<string, unknown> | undefined;
  if (rsa) {
    const heads = (rsa.headlines as string[]) ?? [];
    const descs = (rsa.descriptions as string[]) ?? [];
    return {
      headline: heads[0],
      primary: heads.join(" · "),
      description: descs[0],
    };
  }
  return {};
}
export function templateBudgetCents(
  structure: Record<string, unknown> | undefined,
): number | null {
  const campaign = structure?.campaign as Record<string, unknown> | undefined;
  const b = campaign?.daily_budget_cents;
  return typeof b === "number" ? b : null;
}
export const MERGE_FIELD_META: Record<
  string,
  {
    label: string;
    placeholder?: string;
    help?: string;
    multiline?: boolean;
  }
> = {
  company: { label: "Business name", placeholder: "Example Services" },
  city: { label: "City / geo", placeholder: "Example City" },
  service: { label: "Service", placeholder: "field service" },
  phone: { label: "Phone", placeholder: "Phone number" },
  offer: {
    label: "Offer / CTA line",
    placeholder: "Enter a call to action",
    multiline: true,
  },
  destination_url: {
    label: "Destination URL",
    placeholder: "https://book.example.com",
    help: "Where the ad sends people - your funnel / booking page.",
  },
};
export function mergeFieldLabel(key: string): string {
  return (
    MERGE_FIELD_META[key]?.label ??
    key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, " ")
  );
}
export function adsApiMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String(
          (
            parsed as {
              detail: unknown;
            }
          ).detail,
        );
      }
    } catch {}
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
export interface AdConnectionInput {
  provider: AdProvider;
  name?: string | null;
  ad_account_id?: string | null;
  page_id?: string | null;
  pixel_id?: string | null;
  instagram_id?: string | null;
  customer_id?: string | null;
  access_token?: string | null;
}
export interface MetaAdAccount {
  id: string;
  account_id: string;
  name: string;
  currency?: string | null;
  account_status?: number | null;
}
export interface MetaPage {
  id: string;
  name: string;
}
export interface MetaPixel {
  id: string;
  name: string;
  ad_account_id: string;
}
export interface MetaAssets {
  connection_id: string;
  status: string;
  selected: {
    ad_account_id: string | null;
    page_id: string | null;
    pixel_id: string | null;
    instagram_id: string | null;
  };
  adaccounts: MetaAdAccount[];
  pages: MetaPage[];
  pixels: MetaPixel[];
  connected_at: string | null;
}
export interface MetaSelectInput {
  ad_account_id: string;
  page_id?: string | null;
  pixel_id?: string | null;
  instagram_id?: string | null;
  name?: string | null;
}
export interface GoogleConversionAction {
  id: string;
  name: string;
  type?: string | null;
  status?: string | null;
}
export interface GoogleCustomer {
  id: string;
  display_id: string;
  name: string;
  currency?: string | null;
  is_manager: boolean;
  conversion_actions: GoogleConversionAction[];
}
export interface GoogleAssets {
  connection_id: string;
  status: string;
  selected: {
    customer_id: string | null;
    conversion_action_id: string | null;
  };
  customers: GoogleCustomer[];
  connected_at: string | null;
}
export interface GoogleSelectInput {
  customer_id: string;
  conversion_action_id?: string | null;
  name?: string | null;
}
export const adsApi = {
  listConnections: (provider?: string, signal?: AbortSignal) =>
    apiFetch<{
      connections: AdConnection[];
    }>(`/api/v1/ads/connections${qs({ provider })}`, { signal }),
  createConnection: (body: AdConnectionInput) =>
    apiFetch<AdConnection>("/api/v1/ads/connections", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateConnection: (
    id: string,
    body: Partial<AdConnectionInput> & {
      status?: string;
    },
  ) =>
    apiFetch<AdConnection>(`/api/v1/ads/connections/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteConnection: (id: string) =>
    apiFetch<void>(`/api/v1/ads/connections/${id}`, { method: "DELETE" }),
  getMetaOauthUrl: () =>
    apiFetch<{
      url: string;
    }>("/api/v1/ads/meta/oauth-url"),
  getMetaAssets: (connectionId: string, signal?: AbortSignal) =>
    apiFetch<MetaAssets>(
      `/api/v1/ads/connections/${connectionId}/meta-assets`,
      {
        signal,
      },
    ),
  selectMetaAssets: (connectionId: string, body: MetaSelectInput) =>
    apiFetch<AdConnection>(
      `/api/v1/ads/connections/${connectionId}/meta-select`,
      {
        method: "POST",
        body: JSON.stringify(body),
      },
    ),
  getGoogleOauthUrl: () =>
    apiFetch<{
      url: string;
    }>("/api/v1/ads/google/oauth-url"),
  getGoogleAssets: (connectionId: string, signal?: AbortSignal) =>
    apiFetch<GoogleAssets>(
      `/api/v1/ads/connections/${connectionId}/google-assets`,
      {
        signal,
      },
    ),
  selectGoogleAssets: (connectionId: string, body: GoogleSelectInput) =>
    apiFetch<AdConnection>(
      `/api/v1/ads/connections/${connectionId}/google-select`,
      {
        method: "POST",
        body: JSON.stringify(body),
      },
    ),
  listTemplates: (
    opts: {
      provider?: string;
      vertical?: string;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiFetch<{
      templates: AdTemplate[];
    }>(
      `/api/v1/ads/templates${qs({ provider: opts.provider, vertical: opts.vertical })}`,
      { signal },
    ),
  createTemplate: (
    body: {
      name: string;
      vertical?: string | null;
      provider: AdProvider;
      description?: string | null;
      structure: Record<string, unknown>;
      active?: boolean;
    },
    shared = false,
  ) =>
    apiFetch<AdTemplate>(
      `/api/v1/ads/templates${qs({ shared: shared ? "true" : undefined })}`,
      {
        method: "POST",
        body: JSON.stringify(body),
      },
    ),
  updateTemplate: (
    id: string,
    body: {
      name?: string;
      vertical?: string | null;
      provider?: AdProvider;
      description?: string | null;
      structure?: Record<string, unknown>;
      active?: boolean;
    },
  ) =>
    apiFetch<AdTemplate>(`/api/v1/ads/templates/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  listLaunches: (
    opts: {
      status?: string;
      provider?: string;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiFetch<{
      launches: AdLaunch[];
    }>(
      `/api/v1/ads/launches${qs({ status: opts.status, provider: opts.provider })}`,
      { signal },
    ),
  getLaunch: (id: string, signal?: AbortSignal) =>
    apiFetch<AdLaunch>(`/api/v1/ads/launches/${id}`, { signal }),
  createLaunch: (body: {
    connection_id: string;
    template_id?: string | null;
    provider: AdProvider;
    name?: string | null;
    budget_cents?: number;
    answers?: Record<string, unknown>;
    structure?: Record<string, unknown> | null;
  }) =>
    apiFetch<AdLaunch>("/api/v1/ads/launches", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  pauseLaunch: (id: string) =>
    apiFetch<AdLaunch>(`/api/v1/ads/launches/${id}/pause`, { method: "POST" }),
  listSocialPosts: (status?: string, signal?: AbortSignal) =>
    apiFetch<{
      posts: SocialPost[];
    }>(`/api/v1/social/posts${qs({ status })}`, {
      signal,
    }),
  createSocialPost: (body: {
    title?: string | null;
    body: string;
    channels: SocialChannel[];
    media_urls?: string[] | null;
    scheduled_at?: string | null;
    status?: SocialPostStatus;
  }) =>
    apiFetch<SocialPost>("/api/v1/social/posts", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateSocialPost: (
    id: string,
    body: {
      title?: string | null;
      body?: string;
      channels?: SocialChannel[];
      media_urls?: string[] | null;
      scheduled_at?: string | null;
      status?: SocialPostStatus;
    },
  ) =>
    apiFetch<SocialPost>(`/api/v1/social/posts/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteSocialPost: (id: string) =>
    apiFetch<void>(`/api/v1/social/posts/${id}`, { method: "DELETE" }),
  listSocialAccounts: (signal?: AbortSignal) =>
    apiFetch<SocialAccountsResponse>("/api/v1/social/accounts", { signal }),
  syncSocialAccounts: () =>
    apiFetch<{
      accounts: SocialAccount[];
    }>("/api/v1/social/accounts/sync", {
      method: "POST",
    }),
  deleteSocialAccount: (id: string) =>
    apiFetch<void>(`/api/v1/social/accounts/${id}`, { method: "DELETE" }),
};
export const SOCIAL_PLATFORMS: {
  value: string;
  label: string;
  limit?: number;
}[] = [
  { value: "facebook", label: "Facebook", limit: 63206 },
  { value: "instagram", label: "Instagram", limit: 2200 },
  { value: "x", label: "X / Twitter", limit: 280 },
  { value: "linkedin", label: "LinkedIn", limit: 3000 },
  { value: "tiktok", label: "TikTok", limit: 2200 },
  { value: "youtube", label: "YouTube", limit: 5000 },
  { value: "google", label: "Google Business", limit: 1500 },
];
export function platformLabel(value: string): string {
  return SOCIAL_PLATFORMS.find((p) => p.value === value)?.label ?? value;
}
