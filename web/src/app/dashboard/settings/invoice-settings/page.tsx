"use client";

import * as React from "react";
import { AlertTriangle, Percent, DollarSign, Wallet, Save } from "lucide-react";

import { SettingsHeading } from "@/components/settings-heading";
import { MetricCard } from "@/components/ui/metric-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import { ContentState } from "@/components/ui/content-state";
import { toast } from "@/components/ui/sonner";
import { usePageData } from "@/lib/use-page-data";
import { isAgencyOrg, useOrgs } from "@/lib/use-orgs";
import { formatCurrency } from "@/lib/format";
import { ApiError } from "@/lib/api";
import type { Org } from "@/lib/types";
import {
  previewRebillingFeeCents,
  type RebillingPolicy,
} from "@/lib/lean-fsm";
import {
  createSubmitGuard,
  SalesIdentityBoundary,
  useSalesMe,
  useSalesTransport,
} from "@/lib/sales-state";

const PREVIEW_CHARGE_CENTS = 100000;

function apiMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String((parsed as { detail: unknown }).detail);
      }
    } catch {

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

function describePolicy(p: RebillingPolicy): string {
  if (!p.enabled) return "Off - no platform fee";
  const base =
    p.mode === "flat"
      ? `${formatCurrency(p.flat_cents / 100)} flat / invoice`
      : `${(p.percent_bps / 100).toFixed(2)}% of each charge`;
  const floor = p.min_cents ? ` · floor ${formatCurrency(p.min_cents / 100)}` : "";
  const cap =
    p.max_cents !== null && p.max_cents !== undefined
      ? ` · cap ${formatCurrency(p.max_cents / 100)}`
      : "";
  return `${base}${floor}${cap}`;
}

interface OrgPolicy {
  org: Org;
  policy: RebillingPolicy;
  stored: boolean;

  loadFailed: boolean;
  loadError: string | null;
}

const DEFAULT_POLICY: RebillingPolicy = {
  enabled: false,
  mode: "percent",
  percent_bps: 1000,
  flat_cents: 0,
  min_cents: 0,
  max_cents: null,
};

function PolicyEditor({
  org,
  initial,
  loadFailed,
  onSaved,
}: {
  org: Org;
  initial: RebillingPolicy;
  loadFailed: boolean;
  onSaved: (p: RebillingPolicy) => void;
}) {
  const [policy, setPolicy] = React.useState<RebillingPolicy>(initial);
  const [busy, setBusy] = React.useState(false);

  const transport = useSalesTransport(`fee:${org.id}`);

  const [baseline, setBaseline] = React.useState<RebillingPolicy>(initial);
  const baselineRef = React.useRef(JSON.stringify(initial));
  const policyRef = React.useRef(policy);
  policyRef.current = policy;

  const [conflict, setConflict] = React.useState(false);
  const saveGuardRef = React.useRef(createSubmitGuard());

  React.useEffect(() => {
    const serverJSON = JSON.stringify(initial);
    if (serverJSON === baselineRef.current) return;
    const wasClean = JSON.stringify(policyRef.current) === baselineRef.current;
    baselineRef.current = serverJSON;
    setBaseline(initial);
    if (wasClean) {
      setPolicy(initial);
    } else {
      setConflict(true);
    }
  }, [initial]);

  const dirty = JSON.stringify(policy) !== JSON.stringify(baseline);
  const previewFee = previewRebillingFeeCents(policy, PREVIEW_CHARGE_CENTS);

  const set = <K extends keyof RebillingPolicy>(k: K, v: RebillingPolicy[K]) =>
    setPolicy((p) => ({ ...p, [k]: v }));

  const save = async () => {
    if (conflict) return;

    if (!saveGuardRef.current.tryBegin()) return;

    const body = { ...policyRef.current };
    setBusy(true);
    try {
      const res = await transport.request<RebillingPolicy & { stored: boolean }>(`/api/v1/orgs/${org.id}/rebilling`, {
        method: "PUT",
        body: JSON.stringify(body),
      });
      const saved: RebillingPolicy = {
        enabled: res.enabled,
        mode: res.mode,
        percent_bps: res.percent_bps,
        flat_cents: res.flat_cents,
        min_cents: res.min_cents,
        max_cents: res.max_cents,
      };
      const savedJSON = JSON.stringify(saved);
      baselineRef.current = savedJSON;
      setBaseline(saved);
      if (JSON.stringify(policyRef.current) === JSON.stringify(body)) {
        setPolicy(saved);
      } else {

        setConflict(true);
      }
      onSaved(saved);
      toast.success(`Invoice fee policy saved for ${org.name}`);
    } catch (err) {

      toast.error(apiMessage(err));
    } finally {
      saveGuardRef.current.end();
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3 rounded-lg border border-border bg-muted/30 p-3.5">
      <div className="flex items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm font-medium text-foreground">
          <Switch
            checked={policy.enabled}
            onCheckedChange={(v) => set("enabled", v)}
            aria-label={`Enable invoice application fee for ${org.name}`}
          />
          {policy.enabled ? "Application fee on" : "Application fee off"}
        </label>
        <span className="text-xs text-muted-foreground">
          On a {formatCurrency(PREVIEW_CHARGE_CENTS / 100)} charge you take{" "}
          <span className="font-semibold text-foreground">
            {formatCurrency(previewFee / 100)}
          </span>
        </span>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">Mode</label>
          <Select value={policy.mode} onValueChange={(v) => set("mode", v)}>
            <SelectTrigger className="h-8" disabled={!policy.enabled}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="percent">Percent</SelectItem>
              <SelectItem value="flat">Flat</SelectItem>
            </SelectContent>
          </Select>
        </div>

        {policy.mode === "percent" ? (
          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">Markup %</label>
            <div className="relative">
              <Input
                type="number"
                min={0}
                max={100}
                step={0.25}
                className="h-8 pr-7"
                disabled={!policy.enabled}
                value={(policy.percent_bps / 100).toString()}
                onChange={(e) =>
                  set(
                    "percent_bps",
                    Math.round(Math.max(0, Number(e.target.value || 0)) * 100)
                  )
                }
              />
              <Percent className="absolute right-2 top-2 size-3.5 text-muted-foreground" />
            </div>
          </div>
        ) : (
          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">Flat fee ($)</label>
            <Input
              type="number"
              min={0}
              step={1}
              className="h-8"
              disabled={!policy.enabled}
              value={(policy.flat_cents / 100).toString()}
              onChange={(e) =>
                set(
                  "flat_cents",
                  Math.round(Math.max(0, Number(e.target.value || 0)) * 100)
                )
              }
            />
          </div>
        )}

        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">Floor ($)</label>
          <Input
            type="number"
            min={0}
            step={1}
            className="h-8"
            disabled={!policy.enabled}
            value={(policy.min_cents / 100).toString()}
            onChange={(e) =>
              set(
                "min_cents",
                Math.round(Math.max(0, Number(e.target.value || 0)) * 100)
              )
            }
          />
        </div>

        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">Cap ($, blank = none)</label>
          <Input
            type="number"
            min={0}
            step={1}
            className="h-8"
            disabled={!policy.enabled}
            value={
              policy.max_cents === null || policy.max_cents === undefined
                ? ""
                : (policy.max_cents / 100).toString()
            }
            onChange={(e) => {
              const raw = e.target.value.trim();
              set(
                "max_cents",
                raw === "" ? null : Math.round(Math.max(0, Number(raw)) * 100)
              );
            }}
          />
        </div>
      </div>

      {conflict && (
        <p role="alert" className="flex flex-wrap items-center gap-2 rounded-md border border-amber-300/60 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          A newer stored policy arrived while you had unsaved edits - your draft is kept. Review before saving.
          <button type="button" onClick={() => { setPolicy(baseline); setConflict(false); }} className="font-semibold underline">
            Use stored value
          </button>
          <button type="button" onClick={() => setConflict(false)} className="font-semibold underline">
            Keep my edits
          </button>
        </p>
      )}
      <div className="flex justify-end">
        <Button size="sm" className="h-7" disabled={!dirty || busy || loadFailed || conflict} onClick={save}>
          <Save className="mr-1 size-3.5" />
          {busy ? "Saving…" : loadFailed ? "Load failed - retry first" : "Save"}
        </Button>
      </div>
    </div>
  );
}

export default function InvoiceSettingsPage() {
  return (
    <SalesIdentityBoundary>
      <InvoiceSettingsView />
    </SalesIdentityBoundary>
  );
}

function InvoiceSettingsView() {
  const { orgs, activeOrg, loading } = useOrgs();

  const { me, loading: salesMeLoading, error: salesMeError, retry: salesMeRetry } = useSalesMe("fee");

  const viewTransport = useSalesTransport("fee:list");
  const isReseller =
    me?.org_type === "platform" || me?.org_type === "agency" || isAgencyOrg(activeOrg);
  const children = React.useMemo(
    () => orgs.filter((o) => !isAgencyOrg(o)),
    [orgs]
  );

  const refetchRef = React.useRef<(() => void) | null>(null);
  const refresh = () => refetchRef.current?.();

  const state = usePageData<OrgPolicy[]>({
    cacheKey: "app/dashboard/settings/invoice-settings/page.tsx#1",
    isEmpty: (data) => data.length === 0,
    deps: [children.map((o) => o.id).join(",")],

    refetchRef,
    fetcher: async () => {

      const rows = await Promise.all(
        children.map(async (org) => {
          try {
            const res = await viewTransport.read<RebillingPolicy & { stored: boolean }>(`/api/v1/orgs/${org.id}/rebilling`);
            const policy: RebillingPolicy = {
              enabled: res.enabled,
              mode: res.mode,
              percent_bps: res.percent_bps,
              flat_cents: res.flat_cents,
              min_cents: res.min_cents,
              max_cents: res.max_cents,
            };
            return { org, policy, stored: res.stored ?? false, loadFailed: false, loadError: null };
          } catch (err) {
            return {
              org,
              policy: { ...DEFAULT_POLICY },
              stored: false,
              loadFailed: true,
              loadError: apiMessage(err),
            };
          }
        })
      );
      return rows;
    },
  });

  return (
    <div className="w-full space-y-6">
      <SettingsHeading
        label="Invoice settings"
        description="The platform markup taken on client collections. Default off, one save area per client row."
      />
      <div>
        {salesMeError ? (
          <ContentState state={{ status: "error", error: salesMeError, retry: salesMeRetry }}>{() => null}</ContentState>
        ) : loading || salesMeLoading ? (
          <div className="h-24 animate-pulse rounded-xl bg-muted" />
        ) : !isReseller ? (
          <div className="flex flex-col items-center justify-center gap-2.5 rounded-xl border border-dashed border-border px-6 py-20 text-center">
            <span className="flex size-11 items-center justify-center rounded-full bg-muted text-muted-foreground">
              <AlertTriangle className="size-5" />
            </span>
            <p className="text-sm font-semibold text-foreground">Managing workspace required</p>
            <p className="max-w-md text-xs text-muted-foreground">
              Invoice application-fee policy is set on client accounts from the
              managing workspace.
            </p>
          </div>
        ) : (
          <ContentState
            state={state}
            variant="card"
            empty={{
              title: "No client accounts",
              description: "Create a client account to set its invoice application fee.",
            }}
          >
            {(rows) => {
              const activeCount = rows.filter((r) => r.policy.enabled).length;
              return (
                <div className="space-y-5">
                  <div className="grid gap-4 sm:grid-cols-3">
                    <MetricCard
                      label="Client accounts"
                      value={rows.length}
                      icon={<Wallet className="size-4" />}
                      iconClassName="bg-slate-100 text-slate-600"
                      accent="bg-slate-500"
                    />
                    <MetricCard
                      label="Fee enabled"
                      value={`${activeCount} / ${rows.length}`}
                      icon={<Percent className="size-4" />}
                      iconClassName="bg-green-50 text-green-600"
                      accent="bg-green-500"
                      hint="Clients with a platform application fee turned on"
                    />
                    <MetricCard
                      label="Default markup"
                      value="10.00%"
                      icon={<DollarSign className="size-4" />}
                      iconClassName="bg-blue-50 text-blue-600"
                      accent="bg-blue-500"
                      hint="Suggested starting margin per client"
                    />
                  </div>

                  <section aria-label="Invoice application fee">
                    <h3 className="text-[15px] font-semibold text-foreground">Invoice application fee</h3>
                    <p className="mt-1 text-sm text-muted-foreground">
                      The platform markup taken on every charge a client collects
                      from its customers (Stripe application fee). Default off.
                    </p>
                    <div className="mt-4 space-y-4">
                      {rows.map(({ org, policy, stored, loadFailed, loadError }) => (
                        <div key={org.id} className="space-y-2">
                          <div className="flex items-center justify-between gap-3">
                            <div className="flex items-center gap-2">
                              <span className="text-sm font-semibold text-foreground">
                                {org.name}
                              </span>
                              {loadFailed ? (
                                <Badge variant="destructive">load failed</Badge>
                              ) : stored ? (
                                <Badge variant="secondary">configured</Badge>
                              ) : (
                                <Badge variant="outline">default</Badge>
                              )}
                            </div>
                            <span className="text-xs text-muted-foreground">
                              {loadFailed ? "policy unknown - reload before editing" : describePolicy(policy)}
                            </span>
                          </div>
                          {loadFailed && (
                            <p role="alert" className="flex flex-wrap items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                              Fee policy failed to load ({loadError ?? "unknown error"}) - saving is blocked so a default-off policy can never overwrite the stored one.{" "}
                              <button
                                type="button"
                                onClick={refresh}
                                className="font-semibold underline"
                              >
                                Retry
                              </button>
                            </p>
                          )}
                          <PolicyEditor
                            org={org}
                            initial={policy}
                            loadFailed={loadFailed}
                            onSaved={refresh}
                          />
                        </div>
                      ))}
                    </div>
                  </section>
                </div>
              );
            }}
          </ContentState>
        )}
      </div>
    </div>
  );
}
