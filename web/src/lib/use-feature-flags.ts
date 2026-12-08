"use client";

import { useCallback, useEffect, useState } from "react";
import { cachedGet, getActiveOrgId, invalidateCachedGet } from "@/lib/api";

export type FeatureFlags = Record<string, boolean>;

export type FlagGate = "unresolved" | "on" | "off";

interface FeatureFlagsResponse {
  flags: FeatureFlags;
  overrides?: Record<string, boolean>;
  defaults?: FeatureFlags;
}

interface UseFeatureFlagsResult {
  flags: FeatureFlags;
  loading: boolean;

  flagOn: (key: string) => boolean;

  resolved: boolean;

  flagGate: (key: string) => FlagGate;
}

export const FEATURE_FLAGS_CHANGED_EVENT = "crm:feature-flags-changed";

export function emitFeatureFlagsChanged(): void {
  if (typeof window === "undefined") return;
  invalidateCachedGet("/api/v1/feature-flags");
  window.dispatchEvent(new Event(FEATURE_FLAGS_CHANGED_EVENT));
}

const FLAGS_CACHE_KEY = "crm_feature_flags_cache";

export const FEATURE_FLAGS_EVENT = FEATURE_FLAGS_CHANGED_EVENT;

function readFlagsCache(orgId: string | null): FeatureFlags {
  if (typeof window === "undefined" || !orgId) return {};
  try {
    const raw = window.localStorage.getItem(FLAGS_CACHE_KEY);
    if (!raw) return {};
    const byOrg = JSON.parse(raw) as Record<string, FeatureFlags>;
    return byOrg[orgId] ?? {};
  } catch {
    return {};
  }
}

function writeFlagsCache(orgId: string | null, flags: FeatureFlags): void {
  if (typeof window === "undefined" || !orgId) return;
  try {
    const raw = window.localStorage.getItem(FLAGS_CACHE_KEY);
    const byOrg = raw ? (JSON.parse(raw) as Record<string, FeatureFlags>) : {};
    byOrg[orgId] = flags;
    window.localStorage.setItem(FLAGS_CACHE_KEY, JSON.stringify(byOrg));
  } catch {

  }
}

export function useFeatureFlags(): UseFeatureFlagsResult {

  const orgId = typeof window !== "undefined" ? getActiveOrgId() : null;

  const [flags, setFlags] = useState<FeatureFlags>({});
  const [loading, setLoading] = useState(true);
  const [resolved, setResolved] = useState(false);

  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    const cached = readFlagsCache(orgId);
    if (Object.keys(cached).length > 0) {
      setFlags(cached);
      setLoading(false);
      setResolved(true);
    }
  }, [orgId]);

  useEffect(() => {
    function onChanged() {

      invalidateCachedGet("/api/v1/feature-flags");
      setGeneration((g) => g + 1);
    }
    window.addEventListener(FEATURE_FLAGS_CHANGED_EVENT, onChanged);
    return () => window.removeEventListener(FEATURE_FLAGS_CHANGED_EVENT, onChanged);
  }, []);

  useEffect(() => {
    let cancelled = false;
    cachedGet<FeatureFlagsResponse>("/api/v1/feature-flags")
      .then((res) => {
        if (cancelled) return;
        const resolvedFlags = res.flags || {};
        setFlags(resolvedFlags);
        writeFlagsCache(orgId, resolvedFlags);
      })
      .catch(() => {

        if (!cancelled) setFlags((prev) => (Object.keys(prev).length > 0 ? prev : {}));
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
          setResolved(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [orgId, generation]);

  const flagOn = useCallback((key: string) => flags[key] === true, [flags]);
  const flagGate = useCallback(
    (key: string): FlagGate => (!resolved ? "unresolved" : flags[key] === true ? "on" : "off"),
    [flags, resolved]
  );

  return { flags, loading, flagOn, resolved, flagGate };
}
