import { ApiError } from "@/lib/api";
import { PublicSchedulingError } from "@/lib/scheduling";

export function apiMessage(err: unknown, fallback: string): string {
  let body: string | null = null;
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
  } else if (err instanceof PublicSchedulingError) {
    body = err.body;
  }
  if (body) {
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String((parsed as { detail: unknown }).detail);
      }
    } catch {

    }
    return body || fallback;
  }
  return fallback;
}
