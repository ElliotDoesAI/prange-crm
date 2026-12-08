"use client";
import { useState } from "react";
import { apiFetch, friendlyApiError } from "@/lib/api";
import { usePageData } from "@/lib/use-page-data";
import { emitFeatureFlagsChanged } from "@/lib/use-feature-flags";
import { ContentState } from "@/components/ui/content-state";

type Flags = {
  flags: Record<string, boolean>;
  overrides: Record<string, boolean>;
  self_serve_flags: string[];
};
export default function Features() {
  const state = usePageData<Flags>({
    cacheKey: "settings/features",
    fetcher: (signal) => apiFetch("/api/v1/feature-flags", { signal }),
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function toggle(data: Flags, key: string) {
    setBusy(true);
    setError("");
    try {
      const overrides = Object.fromEntries(
        Object.entries(data.overrides).filter(([k]) =>
          data.self_serve_flags.includes(k),
        ),
      );
      await apiFetch("/api/v1/feature-flags", {
        method: "PUT",
        body: JSON.stringify({
          overrides: { ...overrides, [key]: !data.flags[key] },
        }),
      });
      emitFeatureFlagsChanged();
      if (state.status === "success") state.retry();
    } catch (err) {
      setError(friendlyApiError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <h1>Features</h1>
      {error && <p role="alert">{error}</p>}
      <ContentState state={state}>
        {(data) => (
          <fieldset disabled={busy} className="space-y-2">
            {Object.entries(data.flags).map(([key, on]) => (
              <label key={key} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={on}
                  disabled={!data.self_serve_flags.includes(key)}
                  onChange={() => void toggle(data, key)}
                />
                {key.replaceAll(".", " / ").replaceAll("_", " ")}
              </label>
            ))}
          </fieldset>
        )}
      </ContentState>
    </section>
  );
}
