"use client";
import { QRCodeSVG } from "@rc-component/qrcode";

import * as React from "react";
import { Copy, Check, ExternalLink } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/sonner";
import { funnelsApi } from "@/lib/funnels";
import { InspectorRow } from "@/components/funnels/blocks/shared";
import type { FunnelEditor } from "./use-funnel-editor";

function CopyRow({ label, value, testid }: { label: string; value: string; testid?: string }) {
  const [copied, setCopied] = React.useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      toast.success("Copied");
      setTimeout(() => setCopied(false), 1500);
    } catch {
      toast.error("Copy failed");
    }
  };
  return (
    <InspectorRow label={label}>
      <div className="flex items-center gap-1.5">
        <Input readOnly value={value} className="font-mono text-xs" data-testid={testid} />
        <Button
          type="button"
          variant="outline"
          size="icon"
          onClick={copy}
          data-testid={testid ? `${testid}-copy` : undefined}
          aria-label={`Copy ${label}`}
        >
          {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
        </Button>
      </div>
    </InspectorRow>
  );
}

export function SharePanel({ editor }: { editor: FunnelEditor }) {
  const funnel = editor.state.funnel;
  const origin =
    typeof window !== "undefined" ? window.location.origin : (process.env.NEXT_PUBLIC_SITE_URL || "");
  const canonical = `${origin}/f/${funnel.id}`;

  const [hostSlug, setHostSlug] = React.useState<string | null>(null);
  const [slugDraft, setSlugDraft] = React.useState("");
  const [savingSlug, setSavingSlug] = React.useState(false);
  const [previewBusy, setPreviewBusy] = React.useState(false);

  const openPreview = async () => {
    if (previewBusy) return;
    setPreviewBusy(true);
    try {
      const minted = await funnelsApi.createPreviewToken(funnel.id);
      window.open(minted.preview_path, "_blank", "noreferrer");
    } catch {
      toast.error("Preview unavailable");
    } finally {
      setPreviewBusy(false);
    }
  };

  React.useEffect(() => {
    let alive = true;
    funnelsApi
      .getHostSlug()
      .then((r) => {
        if (!alive) return;
        setHostSlug(r.host_slug);
        setSlugDraft(r.host_slug ?? "");
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  const baseDomain = process.env.NEXT_PUBLIC_FUNNEL_DOMAIN;
  const subdomainUrl = hostSlug && baseDomain ? `https://${hostSlug}.${baseDomain}/${encodeURIComponent(funnel.slug || funnel.id)}` : null;

  const iframeSnippet = `<iframe src="${canonical}" style="border:0;width:100%;height:100vh" title="Form"></iframe>`;

  const saveSlug = async () => {
    const v = slugDraft.trim().toLowerCase();
    if (!v) return;
    setSavingSlug(true);
    try {
      const r = await funnelsApi.putHostSlug(v);
      setHostSlug(r.host_slug);
      toast.success("Subdomain saved");
    } catch (e) {
      const msg = e instanceof Error ? e.message : "";
      toast.error(
        msg.includes("409") ? "That subdomain is taken" : "Invalid subdomain"
      );
    } finally {
      setSavingSlug(false);
    }
  };

  return (
    <div className="space-y-4 p-4" data-testid="share-panel">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold">Share & embed</h3>
        <p className="text-xs text-muted-foreground">
          {funnel.status === "published"
            ? "Live - anyone with the link can complete it."
            : "Publish the funnel to make these links live."}
        </p>
      </div>

      <section aria-label="Public link" className="space-y-3 rounded-xl border border-border bg-card p-3">
      <CopyRow label="Public link" value={canonical} testid="share-url" />

      <button
        type="button"
        onClick={() => void openPreview()}
        disabled={previewBusy}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline disabled:opacity-50"
      >
        <ExternalLink className="size-4" /> Open preview
      </button>

      <QRCodeSVG value={canonical} size={160} title="Funnel link" />
      </section>

      <section aria-label="Embed on your site" className="space-y-1.5 rounded-xl border border-border bg-card p-3">
        <h3 className="text-xs font-semibold text-foreground">Embed on your site</h3>
        <textarea
          readOnly
          value={iframeSnippet}
          rows={3}
          data-testid="share-iframe"
          onFocus={(e) => e.currentTarget.select()}
          className="w-full rounded-md border border-input bg-muted/40 px-2.5 py-1.5 font-mono text-xs outline-none"
        />
        <Button
          type="button"
          variant="outline"
          size="sm"
          data-testid="share-iframe-copy"
          onClick={async () => {
            await navigator.clipboard.writeText(iframeSnippet);
            toast.success("Embed snippet copied");
          }}
        >
          <Copy className="mr-1.5 size-3.5" /> Copy embed code
        </Button>
      </section>

      <section aria-label="Custom subdomain" className="space-y-1.5 rounded-xl border border-border bg-card p-3">
        <h3 className="text-xs font-semibold text-foreground">Custom subdomain</h3>
        <div className="space-y-1.5">
          <span className="text-xs font-medium text-muted-foreground">Subdomain</span>
          <div className="flex flex-wrap items-center gap-1.5">
            <Input
              value={slugDraft}
              onChange={(e) => setSlugDraft(e.target.value)}
              placeholder="your-brand"
              className="lowercase"
            />
            <Button
              type="button"
              size="sm"
              onClick={() => void saveSlug()}
              disabled={savingSlug || !slugDraft.trim()}
            >
              Save
            </Button>
          </div>
        </div>
        {subdomainUrl && <CopyRow label="Subdomain link" value={subdomainUrl} />}
      </section>
    </div>
  );
}
