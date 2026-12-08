import { apiFetch } from "@/lib/api";
export interface NotificationItem {
  id: string;
  kind: string;
  title: string;
  body: string;
  href: string;
  created_at: string;
  contact_id: string | null;
  read: boolean;
}
export interface NotificationListResponse {
  notifications: NotificationItem[];
  total: number;
  limit: number;
  offset: number;
}
export interface UnreadCountResponse {
  unread: number;
}
export interface MarkReadResponse {
  unread: number;
  read_at: string;
}
export const notificationsApi = {
  list: (
    params: {
      limit?: number;
      offset?: number;
    } = {},
    signal?: AbortSignal,
  ) => {
    const q = new URLSearchParams();
    q.set("limit", String(params.limit ?? 20));
    if (params.offset) q.set("offset", String(params.offset));
    return apiFetch<NotificationListResponse>(
      `/api/v1/notifications?${q.toString()}`,
      { signal },
    );
  },
  unreadCount: (signal?: AbortSignal) =>
    apiFetch<UnreadCountResponse>("/api/v1/notifications/unread-count", {
      signal,
    }),
  markRead: () =>
    apiFetch<MarkReadResponse>("/api/v1/notifications/read", {
      method: "POST",
      body: JSON.stringify({}),
    }),
};
