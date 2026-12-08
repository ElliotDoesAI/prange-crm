export const FORM_FIELD_TYPES = [
  "text",
  "textarea",
  "email",
  "phone",
  "number",
  "select",
  "radio",
  "checkboxes",
  "date",
  "heading",
  "paragraph",
  "divider",
  "hidden",
  "consent",
] as const;
export type FormFieldType = (typeof FORM_FIELD_TYPES)[number];

export const FORM_LOGIC_OPS = [
  "equals",
  "not_equals",
  "contains",
  "empty",
  "not_empty",
  "gt",
  "lt",
  "checked",
] as const;
export type FormLogicOp = (typeof FORM_LOGIC_OPS)[number];

export const FORM_LOGIC_ACTIONS = ["show", "hide", "disqualify", "redirect"] as const;
export type FormLogicAction = (typeof FORM_LOGIC_ACTIONS)[number];

export const DISPLAY_FIELD_TYPES = new Set<FormFieldType>(["heading", "paragraph", "divider"]);
export const OPTION_FIELD_TYPES = new Set<FormFieldType>(["select", "radio", "checkboxes"]);

export interface FieldOption {
  value: string;
  label: string;
}

export interface FormField {
  id: string;
  type: FormFieldType;
  key?: string;
  label?: string;
  placeholder?: string;
  required?: boolean;
  width?: "full" | "half";
  options?: FieldOption[];
  content?: string;
  default?: string;
  query_param?: string;
  consent_text?: string;
  consent_channel?: "sms" | "email";
}

export interface FormStep {
  id: string;
  fields: FormField[];
}

export interface LogicCondition {
  field: string;
  op: FormLogicOp;
  value?: string | number;
}

export interface LogicRule {
  match: "and" | "or";
  conditions: LogicCondition[];
  action: FormLogicAction;
  targets?: string[];
  redirect_url?: string | null;
  message?: string | null;
}

export interface FormSchema {
  steps: FormStep[];
  logic: LogicRule[];
}

export interface ThankYouSettings {
  mode: "message" | "redirect";
  message?: string | null;
  redirect_url?: string | null;
}

export interface FormSettings {
  thank_you: ThankYouSettings;
  notify_emails: string[];
  honeypot: boolean;
  duplicate_window_min: number;
  tags: string[];
  disqualify_message: string;
  submit_label?: string;
}

export interface FormDetail {
  id: string;
  org_id: string;
  name: string;
  slug: string;
  status: "draft" | "published" | "archived";
  schema: FormSchema;
  settings: FormSettings;
  view_count: number;
  created_by: string | null;
  updated_by: string | null;
  created_at: string | null;
  updated_at: string | null;
  hosted_url: string;
  iframe_snippet: string;
  js_snippet: string;
  qr_url: string;
}

export interface FormListItem extends FormDetail {
  submission_count: number;
  conversion_rate: number;
}

export interface FormSubmissionRow {
  id: string;
  form_id: string;
  contact_id: string | null;
  data: Record<string, unknown>;
  utm: Record<string, string>;
  page_url: string | null;
  status: "ok" | "disqualified" | "duplicate" | "spam";
  created_at: string | null;
}

export interface FormAnalytics {
  view_count: number;
  submission_count: number;
  conversion_rate: number;
  by_status: Record<string, number>;
  series: { day: string; submissions: number }[];
}

export interface PublicForm {
  id: string;
  slug: string;
  name: string;
  schema: FormSchema;
  submit_label: string;
  honeypot: boolean;
  thank_you: ThankYouSettings;
}

export interface SubmitResult {
  ok: boolean;
  status: string;
  contact_id: string | null;
  created: boolean;
  message: string | null;
  redirect_url: string | null;
}

export const FIELD_TYPE_META: Record<FormFieldType, { label: string; category: "input" | "layout" }> = {
  text: { label: "Text", category: "input" },
  textarea: { label: "Long Text", category: "input" },
  email: { label: "Email", category: "input" },
  phone: { label: "Phone", category: "input" },
  number: { label: "Number", category: "input" },
  select: { label: "Dropdown", category: "input" },
  radio: { label: "Radio", category: "input" },
  checkboxes: { label: "Checkboxes", category: "input" },
  date: { label: "Date", category: "input" },
  hidden: { label: "Hidden", category: "input" },
  consent: { label: "Consent", category: "input" },
  heading: { label: "Heading", category: "layout" },
  paragraph: { label: "Paragraph", category: "layout" },
  divider: { label: "Divider", category: "layout" },
};

export class PublicFormsError extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message);
    this.name = "PublicFormsError";
  }
}

export function publicApiUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (typeof window === "undefined") {

    const internal = process.env.INTERNAL_API_URL;
    return (internal || configured || "").replace(/\/$/, "");
  }

  return configured ? configured.replace(/\/$/, "") : "";
}

async function publicFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${publicApiUrl()}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options?.headers },
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new PublicFormsError(res.status, body);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

const PUBLIC_BASE = "/api/v1/public/forms";

export const publicFormsApi = {
  get: (slug: string) => publicFetch<PublicForm>(`${PUBLIC_BASE}/${encodeURIComponent(slug)}`),
  submit: (
    slug: string,
    body: { values: Record<string, string | string[]>; utm?: Record<string, string>; page_url?: string; hp?: string }
  ) =>
    publicFetch<SubmitResult>(`${PUBLIC_BASE}/${encodeURIComponent(slug)}/submit`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  qrUrl: (slug: string) => `${publicApiUrl()}${PUBLIC_BASE}/${encodeURIComponent(slug)}/qr.svg`,
};

function coerceStr(v: unknown): string {
  if (Array.isArray(v)) return v.join(", ");
  return v === null || v === undefined ? "" : String(v);
}

function condMatches(cond: LogicCondition, values: Record<string, unknown>): boolean {
  const raw = values[cond.field];
  const sval = coerceStr(raw).trim();
  const target = cond.value;
  switch (cond.op) {
    case "equals":
      return sval === coerceStr(target).trim();
    case "not_equals":
      return sval !== coerceStr(target).trim();
    case "contains":
      if (Array.isArray(raw)) return raw.map(String).includes(coerceStr(target));
      return sval.toLowerCase().includes(coerceStr(target).trim().toLowerCase());
    case "empty":
      return sval === "";
    case "not_empty":
      return sval !== "";
    case "checked":
      return raw === true || ["true", "yes", "on", "1"].includes(sval.toLowerCase());
    case "gt": {
      const n = Number(sval);
      const t = Number(target);
      return !Number.isNaN(n) && !Number.isNaN(t) && n > t;
    }
    case "lt": {
      const n = Number(sval);
      const t = Number(target);
      return !Number.isNaN(n) && !Number.isNaN(t) && n < t;
    }
    default:
      return false;
  }
}

function ruleMatches(rule: LogicRule, values: Record<string, unknown>): boolean {
  const results = (rule.conditions || []).map((c) => condMatches(c, values));
  if (results.length === 0) return false;
  return rule.match === "and" ? results.every(Boolean) : results.some(Boolean);
}

export interface LogicResult {
  hidden: Set<string>;
  disqualified: boolean;
  redirectUrl: string | null;
  message: string | null;
}

export function evaluateLogic(schema: FormSchema, values: Record<string, unknown>): LogicResult {
  const hidden = new Set<string>();
  let disqualified = false;
  let redirectUrl: string | null = null;
  let message: string | null = null;
  for (const rule of schema.logic || []) {
    if (!ruleMatches(rule, values)) continue;
    if (rule.action === "hide") {
      for (const t of rule.targets || []) hidden.add(t);
    } else if (rule.action === "show") {
      for (const t of rule.targets || []) hidden.delete(t);
    } else if (rule.action === "disqualify") {
      disqualified = true;
      message = rule.message || message;
    } else if (rule.action === "redirect") {
      redirectUrl = rule.redirect_url || null;
    }
  }
  return { hidden, disqualified, redirectUrl, message };
}

export function allFields(schema: FormSchema): FormField[] {
  return (schema.steps || []).flatMap((s) => s.fields || []);
}

export function missingRequired(
  schema: FormSchema,
  values: Record<string, unknown>,
  hidden: Set<string>
): string[] {
  const missing: string[] = [];
  for (const f of allFields(schema)) {
    if (!f.key || DISPLAY_FIELD_TYPES.has(f.type)) continue;
    if (hidden.has(f.key) || !f.required) continue;
    const raw = values[f.key];
    if (Array.isArray(raw)) {
      if (raw.length === 0) missing.push(f.key);
    } else if (coerceStr(raw).trim() === "") {
      missing.push(f.key);
    }
  }
  return missing;
}

export function defaultSettings(): FormSettings {
  return {
    thank_you: { mode: "message", message: "Thanks! We'll be in touch shortly.", redirect_url: null },
    notify_emails: [],
    honeypot: true,
    duplicate_window_min: 30,
    tags: [],
    disqualify_message: "Thanks for your interest - we're not able to help with this right now.",
  };
}

export function defaultSchema(): FormSchema {
  return { steps: [{ id: "step_1", fields: [] }], logic: [] };
}

let _uid = 0;
export function newFieldId(): string {
  _uid += 1;
  return `f_${Date.now().toString(36)}_${_uid}`;
}

export function slugifyKey(label: string): string {
  return (
    label
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "") || "field"
  );
}
