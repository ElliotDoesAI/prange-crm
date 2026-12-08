"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Building2,
  Mail,
  Plus,
  X,
  Loader2,
  CheckCircle2,
  Plug,
  Copy,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { apiFetch, ApiError } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { SettingsHeading } from "@/components/settings-heading";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";

function Section({
  label,
  description,
  children,
}: {
  label: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <section aria-label={label} className="border-b border-border pb-5 last:border-b-0 last:pb-0">
      <h3 className="text-[15px] font-semibold text-foreground">{label}</h3>
      {description ? (
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      ) : null}
      <div className="mt-4">{children}</div>
    </section>
  );
}

interface EmailAccountOut {
  id: string;
  email: string;
  status: string;
  connected_at: string | null;
}

function WebhookSigning() {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  async function generate() {
    if (!window.confirm("Generate a signing key? This replaces any previous webhook signing key.")) return;
    setBusy(true);
    setKey("");
    try {
      const result = await apiFetch<{key: string}>("/api/v1/automations/webhook-signing-key", {method: "POST"});
      setKey(result.key);
    } catch {
      toast.error("Could not generate a workspace signing key");
    } finally {
      setBusy(false);
    }
  }
  return <Section label="Webhook signing" description="Verify X-CRM-Signature using HMAC SHA-256 over the exact request body.">
    <Button disabled={busy} onClick={generate}>Generate signing key</Button>
    {key && <div><p>Save this key now. It is shown once.</p><code>{key}</code>
      <Button variant="outline" onClick={() => setKey("")}>Hide key</Button></div>}
  </Section>;
}

function EmailCard() {
  const [account, setAccount] = useState<EmailAccountOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setAccount(await apiFetch<EmailAccountOut | null>("/api/v1/email/account"));
    } catch {
      setAccount(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const connect = async () => {
    setBusy(true);
    try {
      const { url } = await apiFetch<{ url: string }>("/api/v1/email/connect-url");
      window.location.href = url;
    } catch (err) {
      toast.error(
        err instanceof ApiError && err.status === 503
          ? "Google OAuth isn't configured on the server yet"
          : "Failed to start the Google connect flow"
      );
      setBusy(false);
    }
  };

  const disconnect = async () => {
    if (!window.confirm("Disconnect this mailbox? Outbound email sends will stop.")) return;
    setBusy(true);
    try {
      await apiFetch<void>("/api/v1/email/account", { method: "DELETE" });
      setAccount(null);
      toast.success("Mailbox disconnected");
    } catch {
      toast.error("Failed to disconnect");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h4 className="flex items-center gap-2 text-sm font-semibold text-foreground">
        <Mail className="size-4 text-muted-foreground" />
        Email
      </h4>
      <div className="mt-3">
        {loading ? (
          <div className="h-12 animate-pulse rounded-lg bg-muted" />
        ) : account ? (
          <div className="flex items-center justify-between rounded-lg border border-border/60 px-4 py-3">
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-foreground">{account.email}</p>
              <p className="text-xs text-muted-foreground">
                {account.connected_at
                  ? `Connected ${new Date(account.connected_at).toLocaleDateString()}`
                  : "Connected"}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant={account.status === "active" ? "success" : "secondary"} className="capitalize">
                {account.status}
              </Badge>
              <Button variant="outline" size="sm" disabled={busy} onClick={() => void disconnect()}>
                Disconnect
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-between rounded-lg border border-dashed border-border px-4 py-3">
            <p className="text-sm text-muted-foreground">No mailbox connected.</p>
            <Button size="sm" disabled={busy} onClick={() => void connect()}>
              {busy ? <Loader2 className="size-4 animate-spin" /> : <Mail className="size-4" />}
              Connect Google
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

type ConnectorRow = {
  provider: string;
  connected: boolean;
  external_account_id?: string | null;
  account_name?: string | null;
  last_sync_at?: string | null;
  status?: string | null;
  last_error?: string | null;
};

const PROVIDER_LABELS: Record<string, string> = {
  jobber: "Jobber",
  quickbooks: "QuickBooks",
};

function ConnectorsCard() {
  const [rows, setRows] = useState<ConnectorRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiFetch<ConnectorRow[]>("/api/v1/connectors");
      setRows(Array.isArray(data) ? data : []);
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const connect = async (provider: string) => {
    setBusy(provider);
    try {
      const res = await apiFetch<{ authorize_url: string }>(
        `/api/v1/connectors/${provider}/authorize`
      );
      if (res?.authorize_url) {
        window.location.href = res.authorize_url;
      } else {
        toast.error("Could not start authorization");
        setBusy(null);
      }
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Authorization failed");
      setBusy(null);
    }
  };

  const sync = async (provider: string) => {
    setBusy(provider);
    try {
      await apiFetch(`/api/v1/connectors/${provider}/sync`, { method: "POST" });
      toast.success(`${PROVIDER_LABELS[provider] ?? provider} sync started`);
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Sync failed");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div>
      <h4 className="flex items-center gap-2 text-sm font-semibold text-foreground">
        <Building2 className="size-4 text-muted-foreground" />
        Connected apps
      </h4>
      <p className="mt-1 text-sm text-muted-foreground">
        Connect this client account&apos;s CRM (Jobber, QuickBooks) to sync clients,
        jobs, and invoices. Each client account authorizes its own account.
      </p>
      <div className="mt-3 space-y-3">
        {loading ? (
          <div className="h-12 animate-pulse rounded-lg bg-muted" />
        ) : rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">No connectors available.</p>
        ) : (
          rows.map((r) => {
            const errored = r.connected && r.status === "error";
            const subline = !r.connected
              ? "Not connected"
              : errored
                ? r.last_error
                  ? `Reconnect needed · ${r.last_error}`
                  : "Reconnect needed"
                : [
                    r.account_name ? `Connected · ${r.account_name}` : "Connected",
                    r.last_sync_at
                      ? `Last sync ${new Date(r.last_sync_at).toLocaleString()}`
                      : null,
                  ]
                    .filter(Boolean)
                    .join(" · ");
            return (
              <div
                key={r.provider}
                className="flex items-center justify-between rounded-lg border border-border/60 px-4 py-3"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-foreground">
                    {PROVIDER_LABELS[r.provider] ?? r.provider}
                  </p>
                  <p className="truncate text-xs text-muted-foreground">{subline}</p>
                </div>
                <div className="flex items-center gap-2">
                  {r.connected ? (
                    errored ? (
                      <>
                        <Badge variant="destructive">Error</Badge>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busy === r.provider}
                          onClick={() => void connect(r.provider)}
                        >
                          {busy === r.provider ? (
                            <Loader2 className="size-4 animate-spin" />
                          ) : (
                            "Reconnect"
                          )}
                        </Button>
                      </>
                    ) : (
                      <>
                        <Badge variant="success">Connected</Badge>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busy === r.provider}
                          onClick={() => void sync(r.provider)}
                        >
                          {busy === r.provider ? (
                            <Loader2 className="size-4 animate-spin" />
                          ) : (
                            "Sync now"
                          )}
                        </Button>
                      </>
                    )
                  ) : (
                    <Button
                      size="sm"
                      disabled={busy === r.provider}
                      onClick={() => void connect(r.provider)}
                    >
                      {busy === r.provider ? (
                        <Loader2 className="size-4 animate-spin" />
                      ) : (
                        <Plus className="size-4" />
                      )}
                      Connect
                    </Button>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

export default function IntegrationsSettingsPage() {
  return (
    <div className="w-full space-y-6">
      <SettingsHeading
        label="Integrations"
        description="Connected apps in one place. Each section keeps its own connect, save, and error handling."
      />

      <WebhookSigning />
      <Section label="CRM connectors">
        <ConnectorsCard />
      </Section>

      <Section label="Email">
        <EmailCard />
      </Section>

    </div>
  );
}
