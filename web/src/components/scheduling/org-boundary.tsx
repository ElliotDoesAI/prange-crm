"use client";

import { Fragment, useEffect, useState, type ReactNode } from "react";
import { ACTIVE_ORG_EVENT, ACTIVE_ORG_KEY, getActiveOrgId } from "@/lib/api";

export function SchedulingOrgBoundary({ children }: { children: ReactNode }) {
  const [orgId, setOrgId] = useState<string | null>(null);
  useEffect(() => {
    const update = () => setOrgId(getActiveOrgId());
    const onStorage = (event: StorageEvent) => {
      if (event.key === ACTIVE_ORG_KEY || event.key === null) update();
    };
    update();
    window.addEventListener(ACTIVE_ORG_EVENT, update);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(ACTIVE_ORG_EVENT, update);
      window.removeEventListener("storage", onStorage);
    };
  }, []);
  if (!orgId) return <p role="status" className="p-4 text-sm text-muted-foreground">Loading workspace…</p>;
  return <Fragment key={orgId}>{children}</Fragment>;
}
