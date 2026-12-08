"use client";
import * as React from "react";
import { PauseCircle, ExternalLink, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PillBadge } from "@/components/ui/pill-badge";
import {
  SlideOverPanel,
  SlideOverField,
} from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { formatDate } from "@/lib/format";
import {
  adsApi,
  adsApiMessage,
  formatCents,
  humanizeLaunchStatus,
  LAUNCH_TONE,
  PROVIDER_LABEL,
  type AdLaunch,
} from "@/lib/ads";
export function LaunchDetail({
  open,
  launch,
  onClose,
  onChanged,
}: {
  open: boolean;
  launch: AdLaunch | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [busy, setBusy] = React.useState(false);
  if (!launch) return null;
  const pause = async () => {
    setBusy(true);
    try {
      await adsApi.pauseLaunch(launch.id);
      toast.success("Marked paused");
      onChanged();
      onClose();
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const externalIds = Object.entries(launch.external_ids ?? {});
  const canPause =
    launch.status === "active" || launch.status === "paused_live";
  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title={launch.name || "Ad launch"}
      subtitle={
        <span className="flex items-center gap-2">
          <PillBadge tone={LAUNCH_TONE[launch.status]} size="sm" dot>
            {humanizeLaunchStatus(launch.status)}
          </PillBadge>
          <PillBadge tone="outline" size="sm">
            {PROVIDER_LABEL[launch.provider]}
          </PillBadge>
        </span>
      }
      footer={
        canPause ? (
          <>
            <Button variant="outline" size="sm" onClick={onClose}>
              Close
            </Button>
            <Button
              variant="destructive"
              size="sm"
              disabled={busy}
              onClick={pause}
            >
              <PauseCircle className="size-4" /> Mark paused
            </Button>
          </>
        ) : (
          <Button variant="outline" size="sm" onClick={onClose}>
            Close
          </Button>
        )
      }
    >
      <div className="space-y-4">
        {launch.status === "draft" || launch.status === "launching" ? (
          <div className="rounded-xl border border-rule-strong bg-panel-2 p-3 text-xs text-muted-foreground">
            <p className="flex items-center gap-1.5 font-semibold text-foreground">
              <ShieldAlert className="size-3.5" /> PAUSED-first
            </p>
            Objects are being built PAUSED. They never go live on their own -
            you activate in Ads Manager.
          </div>
        ) : null}

        {launch.error && (
          <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-xs text-destructive">
            {launch.error}
          </div>
        )}

        <div className="grid grid-cols-2 gap-x-4">
          <SlideOverField label="Daily budget">
            {formatCents(launch.budget_cents)}/day
          </SlideOverField>
          <SlideOverField label="Created">
            {launch.created_at ? formatDate(launch.created_at) : " - "}
          </SlideOverField>
        </div>

        {Object.keys(launch.answers ?? {}).length > 0 && (
          <section
            aria-label="Launch inputs"
            className="space-y-1.5 rounded-xl border border-border bg-card p-4"
          >
            <h3 className="text-sm font-semibold text-foreground">Inputs</h3>
            <dl className="space-y-1 rounded-lg border border-border p-3 text-sm">
              {Object.entries(launch.answers).map(([k, v]) => (
                <div key={k} className="flex items-start justify-between gap-3">
                  <dt className="text-xs text-muted-foreground">
                    {k.replace(/_/g, " ")}
                  </dt>
                  <dd className="min-w-0 max-w-[60%] truncate text-right text-foreground">
                    {String(v)}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        )}

        {externalIds.length > 0 && (
          <section
            aria-label="Created objects"
            className="space-y-1.5 rounded-xl border border-border bg-card p-4"
          >
            <h3 className="text-sm font-semibold text-foreground">
              Created objects
            </h3>
            <dl className="space-y-1 rounded-lg border border-border p-3 text-sm">
              {externalIds.map(([k, v]) => (
                <div key={k} className="flex items-start justify-between gap-3">
                  <dt className="text-xs text-muted-foreground">
                    {k.replace(/_/g, " ")}
                  </dt>
                  <dd className="truncate font-mono text-xs text-foreground">
                    {String(v)}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        )}
      </div>
    </SlideOverPanel>
  );
}
