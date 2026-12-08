"use client";
import { appName } from "@/lib/brand";
import * as React from "react";
import { Loader2, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SettingsHeading } from "@/components/settings-heading";
import { toast } from "@/components/ui/sonner";
import { apiFetch, apiUpload, ApiError } from "@/lib/api";
import { isAgencyAdmin, useMe } from "@/lib/use-me";
import { useOrgs } from "@/lib/use-orgs";
const DEFAULT_ACCENT_HEX = "#475569";
interface Branding {
  product_name: string | null;
  logo_url: string | null;
  logo_url_light: string | null;
  favicon_url: string | null;
  accent_color: string | null;
  custom_domain: string | null;
  domain_status?: string | null;
  domain_token?: string | null;
  domain_verified_at?: string | null;
  stored?: boolean;
}
interface DomainClaim {
  host: string;
  status: string;
  token: string | null;
  record?: {
    type: string;
    name: string;
    value: string;
  } | null;
  verified_at?: string | null;
}
type SlotId = "light" | "dark" | "mark";
type SlotKey = "logo_url_light" | "logo_url" | "favicon_url";
const LOGO_SLOTS: {
  slot: SlotId;
  key: SlotKey;
  label: string;
  where: string;
  defaultUrl: string;
}[] = [
  {
    slot: "light",
    key: "logo_url_light",
    label: "Logo for light backgrounds",
    where: "Shown on the white login and checkout screens.",
    defaultUrl: "",
  },
  {
    slot: "dark",
    key: "logo_url",
    label: "Logo for dark backgrounds",
    where: "Shown on the dark sidebar, for you and every client you manage.",
    defaultUrl: "",
  },
  {
    slot: "mark",
    key: "favicon_url",
    label: "Square mark",
    where: "The browser-tab icon (favicon). A square image works best.",
    defaultUrl: "",
  },
];
const HEX_RE = /^#[0-9a-fA-F]{6}$/;
function Section({
  title,
  description,
  children,
  testid,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  testid?: string;
}) {
  return (
    <section
      aria-label={title}
      className="border-b border-border pb-5 last:border-b-0 last:pb-0"
      data-testid={testid}
    >
      <h3 className="text-[15px] font-semibold text-foreground">{title}</h3>
      {description ? (
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      ) : null}
      <div className="mt-4 space-y-6">{children}</div>
    </section>
  );
}
function LogoSlot({
  def,
  value,
  uploading,
  onFile,
  onUrl,
}: {
  def: (typeof LOGO_SLOTS)[number];
  value: string;
  uploading: boolean;
  onFile: (file: File) => void;
  onUrl: (url: string) => void;
}) {
  const fileRef = React.useRef<HTMLInputElement>(null);
  const effective = value.trim() || def.defaultUrl;
  const isDefault = !value.trim();
  const img = (
    <img
      src={effective}
      alt={`${def.label} preview`}
      className={
        def.slot === "mark"
          ? "h-8 w-8 object-contain"
          : "h-9 w-auto max-w-[200px] object-contain"
      }
      onError={(ev) => {
        (ev.currentTarget as HTMLImageElement).style.visibility = "hidden";
      }}
    />
  );
  return (
    <div
      className="flex flex-col gap-3 border-b border-border pb-5 last:border-b-0 last:pb-0 md:flex-row md:items-start"
      data-testid={`branding-slot-${def.slot}`}
    >
      <div className="min-w-0 md:w-64 md:shrink-0">
        <p className="text-sm font-medium text-foreground">{def.label}</p>
        <p className="mt-0.5 text-xs text-muted-foreground">{def.where}</p>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={uploading}
            onClick={() => fileRef.current?.click()}
            data-testid={`branding-upload-${def.slot}`}
          >
            {uploading ? (
              <Loader2 className="mr-1 size-3.5 animate-spin" />
            ) : (
              <Upload className="mr-1 size-3.5" />
            )}
            {uploading ? "Uploading…" : "Upload image"}
          </Button>
          <input
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/svg+xml,image/x-icon,.ico"
            className="hidden"
            data-testid={`branding-file-${def.slot}`}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onFile(f);
              e.target.value = "";
            }}
          />
          {isDefault ? (
            <span className="rounded-md bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">
              Using the {appName} default
            </span>
          ) : null}
        </div>
        <details className="mt-2">
          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">
            Or paste an image URL
          </summary>
          <Input
            className="mt-1.5"
            placeholder="https://example.com/logo.png"
            value={value}
            onChange={(e) => onUrl(e.target.value)}
            data-testid={`branding-url-${def.slot}`}
          />
        </details>
      </div>

      <div className="flex flex-1 flex-wrap items-center gap-3">
        {def.slot === "light" ? (
          <div
            className="flex h-16 min-w-0 flex-1 items-center justify-center rounded-lg bg-white px-4 ring-1 ring-border"
            data-testid="branding-preview-light"
            data-theme-island="light"
          >
            {img}
          </div>
        ) : null}
        {def.slot === "dark" ? (
          <div
            className="flex h-16 min-w-0 flex-1 items-center justify-center rounded-lg bg-sidebar px-4"
            data-testid="branding-preview-dark"
            data-theme-island="dark"
          >
            {img}
          </div>
        ) : null}
        {def.slot === "mark" ? (
          <div
            className="flex h-16 min-w-0 flex-1 items-center gap-2 rounded-lg bg-muted/40 px-3 ring-1 ring-border"
            data-testid="branding-preview-mark"
            data-theme-island="light"
          >
            <div className="flex max-w-[220px] items-center gap-2 rounded-t-lg bg-white px-3 py-1.5 ring-1 ring-border">
              {img}
              <span className="truncate text-xs text-muted-foreground">
                {appName}
              </span>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
export default function BrandingPage() {
  const { me, loading: meLoading } = useMe();
  const { activeOrg } = useOrgs();
  const isAdmin = isAgencyAdmin(me);
  const [server, setServer] = React.useState<Branding | null>(null);
  const [productName, setProductName] = React.useState("");
  const [logoUrl, setLogoUrl] = React.useState("");
  const [logoUrlLight, setLogoUrlLight] = React.useState("");
  const [faviconUrl, setFaviconUrl] = React.useState("");
  const [accentColor, setAccentColor] = React.useState("");
  const [customDomain, setCustomDomain] = React.useState("");
  const [domainStatus, setDomainStatus] = React.useState<string | null>(null);
  const [domainToken, setDomainToken] = React.useState<string | null>(null);
  const [domainTxtName, setDomainTxtName] = React.useState<string | null>(null);
  const [domainTxtValue, setDomainTxtValue] = React.useState<string | null>(
    null,
  );
  const [domainBusy, setDomainBusy] = React.useState(false);
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [uploadingSlot, setUploadingSlot] = React.useState<SlotId | null>(null);
  const orgId = activeOrg?.id;
  const applyServer = React.useCallback((b: Branding) => {
    setServer(b);
    setProductName(b.product_name ?? "");
    setLogoUrl(b.logo_url ?? "");
    setLogoUrlLight(b.logo_url_light ?? "");
    setFaviconUrl(b.favicon_url ?? "");
    setAccentColor(b.accent_color ?? "");
    setCustomDomain(b.custom_domain ?? "");
    setDomainStatus(b.domain_status ?? null);
    setDomainToken(b.domain_token ?? null);
    if (b.custom_domain && b.domain_token && b.domain_status === "unverified") {
      setDomainTxtName(`_crm-verify.${b.custom_domain}`);
      setDomainTxtValue(`crm-site-verification=${b.domain_token}`);
    } else {
      setDomainTxtName(null);
      setDomainTxtValue(null);
    }
  }, []);
  React.useEffect(() => {
    let cancelled = false;
    if (!orgId || !isAdmin) {
      setLoading(false);
      return;
    }
    setLoading(true);
    apiFetch<Branding>(`/api/v1/orgs/${orgId}/branding`)
      .then((b) => {
        if (!cancelled) applyServer(b);
      })
      .catch(() => {
        if (!cancelled) toast.error("Couldn't load branding");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [orgId, isAdmin, applyServer]);
  const dirty =
    server !== null &&
    (productName.trim() !== (server.product_name ?? "") ||
      logoUrl.trim() !== (server.logo_url ?? "") ||
      logoUrlLight.trim() !== (server.logo_url_light ?? "") ||
      faviconUrl.trim() !== (server.favicon_url ?? "") ||
      accentColor.trim() !== (server.accent_color ?? ""));
  function discard() {
    if (server) applyServer(server);
  }
  async function save() {
    if (!orgId) return;
    setSaving(true);
    try {
      const res = await apiFetch<Branding>(`/api/v1/orgs/${orgId}/branding`, {
        method: "PUT",
        body: JSON.stringify({
          product_name: productName.trim() || null,
          logo_url: logoUrl.trim() || null,
          logo_url_light: logoUrlLight.trim() || null,
          favicon_url: faviconUrl.trim() || null,
          accent_color: accentColor.trim() || null,
        }),
      });
      applyServer(res);
      toast.success("Branding saved - reload to see it applied");
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        toast.error("Use Claim on the domain panel to change the host");
      } else {
        toast.error("Couldn't save branding");
      }
    } finally {
      setSaving(false);
    }
  }
  function applyClaim(res: DomainClaim) {
    setCustomDomain(res.host ?? "");
    setDomainStatus(res.status ?? null);
    setDomainToken(res.status === "unverified" ? res.token : null);
    setDomainTxtName(res.record?.name ?? null);
    setDomainTxtValue(res.record?.value ?? null);
  }
  async function claimDomain() {
    if (!orgId) return;
    setDomainBusy(true);
    try {
      const res = await apiFetch<DomainClaim>(
        `/api/v1/orgs/${orgId}/domain/claim`,
        {
          method: "POST",
          body: JSON.stringify({ host: customDomain.trim() }),
        },
      );
      applyClaim(res);
      toast.success("Verification record ready");
    } catch (e) {
      toast.error(
        e instanceof ApiError ? e.message : "Couldn't claim that domain",
      );
    } finally {
      setDomainBusy(false);
    }
  }
  async function verifyDomain() {
    if (!orgId) return;
    setDomainBusy(true);
    try {
      const res = await apiFetch<{
        status: string;
        verified_at: string | null;
      }>(`/api/v1/orgs/${orgId}/domain/verify`, { method: "POST" });
      setDomainStatus(res.status);
      setDomainToken(null);
      setDomainTxtName(null);
      setDomainTxtValue(null);
      toast.success("Domain verified");
    } catch (e) {
      toast.error(
        e instanceof ApiError ? e.message : "Couldn't verify that domain",
      );
    } finally {
      setDomainBusy(false);
    }
  }
  async function removeDomain() {
    if (!orgId) return;
    setDomainBusy(true);
    try {
      const res = await apiFetch<{
        status: string;
        host: string;
      }>(`/api/v1/orgs/${orgId}/domain`, { method: "DELETE" });
      setCustomDomain(res.host ?? customDomain);
      setDomainStatus(res.status);
      setDomainToken(null);
      setDomainTxtName(null);
      setDomainTxtValue(null);
      toast.success("Domain removed");
    } catch (e) {
      toast.error(
        e instanceof ApiError ? e.message : "Couldn't remove that domain",
      );
    } finally {
      setDomainBusy(false);
    }
  }
  async function uploadFor(def: (typeof LOGO_SLOTS)[number], file: File) {
    if (!orgId) return;
    setUploadingSlot(def.slot);
    try {
      const form = new FormData();
      form.append("slot", def.slot);
      form.append("file", file, file.name);
      const res = await apiUpload<{
        ok: boolean;
        url: string;
      }>(`/api/v1/orgs/${orgId}/branding/upload`, form);
      if (def.key === "logo_url_light") setLogoUrlLight(res.url);
      else if (def.key === "logo_url") setLogoUrl(res.url);
      else setFaviconUrl(res.url);
      toast.success("Image uploaded - save to apply it");
    } catch (e) {
      const detail =
        e instanceof ApiError &&
        /unsupported image type/.test(String(e.message))
          ? "Use a PNG, JPG, WEBP, SVG, or ICO image"
          : "Couldn't upload that image";
      toast.error(detail);
    } finally {
      setUploadingSlot(null);
    }
  }
  const slotValue = (key: SlotKey) =>
    key === "logo_url_light"
      ? logoUrlLight
      : key === "logo_url"
        ? logoUrl
        : faviconUrl;
  const setSlotValue = (key: SlotKey, v: string) => {
    if (key === "logo_url_light") setLogoUrlLight(v);
    else if (key === "logo_url") setLogoUrl(v);
    else setFaviconUrl(v);
  };
  const accentValid = HEX_RE.test(accentColor.trim());
  const accentShown = accentValid ? accentColor.trim() : DEFAULT_ACCENT_HEX;
  if (meLoading || loading) {
    return (
      <div className="space-y-4">
        <SettingsHeading label="Branding" />
        <div className="h-40 animate-pulse rounded-xl bg-muted" />
      </div>
    );
  }
  if (!isAdmin) {
    return (
      <div className="space-y-4">
        <SettingsHeading label="Branding" />
        <div className="rounded-xl border border-border bg-card py-12 text-center text-sm text-muted-foreground">
          Only the managing operator can configure app branding.
        </div>
      </div>
    );
  }
  return (
    <div className="w-full space-y-6 pb-4">
      <SettingsHeading
        label="Branding"
        description={`How the app looks for your workspace. Leave a field blank to use the ${appName} default.`}
      />

      <Section title="Brand identity" testid="branding-section-identity">
        <div className="space-y-2">
          <Label htmlFor="product_name" className="text-[13px] font-semibold">
            Product name
          </Label>
          <Input
            id="product_name"
            placeholder={appName}
            value={productName}
            onChange={(e) => setProductName(e.target.value)}
            className="max-w-md"
            data-testid="branding-product-name"
          />
          <p className="text-xs text-muted-foreground">
            Shown in the workspace sidebar and browser tab. Blank = &quot;
            {appName}&quot;.
          </p>
        </div>

        <div className="space-y-2">
          <Label htmlFor="accent_color" className="text-[13px] font-semibold">
            Accent color
          </Label>
          <div className="flex flex-wrap items-center gap-3">
            <input
              type="color"
              aria-label="Accent color picker"
              value={accentShown}
              onChange={(e) => setAccentColor(e.target.value)}
              className="h-9 w-12 cursor-pointer rounded-md border bg-transparent p-0.5"
              data-testid="branding-accent-picker"
            />
            <Input
              id="accent_color"
              placeholder={DEFAULT_ACCENT_HEX}
              value={accentColor}
              onChange={(e) => setAccentColor(e.target.value)}
              className="max-w-[160px]"
              data-testid="branding-accent-hex"
            />

            <span
              className="inline-flex h-11 items-center rounded-xl px-4 text-sm font-semibold text-white"
              style={{ background: accentShown }}
              data-testid="branding-accent-chip"
            >
              Save changes
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            Buttons, links, and highlights across the app use this color. Blank
            = the default accent ({DEFAULT_ACCENT_HEX}).
          </p>
        </div>
      </Section>

      <Section
        title="Logos"
        description="One slot per surface, previewed on the background it's for."
        testid="branding-section-logos"
      >
        {LOGO_SLOTS.map((def) => (
          <LogoSlot
            key={def.slot}
            def={def}
            value={slotValue(def.key)}
            uploading={uploadingSlot === def.slot}
            onFile={(f) => void uploadFor(def, f)}
            onUrl={(v) => setSlotValue(def.key, v)}
          />
        ))}
      </Section>

      <Section
        title="Custom domain"
        description="A TXT record proves you own the host before it resolves."
        testid="branding-section-domain"
      >
        <div className="space-y-3">
          <Label
            htmlFor="custom_domain"
            className="flex items-center gap-1.5 text-[13px] font-semibold"
          >
            Custom domain

          </Label>
          <Input
            id="custom_domain"
            placeholder="app.example.com"
            value={customDomain}
            onChange={(e) => setCustomDomain(e.target.value)}
            className="max-w-md"
            data-testid="branding-domain"
          />
          <p className="text-sm" data-testid="branding-domain-status">
            Status: {domainStatus ?? "none"}
          </p>
          {domainToken ? (
            <p
              className="text-xs font-mono"
              data-testid="branding-domain-token"
            >
              {domainToken}
            </p>
          ) : null}
          {domainTxtName ? (
            <p
              className="text-xs font-mono"
              data-testid="branding-domain-txt-name"
            >
              {domainTxtName}
            </p>
          ) : null}
          {domainTxtValue ? (
            <p
              className="text-xs font-mono"
              data-testid="branding-domain-txt-value"
            >
              {domainTxtValue}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              onClick={() => void claimDomain()}
              disabled={domainBusy || !customDomain.trim()}
              data-testid="branding-domain-claim"
            >
              Generate verification record
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => void verifyDomain()}
              disabled={domainBusy || domainStatus !== "unverified"}
              data-testid="branding-domain-verify"
            >
              Verify
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => void removeDomain()}
              disabled={
                domainBusy || !domainStatus || domainStatus === "removed"
              }
              data-testid="branding-domain-remove"
            >
              Remove
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Add a TXT record at _crm-verify.&lt;host&gt; equal to
            crm-site-verification=&lt;token&gt;, then click Verify. The host
            does not resolve publicly until verification succeeds.
          </p>
        </div>
      </Section>

      <p className="text-xs text-muted-foreground">
        Applies to {activeOrg?.name ?? "this org"} and its clients on next load.
      </p>

      {dirty ? (
        <div
          className="sticky bottom-3 z-10 flex items-center justify-between rounded-xl border border-border bg-card/95 px-4 py-3 backdrop-blur"
          data-testid="branding-save-bar"
        >
          <span className="text-sm text-muted-foreground">Unsaved changes</span>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={discard}
              data-testid="branding-discard"
            >
              Discard
            </Button>
            <Button
              size="sm"
              onClick={save}
              disabled={saving}
              data-testid="branding-save"
            >
              {saving && <Loader2 className="mr-1 size-4 animate-spin" />}
              {saving ? "Saving…" : "Save branding"}
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
