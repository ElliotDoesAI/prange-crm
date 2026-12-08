"use client";
import * as React from "react";
import { Check, Loader2, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import {
  adsApi,
  adsApiMessage,
  type GoogleAssets,
  type GoogleCustomer,
  type GoogleConversionAction,
} from "@/lib/ads";
export function GoogleAssetPicker({
  open,
  connectionId,
  onClose,
  onSelected,
}: {
  open: boolean;
  connectionId: string | null;
  onClose: () => void;
  onSelected: () => void;
}) {
  const [assets, setAssets] = React.useState<GoogleAssets | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [customerId, setCustomerId] = React.useState<string | null>(null);
  const [convActionId, setConvActionId] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!open || !connectionId) return;
    let cancelled = false;
    setLoading(true);
    setAssets(null);
    adsApi
      .getGoogleAssets(connectionId)
      .then((a) => {
        if (cancelled) return;
        setAssets(a);
        const selectable = a.customers.filter((c) => !c.is_manager);
        setCustomerId(
          a.selected.customer_id ??
            (selectable.length === 1 ? selectable[0].id : null),
        );
        setConvActionId(a.selected.conversion_action_id ?? null);
      })
      .catch((err) => !cancelled && toast.error(adsApiMessage(err)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [open, connectionId]);
  const selectable = (assets?.customers ?? []).filter((c) => !c.is_manager);
  const convActions =
    selectable.find((c) => c.id === customerId)?.conversion_actions ?? [];
  const save = async () => {
    if (!connectionId || !customerId) return;
    setSaving(true);
    try {
      await adsApi.selectGoogleAssets(connectionId, {
        customer_id: customerId,
        conversion_action_id: convActionId,
      });
      toast.success("Google account connected");
      onSelected();
      onClose();
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setSaving(false);
    }
  };
  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title="Finish connecting Google"
      subtitle={
        <span className="flex items-center gap-1.5">
          <ShieldCheck className="size-3.5 text-success" />
          Pick the Google Ads account this client launches into
        </span>
      }
      footer={
        <>
          <Button
            variant="outline"
            size="sm"
            onClick={onClose}
            disabled={saving}
          >
            Cancel
          </Button>
          <Button size="sm" onClick={save} disabled={!customerId || saving}>
            {saving ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <Check className="size-4" />
            )}
            Use this account
          </Button>
        </>
      }
    >
      {loading ? (
        <div className="flex items-center justify-center py-12 text-muted-foreground">
          <Loader2 className="size-5 animate-spin" />
        </div>
      ) : !assets ? (
        <p className="rounded-lg border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          Couldn&apos;t load the connected accounts. Try reconnecting Google.
        </p>
      ) : (
        <div className="space-y-6">
          <Section
            title="Google Ads account"
            empty="No reachable client accounts on this Google login (manager-only logins can't launch). Have the client create or link a Google Ads account, then reconnect."
            count={selectable.length}
          >
            {selectable.map((c: GoogleCustomer) => (
              <PickRow
                key={c.id}
                active={c.id === customerId}
                onClick={() => {
                  setCustomerId(c.id);
                  setConvActionId(null);
                }}
                title={c.name}
                subtitle={`${c.display_id}${c.currency ? ` · ${c.currency}` : ""}`}
              />
            ))}
          </Section>

          <Section
            title="Conversion action"
            hint="Optional - what counts as a conversion"
            empty="No conversion actions on this account (optional - set one up in Google Ads)."
            count={convActions.length}
          >
            {convActions.map((a: GoogleConversionAction) => (
              <PickRow
                key={a.id}
                active={a.id === convActionId}
                onClick={() =>
                  setConvActionId(a.id === convActionId ? null : a.id)
                }
                title={a.name}
                subtitle={`${a.id}${a.type ? ` · ${a.type}` : ""}`}
              />
            ))}
          </Section>

          <div className="rounded-xl border border-rule-strong bg-panel-2 p-3 text-xs text-muted-foreground">
            Connecting only links the account. Campaigns are still created{" "}
            <strong>PAUSED</strong> - nothing spends until you enable it in
            Google Ads.
          </div>
        </div>
      )}
    </SlideOverPanel>
  );
}
function Section({
  title,
  hint,
  empty,
  count,
  children,
}: {
  title: string;
  hint?: string;
  empty: string;
  count: number;
  children: React.ReactNode;
}) {
  return (
    <section
      aria-label={title}
      className="space-y-2 rounded-xl border border-border bg-card p-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-foreground">{title}</h3>
        {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
      </div>
      {count === 0 ? (
        <p className="rounded-lg border border-dashed border-border px-3 py-2.5 text-xs text-muted-foreground">
          {empty}
        </p>
      ) : (
        <div className="space-y-1.5">{children}</div>
      )}
    </section>
  );
}
function PickRow({
  active,
  onClick,
  title,
  subtitle,
}: {
  active: boolean;
  onClick: () => void;
  title: string;
  subtitle: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex w-full items-center justify-between gap-3 rounded-lg border p-2.5 text-left transition-colors",
        active
          ? "border-primary bg-primary/5 ring-1 ring-primary"
          : "border-border hover:bg-muted/50",
      )}
    >
      <div className="min-w-0">
        <p className="truncate text-sm font-medium text-foreground">{title}</p>
        <p className="truncate font-mono text-xs text-muted-foreground">
          {subtitle}
        </p>
      </div>
      {active && <Check className="size-4 shrink-0 text-primary" />}
    </button>
  );
}
