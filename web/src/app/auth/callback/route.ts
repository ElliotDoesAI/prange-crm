import { NextResponse } from "next/server";

import { createClient } from "@/lib/supabase/server";

function publicOrigin(_request: Request, url: URL): string {
  return process.env.NEXT_PUBLIC_SITE_URL || url.origin;
}

export async function GET(request: Request) {
  const url = new URL(request.url);
  const code = url.searchParams.get("code");
  const tokenHash = url.searchParams.get("token_hash");
  const type = url.searchParams.get("type");

  const nextParam = url.searchParams.get("next");
  const safeNext =
    nextParam && ["/dashboard","/reset-password"].includes(nextParam)
      ? nextParam
      : "/dashboard";

  const origin = publicOrigin(request, url);
  const redirectTo = new URL(safeNext, origin);
  const errorRedirect = new URL("/login?error=auth_callback_failed", origin);

  try {
    const supabase = await createClient();

    if (code) {
      const { error } = await supabase.auth.exchangeCodeForSession(code);
      if (error) {
        return NextResponse.redirect(errorRedirect);
      }

      try {
        const { data } = await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
        if (data?.currentLevel === "aal1" && data?.nextLevel === "aal2") {
          const mfaRedirect = new URL("/login?step=mfa", origin);
          return NextResponse.redirect(mfaRedirect);
        }
      } catch {

      }
      return NextResponse.redirect(redirectTo);
    }

    if (tokenHash && type) {
      const { error } = await supabase.auth.verifyOtp({
        token_hash: tokenHash,
        type: type as "signup" | "email",
      });
      if (error) {
        return NextResponse.redirect(errorRedirect);
      }
      return NextResponse.redirect(redirectTo);
    }
  } catch {
    return NextResponse.redirect(errorRedirect);
  }

  return NextResponse.redirect(errorRedirect);
}
