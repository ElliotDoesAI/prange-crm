"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getActiveOrgId } from "@/lib/api";

export type PageLoadState<T> =
  | { status: "loading" }
  | { status: "error"; error: string; retry: () => void }
  | { status: "empty"; retry: () => void; fetchEpoch?: number }
  | { status: "success"; data: T; retry: () => void; fetchEpoch?: number };

interface UsePageDataOptions<T> {

  cacheKey: string;

  fetcher: (signal: AbortSignal) => Promise<T>;

  deps?: readonly unknown[];

  isEmpty?: (data: T) => boolean;

  pollMs?: number;

  mutationEpochRef?: { readonly current: number };

  refetchRef?: { current: (() => void) | null };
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

const pageDataCache = new Map<string, unknown>();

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

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

export function usePageData<T>({
  cacheKey,
  fetcher,
  deps = [],
  isEmpty = defaultIsEmpty,
  pollMs,
  mutationEpochRef,
  refetchRef,
}: UsePageDataOptions<T>): PageLoadState<T> {

  const orgId = getActiveOrgId();
  const key = JSON.stringify([cacheKey, orgId, ...deps]);

  const [state, setState] = useState<PageLoadState<T>>(() => {
    if (!pageDataCache.has(key)) return { status: "loading" };
    const cached = pageDataCache.get(key) as T;
    const retry = () => void runRef.current();
    const fetchEpoch = mutationEpochRef?.current ?? 0;
    return isEmpty(cached)
      ? { status: "empty", retry, fetchEpoch }
      : { status: "success", data: cached, retry, fetchEpoch };
  });

  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const isEmptyRef = useRef(isEmpty);
  isEmptyRef.current = isEmpty;

  const runSeqRef = useRef(0);

  const run = useCallback(
    async (signal: AbortSignal, background: boolean) => {
      const mySeq = ++runSeqRef.current;

      const startEpoch = mutationEpochRef?.current ?? 0;
      if (!background) setState({ status: "loading" });
      try {
        const data = await fetcherRef.current(signal);
        if (signal.aborted) return;

        if (mySeq < runSeqRef.current) return;
        pageDataCache.set(key, data);
        const retry = () => void runRef.current();
        setState(
          isEmptyRef.current(data)
            ? { status: "empty", retry, fetchEpoch: startEpoch }
            : { status: "success", data, retry, fetchEpoch: startEpoch }
        );
      } catch (err) {
        if (signal.aborted || (err as Error)?.name === "AbortError") return;
        if (mySeq < runSeqRef.current) return;
        setState({
          status: "error",
          error: messageFromError(err),
          retry: () => void runRef.current(),
        });
      }
    },

    [key]
  );

  const runRef = useRef<() => void>(() => {});

  useEffect(() => {
    const controller = new AbortController();
    runRef.current = () => void run(new AbortController().signal, false);

    if (refetchRef) {
      refetchRef.current = () => void run(new AbortController().signal, true);
    }

    const cached = pageDataCache.get(key) as T | undefined;
    if (cached !== undefined) {
      const retry = () => void runRef.current();
      const fetchEpoch = mutationEpochRef?.current ?? 0;
      setState(
        isEmptyRef.current(cached)
          ? { status: "empty", retry, fetchEpoch }
          : { status: "success", data: cached, retry, fetchEpoch }
      );
      void run(controller.signal, true);
    } else {
      void run(controller.signal, false);
    }

    let interval: ReturnType<typeof setInterval> | undefined;
    if (pollMs && pollMs > 0) {
      interval = setInterval(() => {
        if (document.visibilityState === "hidden") return;
        void run(new AbortController().signal, true);
      }, pollMs);
    }
    const onVisible = () => {
      if (pollMs && pollMs > 0 && document.visibilityState === "visible") {
        void run(new AbortController().signal, true);
      }
    };
    document.addEventListener("visibilitychange", onVisible);

    return () => {
      controller.abort();
      if (interval) clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisible);
    };

  }, [run, pollMs, key]);

  return state;
}
