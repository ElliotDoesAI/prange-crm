import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/lib/api";

type Refreshable = { refreshing: boolean; refresh: () => void };

export type PageLoadState<T> =
  | ({ status: "loading" } & Refreshable)
  | ({ status: "error"; error: string; retry: () => void } & Refreshable)
  | ({ status: "empty"; retry: () => void } & Refreshable)
  | ({ status: "success"; data: T; retry: () => void } & Refreshable);

interface Options<T> {
  fetcher: (signal: AbortSignal) => Promise<T>;
  deps?: readonly unknown[];
  isEmpty?: (data: T) => boolean;
  pollMs?: number;
}

function defaultIsEmpty(data: unknown): boolean {
  if (data == null) return true;
  if (Array.isArray(data)) return data.length === 0;
  if (typeof data === "object") {
    const obj = data as Record<string, unknown>;
    if (typeof obj.total === "number") return obj.total === 0;
    if (Array.isArray(obj.items)) return obj.items.length === 0;
  }
  return false;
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

export function usePageData<T>({
  fetcher,
  deps = [],
  isEmpty = defaultIsEmpty,
  pollMs,
}: Options<T>): PageLoadState<T> {
  type Core =
    | { status: "loading" }
    | { status: "error"; error: string; retry: () => void }
    | { status: "empty"; retry: () => void }
    | { status: "success"; data: T; retry: () => void };

  const [core, setCore] = useState<Core>({ status: "loading" });
  const [refreshing, setRefreshing] = useState(false);

  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const isEmptyRef = useRef(isEmpty);
  isEmptyRef.current = isEmpty;
  const runRef = useRef<() => void>(() => {});
  // The current effect cycle's controller - shared by foreground load, retry,
  // poll ticks AND pull-to-refresh so EVERY in-flight fetch is aborted on a
  // deps change (e.g. org switch) or unmount. Without this, an in-flight
  // background fetch can resolve under the old org and write stale cross-tenant
  // data into state (multi-tenant violation) or setState after unmount.
  const controllerRef = useRef<AbortController | null>(null);

  const key = JSON.stringify(deps);

  const run = useCallback(
    async (signal: AbortSignal, background: boolean) => {
      if (!background) setCore({ status: "loading" });
      try {
        const data = await fetcherRef.current(signal);
        if (signal.aborted) return;
        const retry = () => runRef.current();
        setCore(
          isEmptyRef.current(data)
            ? { status: "empty", retry }
            : { status: "success", data, retry }
        );
      } catch (err) {
        if (signal.aborted || (err as Error)?.name === "AbortError") return;
        setCore({
          status: "error",
          error: messageFromError(err),
          retry: () => runRef.current(),
        });
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key]
  );

  // by a deps change/unmount (no stale write). Drives the native spinner and
  // leaves the current content in place (no full-screen loading flash).
  const refresh = useCallback(() => {
    const ctrl = controllerRef.current;
    if (!ctrl || ctrl.signal.aborted) return;
    setRefreshing(true);
    void run(ctrl.signal, true).finally(() => {
      if (!ctrl.signal.aborted) setRefreshing(false);
    });
  }, [run]);

  useEffect(() => {
    const controller = new AbortController();
    controllerRef.current = controller;
    runRef.current = () => void run(controller.signal, false);
    void run(controller.signal, false);

    let interval: ReturnType<typeof setInterval> | undefined;
    if (pollMs && pollMs > 0) {
      // Poll ticks share the effect controller → an in-flight tick is aborted on
      // cleanup, never writing into an unmounted / org-switched screen.
      interval = setInterval(() => void run(controller.signal, true), pollMs);
    }
    return () => {
      controller.abort();
      if (interval) clearInterval(interval);
    };
  }, [run, pollMs]);

  return { ...core, refreshing, refresh } as PageLoadState<T>;
}
