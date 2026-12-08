"use client";

import * as React from "react";
import {
  ACTIVE_ORG_EVENT,
  ACTIVE_ORG_KEY,
  apiFetch,
  getActiveOrgId,
} from "@/lib/api";
import { createClient } from "@/lib/supabase/client";
import type { Me } from "@/lib/use-me";

export class SalesIdentityChangedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SalesIdentityChangedError";
  }
}

export function createSalesLifetime() {
  let generation = 0;
  let live = true;
  const controller = new AbortController();
  return {
    signal: controller.signal,

    nextTarget(): number {
      generation += 1;
      return generation;
    },
    current(): number {
      return generation;
    },
    isCurrent(g: number): boolean {
      return live && g === generation;
    },
    isLive(): boolean {
      return live;
    },
    assert(g?: number): void {
      if (!live || (g !== undefined && g !== generation)) {
        throw new SalesIdentityChangedError("Sales target disposed; write refused");
      }
    },

    dispose(): void {
      if (!live) return;
      live = false;
      try {
        controller.abort();
      } catch {

      }
    },
  };
}

export type SalesLifetime = ReturnType<typeof createSalesLifetime>;

export function createSubmitGuard() {
  let active = false;
  return {
    tryBegin(): boolean {
      if (active) return false;
      active = true;
      return true;
    },
    end(): void {
      active = false;
    },
    isActive(): boolean {
      return active;
    },
  };
}

export type SubmitGuard = ReturnType<typeof createSubmitGuard>;

function salesRoutingKey(): string {
  return JSON.stringify([getActiveOrgId()]);
}

function relevantSalesStorage(e: StorageEvent): boolean {
  return (
    e.key === null ||
    [ACTIVE_ORG_KEY].includes(e.key)
  );
}

export function salesTransport(
  lifetime = createSalesLifetime(),
  user?: string | null,
) {
  const originalRouting = salesRoutingKey();
  const initialUser: Promise<string | null | undefined> =
    user !== undefined
      ? Promise.resolve(user)
      : createClient().auth.getSession().then(
          ({ data: { session } }) => session?.user?.id ?? null,
        );
  async function pinnedHeaders(): Promise<Record<string, string>> {
    lifetime.assert();
    const expectedUser = await initialUser;
    lifetime.assert();
    const {
      data: { session },
    } = await createClient().auth.getSession();
    const assertIdentity = (): void => {
      lifetime.assert();
      if (salesRoutingKey() !== originalRouting) {
        lifetime.dispose();
        throw new SalesIdentityChangedError(
          "Sales identity changed while authentication was pending; write refused",
        );
      }
    };
    assertIdentity();
    if (!session || !expectedUser || session.user.id !== expectedUser) {
      lifetime.dispose();
      throw new SalesIdentityChangedError("Sales identity unavailable; write refused");
    }
    const org = getActiveOrgId();

    if (!org) {
      throw new SalesIdentityChangedError("Sales org missing; request refused");
    }

    const access = session.access_token;

    return {
      get "X-Org-Id"() {
        assertIdentity();
        return org;
      },
      get Authorization() {
        assertIdentity();
        return `Bearer ${access}`;
      },
    };
  }
  function rejectReserved(headers: unknown): void {
    if (!headers) return;
    const entries =
      headers instanceof Headers
        ? Array.from(headers.keys())
        : Array.isArray(headers)
          ? (headers as Array<[string, string]>).map(([k]) => k)
          : Object.keys(headers as Record<string, string>);
    for (const k of entries) {
      const lower = k.toLowerCase();
      if (lower === "x-org-id" || lower === "authorization") {
        throw new SalesIdentityChangedError(
          `Sales request rejects reserved header override: ${k}`,
        );
      }
    }
  }
  return {
    lifetime,
    request: async <T,>(path: string, options?: RequestInit): Promise<T> => {
      rejectReserved(options?.headers);
      const pinned = await pinnedHeaders();
      const value = await apiFetch<T>(path, {
        ...options,
        headers: pinned,
        signal: options?.signal
          ? AbortSignal.any([options.signal, lifetime.signal])
          : lifetime.signal,
      });

      lifetime.assert();
      return value;
    },
    read: async <T,>(path: string, options?: RequestInit): Promise<T> => {
      const method = (options?.method ?? "GET").toUpperCase();
      if (method !== "GET" && method !== "HEAD") {
        throw new SalesIdentityChangedError("Sales read accepts GET/HEAD only");
      }
      rejectReserved(options?.headers);
      const pinned = await pinnedHeaders();
      const value = await apiFetch<T>(path, {
        ...options,
        method,
        headers: pinned,
        signal: options?.signal
          ? AbortSignal.any([options.signal, lifetime.signal])
          : lifetime.signal,
      });
      lifetime.assert();
      return value;
    },
  };
}

export type SalesTransport = ReturnType<typeof salesTransport>;

export function salesCanEdit(me: Me | null): boolean {
  if (!me) return false;
  if (me.role === "owner" || me.role === "admin") return true;
  if (!me.permission_set) return false;
  const cell = me.permission_set.matrix?.["opportunities"];
  if (!cell || !cell.enabled) return false;
  return !!cell.edit;
}

export function salesCanView(me: Me | null): boolean {
  if (!me) return false;
  if (me.role === "owner" || me.role === "admin") return true;
  if (!me.permission_set) return false;
  const cell = me.permission_set.matrix?.["opportunities"];
  if (!cell || !cell.enabled) return false;
  return !!cell.view;
}

type SalesIdentityRecord = {
  user: string;
  routing: string;
  lifetimes: Set<SalesLifetime>;

  scope: string;
};

const SalesIdentityContext = React.createContext<SalesIdentityRecord | null>(null);

export function SalesIdentityBoundary({ children }: { children: React.ReactNode }) {
  const [identity, setIdentity] = React.useState<SalesIdentityRecord | null>(null);
  const [epoch, setEpoch] = React.useState(0);
  const [authError, setAuthError] = React.useState<string | null>(null);
  const [authResolved, setAuthResolved] = React.useState(false);
  const [retryTick, setRetryTick] = React.useState(0);
  const retryAuth = React.useCallback(() => {
    setAuthError(null);
    setAuthResolved(false);
    setRetryTick((n) => n + 1);
  }, []);
  const epochRef = React.useRef(0);
  React.useEffect(() => {
    let live = true;
    let current: SalesIdentityRecord | null = null;
    let authObserved = false;
    const apply = (user: string | null | undefined) => {
      if (!live) return;
      const nextRouting = salesRoutingKey();
      if (current && current.user === user && current.routing === nextRouting) return;

      current?.lifetimes.forEach((l) => l.dispose());
      epochRef.current += 1;

      const scope = `${user ?? ""}::${getActiveOrgId() ?? ""}::e${epochRef.current}`;
      current = user ? { user, routing: nextRouting, lifetimes: new Set(), scope } : null;
      setIdentity(current);
      setEpoch((n) => n + 1);
      setAuthResolved(true);
      setAuthError(null);
    };
    const fail = (message: string) => {
      if (!live) return;
      current?.lifetimes.forEach((l) => l.dispose());
      current = null;
      setIdentity(null);
      setAuthResolved(true);
      setAuthError(message);
    };
    const change = () => {
      if (current) apply(current.user);
    };
    const storage = (e: StorageEvent) => {
      if (relevantSalesStorage(e)) change();
    };
    window.addEventListener(ACTIVE_ORG_EVENT, change);
    window.addEventListener("storage", storage);
    const { data: { subscription } } = createClient().auth.onAuthStateChange(
      (_event, session) => {
        authObserved = true;
        apply(session?.user?.id ?? null);
      },
    );
    void createClient()
      .auth.getSession()
      .then(({ data: { session } }) => {
        if (!authObserved) apply(session?.user?.id ?? null);
      })
      .catch(() => {
        if (!authObserved) fail("Sales sign-in unavailable - authentication failed.");
      });
    return () => {
      live = false;
      current?.lifetimes.forEach((l) => l.dispose());
      subscription.unsubscribe();
      window.removeEventListener(ACTIVE_ORG_EVENT, change);
      window.removeEventListener("storage", storage);
    };
  }, [retryTick]);
  if (!identity) {
    if (authError) {
      return (
        <div className="p-4">
          <p role="alert" className="text-sm text-destructive">{authError}</p>
          <button type="button" onClick={retryAuth} className="mt-2 text-sm font-medium text-primary underline">Retry</button>
        </div>
      );
    }
    if (authResolved) {
      return (
        <div className="p-4">
          <p className="text-sm text-muted-foreground">Signed out - sign in to continue.</p>
          <div className="mt-2 flex items-center gap-3">
            <a href="/login" className="text-sm font-medium text-primary underline">Sign in</a>
            <button type="button" onClick={retryAuth} className="text-sm font-medium text-primary underline">Retry</button>
          </div>
        </div>
      );
    }
    return <div className="p-4 text-muted-foreground">Loading sales identity…</div>;
  }
  return (
    <SalesIdentityContext.Provider key={epoch} value={identity}>
      {children}
    </SalesIdentityContext.Provider>
  );
}

export function useSalesTransport(target = ""): SalesTransport {
  const identity = React.useContext(SalesIdentityContext);
  const [generation, setGeneration] = React.useState(0);
  const transport = React.useMemo(
    () => salesTransport(createSalesLifetime(), identity?.user ?? null),

    [target, identity, generation],
  );
  React.useEffect(() => {
    if (!transport.lifetime.isLive()) {
      setGeneration((n) => n + 1);
      return;
    }
    const original = salesRoutingKey();
    identity?.lifetimes.add(transport.lifetime);
    const change = () => {
      if (salesRoutingKey() !== original) transport.lifetime.dispose();
    };
    const storage = (e: StorageEvent) => {
      if (relevantSalesStorage(e)) change();
    };
    window.addEventListener(ACTIVE_ORG_EVENT, change);
    window.addEventListener("storage", storage);
    return () => {
      transport.lifetime.dispose();
      identity?.lifetimes.delete(transport.lifetime);
      window.removeEventListener(ACTIVE_ORG_EVENT, change);
      window.removeEventListener("storage", storage);
    };
  }, [transport, identity]);
  return transport;
}

export function assertSalesMeDoc(doc: Me, user: string): Me {
  if (!doc || doc.user_id !== user) {
    throw new SalesIdentityChangedError(
      "Sales identity changed; stale member doc refused",
    );
  }
  return doc;
}

export function useSalesMe(target = "me"): { me: Me | null; loading: boolean; error: string | null; retry: () => void } {
  const identity = React.useContext(SalesIdentityContext);
  const user = identity?.user ?? null;
  const transport = useSalesTransport(`sales-me:${target}`);
  const [me, setMe] = React.useState<Me | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [retryTick, setRetryTick] = React.useState(0);
  const retry = React.useCallback(() => {
    setRetryTick((n) => n + 1);
  }, []);
  React.useEffect(() => {
    if (!user) {
      setMe(null);
      setLoading(true);
      setError(null);
      return;
    }
    let cancelled = false;
    const myGen = transport.lifetime.current();
    setLoading(true);
    setError(null);
    void transport
      .read<Me>("/api/v1/me")
      .then((doc) => {
        if (cancelled || !transport.lifetime.isCurrent(myGen)) return;
        try {
          setMe(assertSalesMeDoc(doc, user));
          setError(null);
        } catch {
          setMe(null);
          setError("Sales permission load failed - member doc mismatched.");
        }
        setLoading(false);
      })
      .catch((err) => {
        if (!cancelled && transport.lifetime.isCurrent(myGen)) {
          setMe(null);
          setError(err instanceof Error && err.message ? err.message.slice(0, 200) : "Sales permission load failed.");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [transport, user, retryTick]);
  return { me, loading, error, retry };
}

export function useSalesCacheScope(): string {
  const identity = React.useContext(SalesIdentityContext);
  const mountId = React.useId();
  if (identity) return identity.scope;
  return `unresolved-${mountId.replace(/[^a-zA-Z0-9]/g, "")}`;
}
