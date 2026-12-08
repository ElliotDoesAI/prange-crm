import { ApiError, apiBlob, apiFetch, apiUpload } from "./api";
import { createClient } from "./supabase/client";
export interface TeamChannel {
  id: string;
  name: string;
  display_name: string;
  description: string | null;
  kind: string;
  is_private: boolean;
  is_archived: boolean;
  purpose: string | null;
  category: string | null;
  sort_order: number;
  created_at: string | null;
  unread?: number;
}
export interface TeamDm extends TeamChannel {
  peer_principal: string | null;
  peer_email: string | null;
}
export interface TeamMessage {
  id: string;
  seq: number;
  channel_id: string;
  thread_root_id: string | null;
  author: string;
  author_name: string | null;
  is_bot: boolean;
  body: string | null;
  attachments: TeamAttachment[];
  mentions: string[];
  meta: Record<string, unknown>;
  edited_at: string | null;
  deleted_at: string | null;
  created_at: string | null;
}
export interface TeamAttachment {
  fallback?: string;
  color?: string;
  title?: string;
  text?: string;
  fields?: {
    short?: boolean;
    title?: string;
    value?: string;
  }[];
  type?: "image" | "file";
  url?: string;
  filename?: string | null;
  size?: number;
  content_type?: string | null;
}
export async function fetchAttachmentBlob(a: TeamAttachment): Promise<Blob> {
  if (!a.url) throw new Error("attachment has no url");
  if (/^https?:\/\//i.test(a.url)) {
    const res = await fetch(a.url);
    if (!res.ok)
      throw new ApiError(res.status, `attachment fetch failed (${res.status})`);
    return res.blob();
  }
  if (!/^\/api\/v1\/team\/attachments\/[a-zA-Z0-9-]+$/.test(a.url))
    throw new Error("Invalid attachment path");
  return apiBlob(a.url);
}
export interface DirectoryEntry {
  principal: string;
  name: string;
  email?: string | null;
  is_self?: boolean;
  is_bot?: boolean;
}
export type TeamIdentityContext = {
  userId: string;
  teamOrgId: string;
};
type TeamFetch = <T>(path: string, options?: RequestInit) => Promise<T>;
type TeamUpload = <T>(path: string, form: FormData) => Promise<T>;
function buildTeamApi(fetchFn: TeamFetch, uploadFn: TeamUpload) {
  return {
    listChannels: () =>
      fetchFn<{
        channels: TeamChannel[];
      }>("/api/v1/team/channels"),
    createChannel: (body: {
      name: string;
      display_name?: string;
      description?: string;
      is_private?: boolean;
    }) =>
      fetchFn<TeamChannel>("/api/v1/team/channels", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    updateChannel: (
      channelId: string,
      body: {
        display_name?: string;
        description?: string;
        is_archived?: boolean;
        category?: string | null;
        sort_order?: number;
      },
    ) =>
      fetchFn<TeamChannel>(`/api/v1/team/channels/${channelId}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    deleteChannel: (channelId: string) =>
      fetchFn<void>(`/api/v1/team/channels/${channelId}`, { method: "DELETE" }),
    getMessages: (
      channelId: string,
      opts: {
        after_seq?: number;
        before_seq?: number;
        thread_root_id?: string;
        include_replies?: boolean;
        limit?: number;
      } = {},
    ) => {
      const q = new URLSearchParams();
      if (opts.after_seq != null) q.set("after_seq", String(opts.after_seq));
      if (opts.before_seq != null) q.set("before_seq", String(opts.before_seq));
      if (opts.thread_root_id) q.set("thread_root_id", opts.thread_root_id);
      if (opts.include_replies) q.set("include_replies", "true");
      if (opts.limit != null) q.set("limit", String(opts.limit));
      const qs = q.toString();
      return fetchFn<{
        messages: TeamMessage[];
      }>(`/api/v1/team/channels/${channelId}/messages${qs ? `?${qs}` : ""}`);
    },
    postMessage: (
      channelId: string,
      body: {
        body?: string;
        thread_root_id?: string;
        attachments?: TeamAttachment[];
      },
    ) =>
      fetchFn<TeamMessage>(`/api/v1/team/channels/${channelId}/messages`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    uploadFile: (channelId: string, file: File) => {
      const form = new FormData();
      form.append("file", file);
      return uploadFn<{
        attachment: TeamAttachment;
      }>(`/api/v1/team/channels/${channelId}/upload`, form);
    },
    editMessage: (messageId: string, body: string) =>
      fetchFn<TeamMessage>(`/api/v1/team/messages/${messageId}`, {
        method: "PATCH",
        body: JSON.stringify({ body }),
      }),
    deleteMessage: (messageId: string) =>
      fetchFn<void>(`/api/v1/team/messages/${messageId}`, { method: "DELETE" }),
    markRead: (channelId: string, seq: number) =>
      fetchFn<{
        ok: boolean;
      }>(`/api/v1/team/channels/${channelId}/read`, {
        method: "POST",
        body: JSON.stringify({ seq }),
      }),
    search: (q: string) =>
      fetchFn<{
        results: TeamMessage[];
      }>(`/api/v1/team/search?q=${encodeURIComponent(q)}`),
    directory: () =>
      fetchFn<{
        members: DirectoryEntry[];
      }>("/api/v1/team/directory"),
    getContext: () =>
      fetchFn<{
        user_id: string;
        principal: string;
        team_org_id: string;
      }>("/api/v1/team/context"),
    listDms: () =>
      fetchFn<{
        dms: TeamDm[];
      }>("/api/v1/team/dms"),
    createDm: (userId: string) =>
      fetchFn<TeamDm>("/api/v1/team/dms", {
        method: "POST",
        body: JSON.stringify({ user_id: userId }),
      }),
  };
}
export const teamApi = buildTeamApi(apiFetch, apiUpload);
export function createTeamClient(identity: TeamIdentityContext) {
  async function pinAuth(): Promise<Record<string, string>> {
    const supabase = createClient();
    const {
      data: { session },
    } = await supabase.auth.getSession();
    const uid = session?.user?.id;
    if (!session?.access_token || !uid || uid !== identity.userId) {
      throw new ApiError(401, "Team identity changed");
    }
    return { Authorization: `Bearer ${session.access_token}` };
  }
  const fetchPinned: TeamFetch = async (path, options) => {
    const pin = await pinAuth();
    return apiFetch(path, {
      ...options,
      headers: {
        ...(options?.headers as Record<string, string> | undefined),
        ...pin,
      },
    });
  };
  const uploadPinned: TeamUpload = async (path, form) => {
    const pin = await pinAuth();
    return apiUpload(path, form, { headers: pin });
  };
  return { identity, ...buildTeamApi(fetchPinned, uploadPinned) };
}
