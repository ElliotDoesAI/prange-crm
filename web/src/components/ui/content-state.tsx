"use client";

import * as React from "react";
import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import type { PageLoadState } from "@/lib/use-page-data";

type Variant = "card" | "table" | "plain";

interface EmptyConfig {
  title: string;
  description?: string;
  icon?: React.ReactNode;

  action?: React.ReactNode;
}

interface ContentStateProps<T> {
  state: PageLoadState<T>;
  children: (data: T) => React.ReactNode;
  empty?: EmptyConfig;

  variant?: Variant;

  skeletonRows?: number;
  className?: string;
}

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2.5 px-6 py-14 text-center">
      {children}
    </div>
  );
}

function LoadingState({ variant, rows }: { variant: Variant; rows: number }) {
  if (variant === "card") {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-busy aria-label="Loading">
        {Array.from({ length: rows }).map((_, i) => (
          <div
            key={i}
            className="skeleton-shimmer h-24 rounded-lg bg-muted ring-1 ring-border"
          />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-2 p-3" aria-busy aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton-shimmer h-11 rounded-lg bg-muted" />
      ))}
    </div>
  );
}

export function ContentState<T>({
  state,
  children,
  empty,
  variant = "table",
  skeletonRows = 6,
  className,
}: ContentStateProps<T>) {
  if (state.status === "loading") {
    return (
      <div className={className}>
        <LoadingState variant={variant} rows={variant === "card" ? 4 : skeletonRows} />
      </div>
    );
  }

  if (state.status === "error") {
    return (
      <div className={className}>
        <Centered>
          <span className="flex size-12 items-center justify-center rounded-xl border border-rule-strong bg-panel-2 text-muted-foreground">
            <AlertTriangle className="size-5" />
          </span>
          <p className="text-[18px] font-bold text-foreground">
            Couldn&apos;t load this view
          </p>
          <p className="max-w-sm text-sm text-muted-foreground">{state.error}</p>
          <Button variant="outline" size="sm" className="mt-1" onClick={state.retry}>
            <RefreshCw className="size-3.5" /> Retry
          </Button>
        </Centered>
      </div>
    );
  }

  if (state.status === "empty") {
    return (
      <div className={className}>
        <Centered>
          <span className="flex size-12 items-center justify-center rounded-xl border border-rule-strong bg-panel-2 text-muted-foreground">
            {empty?.icon ?? <Inbox className="size-5" />}
          </span>
          <p className="text-[18px] font-bold text-foreground">
            {empty?.title ?? "Nothing here yet"}
          </p>
          {empty?.description && (
            <p className="max-w-sm text-sm text-muted-foreground">
              {empty.description}
            </p>
          )}
          {empty?.action && <div className="mt-1">{empty.action}</div>}
        </Centered>
      </div>
    );
  }

  return <div className={cn(className)}>{children(state.data)}</div>;
}
