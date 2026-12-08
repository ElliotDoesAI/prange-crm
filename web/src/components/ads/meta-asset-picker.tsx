"use client";
import * as React from "react";
import { Check, Loader2, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PillBadge } from "@/components/ui/pill-badge";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import {
  adsApi,
  adsApiMessage,
  type MetaAssets,
  type MetaAdAccount,
  type MetaPage,
  type MetaPixel,
} from "@/lib/ads";
export function MetaAssetPicker({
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
  const [assets, setAssets] = React.useState<MetaAssets | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [acctId, setAcctId] = React.useState<string | null>(null);
  const [pageId, setPageId] = React.useState<string | null>(null);
  const [pixelId, setPixelId] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!open || !connectionId) return;
    let cancelled = false;
    setLoading(true);
    setAssets(null);
    adsApi
      .getMetaAssets(connectionId)
      .then((a) => {
        if (cancelled) return;
        setAssets(a);
        setAcctId(a.selected.ad_account_id ?? a.adaccounts[0]?.id ?? null);
        setPageId(
          a.selected.page_id ?? (a.pages.length === 1 ? a.pages[0].id : null),
        );
        setPixelId(a.selected.pixel_id ?? null);
      })
      .catch((err) => !cancelled && toast.error(adsApiMessage(err)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [open, connectionId]);
  const pixels = (assets?.pixels ?? []).filter(
    (p) => !acctId || p.ad_account_id === acctId,
  );
  const save = async () => {
    if (!connectionId || !acctId) return;
    setSaving(true);
    try {
      await adsApi.selectMetaAssets(connectionId, {
        ad_account_id: acctId,
        page_id: pageId,
        pixel_id: pixelId,
      });
      toast.success("Meta account connected");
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
      title="Finish connecting Meta"
      subtitle={
        <span className="flex items-center gap-1.5">
          <ShieldCheck className="size-3.5 text-success" />
          Pick the ad account this client launches into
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
          <Button size="sm" onClick={save} disabled={!acctId || saving}>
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
          Couldn&apos;t load the connected assets. Try reconnecting Meta.
        </p>
      ) : (
        <div className="space-y-6">
          <Section
            title="Ad account"
            empty="No ad accounts found on this Meta login."
            count={assets.adaccounts.length}
          >
            {assets.adaccounts.map((a: MetaAdAccount) => (
              <PickRow
                key={a.id}
                active={a.id === acctId}
                onClick={() => {
                  setAcctId(a.id);
                  setPixelId(null);
                }}
                title={a.name}
                subtitle={`${a.id}${a.currency ? ` · ${a.currency}` : ""}`}
              />
            ))}
          </Section>

          <Section
            title="Page"
            hint="The Facebook Page ads post from"
            empty="No Pages found - connect a Page in Meta, then reconnect."
            count={assets.pages.length}
          >
            {assets.pages.map((p: MetaPage) => (
              <PickRow
                key={p.id}
                active={p.id === pageId}
                onClick={() => setPageId(p.id === pageId ? null : p.id)}
                title={p.name}
                subtitle={p.id}
              />
            ))}
          </Section>

          <Section
            title="Pixel"
            hint="Optional - for lead/conversion tracking"
            empty="No pixels on this ad account (optional)."
            count={pixels.length}
          >
            {pixels.map((p: MetaPixel) => (
              <PickRow
                key={p.id}
                active={p.id === pixelId}
                onClick={() => setPixelId(p.id === pixelId ? null : p.id)}
                title={p.name}
                subtitle={p.id}
              />
            ))}
          </Section>

          <div className="rounded-xl border border-rule-strong bg-panel-2 p-3 text-xs text-muted-foreground">
            Connecting only links the account. Launches are still created{" "}
            <strong>PAUSED</strong> - nothing spends until you activate it in
            Ads Manager.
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
