"use client";
import Link from "next/link";
import { appName } from "@/lib/brand";
import { dashboardRoutes, surfaceFor } from "@/lib/nav-model";
import { useFeatureFlags } from "@/lib/use-feature-flags";
export default function Suite() {
  const { flags } = useFeatureFlags();
  return (
    <section>
      <h1>{appName} tools</h1>
      <nav className="grid gap-3 py-4 sm:grid-cols-3">
        {dashboardRoutes
          .filter(
            ([, path]) =>
              path &&
              path !== "suite" &&
              (!surfaceFor[path] ||
                flags["surfaces." + surfaceFor[path]] !== false),
          )
          .map(([name, path]) => (
            <Link key={path} href={"/dashboard/" + path}>
              {name}
            </Link>
          ))}
      </nav>
    </section>
  );
}
