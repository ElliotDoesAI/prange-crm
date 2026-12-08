import { apiFetch } from "./api";
export interface AuditRow {
  id: string;
  actor_user_id: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
  meta: Record<string, unknown>;
  created_at: string | null;
}
export interface AuditPage {
  items: AuditRow[];
  total: number;
  limit: number;
  offset: number;
}
export interface AuditFacets {
  actions: string[];
  actors: string[];
}
export interface AuditQuery {
  action?: string;
  actor?: string;
  target_type?: string;
  since?: string;
  until?: string;
  limit?: number;
  offset?: number;
}
function toQuery(q: AuditQuery): string {
  const p = new URLSearchParams();
  if (q.action) p.set("action", q.action);
  if (q.actor) p.set("actor", q.actor);
  if (q.target_type) p.set("target_type", q.target_type);
  if (q.since) p.set("since", q.since);
  if (q.until) p.set("until", q.until);
  if (q.limit != null) p.set("limit", String(q.limit));
  if (q.offset != null) p.set("offset", String(q.offset));
  const s = p.toString();
  return s ? `?${s}` : "";
}
export const auditApi = {
  list: async (q: AuditQuery, signal?: AbortSignal): Promise<AuditPage> => {
    const r = await apiFetch<AuditPage | AuditRow[]>(
      `/api/v1/audit-log${toQuery(q)}`,
      { signal },
    );
    if (Array.isArray(r)) {
      return {
        items: r,
        total: r.length,
        limit: q.limit ?? 50,
        offset: q.offset ?? 0,
      };
    }
    return r;
  },
  facets: (signal?: AbortSignal) =>
    apiFetch<AuditFacets>(`/api/v1/audit-log/facets`, { signal }),
  exportPath: (q: AuditQuery) => {
    const { limit: _l, offset: _o, ...rest } = q;
    void _l;
    void _o;
    return `/api/v1/audit-log/export${toQuery(rest)}`;
  },
};
export function actionLabel(action: string): string {
  if (!action) return "";
  const s = action.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}
