"use client";
import { usePageData } from "@/lib/use-page-data";
import { apiFetch } from "@/lib/api";
import { ContentState } from "@/components/ui/content-state";
import { MetricCard } from "@/components/ui/metric-card";
import type { DashboardReport } from "@/lib/reports";
export default function Dashboard() {
  const state = usePageData<DashboardReport>({
    cacheKey: "dashboard-summary",
    deps: [],
    fetcher: (signal) =>
      apiFetch("/api/v1/reports/dashboard?days=30", { signal }),
  });
  return (
    <>
      <h1 className="mb-4 text-xl font-semibold">Workspace overview</h1>
      <ContentState state={state} empty={{ title: "No activity yet" }}>
        {(data) => (
          <section className="grid gap-4 sm:grid-cols-3">
            <MetricCard
              label="New contacts"
              value={String(data.totals.new_contacts)}
            />
            <MetricCard
              label="Opportunities"
              value={String(data.totals.opportunities)}
            />
            <MetricCard label="Won deals" value={String(data.conversion.won)} />
          </section>
        )}
      </ContentState>
    </>
  );
}
