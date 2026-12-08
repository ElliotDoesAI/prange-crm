"use client";

import * as React from "react";
import { apiFetch, apiUpload, getActiveOrgId, ACTIVE_ORG_EVENT, ACTIVE_ORG_KEY } from "./api";
import { createClient } from "./supabase/client";

export function createConversationLifetime() {
  let live = true;
  const locks = new Set<string>();
  const controller = new AbortController();
  return {
    signal: controller.signal,
    current: () => live,
    assert: () => { if (!live) throw new DOMException("Conversation disposed", "AbortError"); },
    lock: (key: string) => { if (!live || locks.has(key)) return false; locks.add(key); return true; },
    unlock: (key: string) => locks.delete(key),
    dispose: () => { live = false; controller.abort(); locks.clear(); },
  };
}

export interface ConversationsActor {
  role: string;
  is_client: boolean;
  permission_set: { matrix?: Record<string, { enabled: boolean; view: boolean; edit: boolean }> } | null;
}

export function hasOrgManageRole(me: ConversationsActor | null | undefined): boolean {
  return me?.role === "owner" || me?.role === "admin";
}

export function conversationsCanEdit(me: ConversationsActor | null): boolean {
  if (!me) return false;
  if (hasOrgManageRole(me)) return true;
  if (!me.permission_set) return false;
  const cell = me.permission_set.matrix?.["conversations"];
  if (!cell || !cell.enabled) return false;
  return !!cell.edit;
}

export function inboxLibrariesCanManage(me: ConversationsActor | null): boolean {
  if (!me) return false;
  if (!hasOrgManageRole(me)) return false;
  return conversationsCanEdit(me);
}

export function withoutRetiredSuggestions<T extends { id: string; is_suggestion?: boolean }>(messages: T[], retired: { has(id: string): boolean }): T[] {
  return messages.filter(m => !m.is_suggestion || !retired.has(m.id));
}
export function mergeThreadMessages<T extends { id: string; created_at: string }>(older: T[], latest: T[]): T[] {
  const rows = new Map(older.map(m => [m.id, m]));
  latest.forEach(m => rows.set(m.id, m));
  return [...rows.values()].sort((a,b) => a.created_at.localeCompare(b.created_at) || a.id.localeCompare(b.id));
}
const routing = () => JSON.stringify([getActiveOrgId()]);
const relevantStorage = (e: StorageEvent) => e.key === null || [ACTIVE_ORG_KEY].includes(e.key);
type Identity = { user: string; routing: string; lifetimes: Set<ReturnType<typeof createConversationLifetime>> };
const IdentityContext = React.createContext<Identity | null>(null);

export function conversationTransport(lifetime = createConversationLifetime(), user?: string) {
  const org = getActiveOrgId();
  const originalRouting = routing();
  const initialUser = user === undefined ? createClient().auth.getSession().then(({data:{session}}) => session?.user.id) : Promise.resolve(user);
  async function headers() {
    lifetime.assert();
    const expectedUser = await initialUser;
    lifetime.assert();
    const { data: { session } } = await createClient().auth.getSession();
    const assertIdentity = () => {
      lifetime.assert();
      if (routing() !== originalRouting) { lifetime.dispose(); lifetime.assert(); }
    };
    assertIdentity();
    if (!org || !session || !expectedUser || session.user.id !== expectedUser) {
      lifetime.dispose();
      throw new Error("Conversation identity unavailable");
    }

    return {
      get "X-Org-Id"() { assertIdentity(); return org; },
      get Authorization() { assertIdentity(); return `Bearer ${session.access_token}`; },
    };
  }
  return {
    lifetime,
    request: async <T,>(path: string, options?: RequestInit): Promise<T> => {
      const write = options?.method && !["GET", "HEAD"].includes(options.method.toUpperCase());
      const key = `request:${path}`;
      if (write && !lifetime.lock(key)) throw new Error("An update is already pending");
      try {
        const pinned = await headers();
        const value = await apiFetch<T>(path, { ...options, headers: pinned, signal: options?.signal ? AbortSignal.any([options.signal, lifetime.signal]) : lifetime.signal });
        lifetime.assert();
        return value;
      } finally { if (write) lifetime.unlock(key); }
    },
    read: async <T,>(path: string, options?: RequestInit): Promise<T> => {

      const method = (options?.method ?? "GET").toUpperCase();
      if (method !== "GET" && method !== "HEAD") throw new Error("Conversation read accepts GET/HEAD only");
      const entries = Object.entries((options?.headers as Record<string, string> | undefined) ?? {});
      const orgOverride = entries.find(([k]) => k.toLowerCase() === "x-org-id")?.[1];
      if (entries.length > (orgOverride === undefined ? 0 : 1)) throw new Error("Conversation read accepts only an X-Org-Id override");
      const pinned = await headers();
      const lazy = orgOverride === undefined ? pinned : {
        get "X-Org-Id"() { void pinned["X-Org-Id"]; return orgOverride; },
        get Authorization() { return pinned.Authorization; },
      };
      const value = await apiFetch<T>(path, { ...options, method, headers: lazy, signal: options?.signal ? AbortSignal.any([options.signal, lifetime.signal]) : lifetime.signal });
      lifetime.assert();
      return value;
    },
    upload: async <T,>(path: string, form: FormData): Promise<T> => {
      if (!lifetime.lock(`upload:${path}`)) throw new Error("An upload is already pending");
      try {
        const pinned = await headers();
        const value = await apiUpload<T>(path, form, { headers: pinned });
        lifetime.assert();
        return value;
      } finally { lifetime.unlock(`upload:${path}`); }
    },
  };
}
export function useConversationTransport(target = "") {
  const identity = React.useContext(IdentityContext);
  const [generation, setGeneration] = React.useState(0);
  const transport = React.useMemo(() => conversationTransport(createConversationLifetime(), identity?.user), [target, identity, generation]);
  React.useEffect(() => {

    if (!transport.lifetime.current()) { setGeneration(n => n + 1); return; }
    const original = routing();
    identity?.lifetimes.add(transport.lifetime);
    const change = () => { if (routing() !== original) transport.lifetime.dispose(); };
    const storage = (e: StorageEvent) => { if (relevantStorage(e)) change(); };
    window.addEventListener(ACTIVE_ORG_EVENT, change);
    window.addEventListener("storage", storage);
    return () => {
      transport.lifetime.dispose(); identity?.lifetimes.delete(transport.lifetime);
      window.removeEventListener(ACTIVE_ORG_EVENT, change);
      window.removeEventListener("storage", storage);
    };
  }, [transport, identity]);
  return transport;
}

export function ConversationIdentityBoundary({ children }: { children: React.ReactNode }) {
  const [identity, setIdentity] = React.useState<Identity | null>(null);
  const [epoch, setEpoch] = React.useState(0);
  React.useEffect(() => {
    let live = true;
    let current: Identity | null = null;
    let authObserved = false;
    const apply = (user: string | undefined) => {
      if (!live) return;
      const nextRouting = routing();
      if (current && current.user === user && current.routing === nextRouting) return;

      current?.lifetimes.forEach(l => l.dispose());
      current = user ? { user, routing: nextRouting, lifetimes: new Set() } : null;
      setIdentity(current); setEpoch(n => n + 1);
    };
    const change = () => { if (current) apply(current.user); };
    const storage = (e: StorageEvent) => { if (relevantStorage(e)) change(); };
    window.addEventListener(ACTIVE_ORG_EVENT, change);
    window.addEventListener("storage", storage);
    const {data:{subscription}} = createClient().auth.onAuthStateChange((_event, session) => { authObserved = true; apply(session?.user.id); });
    void createClient().auth.getSession().then(({data:{session}}) => { if (!authObserved) apply(session?.user.id); }).catch(() => { if (!authObserved) apply(undefined); });
    return () => {
      live = false; current?.lifetimes.forEach(l => l.dispose()); subscription.unsubscribe();
      window.removeEventListener(ACTIVE_ORG_EVENT, change);
      window.removeEventListener("storage", storage);
    };
  }, []);
  return identity ? <IdentityContext.Provider key={epoch} value={identity}>{children}</IdentityContext.Provider> : <div className="p-4 text-muted-foreground">Loading conversation identity…</div>;
}
