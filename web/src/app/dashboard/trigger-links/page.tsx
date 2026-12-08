"use client";
import * as React from "react";
import { Link2, MoreHorizontal, Plus } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { MARKETING_TABS } from "@/lib/section-tabs";
import { ContentState } from "@/components/ui/content-state";
import { Button } from "@/components/ui/button";
import { DataTableToolbar } from "@/components/ui/data-table-toolbar";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from "@/components/ui/dropdown-menu";
import { toast } from "@/components/ui/sonner";
import { usePageData } from "@/lib/use-page-data";
import { ApiError } from "@/lib/api";
import {
  triggerLinksApi,
  type TriggerLink,
  type UsedInError,
} from "@/lib/trigger-links";
import { LinkEditor } from "@/components/trigger-links/link-editor";
import { LinkAnalyticsPanel } from "@/components/trigger-links/link-analytics";
function parseUsedIn(err: unknown): string[] | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const idx = err.message.indexOf(": ");
  if (idx === -1) return null;
  try {
    const body = JSON.parse(err.message.slice(idx + 2)) as {
      detail?: UsedInError;
    };
    return body.detail?.used_in ?? null;
  } catch {
    return null;
  }
}
export default function TriggerLinksPage() {
  const [search, setSearch] = React.useState("");
  const [reloadKey, setReloadKey] = React.useState(0);
  const [editorOpen, setEditorOpen] = React.useState(false);
  const [editTarget, setEditTarget] = React.useState<TriggerLink | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [analyticsTarget, setAnalyticsTarget] =
    React.useState<TriggerLink | null>(null);
  const [deleteTarget, setDeleteTarget] = React.useState<TriggerLink | null>(
    null,
  );
  const [usedIn, setUsedIn] = React.useState<string[] | null>(null);
  const state = usePageData<TriggerLink[]>({
    cacheKey: "app/dashboard/trigger-links/page.tsx#list",
    fetcher: () => triggerLinksApi.list(search || undefined),
    deps: [reloadKey, search],
  });
  function openCreate() {
    setEditTarget(null);
    setEditorOpen(true);
  }
  function openEdit(link: TriggerLink) {
    setEditTarget(link);
    setEditorOpen(true);
  }
  async function handleSave(body: { name: string; destination_url: string }) {
    setSaving(true);
    try {
      if (editTarget) {
        await triggerLinksApi.update(editTarget.id, body);
        toast.success("Link updated");
      } else {
        await triggerLinksApi.create(body);
        toast.success("Link created");
      }
      setEditorOpen(false);
      setReloadKey((k) => k + 1);
    } finally {
      setSaving(false);
    }
  }
  async function copyLink(link: TriggerLink) {
    void navigator.clipboard
      ?.writeText(link.wrapped_url)
      .then(() => toast.success("Link copied"))
      .catch(() => toast.error("Couldn't copy"));
  }
  async function attemptDelete(link: TriggerLink, force: boolean) {
    try {
      await triggerLinksApi.remove(link.id, force);
      toast.success("Link deleted");
      setUsedIn(null);
      setReloadKey((k) => k + 1);
    } catch (err) {
      const used = !force ? parseUsedIn(err) : null;
      if (used) {
        setUsedIn(used);
      } else {
        toast.error("Couldn't delete link");
      }
      throw err;
    }
  }
  return (
    <>
      <PageHeader
        title="Marketing"
        tabs={MARKETING_TABS}
        activeTab="Tracked links"
      />

      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="w-full space-y-6">
          <ContentState
            state={state}
            variant="table"
            empty={{
              title: "No tracked links yet",
              description: "Create a reusable redirect for a destination URL.",
              icon: <Link2 className="size-5" />,
              action: (
                <Button onClick={openCreate}>
                  <Plus className="size-4" /> New link
                </Button>
              ),
            }}
          >
            {(links) => {
              const totalClicks = links.reduce((s, l) => s + l.total_clicks, 0);
              return (
                <div className="space-y-6">
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <div className="space-y-1">
                      <h2 className="text-lg font-bold text-foreground">
                        Tracked links
                      </h2>
                      <p className="text-sm text-muted-foreground">
                        Create a reusable redirect for a destination URL. Clicks
                        feed automations and reports.
                      </p>
                    </div>
                    <Button
                      onClick={openCreate}
                      data-testid="trigger-links-new"
                    >
                      <Plus className="size-4" /> New link
                    </Button>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-3">
                    <LinkStat label="Links" value={links.length} />
                    <LinkStat label="Total clicks" value={totalClicks} />
                  </div>

                  <DataTableToolbar
                    search={search}
                    onSearchChange={setSearch}
                    searchPlaceholder="Search links…"
                  />

                  <div className="overflow-hidden rounded-xl border border-border bg-card">
                    <ul className="divide-y divide-border md:hidden">
                      {links.map((l) => (
                        <li key={l.id} className="flex flex-col gap-2 p-4">
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <p className="truncate text-sm font-semibold text-foreground">
                                {l.name}
                              </p>
                              <p className="mt-0.5 truncate font-mono text-xs text-muted-foreground">
                                {l.wrapped_url}
                              </p>
                            </div>
                            <DropdownMenu>
                              <DropdownMenuTrigger>
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  aria-label={`Actions for ${l.name}`}
                                >
                                  <MoreHorizontal className="size-4" />
                                </Button>
                              </DropdownMenuTrigger>
                              <DropdownMenuContent>
                                <DropdownMenuItem onClick={() => openEdit(l)}>
                                  Edit
                                </DropdownMenuItem>
                                <DropdownMenuItem
                                  onClick={() => setAnalyticsTarget(l)}
                                >
                                  Analytics
                                </DropdownMenuItem>
                                <DropdownMenuItem
                                  className="text-destructive"
                                  onClick={() => {
                                    setUsedIn(null);
                                    setDeleteTarget(l);
                                  }}
                                >
                                  Delete
                                </DropdownMenuItem>
                              </DropdownMenuContent>
                            </DropdownMenu>
                          </div>
                          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                            <span className="tabular-nums">
                              {l.total_clicks} clicks
                            </span>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => copyLink(l)}
                            >
                              Copy link
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => setAnalyticsTarget(l)}
                            >
                              Analytics
                            </Button>
                          </div>
                        </li>
                      ))}
                    </ul>
                    <div className="hidden md:block">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Name</TableHead>
                            <TableHead>Wrapped URL</TableHead>
                            <TableHead>Destination</TableHead>
                            <TableHead>Clicks</TableHead>
                            <TableHead>Created</TableHead>
                            <TableHead className="w-10" />
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {links.map((l) => (
                            <TableRow
                              key={l.id}
                              data-testid={`trigger-links-row-${l.id}`}
                            >
                              <TableCell>
                                <div className="flex items-center gap-3">
                                  <span
                                    aria-hidden
                                    className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-xs font-semibold text-muted-foreground"
                                  >
                                    {l.name.trim().slice(0, 2).toUpperCase()}
                                  </span>
                                  <span className="min-w-0 truncate font-medium text-foreground">
                                    {l.name}
                                  </span>
                                </div>
                              </TableCell>
                              <TableCell>
                                <div className="flex items-center gap-2">
                                  <code className="max-w-[220px] truncate text-xs text-muted-foreground">
                                    {l.wrapped_url}
                                  </code>
                                  <Button
                                    variant="ghost"
                                    size="sm"
                                    onClick={() => copyLink(l)}
                                    data-testid={`trigger-links-copy-${l.id}`}
                                  >
                                    Copy
                                  </Button>
                                </div>
                              </TableCell>
                              <TableCell className="max-w-[220px] truncate text-muted-foreground">
                                {l.destination_url}
                              </TableCell>
                              <TableCell>{l.total_clicks}</TableCell>
                              <TableCell className="text-muted-foreground">
                                {l.created_at
                                  ? new Date(l.created_at).toLocaleDateString()
                                  : "-"}
                              </TableCell>
                              <TableCell>
                                <DropdownMenu>
                                  <DropdownMenuTrigger>
                                    <Button variant="ghost" size="icon">
                                      <MoreHorizontal className="size-4" />
                                    </Button>
                                  </DropdownMenuTrigger>
                                  <DropdownMenuContent>
                                    <DropdownMenuItem
                                      onClick={() => openEdit(l)}
                                    >
                                      Edit
                                    </DropdownMenuItem>
                                    <DropdownMenuItem
                                      onClick={() => setAnalyticsTarget(l)}
                                    >
                                      Analytics
                                    </DropdownMenuItem>
                                    <DropdownMenuItem
                                      className="text-destructive"
                                      onClick={() => {
                                        setUsedIn(null);
                                        setDeleteTarget(l);
                                      }}
                                    >
                                      Delete
                                    </DropdownMenuItem>
                                  </DropdownMenuContent>
                                </DropdownMenu>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  </div>
                </div>
              );
            }}
          </ContentState>
        </div>
      </div>

      <LinkEditor
        open={editorOpen}
        onOpenChange={setEditorOpen}
        link={editTarget}
        onSave={handleSave}
        saving={saving}
      />

      <LinkAnalyticsPanel
        link={analyticsTarget}
        onClose={() => setAnalyticsTarget(null)}
      />

      <ConfirmDialog
        open={!!deleteTarget}
        onOpenChange={(o) => {
          if (!o) {
            setDeleteTarget(null);
            setUsedIn(null);
          }
        }}
        title={`Delete "${deleteTarget?.name}"?`}
        description={
          usedIn && usedIn.length > 0 ? (
            <span data-testid="trigger-links-used-in">
              This link is used in {usedIn.length} automation rule
              {usedIn.length === 1 ? "" : "s"}:{" "}
              <strong>{usedIn.join(", ")}</strong>. Deleting it will leave those
              rules pointing at a gone link. Click Confirm again to force-delete
              anyway.
            </span>
          ) : (
            "This permanently deletes the link and its click history."
          )
        }
        destructive
        onConfirm={async () => {
          if (!deleteTarget) return;
          await attemptDelete(
            deleteTarget,
            usedIn !== null && usedIn.length > 0,
          );
        }}
      />
    </>
  );
}
function LinkStat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="text-xl font-bold tabular-nums text-foreground">
        {value}
      </div>
      <div className="mt-1 text-xs text-muted-foreground">{label}</div>
    </div>
  );
}
