import type { ReactNode } from "react";
export const dynamic = "force-dynamic";
export default function AuthLayout({ children }: { children: ReactNode }) {
  if (
    !process.env.NEXT_PUBLIC_SUPABASE_URL ||
    !process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY
  ) {
    return (
      <main className="mx-auto max-w-xl p-8">
        <h1>Sign-in setup</h1>
        <p>
          Configure the public Supabase URL and anonymous key to enable sign-in.
        </p>
      </main>
    );
  }
  return children;
}
