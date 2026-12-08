"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, cachedGet, ACTIVE_ORG_EVENT } from "@/lib/api";

export interface PermissionCell {
  enabled: boolean;
  view: boolean;
  edit: boolean;
}

export interface PermissionSet {
  id: string;
  name: string;
  description: string | null;
  role_kind: string;
  matrix: Record<string, PermissionCell>;
  is_system: boolean;
  created_at?: string | null;
  updated_at?: string | null;
}

export type OrgType = "platform" | "agency" | "client";

export interface Me {
  user_id: string;
  email: string | null;
  org_id: string;
  org_name: string;
  role: string;
  is_client: boolean;
  is_agency_admin: boolean;
  assigned_data_only: boolean;
  permission_set: PermissionSet | null;
  modules: string[];

  org_type?: OrgType;

  client_window?: { nav: string[]; enabled: boolean } | null;
}

export type MeErrorKind = "forbidden" | "other";
export type NoWorkspaceKind = "none" | "wrong-org";
export type DashboardChrome = "shell" | "no-workspace";

export function classifyMeError(err: unknown): MeErrorKind {
  return err instanceof ApiError && err.status === 403 ? "forbidden" : "other";
}

export function decideDashboardChrome(input: {
  loading: boolean;
  meError: MeErrorKind | null;
}): DashboardChrome {
  if (!input.loading && input.meError === "forbidden") return "no-workspace";
  return "shell";
}

export function classifyOrgsForNoWorkspace(orgs: unknown): NoWorkspaceKind {
  return Array.isArray(orgs) && orgs.length > 0 ? "wrong-org" : "none";
}

export type NoWorkspaceCopy = {
  title: string;
  description: string;
};

export function noWorkspaceCopy(kind: NoWorkspaceKind): NoWorkspaceCopy {
  if (kind === "wrong-org") {
    return {
      title: "No access to that workspace",
      description: "Ask an admin for an invite to this workspace, or sign out.",
    };
  }
  return {
    title: "No workspace",
    description: "Ask an admin for an invite.",
  };
}

interface UseMeResult {
  me: Me | null;
  loading: boolean;
  reload: () => Promise<void>;
  meError: MeErrorKind | null;
  noWorkspaceKind: NoWorkspaceKind | null;
}

export function useMe(): UseMeResult {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [meError, setMeError] = useState<MeErrorKind | null>(null);
  const [noWorkspaceKind, setNoWorkspaceKind] = useState<NoWorkspaceKind | null>(
    null
  );

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const data = await cachedGet<Me>("/api/v1/me");
      setMe(data);
      setMeError(null);
      setNoWorkspaceKind(null);
    } catch (err) {
      setMe(null);
      const kind = classifyMeError(err);
      setMeError(kind);
      if (kind === "forbidden") {
        try {
          const orgs = await cachedGet<unknown[]>("/api/v1/orgs");
          setNoWorkspaceKind(classifyOrgsForNoWorkspace(orgs));
        } catch {
          setNoWorkspaceKind("none");
        }
      } else {
        setNoWorkspaceKind(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
    const onChange = () => void reload();
    window.addEventListener(ACTIVE_ORG_EVENT, onChange);
    return () => window.removeEventListener(ACTIVE_ORG_EVENT, onChange);
  }, [reload]);

  return { me, loading, reload, meError, noWorkspaceKind };
}

export function isAgencyAdmin(me: Me | null | undefined): boolean {
  return Boolean(me?.is_agency_admin);
}

export function moduleAllows(
  me: Me | null,
  module: string,
  action: "view" | "edit" = "view"
): boolean {

  if (!me) return false;
  if (me.role === "owner" || me.role === "admin") return true;
  if (!me.permission_set) return false;
  const cell = me.permission_set.matrix?.[module];
  if (!cell || !cell.enabled) return false;
  if (action === "view") return !!cell.view;
  return !!cell.edit;
}
