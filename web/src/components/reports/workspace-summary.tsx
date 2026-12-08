"use client";
import { apiFetch } from "@/lib/api";
import { shortDay, type SeriesPoint } from "@/lib/reports";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { LineChart } from "@/components/ui/line-chart";

type Calls = {
  outcomes: { total: number; answered: number; missed: number };
  avg_duration_sec: number;
  direction: { inbound: number; outbound: number };
  series: SeriesPoint[];
};
type RecentCall = { id: string; direction: string | null; created_at: string };
type Revenue = {
  totals: { currency: string; amount_cents: number; invoice_count: number }[];
};

export function WorkspaceSummary({ days }: { days: number }) {
  const calls = usePageData<Calls>({
    cacheKey: "reports/calls",
    deps: [days],
    fetcher: (signal) =>
      apiFetch("/api/v1/reports/calls?days=" + days, { signal }),
  });
  const history = usePageData<RecentCall[]>({
    cacheKey: "reports/recent-calls",
    fetcher: (signal) => apiFetch("/api/v1/calls?limit=20", { signal }),
  });
  const revenue = usePageData<Revenue>({
    cacheKey: "reports/revenue",
    deps: [days],
    fetcher: (signal) =>
      apiFetch("/api/v1/reports/revenue?days=" + days, { signal }),
  });
  return (
    <div className="my-4 grid gap-4 sm:grid-cols-2">
      <section className="rounded border p-4">
        <h2>Call activity</h2>
        <ContentState state={calls}>
          {(data) => (
            <>
              <dl>
                {Object.entries({
                  Total: data.outcomes.total,
                  Answered: data.outcomes.answered,
                  Missed: data.outcomes.missed,
                  Inbound: data.direction.inbound,
                  Outbound: data.direction.outbound,
                }).map(([label, value]) => (
                  <div key={label} className="flex justify-between">
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              <p>
                Average duration: {Math.round(data.avg_duration_sec)} seconds
              </p>
              {data.series.length > 0 && (
                <LineChart
                  series={[
                    {
                      label: "Calls",
                      points: data.series.map((point) => point.count),
                    },
                  ]}
                  xLabels={data.series.map((point) => shortDay(point.day))}
                />
              )}
            </>
          )}
        </ContentState>
      </section>
      <section className="rounded border p-4">
        <h2>Revenue</h2>
        <ContentState state={revenue}>
          {(data) =>
            data.totals.length ? (
              <table>
                <caption>Payments in this period</caption>
                <thead>
                  <tr>
                    <th>Currency</th>
                    <th>Invoices</th>
                    <th>Paid</th>
                  </tr>
                </thead>
                <tbody>
                  {data.totals.map((row) => (
                    <tr key={row.currency}>
                      <td>{row.currency.toUpperCase()}</td>
                      <td>{row.invoice_count}</td>
                      <td>
                        {(row.amount_cents / 100).toLocaleString(undefined, {
                          style: "currency",
                          currency: row.currency,
                        })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p>No invoice payments in this period.</p>
            )
          }
        </ContentState>
      </section>
      <section className="rounded border p-4 sm:col-span-2">
        <h2>Recent calls</h2>
        <ContentState state={history}>
          {(rows) =>
            rows.length ? (
              <table>
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Direction</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.id}>
                      <td>{new Date(row.created_at).toLocaleString()}</td>
                      <td>{row.direction || "Unknown"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p>No recent calls.</p>
            )
          }
        </ContentState>
      </section>
    </div>
  );
}
