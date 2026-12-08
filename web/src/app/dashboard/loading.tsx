export default function DashboardLoading() {
  return (
    <div className="flex-1 overflow-y-auto p-6">
      <div className="space-y-4">
        <div className="h-12 w-full animate-pulse rounded-lg bg-muted" />
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="h-24 animate-pulse rounded-lg bg-muted" />
          <div className="h-24 animate-pulse rounded-lg bg-muted" />
          <div className="h-24 animate-pulse rounded-lg bg-muted" />
        </div>
        <div className="h-72 w-full animate-pulse rounded-lg bg-muted" />
      </div>
    </div>
  );
}
