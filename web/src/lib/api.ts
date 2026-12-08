import { createClient } from "./supabase/client";
import { callerPinnedOrgId, shouldRetryOrgDeactivated } from "./contacts-api-retry";

export const ACTIVE_ORG_KEY = "active_org_id";

export const ACTIVE_ORG_EVENT = "crm:active-org-changed";

export function getActiveOrgId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(ACTIVE_ORG_KEY);
  } catch {
    return null;
  }
}

export function setActiveOrgId(orgId: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (orgId) {
      window.localStorage.setItem(ACTIVE_ORG_KEY, orgId);
    } else {
      window.localStorage.removeItem(ACTIVE_ORG_KEY);
    }
  } catch {

  }
  try {
    window.dispatchEvent(new Event(ACTIVE_ORG_EVENT));
  } catch {

  }
}

export function resolveApiUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (typeof window === "undefined") {

    const internal = process.env.INTERNAL_API_URL;
    return (internal || configured || "").replace(/\/$/, "");
  }

  return configured ? configured.replace(/\/$/, "") : "";
}

const API_URL = resolveApiUrl();

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function friendlyApiError(e: unknown, fallback = "Request failed"): string {
  if (e instanceof ApiError) {
    const m = /^API error \d+: ([\s\S]*)$/.exec(e.message);
    if (m) {
      try {
        const parsed = JSON.parse(m[1]) as { detail?: unknown };
        if (parsed && typeof parsed.detail === "string") return parsed.detail;
      } catch {

      }
      if (m[1].trim()) return m[1].trim();
    }
    return e.message;
  }
  return e instanceof Error ? e.message : fallback;
}

async function getAuthHeaders(): Promise<Record<string, string>> {

  const supabase = createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  if (!session) {
    throw new Error("Not authenticated");
  }

  const headers: Record<string, string> = {
    Authorization: `Bearer ${session.access_token}`,
    "Content-Type": "application/json",
  };



  const orgId = getActiveOrgId();
  if (orgId) {
    headers["X-Org-Id"] = orgId;
  }

  return headers;
}

export async function apiUpload<T>(
  path: string,
  form: FormData,
  opts?: { headers?: Record<string, string> },
): Promise<T> {
  const headers = await getAuthHeaders();
  delete headers["Content-Type"];

  Object.assign(headers, opts?.headers ?? {});
  const res = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers,
    body: form,
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new ApiError(res.status, `API error ${res.status}: ${body}`);
  }
  invalidateCachedGet();
  return res.json();
}

export async function apiDownload(path: string, filename: string): Promise<void> {
  const headers = await getAuthHeaders();
  delete headers["Content-Type"];
  const res = await fetch(`${API_URL}${path}`, { headers });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new ApiError(res.status, `API error ${res.status}: ${body}`);
  }
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

export async function apiBlob(path: string): Promise<Blob> {
  const headers = await getAuthHeaders();
  delete headers["Content-Type"];
  const res = await fetch(`${API_URL}${path}`, { headers });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new ApiError(res.status, `API error ${res.status}: ${body}`);
  }
  return res.blob();
}

const MAX_CONCURRENT_REQUESTS = 6;
let activeRequestCount = 0;
const requestWaiters: Array<() => void> = [];

function acquireRequestSlot(signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(new DOMException("Aborted", "AbortError"));
  }
  if (activeRequestCount < MAX_CONCURRENT_REQUESTS) {
    activeRequestCount++;
    return Promise.resolve();
  }
  return new Promise<void>((resolve, reject) => {
    const onAbort = () => {
      const idx = requestWaiters.indexOf(grant);
      if (idx !== -1) requestWaiters.splice(idx, 1);
      reject(new DOMException("Aborted", "AbortError"));
    };
    const grant = () => {
      signal?.removeEventListener("abort", onAbort);
      activeRequestCount++;
      resolve();
    };
    requestWaiters.push(grant);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

function releaseRequestSlot(): void {
  activeRequestCount--;
  const next = requestWaiters.shift();
  if (next) next();
}

export async function apiFetch<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  return apiFetchInner(path, options, false);
}

async function apiFetchInner<T>(
  path: string,
  options: RequestInit | undefined,
  orgDeactivatedRetried: boolean
): Promise<T> {
  const headers = await getAuthHeaders();
  await acquireRequestSlot(options?.signal ?? undefined);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: { ...headers, ...options?.headers },
    });
  } finally {
    releaseRequestSlot();
  }

  if (!res.ok) {
    const body = await res.text().catch(() => "");
    const method = (options?.method ?? "GET").toUpperCase();
    const pinnedOrg = callerPinnedOrgId(options?.headers);

    if (
      shouldRetryOrgDeactivated({
        alreadyRetried: orgDeactivatedRetried,
        status: res.status,
        body,
        method,
        pinnedOrgId: pinnedOrg,
      })
    ) {
      setActiveOrgId(null);
      const retryHeaders = { ...(options?.headers as Record<string, string> | undefined) };
      delete retryHeaders["X-Org-Id"];
      return apiFetchInner<T>(path, { ...options, headers: retryHeaders }, true);
    }
    throw new ApiError(res.status, `API error ${res.status}: ${body}`);
  }

  const method = (options?.method ?? "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") invalidateCachedGet();

  if (res.status === 204) {
    return undefined as T;
  }

  return res.json();
}

const CACHED_GET_TTL_MS = 300_000;
const cachedGetInflight = new Map<string, Promise<unknown>>();
const cachedGetStore = new Map<string, { at: number; data: unknown }>();

function cachedGetKey(path: string): string {
  return `${path}::${getActiveOrgId() ?? ""}`;
}

function isCacheableValue(v: unknown): boolean {
  if (v === null || v === undefined) return false;
  if (Array.isArray(v)) return v.length > 0;
  if (typeof v === "object") return Object.keys(v as object).length > 0;
  return true;
}

export async function cachedGet<T>(path: string): Promise<T> {
  const key = cachedGetKey(path);

  const hit = cachedGetStore.get(key);
  if (hit && Date.now() - hit.at < CACHED_GET_TTL_MS) {
    return hit.data as T;
  }

  const existing = cachedGetInflight.get(key);
  if (existing) return existing as Promise<T>;

  const p = apiFetch<T>(path)
    .then((data) => {
      if (isCacheableValue(data)) {
        cachedGetStore.set(key, { at: Date.now(), data });
      }
      return data;
    })
    .finally(() => {
      cachedGetInflight.delete(key);
    });

  cachedGetInflight.set(key, p);
  return p as Promise<T>;
}

export function invalidateCachedGet(pathPrefix?: string): void {
  if (!pathPrefix) {
    cachedGetStore.clear();
    return;
  }
  for (const key of cachedGetStore.keys()) {
    if (key.startsWith(pathPrefix)) cachedGetStore.delete(key);
  }
}
