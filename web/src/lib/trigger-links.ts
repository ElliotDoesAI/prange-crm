import { apiFetch } from "@/lib/api";

export type TriggerLink = {
  id: string;
  org_id: string;
  name: string;
  slug: string;
  code: string;
  destination_url: string;
  wrapped_url: string;
  qr_url: string;
  total_clicks: number;
  created_at: string | null;
  updated_at: string | null;
};

export type TriggerLinkAnalytics = {
  total_clicks: number;
  series: { day: string; clicks: number }[];
};

export type UsedInError = { used_in: string[] };

const BASE = "/api/v1/trigger-links";

export const triggerLinksApi = {
  list: (q?: string) => {
    const qs = q ? `?q=${encodeURIComponent(q)}` : "";
    return apiFetch<TriggerLink[]>(`${BASE}${qs}`);
  },
  create: (body: { name: string; destination_url: string }) =>
    apiFetch<TriggerLink>(BASE, { method: "POST", body: JSON.stringify(body) }),
  update: (id: string, body: { name?: string; destination_url?: string }) =>
    apiFetch<TriggerLink>(`${BASE}/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  remove: (id: string, force = false) =>
    apiFetch<{ deleted: boolean; id: string }>(`${BASE}/${id}${force ? "?force=true" : ""}`, {
      method: "DELETE",
    }),
  analytics: (id: string, days = 30) =>
    apiFetch<TriggerLinkAnalytics>(`${BASE}/${id}/analytics?days=${days}`),
};
