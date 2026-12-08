import Link from "next/link";
import { Lock } from "lucide-react";

import { BrandedAuthLogo } from "@/components/branded-auth-logo";

export default function SignupClosedPage() {
  return (
    <div className="flex min-h-svh flex-col bg-background">
      <main className="flex flex-1 items-center justify-center px-4 py-12">
        <div className="w-full max-w-[520px]">
          <div className="rounded-xl border border-border bg-card p-6 shadow-sm sm:p-10">

            <div className="mb-6 flex justify-center">
              <BrandedAuthLogo className="text-2xl" />
            </div>
            <h1 className="mb-8 text-center text-3xl font-normal text-foreground">
              Signup is not available
            </h1>
            <div className="flex flex-col items-center gap-3 text-center">
              <span className="flex size-11 items-center justify-center rounded-full bg-accent text-accent-foreground ring-1 ring-primary/10">
                <Lock className="size-5" />
              </span>
              <p className="text-sm text-muted-foreground">
                This platform is invite-only. Sign in if you already have an
                account.
              </p>
              <p className="pt-2 text-sm text-muted-foreground">
                Already have an account?{" "}
                <Link
                  href="/login"
                  className="font-medium text-primary transition-colors hover:text-primary/80"
                >
                  Sign in
                </Link>
              </p>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
