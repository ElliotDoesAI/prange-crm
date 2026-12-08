
import { Platform } from "react-native";

import {
  apiFetch,
  getActiveOrgId,
} from "@/lib/api";
import { API_URL } from "@/lib/env";
import { supabase } from "@/lib/supabase";
import type {
  ChecklistItem,
  DispatchFeed,
  Job,
  JobListResponse,
  JobStatus,
  JobVisit,
  JobVisitListResponse,
  JobVisitStatus,
  MyDayResponse,
} from "@/lib/types";

// --------------------------------------------------------------------------- //
// Typed API surface (org-scoped via apiFetch).
// --------------------------------------------------------------------------- //
function qs(params: Record<string, string | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") sp.set(k, v);
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const jobsApi = {
  list: (opts: { status?: string; contact_id?: string } = {}, signal?: AbortSignal) =>
    apiFetch<JobListResponse>(
      `/api/v1/jobs${qs({ status: opts.status, contact_id: opts.contact_id })}`,
      { signal }
    ),
  get: (id: string, signal?: AbortSignal) =>
    apiFetch<Job>(`/api/v1/jobs/${id}`, { signal }),
  /** PATCH a job's status (the supported job-level action on the phone). */
  updateStatus: (id: string, status: JobStatus) =>
    apiFetch<Job>(`/api/v1/jobs/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  listVisits: (jobId: string, signal?: AbortSignal) =>
    apiFetch<JobVisitListResponse>(`/api/v1/jobs/${jobId}/visits`, { signal }),
  /** GET one visit's full field-execution detail (status/photos/checklist/notes). */
  getVisit: (jobId: string, visitId: string, signal?: AbortSignal) =>
    apiFetch<JobVisit>(`/api/v1/jobs/${jobId}/visits/${visitId}`, { signal }),
  /**
   * PATCH a visit - flip status (mark complete = 'done' stamps completion server-side),
   * append a note, and/or set the on-site checklist. The crew's field actions ride here.
   */
  updateVisit: (
    jobId: string,
    visitId: string,
    body: {
      status?: JobVisitStatus;
      notes?: string | null;
      checklist?: ChecklistItem[];
    }
  ) =>
    apiFetch<JobVisit>(`/api/v1/jobs/${jobId}/visits/${visitId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  /** GET the logged-in member's visits for a day ('My Day' feed). */
  myDay: (date: string, signal?: AbortSignal) =>
    apiFetch<MyDayResponse>(`/api/v1/jobs/visits/my-day${qs({ date })}`, { signal }),
  dispatch: (date: string, signal?: AbortSignal) =>
    apiFetch<DispatchFeed>(`/api/v1/jobs/dispatch${qs({ date })}`, { signal }),

  /**
   * Upload a before/after field photo to a visit (multipart). Can't ride `apiFetch`
   * (which forces JSON) - hand-builds FormData with the SAME auth headers so
   * org-scoping holds (mirrors teamApi.uploadAttachment). The image is EXIF
   * auto-oriented server-side before storage. Returns the updated visit.
   */
  async uploadVisitPhoto(
    jobId: string,
    visitId: string,
    file: { uri: string; name: string; mimeType?: string | null },
    opts: { caption?: string; slot?: "before" | "after" | "other" } = {}
  ): Promise<JobVisit> {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) throw new Error("Not authenticated");

    const headers: Record<string, string> = {
      Authorization: `Bearer ${session.access_token}`,
      // NB: NO Content-Type - fetch sets the multipart boundary itself.
    };
    const orgId = getActiveOrgId();
    if (orgId) headers["X-Org-Id"] = orgId;

    const form = new FormData();
    if (Platform.OS === "web") {
      const blob = await (await fetch(file.uri)).blob();
      form.append("file", blob, file.name);
    } else {
      // @ts-expect-error - RN FormData accepts this file descriptor at runtime.
      form.append("file", {
        uri: file.uri,
        name: file.name,
        type: file.mimeType || "image/jpeg",
      });
    }
    if (opts.caption) form.append("caption", opts.caption);
    form.append("slot", opts.slot || "other");

    const res = await fetch(
      `${API_URL}/api/v1/jobs/${jobId}/visits/${visitId}/photos`,
      { method: "POST", headers, body: form }
    );
    if (!res.ok) {
      const body = await res.text().catch(() => "");
      throw new Error(`Photo upload failed (${res.status}): ${body}`);
    }
    return (await res.json()) as JobVisit;
  },
};

/** Count of ticked checklist items, e.g. "2/5". */
export function checklistProgress(items: ChecklistItem[] | undefined): string {
  const list = items ?? [];
  if (list.length === 0) return "";
  return `${list.filter((i) => i.done).length}/${list.length}`;
}

// --------------------------------------------------------------------------- //
// Display helpers.
// --------------------------------------------------------------------------- //
/** `in_progress` → `In progress`. */
export function humanizeStatus(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");
}

/** A status → { bg, fg } chip tint (mirrors the web JOB_TONE / VISIT_TONE intent). */
export function statusTint(status: string): { bg: string; fg: string } {
  switch (status) {
    case "scheduled":
      return { bg: "#DBEAFE", fg: "#1D4ED8" }; // blue
    case "in_progress":
      return { bg: "#fffbeb", fg: "#B45309" }; // amber
    case "done":
      return { bg: "#D1FAE5", fg: "#047857" }; // green
    case "invoiced":
      return { bg: "#EDE9FE", fg: "#6D28D9" }; // violet
    case "cancelled":
      return { bg: "#F1F5F9", fg: "#64748B" }; // neutral
    default:
      return { bg: "#F1F5F9", fg: "#64748B" };
  }
}

/** Today's date as YYYY-MM-DD (the dispatch feed's `date` param is a UTC day). */
export function todayDateStr(): string {
  return new Date().toISOString().slice(0, 10);
}

/** Build a tap-to-open-maps URL for an address (Apple Maps on iOS, Google elsewhere). */
export function mapsUrl(address: string): string {
  const q = encodeURIComponent(address);
  return Platform.OS === "ios"
    ? `http://maps.apple.com/?q=${q}`
    : `https://www.google.com/maps/search/?api=1&query=${q}`;
}

/** Friendly time, e.g. `1:30 PM`. */
export function fmtTime(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
}

/** Friendly date, e.g. `Mon, Jun 22`. */
export function fmtDay(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}
