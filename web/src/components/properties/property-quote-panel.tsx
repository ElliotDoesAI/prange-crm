"use client";

import * as React from "react";
import { BadgeDollarSign } from "lucide-react";

import { ApiError } from "@/lib/api";
import { useMe } from "@/lib/use-me";
import { salesCanEdit, salesCanView } from "@/lib/sales-state";
import {
  createPropertyQuote,
  formatCents,
  getPropertyQuote,
  type Property,
  type QuoteBundle,
} from "@/lib/properties";

function messageOf(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        const d = (parsed as { detail: unknown }).detail;
        if (Array.isArray(d)) {
          const parts = d.map((e) => {
            if (typeof e === "string") return e;
            if (e !== null && typeof e === "object") {
              const m = (e as { msg?: unknown }).msg;
              const loc = (e as { loc?: unknown }).loc;
              const where = Array.isArray(loc) ? `${loc.slice(1).join(".")}: ` : "";
              return typeof m === "string" ? where + m : JSON.stringify(e);
            }
            return String(e);
          });
          return parts.join("; ") || body || err.message;
        }
        return String(d);
      }
    } catch {

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

type QuoteState =
  | { status: "loading" }
  | { status: "none" }
  | { status: "ready"; bundle: QuoteBundle }
  | { status: "error"; error: string };

export function PropertyQuotePanel({ property }: { property: Property }) {
  const { me, loading: meLoading } = useMe();
  const [state, setState] = React.useState<QuoteState>({ status: "loading" });
  const [creating, setCreating] = React.useState(false);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    setState({ status: "loading" });
    try {
      const bundle = await getPropertyQuote(property.id);
      setState({ status: "ready", bundle });
    } catch (err) {

      if (err instanceof ApiError && err.status === 404) {
        setState({ status: "none" });
      } else if (err instanceof ApiError && err.status === 403) {
        setState({
          status: "error",
          error: "Quotes are restricted for your role.",
        });
      } else {
        setState({ status: "error", error: messageOf(err) });
      }
    }
  }, [property.id]);

  React.useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate() {
    if (creating) return;
    setCreating(true);
    setActionError(null);
    try {
      const bundle = await createPropertyQuote(property.id);
      setState({ status: "ready", bundle });
    } catch (err) {

      if (err instanceof ApiError && err.status === 409) {
        setActionError(
          "Measure the lawn first; a quote needs a contact and a measured area."
        );
      } else {
        setActionError(messageOf(err));
      }
    } finally {
      setCreating(false);
    }
  }

  if (meLoading) {
    return <div className="h-11 animate-pulse rounded-lg bg-muted" />;
  }

  if (!salesCanView(me)) {
    return (
      <p className="text-xs text-muted-foreground">
        Quotes are restricted for your role.
      </p>
    );
  }

  const canCreate = salesCanEdit(me);

  if (state.status === "loading") {
    return <div className="h-11 animate-pulse rounded-lg bg-muted" />;
  }

  if (state.status === "error") {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-xs text-destructive">{state.error}</p>
        <button
          type="button"
          onClick={() => void load()}
          className="min-h-9 rounded-md border border-input px-3 text-xs text-foreground hover:bg-muted"
        >
          Retry
        </button>
      </div>
    );
  }

  if (state.status === "none") {
    return (
      <div>
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <BadgeDollarSign className="size-3.5" />
          No quote yet for this site
        </p>
        {canCreate ? (
          <button
            type="button"
            onClick={handleCreate}
            disabled={creating}
            className="mt-2 min-h-11 rounded-lg border border-input px-3 text-sm text-foreground hover:bg-muted disabled:opacity-50"
          >
            {creating ? "Creating…" : "Create draft quote"}
          </button>
        ) : (
          <p className="mt-1 text-xs text-muted-foreground">
            Your role can view quotes but not create them.
          </p>
        )}
        {actionError && (
          <p role="alert" className="mt-2 text-xs text-destructive">
            {actionError}
          </p>
        )}
      </div>
    );
  }

  const tiers = [...state.bundle.options].sort(
    (a, b) => a.sort_order - b.sort_order
  );

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-xs font-medium text-foreground">
          {state.bundle.quote.title || `Quote ${state.bundle.quote.number}`}
        </p>
        <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
          {state.bundle.quote.status}
        </span>
        {canCreate && (
          <button
            type="button"
            onClick={handleCreate}
            disabled={creating}
            title="Reload the saved draft quote (the server returns the open draft unchanged)"
            className="ml-auto min-h-9 rounded-md border border-input px-3 text-xs text-foreground hover:bg-muted disabled:opacity-50"
          >
                        {creating ? "Reloading…" : "Reload draft"}
          </button>
        )}
      </div>
      <ul className="mt-2 space-y-2">
        {tiers.map((t) => (
          <li
            key={t.id}
            className="flex items-center justify-between gap-2 rounded-lg border border-border bg-background px-3 py-2"
          >
            <div className="min-w-0">
              <p className="truncate text-xs font-medium text-foreground">
                {t.label}
                {t.is_recommended && (
                  <span className="ml-1.5 rounded bg-green-100 px-1.5 py-0.5 text-[10px] font-medium text-green-700">
                    Recommended
                  </span>
                )}
              </p>
              {t.name && (
                <p className="truncate text-[11px] text-muted-foreground">
                  {t.name}
                </p>
              )}
              {t.includes.length > 0 && (
                <ul className="mt-1 list-inside list-disc text-[11px] text-muted-foreground">
                  {t.includes.map((inc) => (
                    <li key={inc} className="truncate">{inc}</li>
                  ))}
                </ul>
              )}
            </div>
            <p className="shrink-0 text-sm font-semibold text-foreground">
              {formatCents(t.total_cents, state.bundle.quote.currency)}
            </p>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-[11px] text-muted-foreground">
        Draft only. Nothing is sent or charged from here.
      </p>
      {actionError && (
        <p role="alert" className="mt-2 text-xs text-destructive">
          {actionError}
        </p>
      )}
    </div>
  );
}
