import { MetricCard } from "@/components/ui/metric-card";
import {
  Card,
  CardHeader,
  CardTitle,
  CardContent,
  CardDescription,
} from "@/components/ui/card";
import { ContentState } from "@/components/ui/content-state";
import { LineChart } from "@/components/ui/line-chart";
import { usePageData } from "@/lib/use-page-data";
import { apiFetch } from "@/lib/api";
import {
  reportsApi,
  shortDay,
  type AppointmentsReport,
  type DateRange,
} from "@/lib/reports";
import { formatNumber } from "@/lib/format";
import { BreakdownTable } from "./report-chrome";

interface StaffMember {
  user_id: string;
  email: string | null;
  role: string;
}

export function AppointmentsTab({ days, range }: { days: number; range?: DateRange | null }) {
  const state = usePageData<{ report: AppointmentsReport; staff: StaffMember[] }>({ cacheKey: "app/dashboard/reports/page.tsx#5",
    deps: [days, range?.from ?? "", range?.to ?? ""],
    fetcher: async (signal) => {
      const [report, staff] = await Promise.all([
        reportsApi.appointments(days, signal, range),
        apiFetch<StaffMember[]>("/api/v1/staff", { signal }).catch(() => []),
      ]);
      return { report, staff };
    },
  });

  return (
    <ContentState state={state} variant="card" empty={{ title: "No appointment data" }}>
      {({ report, staff }) => {
        const byId = new Map(staff.map((m) => [m.user_id, m.email ?? m.user_id]));
        const resolveMember = (id: string | null, fallback: string) => {
          if (!id) return fallback;
          return byId.get(id) ?? fallback ?? `Member ${id.slice(0, 8)}`;
        };
        const sc = report.status_counts;
        const xLabels = report.series.map((p) => shortDay(p.day));
        return (
          <div className="space-y-5">
            <div className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(200px,1fr))]">
              <MetricCard label="Total" value={formatNumber(sc.total)} />
              <MetricCard label="Confirmed" value={formatNumber(sc.confirmed)} />
              <MetricCard label="Showed" value={formatNumber(sc.showed)} />
              <MetricCard label="Rescheduled" value={formatNumber(sc.rescheduled)} />
              <MetricCard label="Cancelled / no-show" value={formatNumber(sc.cancelled + sc.no_show)} />
            </div>

            <Card className="overflow-hidden">
              <CardHeader>
                <CardTitle className="text-[15px]">Bookings over time</CardTitle>
                <CardDescription>Last {report.days} days</CardDescription>
              </CardHeader>
              <CardContent>
                <LineChart
                  series={[{ label: "Bookings", points: report.series.map((p) => p.count), color: "var(--primary)", area: true }]}
                  xLabels={xLabels}
                  height={220}
                  formatValue={(v) => formatNumber(v)}
                />
              </CardContent>
            </Card>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <BreakdownTable title="By calendar" rows={report.by_calendar} />
              <BreakdownTable title="By team member" rows={report.by_member} resolve={resolveMember} />
            </div>
          </div>
        );
      }}
    </ContentState>
  );
}
