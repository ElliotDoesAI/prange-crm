"use client";

import { createClient } from "@/lib/supabase/client";
import {
  confirmLoginMfaCode,
  startLoginMfaChallenge,
  type LoginMfaChallenge,
  type TotpMfaApi,
} from "@/lib/mfa";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Eye, EyeOff } from "lucide-react";
import { BrandedAuthLogo } from "@/components/branded-auth-logo";
import { apiFetch, setActiveOrgId } from "@/lib/api";

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

async function pinInvitedOrg(raw: string | null): Promise<void> {
  if (!raw || !UUID_RE.test(raw)) return;
  const orgId = raw;
  try {
    const orgs = await apiFetch<Array<{ id: string }>>("/api/v1/orgs");
    if (Array.isArray(orgs) && orgs.some((o) => o.id === orgId)) {
      setActiveOrgId(orgId);
    }
  } catch {

  }
}

function LoginForm() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [mfa, setMfa] = useState<LoginMfaChallenge | null>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [mfaBusy, setMfaBusy] = useState(false);
  const router = useRouter();
  const params = useSearchParams();
  const invitedOrg = params.get("org");
  const callbackError = params.get("error");
  const supabase = createClient();
  const mfaApi = supabase.auth.mfa as unknown as TotpMfaApi;

  useEffect(() => {
    let cancelled = false;
    const client = createClient();
    void (async () => {
      const { data } = await client.auth.getSession();
      if (cancelled || !data.session) return;

      const challenge = await startLoginMfaChallenge(
        client.auth.mfa as unknown as TotpMfaApi
      );
      if (cancelled) return;
      if (challenge) {
        setMfa(challenge);
        return;
      }
      await pinInvitedOrg(invitedOrg);
      if (!cancelled) router.replace("/dashboard");
    })();
    return () => {
      cancelled = true;
    };
  }, [invitedOrg, router]);

  useEffect(() => {
    if (callbackError) setError("Sign-in could not be completed. Please try again.");
  }, [callbackError]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setLoading(true);

    const { error } = await supabase.auth.signInWithPassword({ email, password });

    if (error) {
      setError(error.message);
      setLoading(false);
      return;
    }

    await pinInvitedOrg(invitedOrg);

    const challenge = await startLoginMfaChallenge(mfaApi);
    setLoading(false);
    if (challenge) {
      setMfa(challenge);
      return;
    }
    router.push("/dashboard");
  };

  const handleGoogle = async () => {
    setError(null);
    setNotice(null);
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: `${window.location.origin}/auth/callback` },
    });
    if (error) setError(error.message);
  };

  const handleMfaSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mfa) return;
    setError(null);
    setNotice(null);
    setMfaBusy(true);
    try {
      await confirmLoginMfaCode(mfaApi, mfa, mfaCode);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That code did not work. Try again.");
      setMfaBusy(false);
      return;
    }
    await pinInvitedOrg(invitedOrg);
    router.push("/dashboard");
  };

  const handleDifferentAccount = async () => {
    await supabase.auth.signOut();
    setMfa(null);
    setMfaCode("");
    setError(null);
    setNotice(null);
  };

  const handleForgotPassword = async () => {
    setError(null);
    setNotice(null);
    if (!email) {
      setError("Enter your email above, then click Forgot password.");
      return;
    }
    const { error } = await supabase.auth.resetPasswordForEmail(email, {
      redirectTo: `${window.location.origin}/auth/callback?next=/reset-password`,
    });
    if (error) {
      setError(error.message);
      return;
    }
    setNotice("Password reset link sent - check your email.");
  };

  return (
    <div className="flex min-h-svh flex-col bg-background">

      <header className="flex h-14 items-center justify-end border-b border-border bg-card px-6">
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          <span>Platform Language:</span>
          <select
            aria-label="Platform language"
            defaultValue="en"
            className="h-9 rounded-md border border-input bg-card px-3 text-sm text-foreground shadow-sm outline-none focus:ring-2 focus:ring-ring"
          >
            <option value="en">English</option>
          </select>
        </label>
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-12">
        <div className="w-full max-w-[520px]">
          <div className="rounded-xl border border-border bg-card p-6 shadow-sm sm:p-10">

            <div className="mb-6 flex justify-center">
              <BrandedAuthLogo className="text-2xl" />
            </div>
            <h1 className="mb-8 text-center text-3xl font-normal text-foreground">
              {mfa ? "Check your authenticator app" : "Sign into your account"}
            </h1>

            {mfa ? (
              <form onSubmit={handleMfaSubmit} className="space-y-5">
                {error && (
                  <div
                    role="alert"
                    aria-live="polite"
                    className="rounded-lg border border-destructive/20 bg-destructive/5 px-4 py-3"
                  >
                    <p className="text-sm text-destructive">{error}</p>
                  </div>
                )}
                <p className="text-center text-sm text-muted-foreground">
                  Enter the 6-digit code from {mfa.friendlyName} to finish
                  signing in.
                </p>
                <div className="space-y-2">
                  <Label htmlFor="mfa-code">6-digit code</Label>
                  <Input
                    id="mfa-code"
                    name="mfa-code"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={6}
                    required
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value)}
                    placeholder="Six digits"
                    className="h-11"
                  />
                </div>
                <Button
                  type="submit"
                  disabled={mfaBusy}
                  className="h-11 w-full text-sm font-semibold"
                >
                  {mfaBusy ? "Verifying…" : "Verify and sign in"}
                </Button>
                <p className="text-center text-sm text-muted-foreground">
                  <button
                    type="button"
                    onClick={handleDifferentAccount}
                    className="font-medium text-primary transition-colors hover:text-primary/80"
                  >
                    Use a different account
                  </button>
                </p>
              </form>
            ) : (
            <form onSubmit={handleLogin} className="space-y-5">
              {error && (
                <div
                  role="alert"
                  aria-live="polite"
                  className="rounded-lg border border-destructive/20 bg-destructive/5 px-4 py-3"
                >
                  <p className="text-sm text-destructive">{error}</p>
                </div>
              )}
              {notice && (
                <div
                  role="status"
                  aria-live="polite"
                  className="rounded-lg border border-primary/20 bg-primary/5 px-4 py-3"
                >
                  <p className="text-sm text-primary">{notice}</p>
                </div>
              )}

              <div className="space-y-2">
                <Label htmlFor="email">Email</Label>
                <Input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="Your email address"
                  className="h-11"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="password">Password</Label>
                <div className="relative">
                  <Input
                    id="password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="The password you picked"
                    className="h-11 pr-12"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-0 top-0 flex h-11 w-11 items-center justify-center rounded-md text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={handleForgotPassword}
                    className="text-sm font-medium text-primary transition-colors hover:text-primary/80"
                  >
                    Forgot password?
                  </button>
                </div>
              </div>

              <Button
                type="submit"
                disabled={loading}
                className="h-11 w-full text-sm font-semibold"
              >
                {loading ? "Signing in..." : "Sign in"}
              </Button>

              <div className="flex items-center gap-3">
                <span className="h-px flex-1 bg-border" />
                <span className="text-sm text-muted-foreground">Or Continue with</span>
                <span className="h-px flex-1 bg-border" />
              </div>

              <Button
                type="button"
                variant="outline"
                onClick={handleGoogle}
                className="h-11 w-full gap-2 text-sm font-medium"
              >
                Continue with Google
              </Button>


            </form>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}
