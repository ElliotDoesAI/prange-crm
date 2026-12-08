"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ScrollText, Download, X, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import { SettingsHeading } from "@/components/settings-heading";
import { ContentState } from "@/components/ui/content-state";
import { usePageData } from "@/lib/use-page-data";
import { apiFetch, apiDownload } from "@/lib/api";
import {
  auditApi,
  actionLabel,
  type AuditQuery,
  type AuditPage,
} from "@/lib/audit";
import { isAgencyAdmin, useMe } from "@/lib/use-me";
import { toast } from "@/components/ui/sonner";
const ALL = "__all__";
const PAGE_SIZE = 50;
interface StaffMember {
  user_id: string;
  email: string | null;
  role: string;
}
function fmtTime(iso: string | null): string {
  if (!iso) return " - ";
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
function metaSummary(meta: Record<string, unknown>): string {
  const keys = Object.keys(meta || {});
  if (keys.length === 0) return "";
  return keys
    .slice(0, 4)
    .map((k) => `${k}: ${String((meta as Record<string, unknown>)[k])}`)
    .join(" · ");
}
export default function AuditLogsPage() {
  const { me } = useMe();
  const isAdmin =
    isAgencyAdmin(me) || me?.role === "owner" || me?.role === "admin";
  const [action, setAction] = useState<string>(ALL);
  const [actor, setActor] = useState<string>(ALL);
  const [since, setSince] = useState<string>("");
  const [until, setUntil] = useState<string>("");
  const [offset, setOffset] = useState<number>(0);
  const [actions, setActions] = useState<string[]>([]);
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const emailFor = useCallback(
    (uid: string) =>
      staff.find((s) => s.user_id === uid)?.email || `${uid.slice(0, 8)}…`,
    [staff],
  );
  useEffect(() => {
    if (!isAdmin) return;
    let live = true;
    (async () => {
      try {
        const facets = await auditApi.facets();
        if (live) setActions(facets.actions);
      } catch {}
      try {
        const members = await apiFetch<StaffMember[]>("/api/v1/staff");
        if (live) setStaff(members);
      } catch {}
    })();
    return () => {
      live = false;
    };
  }, [isAdmin]);
  const query: AuditQuery = useMemo(
    () => ({
      action: action === ALL ? undefined : action,
      actor: actor === ALL ? undefined : actor,
      since: since || undefined,
      until: until || undefined,
      limit: PAGE_SIZE,
      offset,
    }),
    [action, actor, since, until, offset],
  );
  const queryKey = JSON.stringify(query);
  const state = usePageData<AuditPage>({
    cacheKey: "app/dashboard/settings/audit-logs/page.tsx#1",
    deps: [queryKey, isAdmin ? 1 : 0],
    fetcher: (signal) =>
      isAdmin
        ? auditApi.list(query, signal)
        : Promise.resolve({ items: [], total: 0, limit: PAGE_SIZE, offset: 0 }),
    isEmpty: (d) => d.items.length === 0,
  });
  const resetFilters = () => {
    setAction(ALL);
    setActor(ALL);
    setSince("");
    setUntil("");
    setOffset(0);
  };
  const handleExport = async () => {
    try {
      await apiDownload(auditApi.exportPath(query), "audit-log.csv");
    } catch {
      toast.error("Export failed");
    }
  };
  if (me && !isAdmin) {
    return (
      <div className="w-full space-y-6">
        <SettingsHeading label="Audit Logs" />
        <div className="flex flex-col items-center gap-2 rounded-xl border border-border bg-card py-12 text-center text-muted-foreground">
          <ShieldAlert className="size-6" />
          <p className="text-sm font-medium">Admins only</p>
          <p className="text-xs">
            Audit Logs are visible to owners and admins.
          </p>
        </div>
      </div>
    );
  }
  return (
    <div className="w-full space-y-6">
      <SettingsHeading
        label="Audit Logs"
        description="Workspace changes are recorded under the account that made them."
      />
      <section aria-label="Audit Logs">
        <div className="flex items-start justify-between gap-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
            <ScrollText className="size-4 text-muted-foreground" />
            Audit Logs
          </h3>
          <Button variant="outline" size="sm" onClick={handleExport}>
            <Download className="size-4" /> Export CSV
          </Button>
        </div>
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap items-end gap-2">
            <div className="space-y-1">
              <label className="text-xs font-medium text-muted-foreground">
                Action
              </label>
              <Select
                value={action}
                onValueChange={(v) => {
                  setAction(v);
                  setOffset(0);
                }}
              >
                <SelectTrigger className="w-48">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>All actions</SelectItem>
                  {actions.map((a) => (
                    <SelectItem key={a} value={a}>
                      {actionLabel(a)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-medium text-muted-foreground">
                Actor
              </label>
              <Select
                value={actor}
                onValueChange={(v) => {
                  setActor(v);
                  setOffset(0);
                }}
              >
                <SelectTrigger className="w-56">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>All actors</SelectItem>
                  {staff.map((s) => (
                    <SelectItem key={s.user_id} value={s.user_id}>
                      {s.email || s.user_id.slice(0, 8)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-medium text-muted-foreground">
                From
              </label>
              <Input
                type="date"
                value={since}
                onChange={(e) => {
                  setSince(e.target.value);
                  setOffset(0);
                }}
                className="w-40"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-muted-foreground">
                To
              </label>
              <Input
                type="date"
                value={until}
                onChange={(e) => {
                  setUntil(e.target.value);
                  setOffset(0);
                }}
                className="w-40"
              />
            </div>

            {(action !== ALL || actor !== ALL || since || until) && (
              <Button variant="ghost" size="sm" onClick={resetFilters}>
                <X className="size-4" /> Clear
              </Button>
            )}
          </div>

          <ContentState
            state={state}
            variant="table"
            skeletonRows={8}
            empty={{
              icon: <ScrollText className="size-5" />,
              title: "No audit activity yet",
            }}
          >
            {(page) => (
              <>
                <div className="overflow-x-auto rounded-md border">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead className="w-44">Timestamp</TableHead>
                        <TableHead>Action</TableHead>
                        <TableHead>Actor</TableHead>
                        <TableHead>Target</TableHead>
                        <TableHead>Details</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {page.items.map((r) => (
                        <TableRow key={r.id}>
                          <TableCell className="whitespace-nowrap text-xs text-muted-foreground">
                            {fmtTime(r.created_at)}
                          </TableCell>
                          <TableCell>
                            <Badge variant="secondary" className="font-normal">
                              {actionLabel(r.action)}
                            </Badge>
                          </TableCell>
                          <TableCell className="text-sm">
                            <span>{emailFor(r.actor_user_id)}</span>
                          </TableCell>
                          <TableCell className="text-xs text-muted-foreground">
                            {r.target_type ? (
                              <span>
                                {r.target_type}
                                {r.target_id
                                  ? ` · ${r.target_id.slice(0, 12)}`
                                  : ""}
                              </span>
                            ) : (
                              " - "
                            )}
                          </TableCell>
                          <TableCell className="max-w-xs truncate text-xs text-muted-foreground">
                            {metaSummary(r.meta)}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>

                <div className="flex items-center justify-between text-sm text-muted-foreground">
                  <span>
                    {page.total === 0
                      ? "0 results"
                      : `${page.offset + 1}-${Math.min(page.offset + page.items.length, page.total)} of ${page.total}`}
                  </span>
                  <div className="flex gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={offset === 0}
                      onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                    >
                      Previous
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={offset + page.items.length >= page.total}
                      onClick={() => setOffset(offset + PAGE_SIZE)}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              </>
            )}
          </ContentState>
        </div>
      </section>
    </div>
  );
}
