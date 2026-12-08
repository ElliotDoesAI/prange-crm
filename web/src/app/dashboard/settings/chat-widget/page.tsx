"use client";
import * as React from "react";
import { Loader2, MessageCircle, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { SettingsHeading } from "@/components/settings-heading";
import { toast } from "@/components/ui/sonner";
import { apiFetch } from "@/lib/api";
import { useMe } from "@/lib/use-me";
import { useOrgs } from "@/lib/use-orgs";
const DEFAULT_ACCENT = "#475569";
interface ChatWidget {
  enabled: boolean;
  business_name: string;
  greeting: string;
  ack: string;
  accent_color: string;
  require_phone: boolean;
  widget_key: string | null;
  embed: string;
}
const HEX_RE = /^#[0-9a-fA-F]{6}$/;
export default function ChatWidgetPage() {
  const { loading: meLoading } = useMe();
  const { activeOrg } = useOrgs();
  const [enabled, setEnabled] = React.useState(false);
  const [businessName, setBusinessName] = React.useState("");
  const [greeting, setGreeting] = React.useState("");
  const [ack, setAck] = React.useState("");
  const [accentColor, setAccentColor] = React.useState(DEFAULT_ACCENT);
  const [requirePhone, setRequirePhone] = React.useState(false);
  const [embed, setEmbed] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [server, setServer] = React.useState<ChatWidget | null>(null);
  const dirty =
    server !== null &&
    (enabled !== server.enabled ||
      businessName !== (server.business_name ?? "") ||
      greeting !== (server.greeting ?? "") ||
      ack !== (server.ack ?? "") ||
      accentColor !== (server.accent_color ?? DEFAULT_ACCENT) ||
      requirePhone !== server.require_phone);
  function discard() {
    if (!server) return;
    setEnabled(server.enabled);
    setBusinessName(server.business_name ?? "");
    setGreeting(server.greeting ?? "");
    setAck(server.ack ?? "");
    setAccentColor(
      server.accent_color && HEX_RE.test(server.accent_color)
        ? server.accent_color
        : DEFAULT_ACCENT,
    );
    setRequirePhone(server.require_phone);
  }
  const orgId = activeOrg?.id;
  React.useEffect(() => {
    let cancelled = false;
    if (!orgId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    apiFetch<ChatWidget>(`/api/v1/orgs/${orgId}/chat-widget`)
      .then((w) => {
        if (cancelled) return;
        setServer(w);
        setEnabled(w.enabled);
        setBusinessName(w.business_name ?? "");
        setGreeting(w.greeting ?? "");
        setAck(w.ack ?? "");
        setAccentColor(
          w.accent_color && HEX_RE.test(w.accent_color)
            ? w.accent_color
            : DEFAULT_ACCENT,
        );
        setRequirePhone(w.require_phone);
        setEmbed(w.embed ?? "");
      })
      .catch(() => {
        if (!cancelled) toast.error("Couldn't load chat widget");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [orgId]);
  async function save() {
    if (!orgId) return;
    setSaving(true);
    try {
      const res = await apiFetch<ChatWidget>(
        `/api/v1/orgs/${orgId}/chat-widget`,
        {
          method: "PUT",
          body: JSON.stringify({
            enabled,
            business_name: businessName.trim(),
            greeting: greeting.trim(),
            ack: ack.trim(),
            accent_color: accentColor,
            require_phone: requirePhone,
          }),
        },
      );
      setEnabled(res.enabled);
      setBusinessName(res.business_name ?? "");
      setGreeting(res.greeting ?? "");
      setAck(res.ack ?? "");
      setAccentColor(
        res.accent_color && HEX_RE.test(res.accent_color)
          ? res.accent_color
          : DEFAULT_ACCENT,
      );
      setRequirePhone(res.require_phone);
      setEmbed(res.embed ?? "");
      setServer(res);
      toast.success("Chat widget saved");
    } catch {
      toast.error("Couldn't save chat widget");
    } finally {
      setSaving(false);
    }
  }
  function copyEmbed() {
    if (!embed) return;
    void navigator.clipboard
      ?.writeText(embed)
      .then(() => toast.success("Copied"))
      .catch(() => toast.error("Couldn't copy"));
  }
  if (meLoading || loading) {
    return (
      <div className="space-y-4">
        <SettingsHeading label="Chat Widget" />
        <div className="h-40 animate-pulse rounded-xl bg-muted" />
      </div>
    );
  }
  return (
    <div className="w-full space-y-6">
      <SettingsHeading
        label="Chat Widget"
        description="A chat bubble for your website. When a visitor sends a message it lands in your CRM inbox as a conversation, so your team can respond."
      />
      <fieldset className="space-y-2 rounded border p-3">
        <legend>Required consent for text replies</legend>
        <label>
          <input type="checkbox" disabled /> I agree to receive text messages from {businessName.trim() || "this business"} about my request. Message and data rates may apply. Reply STOP to opt
          out.
        </label>
        <p>Visitors must check this box themselves before requesting a text.</p>
      </fieldset>

      <section
        aria-label="Website chat widget"
        className="border-b border-border pb-5"
      >
        <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
          <MessageCircle className="size-4 text-primary" />
          Website chat widget
        </h3>
        <div className="mt-4 space-y-6">
          <section aria-label="Visibility" className="space-y-3">
            <div className="flex items-center justify-between gap-4">
              <div className="space-y-1">
                <Label htmlFor="enabled" className="text-[13px] font-semibold">
                  Enabled
                </Label>
                <p className="text-xs text-muted-foreground">
                  Show the bubble on your site.
                </p>
              </div>
              <Switch
                id="enabled"
                checked={enabled}
                onCheckedChange={setEnabled}
                aria-label="Enable chat widget"
              />
            </div>
          </section>

          <section
            aria-label="Copy"
            className="space-y-5 border-t border-border pt-6"
          >
            <div className="space-y-2">
              <Label
                htmlFor="business_name"
                className="text-[13px] font-semibold"
              >
                Business name
              </Label>
              <Input
                id="business_name"
                placeholder="Acme Plumbing"
                value={businessName}
                onChange={(e) => setBusinessName(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">
                Shown in the widget header so visitors know who they&apos;re
                chatting with.
              </p>
            </div>

            <div className="space-y-2">
              <Label htmlFor="greeting" className="text-[13px] font-semibold">
                Greeting
              </Label>
              <textarea
                id="greeting"
                rows={2}
                placeholder="Hi there! How can we help you today?"
                value={greeting}
                onChange={(e) => setGreeting(e.target.value)}
                className="min-h-[88px] w-full resize-none rounded-[10px] border border-input bg-transparent px-3 py-2 text-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40"
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="ack" className="text-[13px] font-semibold">
                Confirmation message
              </Label>
              <textarea
                id="ack"
                rows={2}
                placeholder="Thanks! We got your message and will be in touch shortly."
                value={ack}
                onChange={(e) => setAck(e.target.value)}
                className="min-h-[88px] w-full resize-none rounded-[10px] border border-input bg-transparent px-3 py-2 text-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40"
              />
            </div>
          </section>

          <section
            aria-label="Look and behavior"
            className="space-y-5 border-t border-border pt-6"
          >
            <div className="space-y-2">
              <Label
                htmlFor="accent_color"
                className="text-[13px] font-semibold"
              >
                Accent color
              </Label>
              <div className="flex items-center gap-3">
                <input
                  id="accent_color"
                  type="color"
                  value={
                    HEX_RE.test(accentColor) ? accentColor : DEFAULT_ACCENT
                  }
                  onChange={(e) => setAccentColor(e.target.value)}
                  aria-label="Accent color picker"
                  className="size-9 shrink-0 cursor-pointer rounded-md border border-input bg-transparent p-0.5"
                />
                <Input
                  value={accentColor}
                  onChange={(e) => setAccentColor(e.target.value)}
                  placeholder={DEFAULT_ACCENT}
                  aria-label="Accent color hex"
                  className="w-32 font-mono"
                />

                <span className="text-xs text-muted-foreground">Preview:</span>
                <span
                  aria-hidden
                  className="flex size-9 items-center justify-center rounded-full text-white"
                  style={{
                    backgroundColor: HEX_RE.test(accentColor)
                      ? accentColor
                      : DEFAULT_ACCENT,
                  }}
                >
                  <MessageCircle className="size-4" />
                </span>
              </div>
              <p className="text-xs text-muted-foreground">
                The color of the chat bubble and header. Use a 6-digit hex (e.g.{" "}
                {DEFAULT_ACCENT}).
              </p>
            </div>

            <div className="flex items-center justify-between gap-4">
              <div className="space-y-1">
                <Label
                  htmlFor="require_phone"
                  className="text-[13px] font-semibold"
                >
                  Require phone number
                </Label>
              </div>
              <Switch
                id="require_phone"
                checked={requirePhone}
                onCheckedChange={setRequirePhone}
                aria-label="Require phone number"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
              <span className="text-sm text-muted-foreground">
                {dirty ? "Unsaved changes" : "All changes saved"}
              </span>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={discard}
                  disabled={!dirty || saving}
                >
                  Discard
                </Button>
                <Button onClick={save} disabled={saving} size="sm">
                  {saving && <Loader2 className="mr-1 size-4 animate-spin" />}
                  Save changes
                </Button>
              </div>
            </div>
          </section>
        </div>
      </section>

      <section aria-label="Embed code">
        <h3 className="text-[15px] font-semibold text-foreground">
          Embed code
        </h3>
        <p className="mt-1 text-sm text-muted-foreground">
          Paste this into your website&apos;s HTML, right before the closing
          &lt;/body&gt; tag.
        </p>
        <div className="mt-4 space-y-3">
          {embed ? (
            <>
              <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-md border border-border bg-muted/50 px-3 py-2.5 font-mono text-xs text-foreground">
                {embed}
              </pre>
              <Button variant="outline" size="sm" onClick={copyEmbed}>
                <Copy className="mr-1 size-4" />
                Copy
              </Button>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              Save once to generate your embed code.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
