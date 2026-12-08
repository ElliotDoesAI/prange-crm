"use client";
import { useState } from "react";
import { apiFetch, friendlyApiError } from "@/lib/api";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
type Account = {
  id: string;
  name: string;
  slug: string;
  deactivated_at: string | null;
};
export default function Subaccounts() {
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const state = usePageData<Account[]>({
    cacheKey: "subaccounts",
    fetcher: (signal) => apiFetch("/api/v1/orgs/clients", { signal }),
    isEmpty: () => false,
  });
  async function save(path: string, method: string, body?: object) {
    setError("");
    setBusy(true);
    try {
      await apiFetch(path, {
        method,
        body: body ? JSON.stringify(body) : undefined,
      });
      setName("");
      if (state.status === "success") state.retry();
    } catch (e) {
      setError(friendlyApiError(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <h1>Subaccounts</h1>
      {error && <p role="alert">{error}</p>}
      <form
        className="my-4 flex gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void save("/api/v1/orgs", "POST", { name: name.trim() });
        }}
      >
        <input
          aria-label="New workspace name"
          required
          maxLength={255}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <button disabled={busy || !name.trim()}>Create workspace</button>
      </form>
      <ContentState state={state}>
        {(accounts) => (
          <div>
            {!accounts.length && <p>No subaccounts yet.</p>}
            {accounts.map((a) => (
              <div key={a.id} className="flex gap-4 border-b py-3">
                <strong>{a.name}</strong>
                <span>{a.slug}</span>
                {a.deactivated_at ? (
                  <button
                    disabled={busy}
                    onClick={() =>
                      void save("/api/v1/orgs/" + a.id + "/restore", "POST")
                    }
                  >
                    Restore
                  </button>
                ) : (
                  <>
                    <button
                      disabled={busy}
                      onClick={() => {
                        const n = window
                          .prompt("New workspace name", a.name)
                          ?.trim();
                        if (n)
                          void save("/api/v1/orgs/" + a.id, "PATCH", {
                            name: n,
                          });
                      }}
                    >
                      Rename
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => {
                        if (
                          window.prompt(
                            "Type the workspace name to deactivate it",
                          ) === a.name
                        )
                          void save("/api/v1/orgs/" + a.id, "DELETE", {
                            confirm_name: a.name,
                          });
                      }}
                    >
                      Deactivate
                    </button>
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </ContentState>
    </section>
  );
}
