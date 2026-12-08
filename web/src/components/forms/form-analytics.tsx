"use client";

import type { ReactNode } from "react";
import type { FormAnalytics as FormAnalyticsType } from "@/lib/forms";

export function FormAnalytics({ analytics }: { analytics: FormAnalyticsType }) {
  return (
    <div className="max-w-2xl space-y-4">
      <div className="grid gap-4 sm:grid-cols-3">
        <AnalyticsStat label="Views" value={analytics.view_count} />
        <AnalyticsStat label="Submissions" value={analytics.submission_count} />
        <AnalyticsStat label="Conversion rate" value={`${analytics.conversion_rate}%`} />
      </div>

      {Object.keys(analytics.by_status).length > 0 && (
        <section aria-label="Submissions by status" className="rounded-xl border border-border bg-card p-4">
          <p className="mb-2 text-sm font-medium text-foreground">By status (last window)</p>
          <div className="flex flex-wrap gap-4 text-sm text-muted-foreground">
            {Object.entries(analytics.by_status).map(([status, count]) => (
              <span key={status}>
                {status}: <span className="font-medium text-foreground">{count}</span>
              </span>
            ))}
          </div>
        </section>
      )}

      <section aria-label="Daily submissions" className="rounded-xl border border-border bg-card p-4">
        <p className="mb-2 text-sm font-medium text-foreground">Daily submissions</p>
        {analytics.series.length === 0 ? (
          <p className="text-sm text-muted-foreground">No submissions in this window yet.</p>
        ) : (
          <div className="space-y-1">
            {analytics.series.map((row) => (
              <div key={row.day} className="flex items-center justify-between text-sm">
                <span className="text-muted-foreground">{row.day}</span>
                <span className="font-medium text-foreground">{row.submissions}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function AnalyticsStat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="text-xl font-bold tabular-nums text-foreground">{value}</div>
      <div className="mt-1 text-xs text-muted-foreground">{label}</div>
    </div>
  );
}
