import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/lib/api";

/**
 * Offset-paginated infinite list - the mobile fix for the "list won't scroll past
 * the first page" bug (inbox/contacts were hard-capped at `?limit=50` with no
 * `offset`). Wraps a `fetchPage(offset, limit)` that returns `{items, total}` and
 * exposes `loadMore()` (FlatList `onEndReached`), pull-to-refresh, and an optional
 * light background poll that refreshes the HEAD (page 0) and merges by key so the
 * already-loaded tail and the user's scroll position are preserved.
 *
 * Same multi-tenant discipline as `usePageData`: a single AbortController per deps
 * cycle (org switch / unmount) aborts every in-flight page fetch so a stale page
 * can never write under the wrong org.
 */
export interface Page<T> {
  items: T[];
  total: number;
}

interface Options<T> {
  fetchPage: (offset: number, limit: number, signal: AbortSignal) => Promise<Page<T>>;
  keyOf: (item: T) => string;
  limit?: number;
  deps?: readonly unknown[];
  pollMs?: number;
}

export type InfiniteState<T> =
  | { status: "loading" }
  | { status: "error"; error: string; retry: () => void }
  | { status: "empty"; retry: () => void }
  | { status: "ready"; items: T[]; total: number };

export interface InfiniteList<T> {
  state: InfiniteState<T>;
  refreshing: boolean;
  loadingMore: boolean;
  hasMore: boolean;
  refresh: () => void;
  loadMore: () => void;
}

function messageFromError(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String((parsed as { detail: unknown }).detail);
      }
    } catch {
      /* not JSON */
    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

export function useInfiniteList<T>({
  fetchPage,
  keyOf,
  limit = 30,
  deps = [],
  pollMs,
}: Options<T>): InfiniteList<T> {
  type Core =
    | { status: "loading" }
    | { status: "error"; error: string }
    | { status: "ready"; items: T[]; total: number };

  const [core, setCore] = useState<Core>({ status: "loading" });
  const [refreshing, setRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  const fetchPageRef = useRef(fetchPage);
  fetchPageRef.current = fetchPage;
  const keyOfRef = useRef(keyOf);
  keyOfRef.current = keyOf;

  // off the latest data without re-creating callbacks on every render.
  const itemsRef = useRef<T[]>([]);
  const totalRef = useRef(0);
  const controllerRef = useRef<AbortController | null>(null);

  const key = JSON.stringify(deps);

  const setReady = useCallback((items: T[], total: number) => {
    itemsRef.current = items;
    totalRef.current = total;
    setCore({ status: "ready", items, total });
  }, []);

  // Initial / retry load (page 0, full-screen loading state).
  const loadFirst = useCallback(
    async (signal: AbortSignal) => {
      setCore({ status: "loading" });
      try {
        const page = await fetchPageRef.current(0, limit, signal);
        if (signal.aborted) return;
        setReady(page.items, page.total);
      } catch (err) {
        if (signal.aborted || (err as Error)?.name === "AbortError") return;
        setCore({ status: "error", error: messageFromError(err) });
      }
    },
    [limit, setReady]
  );

  // Merge a fresh HEAD (page 0) over the accumulated list: fresh order wins for the
  // head (new/updated threads float up), the already-paginated tail is preserved.
  const mergeHead = useCallback((fresh: Page<T>) => {
    const k = keyOfRef.current;
    const freshKeys = new Set(fresh.items.map(k));
    const tail = itemsRef.current.filter((i) => !freshKeys.has(k(i)));
    const merged = [...fresh.items, ...tail];
    itemsRef.current = merged;
    totalRef.current = fresh.total;
    setCore({ status: "ready", items: merged, total: fresh.total });
  }, []);

  const refresh = useCallback(() => {
    const ctrl = controllerRef.current;
    if (!ctrl || ctrl.signal.aborted) return;
    setRefreshing(true);
    void (async () => {
      try {
        const page = await fetchPageRef.current(0, limit, ctrl.signal);
        if (ctrl.signal.aborted) return;
        mergeHead(page);
      } catch {
        /* keep current list on a failed refresh */
      } finally {
        if (!ctrl.signal.aborted) setRefreshing(false);
      }
    })();
  }, [limit, mergeHead]);

  const loadMore = useCallback(() => {
    const ctrl = controllerRef.current;
    if (!ctrl || ctrl.signal.aborted) return;
    if (loadingMore) return;
    if (core.status !== "ready") return;
    if (itemsRef.current.length >= totalRef.current) return;
    setLoadingMore(true);
    void (async () => {
      try {
        const page = await fetchPageRef.current(
          itemsRef.current.length,
          limit,
          ctrl.signal
        );
        if (ctrl.signal.aborted) return;
        const k = keyOfRef.current;
        const have = new Set(itemsRef.current.map(k));
        const fresh = page.items.filter((i) => !have.has(k(i)));
        setReady([...itemsRef.current, ...fresh], page.total);
      } catch {
        /* keep current list; user can retry by scrolling */
      } finally {
        if (!ctrl.signal.aborted) setLoadingMore(false);
      }
    })();
  }, [core.status, limit, loadingMore, setReady]);

  // Reset + load when deps change; abort everything in-flight on cleanup.
  useEffect(() => {
    const controller = new AbortController();
    controllerRef.current = controller;
    itemsRef.current = [];
    totalRef.current = 0;
    setLoadingMore(false);
    setRefreshing(false);
    void loadFirst(controller.signal);

    let interval: ReturnType<typeof setInterval> | undefined;
    if (pollMs && pollMs > 0) {
      interval = setInterval(() => {
        if (controller.signal.aborted) return;
        void (async () => {
          try {
            const page = await fetchPageRef.current(0, limit, controller.signal);
            if (controller.signal.aborted) return;
            mergeHead(page);
          } catch {
            /* best-effort poll */
          }
        })();
      }, pollMs);
    }
    return () => {
      controller.abort();
      if (interval) clearInterval(interval);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, limit, pollMs]);

  const retry = useCallback(() => {
    const ctrl = controllerRef.current;
    if (ctrl && !ctrl.signal.aborted) void loadFirst(ctrl.signal);
  }, [loadFirst]);

  let state: InfiniteState<T>;
  if (core.status === "loading") state = { status: "loading" };
  else if (core.status === "error")
    state = { status: "error", error: core.error, retry };
  else if (core.items.length === 0) state = { status: "empty", retry };
  else state = { status: "ready", items: core.items, total: core.total };

  const total = core.status === "ready" ? core.total : 0;
  const loaded = core.status === "ready" ? core.items.length : 0;

  return {
    state,
    refreshing,
    loadingMore,
    hasMore: loaded < total,
    refresh,
    loadMore,
  };
}
