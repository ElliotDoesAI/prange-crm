"use client";

import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  enrollTotp,
  listVerifiedTotp,
  unenrollTotp,
  verifyTotpCode,
  type TotpEnrollment,
  type TotpFactor,
  type TotpMfaApi,
} from "@/lib/mfa";
import { createClient } from "@/lib/supabase/client";

function liveMfa(): TotpMfaApi {
  return createClient().auth.mfa as unknown as TotpMfaApi;
}

function friendlyError(error: unknown): string {
  return error instanceof Error && error.message
    ? error.message
    : "Something went wrong. Try again.";
}

export function MfaSecurityCard() {
  const [loading, setLoading] = useState(true);
  const [factors, setFactors] = useState<TotpFactor[]>([]);
  const [needsStepUp, setNeedsStepUp] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [enrolling, setEnrolling] = useState(false);
  const [friendlyName, setFriendlyName] = useState("Authenticator app");
  const [enrollment, setEnrollment] = useState<TotpEnrollment | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);

  const [removing, setRemoving] = useState<TotpFactor | null>(null);
  const [removeCode, setRemoveCode] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const api = liveMfa();
      const [list, aal] = await Promise.all([
        listVerifiedTotp(api),
        api.getAuthenticatorAssuranceLevel(),
      ]);
      setFactors(list);
      setNeedsStepUp(aal.data?.currentLevel === "aal1");
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const startEnroll = async () => {
    setError(null);
    setBusy(true);
    try {
      setEnrollment(await enrollTotp(liveMfa(), friendlyName));
      setCode("");
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(false);
    }
  };

  const confirmEnroll = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!enrollment) return;
    setError(null);
    setBusy(true);
    try {
      await verifyTotpCode(liveMfa(), enrollment.id, code);
      setEnrollment(null);
      setEnrolling(false);
      setCode("");
      await refresh();
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(false);
    }
  };

  const cancelEnroll = () => {
    setEnrollment(null);
    setEnrolling(false);
    setCode("");
    setError(null);
  };

  const confirmRemove = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!removing) return;
    setError(null);
    setBusy(true);
    try {
      const api = liveMfa();

      if (needsStepUp) await verifyTotpCode(api, removing.id, removeCode);
      await unenrollTotp(api, removing.id);
      setRemoving(null);
      setRemoveCode("");
      await refresh();
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(false);
    }
  };

  const copySecret = async () => {
    if (!enrollment) return;
    try {
      await navigator.clipboard.writeText(enrollment.secret);
    } catch {

    }
  };

  return (
    <div>
      <div>
        <h3 className="text-[15px] font-semibold text-foreground">
          Two-step verification
        </h3>
        <p className="mt-1 text-sm text-muted-foreground">
          Adds a 6-digit code from an authenticator app (Google Authenticator,
          1Password, or similar) on top of your password. After you turn it on,
          signing in takes two steps: your password, then the code. If you lose
          your codes, ask an admin to remove the factor so you can start over.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          aria-live="polite"
          className="mt-4 rounded-xl border border-amber-600/30 bg-amber-500/10 px-4 py-3"
        >
          <p className="text-sm text-destructive">{error}</p>
        </div>
      )}

      <div className="mt-4">
        {loading ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : factors.length > 0 ? (
          <ul className="space-y-1.5">
            {factors.map((factor) => (
              <li
                key={factor.id}
                className="flex items-center justify-between gap-3 rounded-lg border border-border/60 px-4 py-2.5"
              >
                <div className="flex min-w-0 items-center gap-2.5">
                  <span className="truncate text-sm font-medium text-foreground">
                    {factor.friendlyName}
                  </span>
                  <Badge variant="secondary" className="shrink-0">
                    On
                  </Badge>
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="text-amber-700"
                  onClick={() => {
                    setRemoving(factor);
                    setRemoveCode("");
                    setError(null);
                  }}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">
            Off. Your password is the only step right now.
          </p>
        )}
      </div>

      {removing && (
        <form
          onSubmit={confirmRemove}
          className="mt-4 space-y-5 rounded-xl border border-border p-4"
        >
          <div>
            <h3 className="text-[15px] font-semibold text-foreground">
              Remove {removing.friendlyName}?
            </h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Two-step verification turns off for your account. Your password
              keeps working.
              {needsStepUp &&
                " Enter a fresh code first so we know it is you."}
            </p>
          </div>
          {needsStepUp && (
            <div className="space-y-2">
              <Label htmlFor="mfa-remove-code">6-digit code</Label>
              <Input
                id="mfa-remove-code"
                name="mfa-remove-code"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={removeCode}
                onChange={(e) => setRemoveCode(e.target.value)}
                placeholder="Six digits"
                className="h-11 max-w-60"
              />
            </div>
          )}
          <div className="flex gap-2">
            <Button
              type="submit"
              variant="secondary"
              disabled={busy}
              className="h-11 px-6 text-sm font-semibold text-amber-700"
            >
              {busy ? "Removing…" : "Confirm remove"}
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={() => {
                setRemoving(null);
                setRemoveCode("");
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}

      {!enrolling ? (
        <div className="mt-4 border-t border-border pt-4">
          <Button
            type="button"
            variant="secondary"
            disabled={loading}
            onClick={() => {
              setEnrolling(true);
              setError(null);
            }}
            className="h-11 px-6 text-sm font-semibold"
          >
            {factors.length > 0 ? "Set up another app" : "Set up authenticator app"}
          </Button>
        </div>
      ) : (
        <div className="mt-4 space-y-5 rounded-xl border border-border p-4">
          {!enrollment ? (
            <div className="space-y-5">
              <div className="space-y-2">
                <Label htmlFor="mfa-friendly-name">Name this app</Label>
                <Input
                  id="mfa-friendly-name"
                  name="mfa-friendly-name"
                  value={friendlyName}
                  onChange={(e) => setFriendlyName(e.target.value)}
                  placeholder="Authenticator app"
                  className="h-11 max-w-80"
                />
              </div>
              <div className="flex gap-2">
                <Button
                  type="button"
                  disabled={busy}
                  onClick={startEnroll}
                  className="h-11 px-6 text-sm font-semibold"
                >
                  {busy ? "Starting…" : "Show setup code"}
                </Button>
                <Button type="button" variant="ghost" onClick={cancelEnroll}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <form onSubmit={confirmEnroll} className="space-y-5">
              <div>
                <h3 className="text-[15px] font-semibold text-foreground">
                  Scan the code, then enter a 6-digit code
                </h3>
                <p className="mt-1 text-sm text-muted-foreground">
                  Open your authenticator app, add an account, and scan. If you
                  cannot scan, type the secret below into the app instead.
                </p>
              </div>
              {enrollment.qrImageUrl && (
                <img
                  src={enrollment.qrImageUrl}
                  alt="Authenticator setup QR code"
                  width={192}
                  height={192}
                  className="rounded-lg border border-border bg-white p-2"
                />
              )}
              <div className="space-y-2">
                <Label htmlFor="mfa-secret">Secret</Label>
                <div className="flex max-w-md gap-2">
                  <Input
                    id="mfa-secret"
                    name="mfa-secret"
                    readOnly
                    value={enrollment.secret}
                    onFocus={(e) => e.target.select()}
                    className="h-11 font-mono"
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={copySecret}
                    className="h-11 shrink-0"
                  >
                    Copy
                  </Button>
                </div>
              </div>
              <div className="space-y-2">
                <Label htmlFor="mfa-code">6-digit code</Label>
                <Input
                  id="mfa-code"
                  name="mfa-code"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="Six digits"
                  className="h-11 max-w-60"
                />
              </div>
              <div className="flex gap-2">
                <Button
                  type="submit"
                  disabled={busy}
                  className="h-11 px-6 text-sm font-semibold"
                >
                  {busy ? "Verifying…" : "Turn on two-step verification"}
                </Button>
                <Button type="button" variant="ghost" onClick={cancelEnroll}>
                  Cancel
                </Button>
              </div>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
