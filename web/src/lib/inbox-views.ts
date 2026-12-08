import { apiFetch, getActiveOrgId } from "@/lib/api";

export type ViewMode = "all" | "unread" | "read" | "starred" | "recents";

export type ViewDirection = "inbound" | "outbound";

export interface ViewFilters {
  view?: ViewMode;
  assigned_to?: string | null;
  tags?: string[];
  channel?: string | null;
  direction?: ViewDirection | null;
}

export interface InboxView {
  id: string;
  name: string;
  icon?: string | null;
  filters: ViewFilters;
  position: number;
  system: boolean;
}

export type ViewCounts = Record<string, number>;

export type SlaState = "ok" | "due_soon" | "overdue";

export type InboxScope = "mine" | "team" | "unassigned";

export type InboxSort = "newest" | "oldest" | "unread" | "name";

export interface InboxFilter {
  channel?: "sms" | "email" | null;
  assignedTo?: string | null;
  tag?: string | null;
  unreadOnly?: boolean;
}

export const EMPTY_INBOX_FILTER: InboxFilter = {
  channel: null,
  assignedTo: null,
  tag: null,
  unreadOnly: false,
};

export function inboxFilterActiveCount(f: InboxFilter): number {
  let n = 0;
  if (f.channel) n++;
  if (f.assignedTo) n++;
  if (f.tag) n++;
  if (f.unreadOnly) n++;
  return n;
}

export interface ConversationSummary {
  id: string;
  contact_id: string;
  contact_name: string;
  contact_company?: string | null;
  contact_phone: string | null;
  contact_email?: string | null;
  channel: string;
  last_message_at: string | null;
  last_message_preview: string | null;
  unread_count: number;
  status: string;
  starred: boolean;

  assigned_to?: string | null;

  sla_state?: SlaState | null;
}

export interface StaffMember {
  user_id: string;
  email: string | null;
  role: string;
  created_at?: string | null;
}

export interface OrgTag {
  id: string;
  name: string;
  color?: string | null;
}

export function conversationDisplayName(c: {
  contact_name?: string | null;
  contact_company?: string | null;
  contact_phone?: string | null;
}): string {
  const company = c.contact_company?.trim();
  if (company) return company;

  const phone = c.contact_phone?.trim() || null;
  const name = c.contact_name?.trim() || null;
  if (name && name !== phone) return name;

  return name || phone || "Unknown";
}

export interface SlaConfig {
  response_minutes: number;
  enabled: boolean;
  warning_ratio: number;
}

export interface ConversationListResponse {
  conversations: ConversationSummary[];
  total: number;
  limit: number;
  offset: number;
}

export const SYSTEM_VIEW_IDS = [
  "sys_unread",
  "sys_recents",
  "sys_starred",
  "sys_all",
] as const;

export const inboxViewsApi = {
  list: (signal?: AbortSignal) =>
    apiFetch<InboxView[]>("/api/v1/conversations/views", { signal }),

  counts: (signal?: AbortSignal) =>
    apiFetch<ViewCounts>("/api/v1/conversations/views/counts", { signal }),

  replace: (views: InboxView[]) =>
    apiFetch<InboxView[]>("/api/v1/conversations/views", {
      method: "PUT",
      body: JSON.stringify(views),
    }),

  conversations: (
    params: {
      view_id?: string;
      limit?: number;
      offset?: number;
      search?: string;
      scope?: InboxScope;
      overdue?: boolean;
      sort?: InboxSort;
      channel?: string | null;
      assigned_to?: string | null;
      tag?: string | null;
    },
    signal?: AbortSignal
  ) => {
    const q = new URLSearchParams();
    q.set("limit", String(params.limit ?? 50));
    if (params.offset) q.set("offset", String(params.offset));
    if (params.view_id) q.set("view_id", params.view_id);
    if (params.search) q.set("search", params.search);
    if (params.scope) q.set("scope", params.scope);
    if (params.overdue) q.set("overdue", "true");

    if (params.sort && params.sort !== "newest") q.set("sort", params.sort);
    if (params.channel) q.set("channel", params.channel);
    if (params.assigned_to) q.set("assigned_to", params.assigned_to);
    if (params.tag) q.set("tag", params.tag);
    return apiFetch<ConversationListResponse>(
      `/api/v1/conversations?${q.toString()}`,
      { signal }
    );
  },

  star: (id: string, value: boolean) =>
    apiFetch<ConversationSummary>(`/api/v1/conversations/${id}/star`, {
      method: value ? "POST" : "DELETE",
    }),

  setRead: (id: string, read: boolean) =>
    apiFetch<ConversationSummary>(
      `/api/v1/conversations/${id}/${read ? "read" : "unread"}`,
      { method: "POST" }
    ),

  assign: (id: string, assignedTo: string | null) =>
    apiFetch<ConversationSummary>(`/api/v1/conversations/${id}/assign`, {
      method: "POST",
      body: JSON.stringify({ assigned_to: assignedTo }),
    }),

  archive: (id: string, archived: boolean) =>
    apiFetch<ConversationSummary>(`/api/v1/conversations/${id}/archive`, {
      method: "POST",
      body: JSON.stringify({ archived }),
    }),

  staff: (signal?: AbortSignal) =>
    apiFetch<StaffMember[]>("/api/v1/staff", { signal }),

  tags: (signal?: AbortSignal) =>
    apiFetch<OrgTag[]>("/api/v1/tags", { signal }),

  getSla: (signal?: AbortSignal) =>
    apiFetch<SlaConfig>("/api/v1/conversations/sla", { signal }),

  putSla: (patch: Partial<SlaConfig>) =>
    apiFetch<SlaConfig>("/api/v1/conversations/sla", {
      method: "PUT",
      body: JSON.stringify(patch),
    }),

  overdueCount: (signal?: AbortSignal) =>
    apiFetch<{ count: number }>("/api/v1/conversations/overdue/count", {
      signal,
    }),
};

function lastViewKey(explicitOrg?: string | null): string | null {

  const org = explicitOrg !== undefined ? explicitOrg : getActiveOrgId();
  return org ? `inbox_last_view:${org}` : null;
}

export function loadLastView(explicitOrg?: string | null): string | null {
  if (typeof window === "undefined") return null;
  const key = lastViewKey(explicitOrg);
  if (!key) return null;
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function saveLastView(viewId: string, explicitOrg?: string | null): void {
  if (typeof window === "undefined") return;
  const key = lastViewKey(explicitOrg);
  if (!key) return;
  try {
    window.localStorage.setItem(key, viewId);
  } catch {

  }
}

const SORT_VALUES: readonly InboxSort[] = ["newest", "oldest", "unread", "name"];

function lastSortKey(explicitOrg?: string | null): string | null {
  const org = explicitOrg !== undefined ? explicitOrg : getActiveOrgId();
  return org ? `inbox_sort:${org}` : null;
}

export function loadInboxSort(explicitOrg?: string | null): InboxSort {
  if (typeof window === "undefined") return "newest";
  const key = lastSortKey(explicitOrg);
  if (!key) return "newest";
  try {
    const raw = window.localStorage.getItem(key) as InboxSort | null;
    return raw && SORT_VALUES.includes(raw) ? raw : "newest";
  } catch {
    return "newest";
  }
}

export function saveInboxSort(sort: InboxSort, explicitOrg?: string | null): void {
  if (typeof window === "undefined") return;
  const key = lastSortKey(explicitOrg);
  if (!key) return;
  try {
    window.localStorage.setItem(key, sort);
  } catch {

  }
}
