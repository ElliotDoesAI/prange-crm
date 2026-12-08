"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { FileText, MoreHorizontal, Plus, Search } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { MARKETING_TABS } from "@/lib/section-tabs";
import { EmptyState } from "@/components/ui/empty-state";
import { ContentState } from "@/components/ui/content-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PillBadge } from "@/components/ui/pill-badge";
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
import { useFeatureFlags } from "@/lib/use-feature-flags";
import { formsApi, type FormListItem } from "@/lib/forms";

const STATUS_TONE: Record<string, "success" | "neutral" | "outline"> = {
  published: "success",
  draft: "neutral",
  archived: "outline",
};

export default function FormsPage() {
  const router = useRouter();
  const { flagOn, loading: flagsLoading } = useFeatureFlags();
  const [reloadKey, setReloadKey] = React.useState(0);
  const [creating, setCreating] = React.useState(false);
  const [search, setSearch] = React.useState("");
  const [deleteTarget, setDeleteTarget] = React.useState<FormListItem | null>(null);

  const state = usePageData<FormListItem[]>({
    cacheKey: "app/dashboard/forms/page.tsx#list",
    fetcher: () => formsApi.list(),
    deps: [reloadKey],
  });

  async function createForm() {
    setCreating(true);
    try {
      const f = await formsApi.create("Untitled form");
      router.push(`/dashboard/forms/${f.id}`);
    } catch {
      toast.error("Couldn't create form");
    } finally {
      setCreating(false);
    }
  }

  async function copyLink(f: FormListItem) {
    void navigator.clipboard
      ?.writeText(f.hosted_url)
      .then(() => toast.success("Link copied"))
      .catch(() => toast.error("Couldn't copy"));
  }

  async function remove(f: FormListItem) {
    await formsApi.remove(f.id);
    toast.success("Form deleted");
    setReloadKey((k) => k + 1);
  }

  return (
    <>
      <PageHeader title="Marketing" tabs={MARKETING_TABS} activeTab="Forms" />

      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        {!flagsLoading && !flagOn("forms.builder") ? (
          <EmptyState
            icon={<FileText className="size-5" />}
            title="Forms isn't turned on yet"
            description="Ask an admin to enable the Forms builder for this workspace."
          />
        ) : (
          <ContentState
            state={state}
            variant="table"
            empty={{
              title: "No forms yet",
              description: "Build a lead-capture form to embed on your site or share as a link.",
              icon: <FileText className="size-5" />,
              action: (
                <Button onClick={createForm} disabled={creating}>
                  <Plus className="size-4" /> New form
                </Button>
              ),
            }}
          >
            {(forms) => {
              const totalSubmissions = forms.reduce((s, f) => s + f.submission_count, 0);
              const avgConversion = forms.length
                ? Math.round((forms.reduce((s, f) => s + f.conversion_rate, 0) / forms.length) * 10) / 10
                : 0;
              const q = search.trim().toLowerCase();
              const visible = q
                ? forms.filter((f) => f.name.toLowerCase().includes(q))
                : forms;
              return (
                <div className="w-full space-y-6">
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <div className="space-y-1">
                      <h2 className="text-lg font-bold text-foreground">Capture every lead</h2>
                      <p className="text-sm text-muted-foreground">
                        Forms that feed the pipeline. Build, tune the logic, then share the link or embed.
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="relative">
                        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                        <Input
                          value={search}
                          onChange={(e) => setSearch(e.target.value)}
                          placeholder="Search forms…"
                          aria-label="Search forms"
                          className="h-11 w-60 rounded-[10px] pl-9"
                        />
                      </div>
                      <Button onClick={createForm} disabled={creating} data-testid="forms-new">
                        <Plus className="size-4" /> New form
                      </Button>
                    </div>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-3">
                    <FormStat label="Forms" value={forms.length} />
                    <FormStat label="Total submissions" value={totalSubmissions} />
                    <FormStat label="Avg. conversion" value={`${avgConversion}%`} />
                  </div>

                  <div className="overflow-hidden rounded-xl border border-border bg-card">

                    <ul className="divide-y divide-border md:hidden">
                      {visible.map((f) => (
                        <li key={f.id}>
                          <button
                            type="button"
                            onClick={() => router.push(`/dashboard/forms/${f.id}`)}
                            className="flex w-full flex-col gap-1.5 p-4 text-left"
                          >
                            <span className="flex items-start justify-between gap-2">
                              <span className="min-w-0 truncate text-sm font-semibold text-foreground">
                                {f.name}
                              </span>
                              <PillBadge tone={STATUS_TONE[f.status] || "neutral"}>
                                {f.status}
                              </PillBadge>
                            </span>
                            <span className="text-xs text-muted-foreground tabular-nums">
                              {f.submission_count} submissions · {f.conversion_rate}% conversion
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                    <div className="hidden md:block">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Name</TableHead>
                          <TableHead>Status</TableHead>
                          <TableHead>Views</TableHead>
                          <TableHead>Submissions</TableHead>
                          <TableHead>Conversion</TableHead>
                          <TableHead>Created</TableHead>
                          <TableHead className="w-10" />
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {visible.map((f) => (
                          <TableRow
                            key={f.id}
                            className="cursor-pointer"
                            onClick={() => router.push(`/dashboard/forms/${f.id}`)}
                            data-testid={`forms-row-${f.id}`}
                          >
                            <TableCell>
                              <div className="flex items-center gap-3">
                                <span
                                  aria-hidden
                                  className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-xs font-semibold text-muted-foreground"
                                >
                                  {f.name.trim().slice(0, 2).toUpperCase()}
                                </span>
                                <span className="min-w-0 truncate font-medium text-foreground">{f.name}</span>
                              </div>
                            </TableCell>
                            <TableCell>
                              <PillBadge tone={STATUS_TONE[f.status] || "neutral"}>{f.status}</PillBadge>
                            </TableCell>
                            <TableCell>{f.view_count}</TableCell>
                            <TableCell>{f.submission_count}</TableCell>
                            <TableCell>{f.conversion_rate}%</TableCell>
                            <TableCell className="text-muted-foreground">
                              {f.created_at ? new Date(f.created_at).toLocaleDateString() : "-"}
                            </TableCell>
                            <TableCell onClick={(e) => e.stopPropagation()}>
                              <DropdownMenu>
                                <DropdownMenuTrigger>
                                  <Button variant="ghost" size="icon">
                                    <MoreHorizontal className="size-4" />
                                  </Button>
                                </DropdownMenuTrigger>
                                <DropdownMenuContent>
                                  <DropdownMenuItem onClick={() => router.push(`/dashboard/forms/${f.id}`)}>
                                    Edit
                                  </DropdownMenuItem>
                                  <DropdownMenuItem onClick={() => copyLink(f)}>Copy link</DropdownMenuItem>
                                  <DropdownMenuItem
                                    onClick={() => router.push(`/dashboard/forms/${f.id}?tab=share`)}
                                  >
                                    Share
                                  </DropdownMenuItem>
                                  <DropdownMenuItem
                                    className="text-destructive"
                                    onClick={() => setDeleteTarget(f)}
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
        )}
      </div>

      <ConfirmDialog
        open={!!deleteTarget}
        onOpenChange={(o) => !o && setDeleteTarget(null)}
        title={`Delete "${deleteTarget?.name}"?`}
        description="This permanently deletes the form and all its submissions."
        destructive
        onConfirm={async () => {
          if (deleteTarget) await remove(deleteTarget);
        }}
      />
    </>
  );
}

function FormStat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="text-xl font-bold tabular-nums text-foreground">{value}</div>
      <div className="mt-1 text-xs text-muted-foreground">{label}</div>
    </div>
  );
}
