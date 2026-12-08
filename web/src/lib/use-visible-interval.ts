"use client";

import { useEffect, useRef } from "react";

export function useVisibleInterval(
  callback: () => void,
  ms: number,
  enabled: boolean = true
): void {
  const cbRef = useRef(callback);
  cbRef.current = callback;

  useEffect(() => {
    if (!enabled || ms <= 0) return;
    const interval = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      cbRef.current();
    }, ms);
    const onVisible = () => {
      if (document.visibilityState === "visible") cbRef.current();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [ms, enabled]);
}
