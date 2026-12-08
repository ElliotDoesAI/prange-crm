import { apiFetch } from "@/lib/api";

const BASE = "/api/v1/funnels";

export type BlockType =
  | "headline"
  | "paragraph"
  | "image"
  | "video"
  | "button"
  | "spacer"
  | "divider"
  | "choice"
  | "multi_choice"
  | "dropdown"
  | "text_input"
  | "long_text"
  | "email_input"
  | "phone_input"
  | "testimonial"
  | "stats"
  | "faq"
  | "calendar"
  | "thank_you"
  | "redirect";

export type BlockCategory =
  | "content"
  | "input"
  | "media"
  | "social_proof"
  | "ending";

export interface ChoiceOption {
  value: string;
  label: string;
}

export interface BlockProps {
  text?: string;
  url?: string;
  label?: string;
  action?: string;
  key?: string;
  options?: ChoiceOption[];
  contact_field?: string;
  placeholder?: string;
  quote?: string;
  author?: string;
  items?: Array<Record<string, string>>;
  calendar_slug?: string;
  headline?: string;
  body?: string;
  confetti?: boolean;
  [k: string]: unknown;
}

export interface Block {
  id: string;
  type: BlockType;
  props: BlockProps;
}

export interface StepSettings {
  show_progress?: boolean;
  show_back?: boolean;
  next_label?: string;
}

export interface StepConfigV2 {
  v: 2;
  name?: string;
  key?: string;
  blocks: Block[];
  settings?: StepSettings;
}

export type StepKind =
  | "question"
  | "content"
  | "capture"
  | "booking"
  | "payment"
  | "result";

export interface FunnelStepV2 {
  id: string;
  order_index: number;
  kind: StepKind;
  config: StepConfigV2;
  score_weights?: Record<string, unknown> | null;
}

export type RuleAction = "goto_step" | "set_score" | "disqualify" | "tag";

export interface RuleCondition {
  op?: "eq" | "in" | "range" | "any" | "all";
  value?: string | string[] | number;
  min?: number;
  max?: number;
  step_key?: string;
  step_id?: string;
  any?: RuleCondition[];
  all?: RuleCondition[];
  [k: string]: unknown;
}

export interface FunnelRule {
  id: string;
  from_step_id: string | null;
  condition: RuleCondition;
  action: RuleAction;
  target_step_id: string | null;
  score_delta: number;
  meta: Record<string, unknown>;
}

export type ThemeFont =
  | "inter"
  | "lora"
  | "manrope"
  | "space-grotesk"
  | "dm-serif";
export type ThemeRadius = "md" | "lg" | "full";

export interface ThemeColors {
  primary: string;
  bg: string;
  text: string;
  button_text: string;
}

export interface ThemeV2 {
  v: 2;
  colors: ThemeColors;
  font: ThemeFont;
  logo_url: string | null;
  radius: ThemeRadius;
}

export interface Tier {
  key: string;
  min: number;
}

export interface FunnelMeta {
  score_threshold?: number;
  scoring?: { tiers?: Tier[] };
  seo?: { title?: string; description?: string };
  [k: string]: unknown;
}

export type FunnelStatus = "draft" | "published" | "archived";

export interface FunnelListItem {
  id: string;
  slug: string;
  name: string;
  status: FunnelStatus;
  template_kind: string | null;
  theme: ThemeV2 | Record<string, unknown>;
  meta: FunnelMeta;
  score_threshold: number | null;
  created_at: string;
  step_count: number;
  rule_count: number;
  session_count: number;
}

export interface FunnelDetail {
  id: string;
  slug: string;
  name: string;
  status: FunnelStatus;
  template_kind: string | null;
  theme: ThemeV2 | Record<string, unknown>;
  meta: FunnelMeta;
  score_threshold: number | null;
  created_at: string;
  steps: FunnelStepV2[];
  rules: FunnelRule[];
}

export interface FunnelTemplate {
  key: string;
  name: string;
  vertical: string;
  theme?: ThemeV2 | Record<string, unknown>;
  tiers?: Tier[];
  ending?: string;
  [k: string]: unknown;
}

export interface StepMetric {
  step_id: string;
  view_count: number;
  answer_count: number;
  drop_rate?: number;
  [k: string]: unknown;
}

export interface FunnelMetrics {
  funnel_id: string;
  steps: StepMetric[];
  sessions?: number;
  captures?: number;
  completes?: number;
  bookings?: number;
  capture_rate?: number;
  series?: Array<{ day: string; views?: number; captures?: number }>;
  device_split?: Record<string, number>;
  [k: string]: unknown;
}

export interface FunnelSummaryRow {
  funnel_id: string;
  funnel_name?: string;
  views?: number;
  leads?: number;
  capture_rate?: number;
  [k: string]: unknown;
}

export interface FunnelLead {
  session_id: string;
  contact_id: string;
  first_name: string | null;
  last_name: string | null;
  email: string | null;
  phone: string | null;
  score: number | null;
  tier: string | null;
  qualified?: boolean;
  completed_at: string | null;
  created_at: string;
}

export interface FunnelCreateInput {
  slug: string;
  name: string;
  template_kind?: string;
  theme?: ThemeV2 | Record<string, unknown>;
  score_threshold?: number;
}

export interface FunnelPatchInput {
  slug?: string;
  name?: string;
  status?: FunnelStatus;
  theme?: ThemeV2 | Record<string, unknown>;
  meta?: FunnelMeta;
  score_threshold?: number;
}

export interface StepCreateInput {
  kind: StepKind;
  config?: StepConfigV2 | Record<string, unknown>;
  score_weights?: Record<string, unknown> | null;
  order_index?: number;
}

export interface StepPatchInput {
  kind?: StepKind;
  config?: StepConfigV2 | Record<string, unknown>;
  score_weights?: Record<string, unknown> | null;
  order_index?: number;
}

export interface RuleInput {
  from_step_id?: string | null;
  condition?: RuleCondition;
  action?: RuleAction;
  target_step_id?: string | null;
  score_delta?: number;
  meta?: Record<string, unknown>;
}

function j(body: unknown): RequestInit {
  return { body: JSON.stringify(body) };
}

export const funnelsApi = {

  list: () => apiFetch<FunnelListItem[]>(BASE),
  detail: (id: string) => apiFetch<FunnelDetail>(`${BASE}/${id}`),
  create: (input: FunnelCreateInput) =>
    apiFetch<FunnelDetail>(BASE, { method: "POST", ...j(input) }),
  patch: (id: string, input: FunnelPatchInput) =>
    apiFetch<FunnelDetail>(`${BASE}/${id}`, { method: "PATCH", ...j(input) }),
  remove: (id: string) =>
    apiFetch<{ deleted: boolean; id: string }>(`${BASE}/${id}`, {
      method: "DELETE",
    }),
  duplicate: (id: string) =>
    apiFetch<FunnelDetail>(`${BASE}/${id}/duplicate`, { method: "POST" }),

  createStep: (funnelId: string, input: StepCreateInput) =>
    apiFetch<FunnelStepV2>(`${BASE}/${funnelId}/steps`, {
      method: "POST",
      ...j(input),
    }),
  patchStep: (funnelId: string, stepId: string, input: StepPatchInput) =>
    apiFetch<FunnelStepV2>(`${BASE}/${funnelId}/steps/${stepId}`, {
      method: "PATCH",
      ...j(input),
    }),
  deleteStep: (funnelId: string, stepId: string) =>
    apiFetch<{ deleted: boolean; id: string }>(
      `${BASE}/${funnelId}/steps/${stepId}`,
      { method: "DELETE" }
    ),
  reorderSteps: (funnelId: string, orderedIds: string[]) =>
    apiFetch<{ ordered: FunnelStepV2[] }>(`${BASE}/${funnelId}/steps/reorder`, {
      method: "POST",
      ...j({ ordered_ids: orderedIds }),
    }),

  createRule: (funnelId: string, input: RuleInput) =>
    apiFetch<FunnelRule>(`${BASE}/${funnelId}/rules`, {
      method: "POST",
      ...j(input),
    }),
  patchRule: (funnelId: string, ruleId: string, input: RuleInput) =>
    apiFetch<FunnelRule>(`${BASE}/${funnelId}/rules/${ruleId}`, {
      method: "PATCH",
      ...j(input),
    }),
  deleteRule: (funnelId: string, ruleId: string) =>
    apiFetch<{ deleted: boolean; id: string }>(
      `${BASE}/${funnelId}/rules/${ruleId}`,
      { method: "DELETE" }
    ),

  templates: () => apiFetch<FunnelTemplate[]>(`${BASE}/templates`),
  fromTemplate: (input: {
    template_key: string;
    name?: string;
    slug?: string;
  }) =>
    apiFetch<FunnelDetail>(`${BASE}/from-template`, {
      method: "POST",
      ...j(input),
    }),

  metrics: (id: string, days = 30) =>
    apiFetch<FunnelMetrics>(`${BASE}/${id}/metrics?days=${days}`),
  metricsSummary: (days = 30) =>
    apiFetch<FunnelSummaryRow[]>(`${BASE}/metrics/summary?days=${days}`),

  leads: (id: string) => apiFetch<FunnelLead[]>(`${BASE}/${id}/leads`),

  getHostSlug: () =>
    apiFetch<{ host_slug: string | null }>(`${BASE}/host-slug`),
  putHostSlug: (slug: string) =>
    apiFetch<{ host_slug: string }>(`${BASE}/host-slug`, {
      method: "PUT",
      ...j({ slug }),
    }),

  createPreviewToken: (id: string) =>
    apiFetch<{
      token: string;
      expires_at: string;
      expires_in: number;
      preview_path: string;
    }>(`${BASE}/${id}/preview-token`, { method: "POST" }),
};

export function tiersOf(f: {
  meta?: FunnelMeta;
}): Tier[] {
  return f.meta?.scoring?.tiers ?? [];
}

export function isThemeV2(t: unknown): t is ThemeV2 {
  return !!t && typeof t === "object" && (t as { v?: number }).v === 2;
}
