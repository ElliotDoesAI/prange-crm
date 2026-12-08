import { needsMfaStep } from "@/lib/mfa";
import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

const APP_HOSTS = (process.env.NEXT_PUBLIC_APP_HOSTS ?? "")
  .split(",")
  .map((h) => h.trim().toLowerCase())
  .filter(Boolean);

export async function middleware(request: NextRequest) {
  const host = (request.headers.get("host") ?? "").toLowerCase();
  const path = request.nextUrl.pathname;
  const bareHost = host.split(":")[0];
  const isAppHost =
    host === "" ||
    APP_HOSTS.includes(host) ||
    host.endsWith(".localhost") ||
    bareHost === "localhost" ||
    bareHost === "127.0.0.1";
  const reserved =
    path === "/" ||
    path.startsWith("/f") ||
    path.startsWith("/api") ||
    path.startsWith("/_next");
  if (APP_HOSTS.length && !isAppHost && !reserved) {
    const slug = path.split("/").filter(Boolean)[0];
    if (slug) {
      const url = request.nextUrl.clone();
      url.pathname = `/f/host/${encodeURIComponent(host)}/${encodeURIComponent(slug)}`;
      return NextResponse.rewrite(url);
    }
  }

  const protectedRoute =
    path === "/dashboard" || path.startsWith("/dashboard/");
  if (!protectedRoute && path !== "/login") return NextResponse.next();
  if (
    !process.env.NEXT_PUBLIC_SUPABASE_URL ||
    !process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY
  ) {
    return protectedRoute
      ? NextResponse.redirect(new URL("/login", request.url))
      : NextResponse.next();
  }
  let supabaseResponse = NextResponse.next({
    request,
  });

  const supabase = createServerClient(
    process.env.SUPABASE_URL_INTERNAL ?? process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookieOptions: { name: "crm-auth" },
      cookies: {
        getAll() {
          return request.cookies.getAll();
        },
        setAll(
          cookiesToSet: {
            name: string;
            value: string;
            options?: Record<string, unknown>;
          }[],
        ) {
          cookiesToSet.forEach(({ name, value }) =>
            request.cookies.set(name, value),
          );
          supabaseResponse = NextResponse.next({
            request,
          });
          cookiesToSet.forEach(({ name, value, options }) =>
            supabaseResponse.cookies.set(
              name,
              value,
              options as Parameters<typeof supabaseResponse.cookies.set>[2],
            ),
          );
        },
      },
    },
  );

  function redirectTo(pathname: string) {
    const response = NextResponse.redirect(new URL(pathname, request.url));
    for (const cookie of supabaseResponse.cookies.getAll())
      response.cookies.set(cookie);
    return response;
  }

  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) return protectedRoute ? redirectTo("/login") : supabaseResponse;
  const { data, error } =
    await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
  if (error || !data)
    return protectedRoute ? redirectTo("/login?step=mfa") : supabaseResponse;
  if (needsMfaStep(data.currentLevel, data.nextLevel)) {
    return protectedRoute ? redirectTo("/login?step=mfa") : supabaseResponse;
  }
  return protectedRoute ? supabaseResponse : redirectTo("/dashboard");
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)",
  ],
};
