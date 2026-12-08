"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { BrandedAuthLogo } from "@/components/branded-auth-logo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { createClient } from "@/lib/supabase/client";

function ConfirmForm() {
  const params = useSearchParams();
  const router = useRouter();
  const supabase = createClient();
  const [email, setEmail] = useState(params.get("email") || "");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const otpType = (params.get("type") || "signup") as "signup" | "email";

  const verifyCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setMessage(null);
    setLoading(true);

    const { error } = await supabase.auth.verifyOtp({ email, token: code, type: otpType });

    if (error) {
      setError(error.message);
      setLoading(false);
      return;
    }

    router.push("/dashboard");
  };

  const resendCode = async () => {
    setError(null);
    setMessage(null);
    setResending(true);
    const { error } = await supabase.auth.resend({ type: "signup", email });
    if (error) setError(error.message);
    else setMessage("A new confirmation code was sent.");
    setResending(false);
  };

  return (
    <div className="flex min-h-svh flex-col bg-background">
      <main className="flex flex-1 items-center justify-center px-4 py-12">
        <div className="w-full max-w-[520px]">
          <div className="rounded-xl border border-border bg-card p-6 shadow-sm sm:p-10">

            <div className="mb-6 flex justify-center">
              <BrandedAuthLogo className="text-2xl" />
            </div>
            <h1 className="text-center text-3xl font-normal text-foreground">
              Confirm your account
            </h1>
            <p className="mb-8 mt-2 text-center text-sm text-muted-foreground">
              Enter the confirmation code to finish setting up your account.
            </p>

            <form onSubmit={verifyCode} className="space-y-5">
              {error && (
                <div
                  role="alert"
                  aria-live="polite"
                  className="rounded-lg border border-destructive/20 bg-destructive/5 px-4 py-3"
                >
                  <p className="text-sm text-destructive">{error}</p>
                </div>
              )}
              {message && (
                <div
                  role="status"
                  aria-live="polite"
                  className="rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-4 py-3"
                >
                  <p className="text-sm text-emerald-700">{message}</p>
                </div>
              )}

              <div className="space-y-2">
                <Label htmlFor="email">Email</Label>
                <Input
                  id="email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="h-11"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="code">Confirmation code</Label>
                <Input
                  id="code"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value.trim())}
                  placeholder="Enter the 6-digit code"
                  className="h-11"
                />
              </div>

              <Button type="submit" disabled={loading} className="h-11 w-full text-sm font-semibold">
                {loading ? "Verifying..." : "Verify code"}
              </Button>

              <Button
                type="button"
                variant="outline"
                disabled={resending || !email}
                onClick={resendCode}
                className="h-11 w-full text-sm font-semibold"
              >
                {resending ? "Resending..." : "Resend code"}
              </Button>

              <p className="text-center text-sm text-muted-foreground">
                Already confirmed?{" "}
                <Link href="/login" className="font-medium text-primary transition-colors hover:text-primary/80">
                  Sign in
                </Link>
              </p>
            </form>
          </div>
        </div>
      </main>
    </div>
  );
}

export default function ConfirmPage() {
  return (
    <Suspense fallback={null}>
      <ConfirmForm />
    </Suspense>
  );
}
