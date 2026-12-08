import { Platform, Share } from "react-native";

import { apiFetch } from "@/lib/api";
import { API_URL } from "@/lib/env";
import { supabase } from "@/lib/supabase";
import { getActiveOrgId } from "@/lib/api";
import type {
  TeamAttachment,
  TeamChannel,
  TeamDirectoryMember,
  TeamMessage,
} from "@/lib/types";

export const teamApi = {
  /**
   * Hand-built auth headers (Bearer + X-Org-Id) shared by the
   * multipart uploader and attachment byte-fetches - apiFetch forces a JSON
   * content-type, these calls must not carry one.
   */
  async buildAuthHeaders(): Promise<Record<string, string>> {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) throw new Error("Not authenticated");
    const headers: Record<string, string> = {
      Authorization: `Bearer ${session.access_token}`,
    };
    const orgId = getActiveOrgId();
    if (orgId) headers["X-Org-Id"] = orgId;
    return headers;
  },

  /** Channels the caller can see, each with a per-principal unread count. */
  async listChannels(): Promise<TeamChannel[]> {
    const r = await apiFetch<{ channels: TeamChannel[] }>("/api/v1/team/channels");
    return Array.isArray(r?.channels) ? r.channels : [];
  },

  /** The caller's DM channels, each labelled by the other participant + unread. */
  async listDms(): Promise<TeamChannel[]> {
    const r = await apiFetch<{ dms: TeamChannel[] }>("/api/v1/team/dms");
    return Array.isArray(r?.dms) ? r.dms : [];
  },

  /** Find-or-create a 1:1 DM channel with another team member. */
  async createDm(userId: string): Promise<TeamChannel> {
    return apiFetch<TeamChannel>("/api/v1/team/dms", {
      method: "POST",
      body: JSON.stringify({ user_id: userId }),
    });
  },

  async listMessages(
    channelId: string,
    opts?: { afterSeq?: number; beforeSeq?: number; limit?: number; threadRootId?: string },
    signal?: AbortSignal
  ): Promise<TeamMessage[]> {
    const qs = new URLSearchParams();
    if (opts?.afterSeq != null) qs.set("after_seq", String(opts.afterSeq));
    if (opts?.beforeSeq != null) qs.set("before_seq", String(opts.beforeSeq));
    if (opts?.limit != null) qs.set("limit", String(opts.limit));
    if (opts?.threadRootId) qs.set("thread_root_id", opts.threadRootId);
    const tail = qs.toString();
    const r = await apiFetch<{ messages: TeamMessage[] }>(
      `/api/v1/team/channels/${channelId}/messages${tail ? `?${tail}` : ""}`,
      { signal }
    );
    return Array.isArray(r?.messages) ? r.messages : [];
  },

  /** Post a message (text and/or attachments). */
  async postMessage(
    channelId: string,
    payload: { body?: string; attachments?: TeamAttachment[]; threadRootId?: string }
  ): Promise<TeamMessage> {
    return apiFetch<TeamMessage>(`/api/v1/team/channels/${channelId}/messages`, {
      method: "POST",
      body: JSON.stringify({
        body: payload.body,
        attachments: payload.attachments,
        thread_root_id: payload.threadRootId,
      }),
    });
  },

  /** Mark the channel read up to `seq` (clears the unread badge). */
  async markRead(channelId: string, seq: number): Promise<void> {
    await apiFetch(`/api/v1/team/channels/${channelId}/read`, {
      method: "POST",
      body: JSON.stringify({ seq }),
    });
  },

  /** Mute/unmute a channel's push (mentions/DMs still notify). */
  async setMute(channelId: string, muted: boolean): Promise<void> {
    await apiFetch(`/api/v1/team/channels/${channelId}/mute`, {
      method: "POST",
      body: JSON.stringify({ muted }),
    });
  },

  async directory(): Promise<TeamDirectoryMember[]> {
    const r = await apiFetch<{ members: TeamDirectoryMember[] }>("/api/v1/team/directory");
    return Array.isArray(r?.members) ? r.members : [];
  },

  /**
   * Upload a file/image to a channel and return the attachment record (which the
   * caller then includes in postMessage). Multipart - can't go through apiFetch
   * (which forces a JSON content-type), so we hand-build the request with the same
   * Bearer + X-Org-Id headers.
   */
  async uploadAttachment(
    channelId: string,
    file: { uri: string; name: string; mimeType?: string | null }
  ): Promise<TeamAttachment> {
    const headers = await this.buildAuthHeaders();
    // NB: deliberately NO Content-Type - fetch sets the multipart boundary itself.

    const form = new FormData();
    // On native, RN's FormData accepts the {uri,name,type} blob shape; on web we
    // fetch the (object/data) URI into a real Blob so the multipart part is valid.
    if (Platform.OS === "web") {
      const blob = await (await fetch(file.uri)).blob();
      form.append("file", blob, file.name);
    } else {
      // @ts-expect-error - RN FormData accepts this file descriptor at runtime.
      form.append("file", {
        uri: file.uri,
        name: file.name,
        type: file.mimeType || "application/octet-stream",
      });
    }

    const res = await fetch(`${API_URL}/api/v1/team/channels/${channelId}/upload`, {
      method: "POST",
      headers,
      body: form,
    });
    if (!res.ok) {
      const body = await res.text().catch(() => "");
      throw new Error(`Upload failed (${res.status}): ${body}`);
    }
    const json = (await res.json()) as { attachment: TeamAttachment };
    return json.attachment;
  },

  /** Send authorization headers only to the configured API origin. */
  async fetchAttachmentObjectUrl(a: TeamAttachment): Promise<string> {
    if (!a.url) throw new Error("attachment has no url");
    const target = new URL(a.url, API_URL);
    if (target.origin !== new URL(API_URL).origin ||
        !target.pathname.startsWith("/api/v1/team/attachments/")) {
      throw new Error("Invalid attachment URL");
    }
    const res = await fetch(target.toString(), { headers: await this.buildAuthHeaders() });
    if (!res.ok) throw new Error(`Attachment fetch failed (${res.status})`);
    const contentType =
      res.headers.get("content-type") || a.content_type || "application/octet-stream";
    const bytes = new Uint8Array(await res.arrayBuffer());
    if (
      typeof Blob !== "undefined" &&
      typeof URL?.createObjectURL === "function"
    ) {
      return URL.createObjectURL(new Blob([bytes], { type: contentType }));
    }
    return `data:${contentType};base64,${base64FromBytes(bytes)}`;
  },

  /** Open/download an attachment's resolved bytes. Web: programmatic <a download>
   * click on an object URL. Native: OS share sheet with the data URI. Either way
   * the raw attachment URL never reaches the DOM or the OS. */
  async downloadAttachment(a: TeamAttachment): Promise<void> {
    const uri = await this.fetchAttachmentObjectUrl(a);
    if (Platform.OS === "web") {
      // RN-web runs in a real browser: anchor-download the object URL.
      const doc = globalThis.document;
      if (!doc) throw new Error("downloads require a browser environment");
      const anchor = doc.createElement("a");
      anchor.href = uri;
      anchor.download = a.filename || "attachment";
      doc.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      return;
    }
    await Share.share({ title: a.filename || "attachment", url: uri, message: a.filename || undefined });
  },
};

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/** Dependency-free base64 (Hermes has no btoa); used only for native data URIs. */
function base64FromBytes(bytes: Uint8Array): string {
  let out = "";
  let i = 0;
  for (; i + 2 < bytes.length; i += 3) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2];
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + B64[n & 63];
  }
  const rem = bytes.length - i;
  if (rem === 1) {
    const n = bytes[i] << 16;
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + "==";
  } else if (rem === 2) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8);
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + "=";
  }
  return out;
}
