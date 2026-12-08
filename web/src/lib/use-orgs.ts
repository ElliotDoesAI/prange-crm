"use client";

import { useCallback, useEffect, useState } from "react";
import {
  cachedGet,
  getActiveOrgId,
  setActiveOrgId,
  ACTIVE_ORG_EVENT,
  ACTIVE_ORG_KEY,
} from "@/lib/api";
import type { Org } from "@/lib/types";

export function isAgencyOrg(
  org: { id?: string; is_agency?: boolean } | null | undefined
): boolean {
  return Boolean(org?.is_agency);
}

interface UseOrgsResult {
  orgs: Org[];
  activeOrg: Org | null;
  activeOrgId: string | null;
  loading: boolean;
  switchOrg: (orgId: string) => void;
  reload: () => Promise<void>;
}

const PENDING_ORG_KEY = "crm_pending_org";

let pendingOrgForLoad: string | null | undefined = undefined;

let pinnedOrgForLoad: string | null = null;

export function pinActiveOrgForLoad(orgId: string): void {
  pinnedOrgForLoad = orgId;
}

function consumePendingOrgOnce(): string | null {
  if (pendingOrgForLoad !== undefined) return pendingOrgForLoad;
  try {
    const v = sessionStorage.getItem(PENDING_ORG_KEY);
    if (v) sessionStorage.removeItem(PENDING_ORG_KEY);
    pendingOrgForLoad = v ?? null;
  } catch {
    pendingOrgForLoad = null;
  }
  return pendingOrgForLoad;
}

export function useOrgs(): UseOrgsResult {

  const [orgs, setOrgs] = useState<Org[]>([]);
  const [activeOrgId, setActiveId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const stored = getActiveOrgId();
    if (stored) setActiveId(stored);

  }, []);

  const reload = useCallback(async () => {
    try {
      const data = await cachedGet<Org[]>("/api/v1/orgs");
      setOrgs(data);


      const pending = consumePendingOrgOnce();
      const pendingValid =
        pending && data.some((o) => o.id === pending) ? pending : null;

      const pinnedValid =
        pinnedOrgForLoad && data.some((o) => o.id === pinnedOrgForLoad)
          ? pinnedOrgForLoad
          : null;

      const stored = getActiveOrgId();
      const storedValid =
        stored && data.some((o) => o.id === stored) ? stored : null;

      const agencyId = data.find(isAgencyOrg)?.id ?? null;
      const resolved =
        pendingValid ?? pinnedValid ?? storedValid ?? agencyId ?? data[0]?.id ?? null;

      if (resolved && resolved !== stored) {
        setActiveOrgId(resolved);
      }
      setActiveId(resolved);
    } catch {

      setActiveId((prev) => prev ?? getActiveOrgId());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    function onActiveOrgChanged() {
      const next = getActiveOrgId();
      setActiveId((prev) => (prev === next ? prev : next));
    }
    window.addEventListener(ACTIVE_ORG_EVENT, onActiveOrgChanged);

    function onStorage(e: StorageEvent) {
      if (e.key === ACTIVE_ORG_KEY) onActiveOrgChanged();
    }
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(ACTIVE_ORG_EVENT, onActiveOrgChanged);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  const switchOrg = useCallback((orgId: string) => {

    try {
      sessionStorage.setItem(PENDING_ORG_KEY, orgId);
    } catch {

    }
    setActiveOrgId(orgId);

    window.location.reload();
  }, []);

  const activeOrg = orgs.find((o) => o.id === activeOrgId) ?? null;

  return { orgs, activeOrg, activeOrgId, loading, switchOrg, reload };
}
