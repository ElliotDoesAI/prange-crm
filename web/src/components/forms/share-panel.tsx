"use client";

import * as React from "react";
import { Copy, ExternalLink } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { toast } from "@/components/ui/sonner";
import type { FormDetail } from "@/lib/forms";
import { publicFormsApi } from "@/lib/forms";

interface SharePanelProps {
  form: FormDetail;
  onPublish: () => void;
  onUnpublish: () => void;
  publishing?: boolean;
}

function copy(text: string, label: string) {
  void navigator.clipboard
    ?.writeText(text)
    .then(() => toast.success(`${label} copied`))
    .catch(() => toast.error("Couldn't copy"));
}

export function SharePanel({ form, onPublish, onUnpublish, publishing }: SharePanelProps) {
  const published = form.status === "published";

  return (
    <div className="max-w-2xl space-y-4">
      <section aria-label="Publish" className="space-y-2 rounded-xl border border-border bg-card p-4">
        <h3 className="text-sm font-semibold text-foreground">Go live</h3>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Label>Published</Label>
          <p className="text-xs text-muted-foreground">
            {published ? "Live - the hosted page and embeds are reachable." : "Draft - not reachable until published."}
          </p>
        </div>
        <Switch
          checked={published}
          disabled={publishing}
          onCheckedChange={(v) => (v ? onPublish() : onUnpublish())}
          aria-label="Publish form"
          data-testid="form-publish-toggle"
        />
      </div>
      </section>

      <section aria-label="Share the link" className="space-y-3 rounded-xl border border-border bg-card p-4">
        <h3 className="text-sm font-semibold text-foreground">Share the link</h3>

      <div className="space-y-2">
        <Label>Hosted URL</Label>
        <div className="flex flex-wrap items-center gap-2">
          <code className="min-w-0 flex-1 truncate rounded-md border border-border bg-muted/50 px-3 py-2 text-xs">
            {form.hosted_url}
          </code>
          <Button variant="outline" size="sm" onClick={() => copy(form.hosted_url, "URL")}>
            <Copy className="size-3.5" />
          </Button>
          <a
            href={form.hosted_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex size-9 items-center justify-center rounded-md border border-input text-sm font-medium transition-colors hover:bg-muted"
          >
            <ExternalLink className="size-3.5" />
          </a>
        </div>
      </div>

      <div className="space-y-2">
        <Label>QR code</Label>

        <img
          src={publicFormsApi.qrUrl(form.slug)}
          alt="Form QR code"
          data-theme-island="light"
          width={140}
          height={140}
          className="rounded-md border border-border bg-white p-2"
        />
      </div>
      </section>

      <section aria-label="Embed on your site" className="space-y-3 rounded-xl border border-border bg-card p-4">
        <h3 className="text-sm font-semibold text-foreground">Embed on your site</h3>
      <div className="space-y-2">
        <Label>Iframe embed</Label>
        <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-md border border-border bg-muted/50 px-3 py-2.5 font-mono text-xs">
          {form.iframe_snippet}
        </pre>
        <Button variant="outline" size="sm" onClick={() => copy(form.iframe_snippet, "Iframe snippet")}>
          <Copy className="mr-1 size-3.5" /> Copy
        </Button>
      </div>

      <div className="space-y-2">
        <Label>JavaScript embed (auto-resizes)</Label>
        <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-md border border-border bg-muted/50 px-3 py-2.5 font-mono text-xs">
          {form.js_snippet}
        </pre>
        <Button variant="outline" size="sm" onClick={() => copy(form.js_snippet, "JS snippet")}>
          <Copy className="mr-1 size-3.5" /> Copy
        </Button>
      </div>
      </section>
    </div>
  );
}
