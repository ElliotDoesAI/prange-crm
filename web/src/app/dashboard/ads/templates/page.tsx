"use client";
import { useCallback, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Layers, Plus, Trash2, ChevronRight } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { MARKETING_TABS } from "@/lib/section-tabs";
import { EmptyState } from "@/components/ui/empty-state";
import { apiFetch } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { DataTableToolbar } from "@/components/ui/data-table-toolbar";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { isAgencyOrg, useOrgs } from "@/lib/use-orgs";
import { TemplateEditor } from "@/components/ads/template-editor";
import { adsApi, PROVIDER_LABEL, type AdTemplate } from "@/lib/ads";
export default function AdTemplatesPage() {
  const { activeOrg, loading } = useOrgs();
  const router = useRouter();
  const pathname = usePathname();
  const isAgency = isAgencyOrg(activeOrg);
  const [providerFilter, setProviderFilter] = useState<string>("all");
  const [reloadKey, setReloadKey] = useState(0);
  const [editing, setEditing] = useState<AdTemplate | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [toDelete, setToDelete] = useState<AdTemplate | null>(null);
  const state = usePageData<AdTemplate[]>({
    cacheKey: "app/dashboard/ads/templates/page.tsx#1",
    deps: [providerFilter, reloadKey, isAgency],
    isEmpty: (d) => d.length === 0,
    fetcher: async (signal) => {
      if (!isAgency) return [];
      return (
        await adsApi.listTemplates(
          providerFilter === "all" ? {} : { provider: providerFilter },
          signal,
        )
      ).templates;
    },
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  const openNew = () => {
    setEditing(null);
    setEditorOpen(true);
  };
  const openTemplate = (t: AdTemplate) => {
    setEditing(t);
    setEditorOpen(true);
  };
  return (
    <>
      <PageHeader title="Ads" tabs={MARKETING_TABS} activeTab="Ads" />

      <div className="shrink-0 px-6 pt-4">
        <SegmentedControl
          options={[
            { value: "/dashboard/ads", label: "Launches" },
            { value: "/dashboard/ads/templates", label: "Templates" },
          ]}
          value={pathname}
          onValueChange={(href) => router.push(href)}
          aria-label="Ads view"
        />
      </div>
      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        {loading ? (
          <div className="w-full">
            <div className="h-24 animate-pulse rounded-xl bg-muted" />
          </div>
        ) : !isAgency ? (
          <EmptyState
            icon={<Layers className="size-5" />}
            title="Managing workspace required"
            description="Open the managing workspace to edit shared campaign templates."
          />
        ) : (
          <div className="w-full space-y-6">
            <div className="space-y-1">
              <h2 className="text-lg font-bold text-foreground">
                Shared campaign starters
              </h2>
              <p className="text-sm text-muted-foreground">
                Create and edit reusable campaign templates.
              </p>
            </div>
            <DataTableToolbar
              leading={
                <SegmentedControl
                  options={[
                    { value: "all", label: "All" },
                    { value: "meta", label: "Meta" },
                    { value: "google", label: "Google" },
                  ]}
                  value={providerFilter}
                  onValueChange={setProviderFilter}
                  size="sm"
                />
              }
              trailing={
                <Button onClick={openNew}>
                  <Plus className="size-4" /> New template
                </Button>
              }
            />

            <Card>
              <CardContent className="p-0">
                <ContentState
                  state={state}
                  variant="table"
                  empty={{
                    icon: <Layers className="size-5" />,
                    title: "No templates",
                    description:
                      "Create a template to start a campaign.",
                    action: (
                      <Button size="sm" onClick={openNew}>
                        <Plus className="size-4" /> New template
                      </Button>
                    ),
                  }}
                >
                  {(rows) => (
                    <>
                      <ul className="divide-y divide-border md:hidden">
                        {rows.map((t) => (
                          <li key={t.id}>
                            <button
                              type="button"
                              onClick={() => openTemplate(t)}
                              className="flex w-full flex-col gap-1.5 p-4 text-left"
                            >
                              <span className="flex items-start justify-between gap-2">
                                <span className="min-w-0 truncate text-sm font-semibold text-foreground">
                                  {t.name}
                                </span>
                                <PillBadge
                                  tone={t.active ? "success" : "neutral"}
                                  size="sm"
                                  dot
                                >
                                  {t.active ? "Active" : "Inactive"}
                                </PillBadge>
                              </span>
                              <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                                <PillBadge tone="outline" size="sm">
                                  {PROVIDER_LABEL[t.provider]}
                                </PillBadge>
                                {t.vertical && <span>{t.vertical}</span>}
                                {t.shared && <span>Shared</span>}
                                {t.is_seed && <span>Seed</span>}
                              </span>
                            </button>
                          </li>
                        ))}
                      </ul>
                      <div className="hidden md:block">
                        <Table>
                          <TableHeader>
                            <TableRow className="hover:bg-transparent">
                              <TableHead>Name</TableHead>
                              <TableHead>Provider</TableHead>
                              <TableHead>Vertical</TableHead>
                              <TableHead>Scope</TableHead>
                              <TableHead>Status</TableHead>
                              <TableHead className="w-10" aria-label="Open" />
                              <TableHead className="text-right"></TableHead>
                            </TableRow>
                          </TableHeader>
                          <TableBody>
                            {rows.map((t) => (
                              <TableRow
                                key={t.id}
                                className="cursor-pointer"
                                onClick={() => openTemplate(t)}
                              >
                                <TableCell>
                                  <div className="flex items-center gap-3">
                                    <span
                                      aria-hidden
                                      className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-xs font-semibold text-muted-foreground"
                                    >
                                      {t.name.trim().slice(0, 2).toUpperCase()}
                                    </span>
                                    <div className="min-w-0">
                                      <div className="truncate font-medium text-foreground">
                                        {t.name}
                                      </div>
                                      <div className="mt-0.5 truncate text-xs text-muted-foreground">
                                        {t.vertical || "No vertical"}
                                      </div>
                                    </div>
                                  </div>
                                </TableCell>
                                <TableCell>
                                  <PillBadge tone="outline" size="sm">
                                    {PROVIDER_LABEL[t.provider]}
                                  </PillBadge>
                                </TableCell>
                                <TableCell className="text-xs text-muted-foreground">
                                  {t.vertical || " - "}
                                </TableCell>
                                <TableCell>
                                  {t.shared ? (
                                    <PillBadge tone="violet" size="sm">
                                      Shared
                                    </PillBadge>
                                  ) : (
                                    <PillBadge tone="neutral" size="sm">
                                      Org
                                    </PillBadge>
                                  )}
                                  {t.is_seed && (
                                    <PillBadge
                                      tone="primary"
                                      size="sm"
                                      className="ml-1"
                                    >
                                      Seed
                                    </PillBadge>
                                  )}
                                </TableCell>
                                <TableCell>
                                  <PillBadge
                                    tone={t.active ? "success" : "neutral"}
                                    size="sm"
                                    dot
                                  >
                                    {t.active ? "Active" : "Inactive"}
                                  </PillBadge>
                                </TableCell>
                                <TableCell className="w-10">
                                  <ChevronRight className="ml-auto size-4 text-muted-foreground" />
                                </TableCell>
                                <TableCell
                                  className="text-right"
                                  onClick={(e) => e.stopPropagation()}
                                >
                                  <Button
                                    variant="ghost"
                                    size="icon"
                                    aria-label={`Delete ${t.name}`}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setToDelete(t);
                                    }}
                                  >
                                    <Trash2 className="size-4 text-muted-foreground" />
                                  </Button>
                                </TableCell>
                              </TableRow>
                            ))}
                          </TableBody>
                        </Table>
                      </div>
                    </>
                  )}
                </ContentState>
              </CardContent>
            </Card>
          </div>
        )}
      </div>

      <TemplateEditor
        open={editorOpen}
        template={editing}
        onClose={() => setEditorOpen(false)}
        onSaved={reload}
      />

      <ConfirmDialog
        open={!!toDelete}
        onOpenChange={(o) => !o && setToDelete(null)}
        title="Delete template"
        description={
          toDelete
            ? `Permanently delete "${toDelete.name}". This cannot be undone.`
            : ""
        }
        destructive
        onConfirm={async () => {
          if (!toDelete) return;
          try {
            await apiFetch(`/api/v1/ads/templates/${toDelete.id}`, {
              method: "DELETE",
            });
            toast.success("Deleted");
            setToDelete(null);
            reload();
          } catch (err) {
            toast.error(
              err instanceof Error
                ? err.message.slice(0, 160)
                : "Failed to delete",
            );
            throw err;
          }
        }}
      />
    </>
  );
}
