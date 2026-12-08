"use client";
import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  Megaphone,
  Plus,
  Rocket,
  ShieldAlert,
  ChevronRight,
} from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { MARKETING_TABS } from "@/lib/section-tabs";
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
import { formatDate } from "@/lib/format";
import { isAgencyOrg, useOrgs } from "@/lib/use-orgs";
import { LaunchWizard } from "@/components/ads/launch-wizard";
import { LaunchDetail } from "@/components/ads/launch-detail";
import { MetaAssetPicker } from "@/components/ads/meta-asset-picker";
import { GoogleAssetPicker } from "@/components/ads/google-asset-picker";
import { toast } from "@/components/ui/sonner";
import {
  adsApi,
  AD_LAUNCH_STATUSES,
  formatCents,
  humanizeLaunchStatus,
  LAUNCH_TONE,
  PROVIDER_LABEL,
  type AdConnection,
  type AdLaunch,
  type AdTemplate,
} from "@/lib/ads";
export default function AdsPage() {
  const { activeOrg } = useOrgs();
  const router = useRouter();
  const pathname = usePathname();
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [reloadKey, setReloadKey] = useState(0);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [detail, setDetail] = useState<AdLaunch | null>(null);
  const [connections, setConnections] = useState<AdConnection[]>([]);
  const [templates, setTemplates] = useState<AdTemplate[]>([]);
  const [metaPickerConn, setMetaPickerConn] = useState<string | null>(null);
  const [googlePickerConn, setGooglePickerConn] = useState<string | null>(null);
  const loadAux = useCallback(async () => {
    try {
      const [{ connections: cs }, { templates: ts }] = await Promise.all([
        adsApi.listConnections(),
        adsApi.listTemplates(),
      ]);
      setConnections(cs);
      setTemplates(ts);
    } catch {}
  }, []);
  useEffect(() => {
    void loadAux();
  }, [loadAux, reloadKey]);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const meta = params.get("meta");
    const google = params.get("google");
    if (meta === "connected") {
      const conn = params.get("connection");
      const status = params.get("status");
      if (conn && status === "pending_selection") {
        setMetaPickerConn(conn);
      } else {
        toast.success("Meta account connected");
        void loadAux();
        setReloadKey((k) => k + 1);
      }
    } else if (meta === "error") {
      toast.error(
        `Could not connect Meta${params.get("reason") ? ` - ${params.get("reason")}` : ""}. Please try again.`,
      );
    }
    if (google === "connected") {
      const conn = params.get("connection");
      const status = params.get("status");
      if (conn && status === "pending_selection") {
        setGooglePickerConn(conn);
      } else {
        toast.success("Google account connected");
        void loadAux();
        setReloadKey((k) => k + 1);
      }
    } else if (google === "error") {
      toast.error(
        `Could not connect Google${params.get("reason") ? ` - ${params.get("reason")}` : ""}. Please try again.`,
      );
    }
    if (meta || google) {
      params.delete("meta");
      params.delete("google");
      params.delete("connection");
      params.delete("status");
      params.delete("reason");
      const qs = params.toString();
      window.history.replaceState(
        {},
        "",
        window.location.pathname + (qs ? `?${qs}` : ""),
      );
    }
  }, [loadAux]);
  const state = usePageData<AdLaunch[]>({
    cacheKey: "app/dashboard/ads/page.tsx#1",
    deps: [statusFilter, reloadKey],
    isEmpty: (d) => d.length === 0,
    fetcher: async (signal) =>
      (
        await adsApi.listLaunches(
          statusFilter === "all" ? {} : { status: statusFilter },
          signal,
        )
      ).launches,
    pollMs: 6000,
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  const launches = state.status === "success" ? state.data : [];
  const stats = useMemo(() => {
    const live = launches.filter((l) => l.status === "active").length;
    const built = launches.filter((l) => l.status === "paused_live").length;
    const failed = launches.filter((l) => l.status === "failed").length;
    return { total: launches.length, live, built, failed };
  }, [launches]);
  return (
    <>
      <PageHeader title="Ads" tabs={MARKETING_TABS} activeTab="Ads" />

      <div className="shrink-0 px-6 pt-4">
        <SegmentedControl
          options={[
            { value: "/dashboard/ads", label: "Launches" },
            ...(isAgencyOrg(activeOrg)
              ? [{ value: "/dashboard/ads/templates", label: "Templates" }]
              : []),
          ]}
          value={pathname}
          onValueChange={(href) => router.push(href)}
          aria-label="Ads view"
        />
      </div>
      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="w-full space-y-6">
          <div className="space-y-1">
            <h2 className="text-lg font-bold text-foreground">
              Launches, paused first
            </h2>
            <p className="text-sm text-muted-foreground">
              Every campaign builds paused in your ad account. Nothing spends
              until you activate it in Ads Manager.
            </p>
          </div>

          {connections
            .filter(
              (c) => c.provider === "meta" && c.status === "pending_selection",
            )
            .map((c) => (
              <div
                key={c.id}
                className="flex items-center justify-between gap-3 rounded-xl border border-warning-border bg-warning-bg px-4 py-3"
              >
                <p className="text-sm text-warning">
                  <strong>Meta connected</strong> - pick the ad account to
                  finish setup.
                </p>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setMetaPickerConn(c.id)}
                >
                  Finish setup
                </Button>
              </div>
            ))}

          {connections
            .filter(
              (c) =>
                c.provider === "google" && c.status === "pending_selection",
            )
            .map((c) => (
              <div
                key={c.id}
                className="flex items-center justify-between gap-3 rounded-xl border border-warning-border bg-warning-bg px-4 py-3"
              >
                <p className="text-sm text-warning">
                  <strong>Google connected</strong> - pick the ad account to
                  finish setup.
                </p>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setGooglePickerConn(c.id)}
                >
                  Finish setup
                </Button>
              </div>
            ))}

          <div className="flex items-start gap-2.5 rounded-xl border border-rule-strong bg-panel-2 px-4 py-3">
            <ShieldAlert className="mt-0.5 size-4 shrink-0 text-foreground" />
            <p className="text-sm text-foreground">
              <strong>Every launch is created PAUSED.</strong> We build the
              whole campaign in your ad account, but nothing spends until you
              activate it yourself in Ads Manager.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <AdStat
              label="Launches"
              value={state.status === "success" ? stats.total : " - "}
            />
            <AdStat
              label="Built (paused)"
              value={state.status === "success" ? stats.built : " - "}
              hint="ready to activate"
            />
            <AdStat
              label="Active"
              value={state.status === "success" ? stats.live : " - "}
              hint="you activated"
            />
            <AdStat
              label="Failed"
              value={state.status === "success" ? stats.failed : " - "}
            />
          </div>

          <DataTableToolbar
            leading={
              <SegmentedControl
                options={[
                  { value: "all", label: "All" },
                  ...AD_LAUNCH_STATUSES.map((s) => ({
                    value: s,
                    label: humanizeLaunchStatus(s),
                  })),
                ]}
                value={statusFilter}
                onValueChange={setStatusFilter}
                size="sm"
              />
            }
            trailing={
              <Button onClick={() => setWizardOpen(true)}>
                <Plus className="size-4" /> New launch
              </Button>
            }
          />

          <Card>
            <CardContent className="p-0">
              <ContentState
                state={state}
                variant="table"
                empty={{
                  icon: <Megaphone className="size-5" />,
                  title:
                    statusFilter === "all"
                      ? "No launches yet"
                      : "No launches in this status",
                  action:
                    statusFilter === "all" ? (
                      <Button size="sm" onClick={() => setWizardOpen(true)}>
                        <Rocket className="size-4" /> New launch
                      </Button>
                    ) : undefined,
                }}
              >
                {(rows) => (
                  <>
                    <ul className="divide-y divide-border md:hidden">
                      {rows.map((l) => (
                        <li key={l.id}>
                          <button
                            type="button"
                            onClick={() => setDetail(l)}
                            className="flex w-full flex-col gap-1.5 p-4 text-left"
                          >
                            <span className="flex items-start justify-between gap-2">
                              <span className="min-w-0 truncate text-sm font-semibold text-foreground">
                                {l.name || "Untitled launch"}
                              </span>
                              <PillBadge
                                tone={LAUNCH_TONE[l.status]}
                                size="sm"
                                dot
                              >
                                {humanizeLaunchStatus(l.status)}
                              </PillBadge>
                            </span>
                            <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                              <PillBadge tone="outline" size="sm">
                                {PROVIDER_LABEL[l.provider]}
                              </PillBadge>
                              <span className="tabular-nums">
                                {formatCents(l.budget_cents)}/day
                              </span>
                              <span>
                                {l.created_at
                                  ? formatDate(l.created_at)
                                  : " - "}
                              </span>
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                    <div className="hidden md:block">
                      <Table>
                        <TableHeader>
                          <TableRow className="hover:bg-transparent">
                            <TableHead>Campaign</TableHead>
                            <TableHead>Provider</TableHead>
                            <TableHead>Status</TableHead>
                            <TableHead className="text-right">
                              Budget/day
                            </TableHead>
                            <TableHead>Created</TableHead>
                            <TableHead className="w-10" aria-label="Open" />
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {rows.map((l) => (
                            <TableRow
                              key={l.id}
                              className="cursor-pointer"
                              onClick={() => setDetail(l)}
                            >
                              <TableCell>
                                <div className="flex items-center gap-3">
                                  <span
                                    aria-hidden
                                    className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-xs font-semibold text-muted-foreground"
                                  >
                                    {(l.name || "UL")
                                      .trim()
                                      .slice(0, 2)
                                      .toUpperCase()}
                                  </span>
                                  <div className="min-w-0">
                                    <div className="truncate font-medium text-foreground">
                                      {l.name || "Untitled launch"}
                                    </div>
                                    <div className="mt-0.5 text-xs text-muted-foreground">
                                      {l.created_at
                                        ? formatDate(l.created_at)
                                        : " - "}
                                    </div>
                                  </div>
                                </div>
                              </TableCell>
                              <TableCell>
                                <PillBadge tone="outline" size="sm">
                                  {PROVIDER_LABEL[l.provider]}
                                </PillBadge>
                              </TableCell>
                              <TableCell>
                                <PillBadge
                                  tone={LAUNCH_TONE[l.status]}
                                  size="sm"
                                  dot
                                >
                                  {humanizeLaunchStatus(l.status)}
                                </PillBadge>
                              </TableCell>
                              <TableCell className="text-right tabular-nums">
                                {formatCents(l.budget_cents)}
                              </TableCell>
                              <TableCell className="text-xs text-muted-foreground">
                                {l.created_at
                                  ? formatDate(l.created_at)
                                  : " - "}
                              </TableCell>
                              <TableCell className="w-10">
                                <ChevronRight className="ml-auto size-4 text-muted-foreground" />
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
      </div>

      <LaunchWizard
        open={wizardOpen}
        connections={connections}
        templates={templates}
        onClose={() => setWizardOpen(false)}
        onLaunched={reload}
        onConnectionsChanged={() => void loadAux()}
      />

      <LaunchDetail
        open={detail !== null}
        launch={detail}
        onClose={() => setDetail(null)}
        onChanged={reload}
      />

      <MetaAssetPicker
        open={metaPickerConn !== null}
        connectionId={metaPickerConn}
        onClose={() => setMetaPickerConn(null)}
        onSelected={() => {
          void loadAux();
          reload();
        }}
      />

      <GoogleAssetPicker
        open={googlePickerConn !== null}
        connectionId={googlePickerConn}
        onClose={() => setGooglePickerConn(null)}
        onSelected={() => {
          void loadAux();
          reload();
        }}
      />
    </>
  );
}
function AdStat({
  label,
  value,
  hint,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
}) {
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="text-xl font-bold tabular-nums text-foreground">
        {value}
      </div>
      <div className="mt-1 text-xs text-muted-foreground">
        {label}
        {hint ? ` · ${hint}` : ""}
      </div>
    </div>
  );
}
