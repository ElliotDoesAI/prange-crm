import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

import { API_URL } from "@/lib/env";
import { mergeRequestHeaders } from "@/lib/headers";
import { supabase } from "@/lib/supabase";

const ACTIVE_ORG_KEY = "active_org_id";

let activeOrgCache: string | null = null;

/** Load the persisted active org id into the in-memory cache (call once at boot). */
export async function loadActiveOrgId(): Promise<string | null> {
  try {
    activeOrgCache =
      Platform.OS === "web" ? null : await SecureStore.getItemAsync(ACTIVE_ORG_KEY);
  } catch {
    activeOrgCache = null;
  }
  return activeOrgCache;
}

export function getActiveOrgId(): string | null {
  return activeOrgCache;
}

export async function setActiveOrgId(orgId: string | null): Promise<void> {
  activeOrgCache = orgId;
  if (Platform.OS === "web") return;
  try {
    if (orgId) await SecureStore.setItemAsync(ACTIVE_ORG_KEY, orgId);
    else await SecureStore.deleteItemAsync(ACTIVE_ORG_KEY);
  } catch {
    // ignore storage failures - cache still drives the header this session
  }
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function getAuthHeaders(): Promise<Record<string, string>> {
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) throw new Error("Not authenticated");

  const headers: Record<string, string> = {
    Authorization: `Bearer ${session.access_token}`,
    "Content-Type": "application/json",
  };
  const orgId = getActiveOrgId();
  if (orgId) headers["X-Org-Id"] = orgId;
  return headers;
}

export interface ApiFetchOptions extends Omit<RequestInit, "signal"> {
  signal?: AbortSignal;
}

export async function apiFetch<T>(
  path: string,
  options?: ApiFetchOptions
): Promise<T> {
  const headers = await getAuthHeaders();
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: mergeRequestHeaders(options?.headers, headers),
  });

  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new ApiError(res.status, `API error ${res.status}: ${body}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

/** Best-effort detail extraction from an ApiError body (FastAPI `{detail}`). */
export function apiMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String((parsed as { detail: unknown }).detail);
      }
    } catch {
      /* not JSON */
    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}
