"use client";

import { useEffect, useState } from "react";
import { Eye, Settings } from "lucide-react";

import { MfaSecurityCard } from "@/components/mfa-security-card";
import { SettingsHeading } from "@/components/settings-heading";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { createClient } from "@/lib/supabase/client";
import { useMe } from "@/lib/use-me";
interface Profile {
  email: string;
  id: string;
  created_at?: string;
}

export default function MyProfilePage() {
  const [profile, setProfile] = useState<Profile | null>(null);

  useEffect(() => {
    const supabase = createClient();
    supabase.auth.getSession().then(({ data: { session } }) => {
      if (session?.user) {
        setProfile({
          email: session.user.email || "",
          id: session.user.id,
          created_at: session.user.created_at,
        });
      }
    });
  }, []);

  const initials = profile?.email ? profile.email.slice(0, 2).toUpperCase() : "ME";

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwSubmitting, setPwSubmitting] = useState(false);
  const [pwError, setPwError] = useState<string | null>(null);
  const [pwSuccess, setPwSuccess] = useState(false);

  const handlePasswordUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwError(null);
    setPwSuccess(false);

    if (newPassword.length < 8) {
      setPwError("Password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwError("Passwords do not match.");
      return;
    }

    setPwSubmitting(true);
    const supabase = createClient();
    const { error } = await supabase.auth.updateUser({ password: newPassword });
    setPwSubmitting(false);

    if (error) {
      setPwError(error.message);
      return;
    }

    setNewPassword("");
    setConfirmPassword("");
    setPwSuccess(true);
  };

  return (
    <>
      <div className="w-full space-y-6">
      <SettingsHeading
        label="My Profile"
        description="Your account, password, two-step verification, sidebar focus, and the phone app."
      />
      <section aria-label="Account" className="border-b border-border pb-5">
        <div className="flex items-center gap-4">
          <span className="flex size-14 items-center justify-center rounded-full bg-accent text-lg font-semibold text-accent-foreground">
            {initials}
          </span>
          <div>
            <p className="text-base font-semibold text-foreground">
              {profile?.email || "Loading…"}
            </p>
            <p className="text-sm text-muted-foreground">Your account</p>
          </div>
        </div>
        <dl className="mt-4 divide-y divide-border rounded-xl border border-border text-sm">
          <div className="flex items-center justify-between px-4 py-3">
            <dt className="text-muted-foreground">Email</dt>
            <dd className="text-foreground">{profile?.email || " - "}</dd>
          </div>
          <div className="flex items-center justify-between px-4 py-3">
            <dt className="text-muted-foreground">Joined</dt>
            <dd className="text-foreground">
              {profile?.created_at
                ? new Date(profile.created_at).toLocaleDateString("en-US", {
                    month: "short",
                    day: "numeric",
                    year: "numeric",
                  })
                : " - "}
            </dd>
          </div>
        </dl>
      </section>

      <section aria-label="Password" className="border-b border-border pb-5">
        <div>
          <h3 className="text-[15px] font-semibold text-foreground">Change password</h3>
          <p className="mt-1 text-sm text-muted-foreground">Use at least 8 characters. You stay signed in on this device.</p>
        </div>
        <form onSubmit={handlePasswordUpdate} className="mt-4 space-y-5">
          {pwError && (
            <div className="rounded-xl border border-amber-600/30 bg-amber-500/10 px-4 py-3">
              <p className="text-sm text-destructive">{pwError}</p>
            </div>
          )}
          {pwSuccess && (
            <div className="rounded-xl border border-border bg-card px-4 py-3">
              <p className="text-sm text-emerald-600">Password updated</p>
            </div>
          )}

          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="new-password">New password</Label>
            <Input
              id="new-password"
              name="new-password"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Enter a new password"
              className="h-11"
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="confirm-password">Confirm new password</Label>
            <Input
              id="confirm-password"
              name="confirm-password"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Re-enter the new password"
              className="h-11"
            />
          </div>
          </div>

          <div className="border-t border-border pt-4">
          <Button
            type="submit"
            disabled={pwSubmitting}
            className="h-11 px-6 text-sm font-semibold"
          >
            {pwSubmitting ? "Updating..." : "Update password"}
          </Button>
          </div>
        </form>
      </section>

      <section aria-label="Two-step verification" className="border-b border-border pb-5">
        <MfaSecurityCard />
      </section>

      </div>
    </>
  );
}
