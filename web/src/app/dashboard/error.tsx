"use client";
import { reportApplicationEvent } from "@/lib/posthog-client";
import * as React from "react";
import Link from "next/link";
import { AlertTriangle } from "lucide-react";
export default function DashboardError({
  error,
  reset,
}: {
  error: Error & {
    digest?: string;
  };
  reset: () => void;
}) {
  React.useEffect(() => {
    void reportApplicationEvent("application_error");
  }, [error]);
  return (
    <div
      data-testid="dashboard-error-boundary"
      className="flex min-h-[60vh] w-full flex-1 items-center justify-center bg-background px-4 py-10"
    >
      <div className="flex w-full max-w-md flex-col items-center gap-2.5 rounded-xl border border-border bg-card px-6 py-12 text-center">
        <span className="flex size-12 items-center justify-center rounded-xl border border-rule-strong bg-panel-2 text-muted-foreground">
          <AlertTriangle className="size-5" />
        </span>
        <h2 className="font-sans text-[18px] font-bold tracking-tight text-foreground">
          This page hit a snag
        </h2>
        <p className="max-w-sm text-sm leading-relaxed text-muted-foreground">
          The page could not load. Try again or return to the dashboard.
        </p>
        <div className="mt-1 flex flex-col gap-2">
          <button
            type="button"
            data-testid="dashboard-error-retry"
            onClick={reset}
            className="inline-flex min-h-[44px] w-full items-center justify-center rounded-xl bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground transition-colors hover:bg-accent-hover"
          >
            Try again
          </button>
          <Link
            href="/dashboard"
            className="inline-flex min-h-[44px] w-full items-center justify-center rounded-xl border border-rule-strong bg-card px-4 py-2.5 text-sm font-semibold text-foreground transition-colors hover:bg-muted"
          >
            Go to my dashboard
          </Link>
        </div>
      </div>
    </div>
  );
}
