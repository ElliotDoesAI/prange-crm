"use client";
import Link from "next/link";
import { appName } from "@/lib/brand";
import { moduleAllows, useMe, noWorkspaceCopy } from "@/lib/use-me";
import { setDisplayTimeZone } from "@/lib/format";
import { useOrgs } from "@/lib/use-orgs";
import { createClient } from "@/lib/supabase/client";
import { Toaster } from "@/components/ui/sonner";
import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { dashboardRoutes as routes } from "@/lib/nav-model";
import { useFeatureFlags } from "@/lib/use-feature-flags";
import { surfaceFor } from "@/lib/nav-model";
import { NotificationBell } from "@/components/notifications/notification-bell";
import {
  getSidebarCollapsed,
  setSidebarCollapsed,
  loadPrefsFromServer,
  subscribeSidebarPrefs,
} from "@/lib/sidebar-prefs";
function brandAsset(value?: string | null) {
  return value &&
    (/^https:\/\//i.test(value) || /^\/(?!\/)/.test(value)) &&
    !value.includes("\\")
    ? value
    : undefined;
}

export default function DashboardLayout({ children }: { children: ReactNode }) {
  const { orgs, activeOrg, activeOrgId, switchOrg } = useOrgs();
  const branding = activeOrg?.effective_branding;
  const customBrand = branding && !branding.is_default ? branding : null;
  const title = customBrand?.product_name?.trim() || appName;
  const logo =
    brandAsset(customBrand?.logo_url_light) ||
    brandAsset(customBrand?.logo_url);
  const favicon = brandAsset(customBrand?.favicon_url);
  const accent = customBrand?.accent_color;
  const style =
    accent && /^#[0-9a-f]{6}$/i.test(accent)
      ? ({ "--primary": accent, "--ring": accent } as CSSProperties)
      : undefined;
  useEffect(() => {
    document.title = title;
    const icon = favicon ? document.createElement("link") : null;
    if (icon && favicon) {
      icon.rel = "icon";
      icon.href = favicon;
      document.head.appendChild(icon);
    }
    return () => {
      document.title = appName;
      icon?.remove();
    };
  }, [title, favicon]);
  useEffect(() => {
    setDisplayTimeZone(
      activeOrg?.timezone ||
        Intl.DateTimeFormat().resolvedOptions().timeZone ||
        "UTC",
    );
  }, [activeOrg?.timezone]);
  const { me, loading, meError, noWorkspaceKind, reload } = useMe();
  const [collapsed, setCollapsed] = useState(false);
  const userId = me?.user_id;
  useEffect(() => {
    if (!userId) return;
    const refresh = () => setCollapsed(getSidebarCollapsed(userId));
    refresh();
    const unsubscribe = subscribeSidebarPrefs(refresh);
    void loadPrefsFromServer(userId);
    return unsubscribe;
  }, [userId]);
  const modules: Record<string, string> = {
    contacts: "contacts",
    pipeline: "opportunities",
    inbox: "conversations",
    calendars: "calendar",
    tasks: "tasks",
    reports: "reporting",
    automation: "automations",
    invoices: "billing",
    quotes: "billing",
    jobs: "billing",
    sales: "billing",
    "sales/invoice-settings": "billing",
    "checkout-links": "billing",
  };
  const { flags } = useFeatureFlags();
  const visible = routes.filter(
    ([, path]) =>
      me &&
      (!surfaceFor[path] || flags["surfaces." + surfaceFor[path]] !== false) &&
      (!modules[path] || moduleAllows(me, modules[path])),
  );
  const empty = noWorkspaceCopy(noWorkspaceKind || "none");
  return (
    <div className="min-h-screen md:flex" style={style}>
      <aside className="shrink-0 border-r bg-card p-4 md:w-56">
        <Link href="/dashboard" className="text-xl font-semibold">
          {logo && (
            <img
              src={logo}
              alt=""
              className="mb-1 max-h-9 max-w-full"
              referrerPolicy="no-referrer"
            />
          )}
          {title}
        </Link>
        <label className="my-4 block">
          Workspace
          <select
            aria-label="Workspace"
            className="block w-full"
            value={activeOrgId ?? ""}
            onChange={(e) => switchOrg(e.target.value)}
          >
            {orgs.map((org) => (
              <option key={org.id} value={org.id}>
                {org.name}
              </option>
            ))}
          </select>
        </label>
        {me && <NotificationBell />}
        {userId && (
          <button
            type="button"
            aria-expanded={!collapsed}
            aria-controls="workspace-nav"
            onClick={() => setSidebarCollapsed(userId, !collapsed)}
          >
            {collapsed ? "Show navigation" : "Hide navigation"}
          </button>
        )}
        <nav
          id="workspace-nav"
          aria-label="Workspace navigation"
          className={collapsed ? "hidden" : "flex flex-wrap gap-2 md:flex-col"}
        >
          {visible.map(([label, path]) => (
            <Link key={label} href={"/dashboard" + (path ? "/" + path : "")}>
              {label}
            </Link>
          ))}
        </nav>
        <button
          className="mt-4"
          onClick={async () => {
            const { error } = await createClient().auth.signOut();
            if (!error) window.location.assign("/login");
          }}
        >
          Sign out
        </button>
      </aside>
      <main key={activeOrgId} className="min-w-0 flex-1 p-4">
        {loading ? (
          <p>Loading workspace…</p>
        ) : meError === "forbidden" ? (
          <section>
            <h1>{empty.title}</h1>
            <p>{empty.description}</p>
          </section>
        ) : !me ? (
          <button onClick={() => void reload()}>Retry loading workspace</button>
        ) : (
          children
        )}
      </main>
      <Toaster />
    </div>
  );
}
