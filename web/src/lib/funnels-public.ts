export interface PublicThemeColors {
  primary: string;
  bg: string;
  text: string;
  button_text: string;
}
export interface PublicTheme {
  v?: number;
  colors?: PublicThemeColors;
  font?: string;
  logo_url?: string | null;
  radius?: string;
  [k: string]: unknown;
}

export interface PublicBlock {
  id: string;
  type: string;
  props: Record<string, unknown>;
}

export interface PublicStep {
  id: string;
  order_index: number;
  kind: string;
  config: {
    v?: number;
    name?: string;
    key?: string;
    blocks?: PublicBlock[];
    settings?: {
      show_progress?: boolean;
      show_back?: boolean;
      next_label?: string;
    };
  };
}

export interface PublicFunnel {
  id: string;
  slug: string;
  name: string;
  status: string;
  theme: PublicTheme;
  seo?: { title?: string; description?: string } | null;
  steps: PublicStep[];
  step_count: number;
  first_step_id: string | null;
  host_slug: string | null;
}

export interface SessionStart {
  session_id: string;
  step: PublicStep | null;
  score: number;
}

export interface AnswerResult {
  next: PublicStep | null;
  terminal: boolean;
  disqualified: boolean;
  score: number;
}

export interface CaptureResult {
  ok: boolean;
  contact_id: string;
  created: boolean;
  captured: boolean;
  qualified: boolean;
  disqualified: boolean;
  score: number;
  tier: string | null;
}

export interface CompleteResult {
  ok: boolean;
  contact_id: string | null;
  qualified: boolean;
  disqualified: boolean;
  score: number;
  tier: string | null;
  completed_at: string | null;
}

export interface CaptureInput {
  first_name?: string;
  last_name?: string;
  email?: string;
  phone?: string;
  company?: string;
  test?: boolean;
}

export interface SessionStartInput {
  visitor_id?: string;
  utm?: Record<string, unknown>;
  device?: string;
  referrer?: string;
  params?: Record<string, unknown>;
}

export type BeaconEvent = {
  kind: "view" | "booking";
  step_id?: string;
  device?: string;
};

const PUBLIC_BASE = "/api/v1/public/funnels";

export function withPreviewToken(
  path: string,
  previewToken?: string | null
): string {
  if (!previewToken) return path;
  const join = path.includes("?") ? "&" : "?";
  return `${path}${join}preview_token=${encodeURIComponent(previewToken)}`;
}

export function publicApiUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (typeof window === "undefined") {

    const internal = process.env.INTERNAL_API_URL;
    return (internal || configured || "").replace(/\/$/, "");
  }

  return configured ? configured.replace(/\/$/, "") : "";
}

export class PublicFunnelError extends Error {
  constructor(
    public status: number,
    public body: string
  ) {
    super(`Public funnel error ${status}`);
    this.name = "PublicFunnelError";
  }
}

async function publicFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${publicApiUrl()}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options?.headers },
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new PublicFunnelError(res.status, body);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export const publicFunnelApi = {

  get: (id: string, previewToken?: string) =>
    publicFetch<PublicFunnel>(
      withPreviewToken(`${PUBLIC_BASE}/${encodeURIComponent(id)}`, previewToken)
    ),
  resolve: (host: string, slug: string) =>
    publicFetch<PublicFunnel>(
      `${PUBLIC_BASE}/resolve?host=${encodeURIComponent(host)}&slug=${encodeURIComponent(slug)}`
    ),
  startSession: (id: string, input: SessionStartInput, previewToken?: string) =>
    publicFetch<SessionStart>(
      withPreviewToken(
        `${PUBLIC_BASE}/${encodeURIComponent(id)}/sessions`,
        previewToken
      ),
      {
        method: "POST",
        body: JSON.stringify(input),
      }
    ),
  answer: (sessionId: string, stepId: string, value: string | string[]) =>
    publicFetch<AnswerResult>(
      `${PUBLIC_BASE}/sessions/${encodeURIComponent(sessionId)}/answer`,
      { method: "POST", body: JSON.stringify({ step_id: stepId, value }) }
    ),
  capture: (sessionId: string, input: CaptureInput) =>
    publicFetch<CaptureResult>(
      `${PUBLIC_BASE}/sessions/${encodeURIComponent(sessionId)}/capture`,
      { method: "POST", body: JSON.stringify(input) }
    ),
  complete: (
    sessionId: string,
    input: CaptureInput & { utm?: Record<string, unknown> } = {}
  ) =>
    publicFetch<CompleteResult>(
      `${PUBLIC_BASE}/sessions/${encodeURIComponent(sessionId)}/complete`,
      { method: "POST", body: JSON.stringify(input) }
    ),
};

export function sendFunnelEvents(
  sessionId: string,
  events: BeaconEvent[]
): void {
  if (!events.length) return;
  const url = `${publicApiUrl()}${PUBLIC_BASE}/sessions/${encodeURIComponent(
    sessionId
  )}/events`;
  const payload = JSON.stringify({ events });
  try {
    if (
      typeof navigator !== "undefined" &&
      typeof navigator.sendBeacon === "function"
    ) {

      const blob = new Blob([payload], { type: "text/plain" });
      const ok = navigator.sendBeacon(url, blob);
      if (ok) return;
    }
  } catch {

  }

  void fetch(url, {
    method: "POST",
    body: payload,
    headers: { "Content-Type": "text/plain" },
    keepalive: true,
  }).catch(() => {});
}

const SCHED_BASE = "/api/v1/public/scheduling";

export interface PublicEventType {
  name: string;
  slug: string;
  duration_min: number;
}
export interface PublicSlot {
  start: string;
  end?: string;
}

export const publicScheduling = {
  calendarInfo: (calendarSlug: string) =>
    publicFetch<{ event_types: PublicEventType[]; calendar: { name: string } }>(
      `${SCHED_BASE}/${encodeURIComponent(calendarSlug)}`
    ),
  slots: (calendarSlug: string, eventSlug: string, from: string, to: string) =>
    publicFetch<{ slots: PublicSlot[] }>(
      `${SCHED_BASE}/${encodeURIComponent(calendarSlug)}/${encodeURIComponent(
        eventSlug
      )}/slots?from=${from}&to=${to}`
    ).then((r) => r.slots),
  book: (
    calendarSlug: string,
    eventSlug: string,
    body: {
      event_type_slug: string;
      start: string;
      name?: string;
      email?: string;
      phone?: string;
      timezone: string;
      form_data?: Record<string, unknown>;
    }
  ) =>
    publicFetch<{ id: string; start: string }>(
      `${SCHED_BASE}/${encodeURIComponent(calendarSlug)}/${encodeURIComponent(
        eventSlug
      )}/book`,
      { method: "POST", body: JSON.stringify(body) }
    ),
};

export interface TokenContext {
  answers?: Record<string, string | string[]>;
  params?: Record<string, unknown>;
  contact?: Record<string, unknown>;
}

const TOKEN_RE = /\{\{\s*(answers|params|contact)\.([a-zA-Z0-9_-]+)\s*\}\}/g;

export function substituteTokens(text: string, ctx: TokenContext): string {
  if (!text || text.indexOf("{{") === -1) return text;
  return text.replace(TOKEN_RE, (_m, ns: string, key: string) => {
    const bag =
      ns === "answers" ? ctx.answers : ns === "params" ? ctx.params : ctx.contact;
    if (!bag) return "";
    const v = (bag as Record<string, unknown>)[key];
    if (v == null) return "";
    if (Array.isArray(v)) return v.join(", ");
    return String(v);
  });
}
