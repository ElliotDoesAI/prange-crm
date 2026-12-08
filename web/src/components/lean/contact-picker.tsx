"use client";

import * as React from "react";
import { Search, X } from "lucide-react";

import { apiFetch } from "@/lib/api";
import { contactName, type ContactLite } from "@/lib/lean-fsm";
import { FloatingPortal, useFloating } from "@/components/ui/floating";

export function ContactPicker({
  value,
  onChange,
  disabled,
  read,
}: {
  value: ContactLite | null;
  onChange: (c: ContactLite | null) => void;
  disabled?: boolean;

  read?: <T>(path: string, init?: RequestInit) => Promise<T>;
}) {
  const [query, setQuery] = React.useState("");
  const [results, setResults] = React.useState<ContactLite[]>([]);
  const [open, setOpen] = React.useState(false);
  const [searching, setSearching] = React.useState(false);
  const [searchFailed, setSearchFailed] = React.useState(false);
  const [attempt, setAttempt] = React.useState(0);
  const containerRef = React.useRef<HTMLDivElement | null>(null);

  const triggerRef = React.useRef<HTMLDivElement | null>(null);
  const { floatingRef, setFloating, style } = useFloating({ open, triggerRef, matchWidth: true });

  const readRef = React.useRef(read ?? apiFetch);
  readRef.current = read ?? apiFetch;

  React.useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      setResults([]);
      return;
    }
    let cancelled = false;
    setSearching(true);
    setSearchFailed(false);
    const t = setTimeout(async () => {
      try {
        const data = await readRef.current<{ contacts: ContactLite[] }>(
          `/api/v1/contacts?limit=8&q=${encodeURIComponent(q)}`,
        );
        if (!cancelled) {
          setResults(data.contacts ?? []);
          setOpen(true);
        }
      } catch {

        if (!cancelled) {
          setResults([]);
          setSearchFailed(true);
          setOpen(true);
        }
      } finally {
        if (!cancelled) setSearching(false);
      }
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [query, attempt]);

  React.useEffect(() => {
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;

      if (containerRef.current?.contains(t)) return;
      if (floatingRef.current?.contains(t)) return;
      setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [floatingRef]);

  if (value) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-xl border border-input bg-muted/30 px-4 py-3">
        <div className="min-w-0 space-y-0.5">
          <p className="truncate text-sm font-medium text-foreground">
            {contactName(value)}
          </p>
          <p className="truncate text-xs text-muted-foreground">
            {value.phone || value.email || value.company || " - "}
          </p>
        </div>
        {!disabled && (
          <button
            type="button"
            onClick={() => onChange(null)}
            className="shrink-0 rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-label="Clear contact"
          >
            <X className="size-4" />
          </button>
        )}
      </div>
    );
  }

  return (
    <div ref={containerRef} className="relative">
      <div ref={triggerRef} className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
        <input
          value={query}
          disabled={disabled}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => results.length > 0 && setOpen(true)}
          placeholder="Search a contact by name, phone, email…"
          aria-label="Search contacts"
          className="h-11 w-full rounded-xl border border-input bg-transparent pl-9 pr-3 text-sm outline-none transition-colors focus-visible:border-ring disabled:opacity-50"
        />
      </div>
      {open && (
        <FloatingPortal>
        <div
          ref={setFloating}
          style={style}
          className="z-[60] overflow-hidden rounded-xl border border-border bg-popover text-popover-foreground shadow-lg"
        >
          {searching && results.length === 0 && !searchFailed ? (
            <p className="px-3 py-3 text-sm text-muted-foreground">Searching…</p>
          ) : searchFailed ? (
            <p className="flex items-center justify-between gap-2 px-3 py-3 text-sm text-destructive">
              Contact search failed.
              <button
                type="button"
                onClick={() => setAttempt((a) => a + 1)}
                className="font-semibold underline"
              >
                Retry
              </button>
            </p>
          ) : results.length === 0 ? (
            <p className="px-3 py-3 text-sm text-muted-foreground">
              No contacts found
            </p>
          ) : (
            <ul className="max-h-72 overflow-y-auto p-1">
              {results.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    onClick={() => {
                      onChange(c);
                      setOpen(false);
                      setQuery("");
                    }}
                    className="flex w-full flex-col gap-0.5 rounded-lg px-3 py-2.5 text-left text-sm transition-colors hover:bg-muted"
                  >
                    <span className="min-w-0 flex-1 truncate font-medium text-foreground">
                      {contactName(c)}
                    </span>
                    {(c.company || c.phone || c.email) && (
                      <span className="truncate text-xs text-muted-foreground">
                        {[c.company, c.phone || c.email].filter(Boolean).join(" · ")}
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        </FloatingPortal>
      )}
    </div>
  );
}
