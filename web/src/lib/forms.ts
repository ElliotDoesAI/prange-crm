import { apiFetch } from "@/lib/api";

export * from "./forms-public";
import type {
  FormListItem,
  FormDetail,
  FormSchema,
  FormSettings,
  FormSubmissionRow,
  FormAnalytics,
} from "./forms-public";

const BASE = "/api/v1/forms";

export const formsApi = {
  list: () => apiFetch<FormListItem[]>(BASE),
  create: (name: string) =>
    apiFetch<FormDetail>(BASE, { method: "POST", body: JSON.stringify({ name }) }),
  get: (id: string) => apiFetch<FormDetail>(`${BASE}/${id}`),
  update: (
    id: string,
    body: { name?: string; status?: string; schema?: FormSchema; settings?: Partial<FormSettings> }
  ) => apiFetch<FormDetail>(`${BASE}/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  publish: (id: string) => apiFetch<FormDetail>(`${BASE}/${id}/publish`, { method: "POST" }),
  unpublish: (id: string) => apiFetch<FormDetail>(`${BASE}/${id}/unpublish`, { method: "POST" }),
  remove: (id: string) => apiFetch<{ deleted: boolean; id: string }>(`${BASE}/${id}`, { method: "DELETE" }),
  submissions: (id: string, params?: { limit?: number; offset?: number; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.offset) qs.set("offset", String(params.offset));
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<FormSubmissionRow[]>(`${BASE}/${id}/submissions${suffix}`);
  },
  analytics: (id: string, days = 30) =>
    apiFetch<FormAnalytics>(`${BASE}/${id}/analytics?days=${days}`),
};
