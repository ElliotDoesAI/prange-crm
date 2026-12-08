import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Session } from "@supabase/supabase-js";

import { supabase } from "@/lib/supabase";
import {
  apiFetch,
  getActiveOrgId,
  loadActiveOrgId,
  setActiveOrgId,
} from "@/lib/api";
import { unregisterDeviceToken } from "@/lib/push";
import type { Me, Org } from "@/lib/types";

/**
 * Central auth + org + role context for the whole app (the mobile analogue of the
 * web app's supabase session + useOrgs + useMe trio). Owns:
 *   - the Supabase session (persisted in SecureStore via lib/supabase)
 *   - the org list + active org (X-Org-Id source, persisted in SecureStore)
 *   - the /me role signal (is_client / permission matrix) that gates the chrome
 *
 * Unlike web (which hard-reloads on org switch), mobile re-fetches me + downstream
 * screens by bumping `orgEpoch` - screens fold it into their effect deps.
 */
interface AuthState {
  ready: boolean; // initial session + bootstrap resolved
  session: Session | null;
  me: Me | null;
  orgs: Org[];
  activeOrgId: string | null;
  activeOrg: Org | null;
  orgEpoch: number; // bump-on-switch so screens re-fetch
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  switchOrg: (orgId: string) => Promise<void>;
  reloadMe: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [session, setSession] = useState<Session | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [orgs, setOrgs] = useState<Org[]>([]);
  const [activeOrgId, setActiveId] = useState<string | null>(null);
  const [orgEpoch, setOrgEpoch] = useState(0);
  const bootstrappedFor = useRef<string | null>(null);

  // Resolve orgs + active org + me once we have a session. Idempotent per user.
  const bootstrap = useCallback(async (s: Session) => {
    await loadActiveOrgId();
    let resolvedOrgs: Org[] = [];
    try {
      resolvedOrgs = await apiFetch<Org[]>("/api/v1/orgs");
    } catch {
      resolvedOrgs = [];
    }
    setOrgs(resolvedOrgs);

    const stored = getActiveOrgId();
    const valid =
      stored && resolvedOrgs.some((o) => o.id === stored) ? stored : null;
    const resolved = valid ?? resolvedOrgs[0]?.id ?? null;
    if (resolved && resolved !== stored) await setActiveOrgId(resolved);
    setActiveId(resolved);

    try {
      setMe(await apiFetch<Me>("/api/v1/me"));
    } catch {
      setMe(null);
    }
    bootstrappedFor.current = s.user.id;
  }, []);

  // Wire the Supabase session lifecycle.
  useEffect(() => {
    let mounted = true;
    (async () => {
      const {
        data: { session: s },
      } = await supabase.auth.getSession();
      if (!mounted) return;
      setSession(s);
      if (s) await bootstrap(s);
      setReady(true);
    })();

    const { data: sub } = supabase.auth.onAuthStateChange((_event, s) => {
      setSession(s);
      if (!s) {
        // Signed out - clear derived state.
        setMe(null);
        setOrgs([]);
        setActiveId(null);
        bootstrappedFor.current = null;
        return;
      }
      if (bootstrappedFor.current !== s.user.id) void bootstrap(s);
    });

    return () => {
      mounted = false;
      sub.subscription.unsubscribe();
    };
  }, [bootstrap]);

  const signIn = useCallback(async (email: string, password: string) => {
    const { error } = await supabase.auth.signInWithPassword({
      email: email.trim(),
      password,
    });
    if (error) throw error;
    // onAuthStateChange handles bootstrap.
  }, []);

  const signOut = useCallback(async () => {
    try {
      await unregisterDeviceToken();
    } catch {
      /* fail-soft: never block sign-out */
    }
    await setActiveOrgId(null);
    await supabase.auth.signOut();
  }, []);

  const switchOrg = useCallback(
    async (orgId: string) => {
      try {
        await unregisterDeviceToken();
      } catch {
        /* fail-soft: never block the org switch */
      }
      await setActiveOrgId(orgId);
      setActiveId(orgId);
      // Re-fetch the role signal under the new org, then bump the epoch so every
      // screen re-fetches its org-scoped data (mobile equivalent of web's reload).
      try {
        setMe(await apiFetch<Me>("/api/v1/me"));
      } catch {
        /* keep prior me */
      }
      setOrgEpoch((e) => e + 1);
    },
    []
  );

  const reloadMe = useCallback(async () => {
    try {
      setMe(await apiFetch<Me>("/api/v1/me"));
    } catch {
      /* ignore */
    }
  }, []);

  const activeOrg = useMemo(
    () => orgs.find((o) => o.id === activeOrgId) ?? null,
    [orgs, activeOrgId]
  );

  const value = useMemo<AuthState>(
    () => ({
      ready,
      session,
      me,
      orgs,
      activeOrgId,
      activeOrg,
      orgEpoch,
      signIn,
      signOut,
      switchOrg,
      reloadMe,
    }),
    [
      ready,
      session,
      me,
      orgs,
      activeOrgId,
      activeOrg,
      orgEpoch,
      signIn,
      signOut,
      switchOrg,
      reloadMe,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
