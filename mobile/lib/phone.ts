import { apiFetch, getAuthHeaders } from "@/lib/api";
import { PHONE_URL } from "@/lib/env";

export async function phoneFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  if (!PHONE_URL) return apiFetch<T>(`/api/v1${path}`, options as Parameters<typeof apiFetch>[1]);
  const headers = await getAuthHeaders();
  const response = await fetch(`${PHONE_URL}${path}`, { ...options, headers });
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw new Error(typeof result.detail === "string" ? result.detail : "Phone request failed");
  }
  return response.json();
}
