"use client";

import * as React from "react";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { MetricCard } from "@/components/ui/metric-card";
import { LineChart, type LineSeries } from "@/components/ui/line-chart";
import { funnelsApi, type FunnelMetrics, type FunnelStepV2 } from "@/lib/funnels";

function pct(n: number, d: number): number {
  return d > 0 ? Math.round((n / d) * 100) : 0;
}

export function MetricsTab({
  funnelId,
  steps,
}: {
  funnelId: string;
  steps: FunnelStepV2[];
}) {
  const state = usePageData<FunnelMetrics>({
    cacheKey: `funnels/builder/metrics#${funnelId}`,
    fetcher: () => funnelsApi.metrics(funnelId, 30),
    isEmpty: (m) => !m || (m.steps?.length ?? 0) === 0,
  });

  const stepName = (id: string) => {
    const i = steps.findIndex((s) => s.id === id);
    return i === -1 ? "Step" : steps[i].config.name?.trim() || `Page ${i + 1}`;
  };

  return (
    <div className="overflow-y-auto p-4 sm:p-6">
      <div className="mx-auto w-full max-w-4xl">
      <ContentState state={state} empty={{ title: "No funnel activity yet" }} variant="plain">
        {(m) => {
          const maxViews = Math.max(1, ...m.steps.map((s) => s.view_count ?? 0));
          const series: LineSeries[] = m.series?.length
            ? [
                {
                  label: "Views",
                  points: m.series.map((d) => d.views ?? 0),
                  area: true,
                },
                {
                  label: "Captures",
                  points: m.series.map((d) => d.captures ?? 0),
                  color: "#059669",
                },
              ]
            : [];
          return (
            <div className="space-y-4">
              <div className="space-y-1">
                <h2 className="text-base font-semibold text-foreground">Last 30 days</h2>
                <p className="text-xs text-muted-foreground">
                  Sessions, captures, and where visitors drop off.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <MetricCard label="Sessions" value={m.sessions ?? 0} />
                <MetricCard label="Leads" value={m.captures ?? 0} />
                <MetricCard label="Completed" value={m.completes ?? 0} />
                <MetricCard
                  label="Capture rate"
                  value={`${Math.round((m.capture_rate ?? 0) * 100)}%`}
                />
              </div>

              {series.length > 0 && (
                <section aria-label="Views and captures" className="rounded-xl border border-border bg-card p-4">
                  <h3 className="mb-3 text-sm font-semibold">Views & captures</h3>
                  <LineChart
                    series={series}
                    xLabels={m.series?.map((d) => d.day.slice(5)) ?? []}
                    height={220}
                  />
                </section>
              )}

              <section aria-label="Per-step drop-off" className="rounded-xl border border-border bg-card p-4">
                <h3 className="mb-3 text-sm font-semibold">Per-step drop-off</h3>
                <div className="space-y-2.5">
                  {m.steps.map((s) => (
                    <div key={s.step_id}>
                      <div className="mb-1 flex items-center justify-between text-xs">
                        <span className="font-medium">{stepName(s.step_id)}</span>
                        <span className="text-muted-foreground">
                          {s.view_count ?? 0} views
                          {typeof s.drop_rate === "number" &&
                            ` · ${Math.round((s.drop_rate ?? 0) * 100)}% drop`}
                        </span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
                        <div
                          className="h-full rounded-full bg-primary"
                          style={{ width: `${pct(s.view_count ?? 0, maxViews)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          );
        }}
      </ContentState>
      </div>
    </div>
  );
}
