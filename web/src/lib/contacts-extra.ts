import { apiFetch, getActiveOrgId } from "@/lib/api";
import type { FilterQuery } from "@/lib/smart-list";

const orgHeaders = (orgId?: string | null): HeadersInit => {
  const id = orgId === undefined ? getActiveOrgId() : orgId;
  return id ? { "X-Org-Id": id } : {};
};

const orgGet = () => ({ headers: orgHeaders() }) as const;
const post = (body: unknown, orgId?: string | null) =>
  ({ method: "POST", body: JSON.stringify(body), headers: orgHeaders(orgId) }) as const;
const patch = (body: unknown, orgId?: string | null) =>
  ({ method: "PATCH", body: JSON.stringify(body), headers: orgHeaders(orgId) }) as const;
const put = (body: unknown, orgId?: string | null) =>
  ({ method: "PUT", body: JSON.stringify(body), headers: orgHeaders(orgId) }) as const;

export interface BulkResult {
  requested: number;
  affected: number;
  skipped: number;
}

export interface TaskItem {
  id: string;
  title: string;
  due: string | null;
  done: boolean;
  contact_id: string | null;
  contact_name: string | null;
  actor: string;
  created_at: string;
}

export interface TaskListResponse {
  items: TaskItem[];
  total: number;
}

export interface CompanyRow {
  name: string;
  contact_count: number;
}

export interface CompanyListResponse {
  items: CompanyRow[];
  total: number;
}

export interface DraftItem {
  id: string;
  body: string;
  contact_id: string | null;
  contact_name: string | null;
  channel: string | null;
  bulk_draft: boolean;
  created_at: string;
}

export interface DraftListResponse {
  items: DraftItem[];
  total: number;
}

export interface SavedContactView {
  id: string;
  name: string;
  query: FilterQuery;
  q?: string;
  company?: string;
}

export interface SavedViewsResponse {
  views: SavedContactView[];
  revision?: string;
}

export type ContactsScopedRequest = typeof apiFetch;
export function createContactsExtraApi(request: ContactsScopedRequest = apiFetch) {
return {
  bulkTag: (
    contactIds: string[],
    name: string,
    action: "add" | "remove",
    orgId?: string | null
  ) =>
    apiFetch<BulkResult>(
      `/api/v1/contacts/bulk/tag`,
      post({ contact_ids: contactIds, name, action }, orgId)
    ),

  bulkSmsDraft: (contactIds: string[], body: string, orgId?: string | null) =>
    apiFetch<BulkResult>(
      `/api/v1/contacts/bulk/sms-draft`,
      post({ contact_ids: contactIds, body }, orgId)
    ),

  listTasks: (params?: {
    done?: boolean;
    bucket?: string;
    contactId?: string;
    limit?: number;
    offset?: number;
  }) => {
    const q = new URLSearchParams();
    if (params?.done !== undefined) q.set("done", String(params.done));
    if (params?.bucket) q.set("bucket", params.bucket);
    if (params?.contactId) q.set("contact_id", params.contactId);
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    if (params?.offset !== undefined) q.set("offset", String(params.offset));
    const qs = q.toString();
    return request<TaskListResponse>(
      `/api/v1/contacts/list/tasks${qs ? `?${qs}` : ""}`,
      orgGet()
    );
  },

  setTaskDone: (taskId: string, done: boolean) =>
    request<TaskItem>(`/api/v1/contacts/tasks/${taskId}`, patch({ done })),

  updateTask: (
    taskId: string,
    body: { done?: boolean; title?: string; due?: string | null }
  ) => request<TaskItem>(`/api/v1/contacts/tasks/${taskId}`, patch(body)),

  createTask: (contactId: string, title: string, due?: string | null) =>
    request(`/api/v1/contacts/${contactId}/tasks`, post({ title, due: due || null })),

  listCompanies: (params?: { q?: string; limit?: number; offset?: number }) => {
    const sp = new URLSearchParams();
    if (params?.q) sp.set("q", params.q);
    if (params?.limit !== undefined) sp.set("limit", String(params.limit));
    if (params?.offset !== undefined) sp.set("offset", String(params.offset));
    const qs = sp.toString();
    return apiFetch<CompanyListResponse>(
      `/api/v1/contacts/list/companies${qs ? `?${qs}` : ""}`,
      orgGet()
    );
  },

  listDrafts: (params?: { contactId?: string; limit?: number; offset?: number }) => {
    const sp = new URLSearchParams();
    if (params?.contactId) sp.set("contact_id", params.contactId);
    if (params?.limit !== undefined) sp.set("limit", String(params.limit));
    if (params?.offset !== undefined) sp.set("offset", String(params.offset));
    const qs = sp.toString();
    return request<DraftListResponse>(
      `/api/v1/contacts/list/drafts${qs ? `?${qs}` : ""}`,
      orgGet()
    );
  },

  listViews: () => apiFetch<SavedViewsResponse>(`/api/v1/contacts/views`, orgGet()),

  replaceViews: (views: SavedContactView[], expectedRevision?: string | null) => {
    if (!expectedRevision) {
      return Promise.reject(
        new Error("Saved views have not loaded; refuse to overwrite.")
      );
    }
    return apiFetch<SavedViewsResponse>(
      `/api/v1/contacts/views`,
      put({ views, expected_revision: expectedRevision })
    );
  },
};
}
export const contactsExtraApi = createContactsExtraApi();
