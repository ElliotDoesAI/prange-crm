"use client";
import * as React from "react";
import { ExternalLink, RefreshCw, Trash2, Plug, Link2 } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { PillBadge } from "@/components/ui/pill-badge";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import {
  adsApi,
  adsApiMessage,
  platformLabel,
  type SocialAccount,
  type SocialAccountsResponse,
} from "@/lib/ads";
export function SocialAccountsPanel({
  open,
  onClose,
  onChanged,
}: {
  open: boolean;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [data, setData] = React.useState<SocialAccountsResponse | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const load = React.useCallback(async () => {
    setLoading(true);
    try {
      setData(await adsApi.listSocialAccounts());
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);
  React.useEffect(() => {
    if (open) void load();
  }, [open, load]);
  const sync = async () => {
    setBusy(true);
    try {
      const res = await adsApi.syncSocialAccounts();
      setData((d) => (d ? { ...d, accounts: res.accounts } : d));
      toast.success(
        res.accounts.length
          ? `Synced ${res.accounts.length} channel${res.accounts.length === 1 ? "" : "s"}`
          : "No connected channels found in Postiz yet",
      );
      onChanged();
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (a: SocialAccount) => {
    setBusy(true);
    try {
      await adsApi.deleteSocialAccount(a.id);
      setData((d) =>
        d ? { ...d, accounts: d.accounts.filter((x) => x.id !== a.id) } : d,
      );
      toast.success("Channel removed");
      onChanged();
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const accounts = data?.accounts ?? [];
  const configured = data?.configured ?? false;
  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title="Connect socials"
      footer={
        <Button variant="outline" size="sm" onClick={onClose}>
          Done
        </Button>
      }
    >
      <div className="space-y-4">
        <section
          aria-label="Connect an account"
          className="space-y-2 rounded-xl border border-border bg-card p-4"
        >
          <h3 className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <Plug className="size-4 text-primary" />
            1. Connect an account
          </h3>
          <p className="text-xs text-muted-foreground">
            Connecting Facebook, Instagram, Google Business, X, LinkedIn and
            more happens in the secure scheduler. Connect your accounts there,
            then come back and sync.
          </p>
          {configured && data?.connect_url ? (
            <a
              href={data.connect_url}
              target="_blank"
              rel="noopener noreferrer"
              className={buttonVariants({ size: "sm" })}
            >
              <Link2 className="size-4" /> Open connect page
              <ExternalLink className="size-3.5 opacity-70" />
            </a>
          ) : (
            <PillBadge tone="warning" size="sm">
              Social publishing isn&apos;t set up for this account yet
            </PillBadge>
          )}
        </section>

        <section
          aria-label="Connected channels"
          className="space-y-2 rounded-xl border border-border bg-card p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-foreground">
              2. Connected channels
            </h3>
            <Button
              variant="outline"
              size="sm"
              onClick={sync}
              disabled={busy || !configured}
            >
              <RefreshCw className={`size-4 ${busy ? "animate-spin" : ""}`} />
              Sync from scheduler
            </Button>
          </div>

          {loading ? (
            <p className="py-6 text-center text-sm text-muted-foreground">
              Loading…
            </p>
          ) : accounts.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border py-6 text-center text-sm text-muted-foreground">
              No channels connected yet. Connect accounts above, then hit
              “Sync”.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {accounts.map((a) => (
                <li
                  key={a.id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2"
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    {a.avatar_url ? (
                      <img
                        src={a.avatar_url}
                        alt=""
                        className="size-7 shrink-0 rounded-full object-cover"
                      />
                    ) : (
                      <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold uppercase text-muted-foreground">
                        {a.platform.slice(0, 2)}
                      </span>
                    )}
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-foreground">
                        {a.name || platformLabel(a.platform)}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {platformLabel(a.platform)}
                      </p>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {!a.active && (
                      <PillBadge tone="warning" size="sm">
                        Disconnected
                      </PillBadge>
                    )}
                    <button
                      type="button"
                      onClick={() => remove(a)}
                      disabled={busy}
                      className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive disabled:opacity-50"
                      aria-label="Remove channel"
                    >
                      <Trash2 className="size-4" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </SlideOverPanel>
  );
}
