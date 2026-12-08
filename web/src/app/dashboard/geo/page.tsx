"use client";
import * as React from "react";
import {
  Sparkles,
  RefreshCw,
  Settings2,
  ListChecks,
  Gauge,
  Info,
} from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { PageToolbar } from "@/components/ui/page-toolbar";
import { REPORTS_TABS } from "@/lib/section-tabs";
import { ContentState } from "@/components/ui/content-state";
import { MetricCard } from "@/components/ui/metric-card";
import { SegmentedControl } from "@/components/ui/segmented-control";
import {
  Card,
  CardHeader,
  CardTitle,
  CardContent,
  CardDescription,
} from "@/components/ui/card";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { usePageData } from "@/lib/use-page-data";
import { formatPercent } from "@/lib/format";
import {
  geoApi,
  type GeoConfig,
  type GeoConfigBody,
  type GeoOverview,
  type GeoEngineSnapshot,
  type GeoChecklist,
  type GeoRun,
} from "@/lib/geo";
type Tab = "Visibility" | "Checklist";
const ENGINE_LABELS: Record<string, string> = {
  tavily: "Tavily (neutral)",
  chatgpt: "ChatGPT",
  perplexity: "Perplexity",
  gemini: "Gemini",
  ai_overviews: "AI Overviews",
  copilot: "Copilot",
};
function engineLabel(e: string): string {
  return ENGINE_LABELS[e] ?? e;
}
function csv(s: string): string[] {
  return s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
}
export default function GeoPage() {
  const [tab, setTab] = React.useState<Tab>("Visibility");
  const [reloadKey, setReloadKey] = React.useState(0);
  const [configOpen, setConfigOpen] = React.useState(false);
  const [running, setRunning] = React.useState(false);
  const [runMsg, setRunMsg] = React.useState<string | null>(null);
  const overviewState = usePageData<GeoOverview>({
    cacheKey: "app/dashboard/geo/page.tsx#1",
    deps: [reloadKey],
    isEmpty: (d) => d.engines.length === 0,
    fetcher: async () => geoApi.overview(),
  });
  const [config, setConfig] = React.useState<GeoConfig | null>(null);
  const loadConfig = React.useCallback(async () => {
    try {
      setConfig(await geoApi.getConfig());
    } catch {
      setConfig(null);
    }
  }, []);
  React.useEffect(() => {
    void loadConfig();
  }, [loadConfig, reloadKey]);
  const reload = () => setReloadKey((k) => k + 1);
  const runNow = async () => {
    setRunning(true);
    setRunMsg(null);
    try {
      const res = await geoApi.run();
      if (res.ran) {
        setRunMsg(
          `Ran ${res.prompts} prompts across ${res.runs.length} engine(s).`,
        );
        reload();
      } else {
        setRunMsg(
          res.reason === "no_answers_scored"
            ? "No answers scored - the neutral engine has no API key, or hit its daily cap. Try again later."
            : "Set up search visibility first.",
        );
      }
    } catch {
      setRunMsg(
        "Run failed. Check the search visibility config and try again.",
      );
    } finally {
      setRunning(false);
    }
  };
  return (
    <>
      <PageHeader
        title="Search visibility"
        tabs={REPORTS_TABS}
        activeTab="Search visibility"
      />

      <div className="flex-1 overflow-y-auto p-3 sm:p-5">
        <div className="w-full space-y-6">
          <div className="space-y-1">
            <h2 className="text-lg font-bold text-foreground">
              Show up in AI answers
            </h2>
            <p className="text-sm text-muted-foreground">
              Where this client gets named and cited across AI search, plus the
              checklist that moves it. Run a fresh check any time.
            </p>
          </div>
          <PageToolbar
            left={
              <SegmentedControl
                options={[
                  { value: "Visibility", label: "Visibility" },
                  { value: "Checklist", label: "Checklist" },
                ]}
                value={tab}
                onValueChange={(v) => setTab(v as Tab)}
              />
            }
            right={
              tab === "Visibility" ? (
                <>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setConfigOpen(true)}
                  >
                    <Settings2 className="size-4" /> Tracked prompts
                  </Button>
                  <Button
                    size="sm"
                    onClick={runNow}
                    disabled={running || !config}
                  >
                    <RefreshCw
                      className={`size-4 ${running ? "animate-spin" : ""}`}
                    />{" "}
                    Run now
                  </Button>
                </>
              ) : undefined
            }
          />

          {tab === "Visibility" ? (
            <VisibilityTab
              state={overviewState}
              config={config}
              runMsg={runMsg}
              onConfigure={() => setConfigOpen(true)}
            />
          ) : (
            <ChecklistTab />
          )}
        </div>
      </div>

      <SlideOverPanel
        open={configOpen}
        onClose={() => setConfigOpen(false)}
        title="Tracked prompts"
        subtitle="The brand + cities + services + competitors that build the AI-search prompt set."
        width="lg"
      >
        <ConfigForm
          initial={config}
          onCancel={() => setConfigOpen(false)}
          onSaved={(c) => {
            setConfig(c);
            setConfigOpen(false);
            reload();
          }}
        />
      </SlideOverPanel>
    </>
  );
}
function VisibilityTab({
  state,
  config,
  runMsg,
  onConfigure,
}: {
  state: ReturnType<typeof usePageData<GeoOverview>>;
  config: GeoConfig | null;
  runMsg: string | null;
  onConfigure: () => void;
}) {
  return (
    <div className="space-y-6">
      {config ? (
        <Card className="overflow-hidden">
          <CardContent className="flex flex-wrap items-center gap-2 py-3 text-sm">
            <span className="font-medium">{config.brand}</span>
            <span className="text-muted-foreground">·</span>
            <span className="text-muted-foreground">{config.niche}</span>
            {config.state ? (
              <PillBadge tone="neutral">{config.state}</PillBadge>
            ) : null}
            <span className="text-muted-foreground">
              {config.cities.length} cities · {config.services.length} services
              · {config.competitors.length} competitors tracked
            </span>
          </CardContent>
        </Card>
      ) : null}

      {runMsg ? (
        <div className="flex items-center gap-2 rounded-md border border-border bg-muted/40 px-3 py-2 text-sm text-muted-foreground">
          <Info className="size-4 shrink-0" /> {runMsg}
        </div>
      ) : null}

      <ContentState
        state={state}
        variant="card"
        empty={{
          title: config
            ? "No tracker runs yet"
            : "Search visibility not configured",
          description: config
            ? "Hit Run now to measure where this client shows up in AI search."
            : "Set the tracked prompts (brand, cities, services, competitors) to start measuring.",
          action: config ? undefined : (
            <Button size="sm" onClick={onConfigure}>
              <Settings2 className="size-4" /> Set tracked prompts
            </Button>
          ),
        }}
      >
        {(data) => <EngineSnapshots engines={data.engines} />}
      </ContentState>

      <RunHistory />
    </div>
  );
}
function EngineSnapshots({ engines }: { engines: GeoEngineSnapshot[] }) {
  return (
    <div className="space-y-4">
      {engines.map((e) => (
        <Card key={e.engine} className="overflow-hidden">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-[15px]">
              <Gauge className="size-4 text-primary" /> {engineLabel(e.engine)}
              {e.as_of ? (
                <span className="text-xs font-normal text-muted-foreground">
                  as of {new Date(e.as_of).toLocaleDateString()}
                </span>
              ) : null}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 sm:gap-4 [grid-template-columns:repeat(auto-fit,minmax(200px,1fr))]">
              <MetricCard
                label="Presence rate"
                value={formatPercent(e.presence_rate)}
                hint={`${e.queries} prompts`}
              />
              <MetricCard label="Avg SOV" value={formatPercent(e.avg_sov)} />
              <MetricCard
                label="Citation rate"
                value={formatPercent(e.citation_rate)}
              />
              <MetricCard
                label="Avg position"
                value={
                  e.avg_position != null ? e.avg_position.toFixed(1) : " - "
                }
                hint="when named"
              />
            </div>
            {e.top_competitors.length > 0 ? (
              <div className="flex flex-wrap items-center gap-1.5 text-sm">
                <span className="text-muted-foreground">
                  Most-named rivals:
                </span>
                {e.top_competitors.map(([name, n]) => (
                  <PillBadge key={name} tone="neutral">
                    {name} ({n})
                  </PillBadge>
                ))}
              </div>
            ) : null}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
function RunHistory() {
  const state = usePageData<{
    runs: GeoRun[];
  }>({
    cacheKey: "app/dashboard/geo/page.tsx#2",
    isEmpty: (d) => d.runs.length === 0,
    fetcher: async () => geoApi.runs(),
  });
  return (
    <Card className="overflow-hidden">
      <CardHeader className="pb-2">
        <CardTitle className="text-[15px]">Run history</CardTitle>
        <CardDescription>
          The AI-visibility time-series (monthly tracker + on-demand).
        </CardDescription>
      </CardHeader>
      <CardContent className="p-0">
        <ContentState
          state={state}
          variant="table"
          empty={{ title: "No runs yet" }}
        >
          {(data) => (
            <>
              <ul className="divide-y divide-border md:hidden">
                {data.runs.map((r) => (
                  <li key={r.id} className="flex flex-col gap-1.5 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-sm font-semibold text-foreground">
                        {engineLabel(r.engine)}
                      </p>
                      <p className="shrink-0 text-xs tabular-nums text-muted-foreground">
                        {new Date(r.created_at).toLocaleDateString()}
                      </p>
                    </div>
                    <p className="text-xs tabular-nums text-muted-foreground">
                      {r.queries} prompts · presence{" "}
                      {formatPercent(r.presence_rate)} · SOV{" "}
                      {formatPercent(r.avg_sov)} · cited{" "}
                      {formatPercent(r.citation_rate)} · pos{" "}
                      {r.avg_position != null
                        ? r.avg_position.toFixed(1)
                        : " - "}
                    </p>
                  </li>
                ))}
              </ul>
              <div className="hidden overflow-x-auto md:block">
                <Table className="min-w-[560px]">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Date</TableHead>
                      <TableHead>Engine</TableHead>
                      <TableHead className="text-right">Prompts</TableHead>
                      <TableHead className="text-right">Presence</TableHead>
                      <TableHead className="text-right">SOV</TableHead>
                      <TableHead className="text-right">Citation</TableHead>
                      <TableHead className="text-right">Avg pos</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.runs.map((r) => (
                      <TableRow key={r.id}>
                        <TableCell>
                          {new Date(r.created_at).toLocaleDateString()}
                        </TableCell>
                        <TableCell>{engineLabel(r.engine)}</TableCell>
                        <TableCell className="text-right">
                          {r.queries}
                        </TableCell>
                        <TableCell className="text-right">
                          {formatPercent(r.presence_rate)}
                        </TableCell>
                        <TableCell className="text-right">
                          {formatPercent(r.avg_sov)}
                        </TableCell>
                        <TableCell className="text-right">
                          {formatPercent(r.citation_rate)}
                        </TableCell>
                        <TableCell className="text-right">
                          {r.avg_position != null
                            ? r.avg_position.toFixed(1)
                            : " - "}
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
  );
}
function ConfigForm({
  initial,
  onSaved,
  onCancel,
}: {
  initial: GeoConfig | null;
  onSaved: (c: GeoConfig) => void;
  onCancel: () => void;
}) {
  const [brand, setBrand] = React.useState(initial?.brand ?? "");
  const [aliases, setAliases] = React.useState(
    (initial?.aliases ?? []).join(", "),
  );
  const [niche, setNiche] = React.useState(initial?.niche ?? "");
  const [stateField, setStateField] = React.useState(initial?.state ?? "");
  const [domain, setDomain] = React.useState(initial?.domain ?? "");
  const [cities, setCities] = React.useState(
    (initial?.cities ?? []).join(", "),
  );
  const [services, setServices] = React.useState(
    (initial?.services ?? []).join(", "),
  );
  const [competitors, setCompetitors] = React.useState(
    (initial?.competitors ?? []).join(", "),
  );
  const [saving, setSaving] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const save = async () => {
    if (!brand.trim()) {
      setErr("Brand is required.");
      return;
    }
    setSaving(true);
    setErr(null);
    try {
      const body: GeoConfigBody = {
        brand: brand.trim(),
        aliases: csv(aliases),
        niche: niche.trim() || "field service",
        state: stateField.trim(),
        domain: domain.trim(),
        cities: csv(cities),
        services: csv(services),
        competitors: csv(competitors),
        max_city_prompts: initial?.max_city_prompts ?? 6,
        max_service_city_prompts: initial?.max_service_city_prompts ?? 12,
      };
      onSaved(await geoApi.putConfig(body));
    } catch {
      setErr("Save failed.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="space-y-4">
      <div className="space-y-1.5">
        <Label>Brand *</Label>
        <Input
          value={brand}
          onChange={(e) => setBrand(e.target.value)}
          placeholder="Example Services"
        />
      </div>
      <div className="space-y-1.5">
        <Label>Aliases (comma-separated)</Label>
        <Input
          value={aliases}
          onChange={(e) => setAliases(e.target.value)}
          placeholder="Other names for your business"
        />
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label>Niche</Label>
          <Input
            value={niche}
            onChange={(e) => setNiche(e.target.value)}
            placeholder="field service"
          />
        </div>
        <div className="space-y-1.5">
          <Label>State</Label>
          <Input
            value={stateField}
            onChange={(e) => setStateField(e.target.value)}
            placeholder="State"
          />
        </div>
      </div>
      <div className="space-y-1.5">
        <Label>Website domain (citation detection)</Label>
        <Input
          value={domain}
          onChange={(e) => setDomain(e.target.value)}
          placeholder="example.com"
        />
      </div>
      <div className="space-y-1.5">
        <Label>Cities (comma-separated)</Label>
        <Input
          value={cities}
          onChange={(e) => setCities(e.target.value)}
          placeholder="Example City"
        />
      </div>
      <div className="space-y-1.5">
        <Label>Services (comma-separated)</Label>
        <Input
          value={services}
          onChange={(e) => setServices(e.target.value)}
          placeholder="sod installation, pressure washing"
        />
      </div>
      <div className="space-y-1.5">
        <Label>Competitors (comma-separated)</Label>
        <Input
          value={competitors}
          onChange={(e) => setCompetitors(e.target.value)}
          placeholder="Other businesses in your market"
        />
      </div>
      {err ? <p className="text-sm text-destructive">{err}</p> : null}
      <div className="flex items-center justify-end gap-2 pt-2">
        <Button variant="outline" onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
        <Button onClick={save} disabled={saving}>
          {saving ? "Saving…" : "Save"}
        </Button>
      </div>
    </div>
  );
}
function ChecklistTab() {
  const state = usePageData<{
    checklist: GeoChecklist;
  }>({
    cacheKey: "app/dashboard/geo/page.tsx#3",
    fetcher: async () => geoApi.checklist(),
  });
  return (
    <ContentState state={state} variant="plain">
      {(data) => {
        const c = data.checklist;
        return (
          <div className="space-y-6">
            <Card className="overflow-hidden">
              <CardContent className="py-3 text-sm text-muted-foreground">
                {c.thesis}
              </CardContent>
            </Card>
            <Card className="overflow-hidden">
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-[15px]">
                  <ListChecks className="size-4 text-primary" /> Core-30 on-page
                  pillars
                </CardTitle>
                <CardDescription>{c.grade_bands}</CardDescription>
              </CardHeader>
              <CardContent>
                <ul className="space-y-2 md:hidden">
                  {c.core30_pillars.map((p) => (
                    <li
                      key={p.pillar}
                      className="rounded-md border border-border p-3"
                    >
                      <div className="flex items-baseline justify-between gap-2">
                        <p className="text-sm font-medium">{p.pillar}</p>
                        <p className="shrink-0 text-xs tabular-nums text-muted-foreground">
                          Weight {p.weight}
                        </p>
                      </div>
                      <p className="mt-1 text-sm text-muted-foreground">
                        {p.a_looks_like}
                      </p>
                    </li>
                  ))}
                </ul>
                <div className="hidden overflow-x-auto md:block">
                  <Table className="min-w-[560px]">
                    <TableHeader>
                      <TableRow>
                        <TableHead>Pillar</TableHead>
                        <TableHead className="text-right">Weight</TableHead>
                        <TableHead>What &quot;A&quot; looks like</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {c.core30_pillars.map((p) => (
                        <TableRow key={p.pillar}>
                          <TableCell className="font-medium">
                            {p.pillar}
                          </TableCell>
                          <TableCell className="text-right">
                            {p.weight}
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {p.a_looks_like}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </CardContent>
            </Card>
            <Card className="overflow-hidden">
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-[15px]">
                  <Sparkles className="size-4 text-primary" /> Answer-engine
                  levers
                </CardTitle>
                <CardDescription>
                  What gets a local business NAMED/CITED by AI search.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2">
                {c.geo_levers.map((l) => (
                  <div
                    key={l.lever}
                    className="rounded-md border border-border p-3"
                  >
                    <p className="text-sm font-medium">{l.lever}</p>
                    <p className="text-sm text-muted-foreground">{l.detail}</p>
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>
        );
      }}
    </ContentState>
  );
}
