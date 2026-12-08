"use client";

import { X } from "lucide-react";

import { useEffect, useRef, useState } from "react";

import { apiFetch } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { Button } from "@/components/ui/button";
import { FloatingPortal, useFloating } from "@/components/ui/floating";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { errorMessage } from "@/components/pipeline/opportunity-card";
import { SourceField } from "@/components/pipeline/source-field";
import type {
  ContactSearchResult,
  PipelineSummary,
} from "@/components/pipeline/board-utils";

export function NewDealForm({
  pipeline,
  onCreated,
  onCancel,
}: {
  pipeline: PipelineSummary;
  onCreated: () => void;
  onCancel: () => void;
}) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<ContactSearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [selectedContact, setSelectedContact] = useState<ContactSearchResult | null>(null);

  const [value, setValue] = useState("");

  const [dealSource, setDealSource] = useState("");
  const [stageId, setStageId] = useState<string>(pipeline.stages[0]?.id ?? "");
  const [submitting, setSubmitting] = useState(false);

  const searchWrapRef = useRef<HTMLDivElement | null>(null);
  const resultsOpen = searching || results.length > 0;
  const { setFloating, style } = useFloating({ open: resultsOpen, triggerRef: searchWrapRef, matchWidth: true });

  useEffect(() => {
    if (selectedContact) return;
    const q = query.trim();
    if (q.length < 2) {
      setResults([]);
      return;
    }
    let cancelled = false;
    const t = setTimeout(async () => {
      setSearching(true);
      try {
        const data = await apiFetch<{ contacts: ContactSearchResult[] }>(
          `/api/v1/contacts?limit=8&q=${encodeURIComponent(q)}`
        );
        if (!cancelled) setResults(data.contacts ?? []);
      } catch (err) {
        if (!cancelled) toast.error(errorMessage(err));
      } finally {
        if (!cancelled) setSearching(false);
      }
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [query, selectedContact]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedContact || !stageId) return;
    setSubmitting(true);
    try {
      const parsedValue = value.trim() === "" ? null : Number(value);

      const autoTitle =
        selectedContact.company?.trim() ||
        selectedContact.full_name?.trim() ||
        "New opportunity";
      await apiFetch("/api/v1/opportunities", {
        method: "POST",
        body: JSON.stringify({
          contact_id: selectedContact.id,
          pipeline_id: pipeline.id,
          stage_id: stageId,
          title: autoTitle,
          value: Number.isNaN(parsedValue as number) ? null : parsedValue,
        }),
      });

      if (dealSource) {
        try {
          await apiFetch(`/api/v1/contacts/${selectedContact.id}`, {
            method: "PATCH",
            body: JSON.stringify({ source: dealSource }),
          });
        } catch (err) {
          toast.error(`Opportunity created, but source save failed - ${errorMessage(err)}`);
        }
      }
      toast.success("Opportunity created");
      onCreated();
    } catch (err) {
      toast.error(`Create failed - ${errorMessage(err)}`);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      <section className="space-y-2">
        <h3 className="text-sm font-semibold text-foreground">Contact</h3>
        {selectedContact ? (
          <div className="flex min-h-11 items-center justify-between rounded-xl border border-input bg-card px-3 py-2 text-sm">
            <span className="text-foreground">
              {selectedContact.full_name ?? "Unnamed contact"}
              {selectedContact.company && (
                <span className="text-muted-foreground"> · {selectedContact.company}</span>
              )}
            </span>
            <button
              type="button"
              onClick={() => {
                setSelectedContact(null);
                setQuery("");
                setResults([]);
                setDealSource("");
              }}
              className="text-muted-foreground hover:text-foreground"
              aria-label="Clear contact"
            >
              <X className="size-3.5" />
            </button>
          </div>
        ) : (
          <div ref={searchWrapRef} className="relative">
            <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search contacts…" aria-label="Search contacts" className="h-11 bg-card" />
            {resultsOpen && (
              <FloatingPortal>
              <div ref={setFloating} style={style} className="z-[60] max-h-56 overflow-y-auto rounded-lg border border-border bg-popover shadow-md">
                {searching && <p className="px-3 py-2 text-xs text-muted-foreground">Searching…</p>}
                {!searching &&
                  results.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => {
                        setSelectedContact(c);
                        setResults([]);
                      }}
                      className="block w-full px-3 py-2 text-left text-sm hover:bg-muted"
                    >
                      <span className="font-medium text-foreground">{c.full_name ?? "Unnamed contact"}</span>
                      {c.company && <span className="text-muted-foreground"> · {c.company}</span>}
                    </button>
                  ))}
              </div>
              </FloatingPortal>
            )}
          </div>
        )}
      </section>

      <section className="space-y-3 border-t border-border pt-4">
        <h3 className="text-sm font-semibold text-foreground">Deal details</h3>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="deal-stage">Stage</Label>
            <Select value={stageId} onValueChange={setStageId}>
              <SelectTrigger id="deal-stage" className="h-11 bg-card">
                <SelectValue placeholder="Select stage" />
              </SelectTrigger>
              <SelectContent>
                {pipeline.stages.map((s) => (
                  <SelectItem key={s.id} value={s.id}>
                    {s.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="deal-value">Value ($)</Label>
            <Input
              id="deal-value"
              type="number"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder="0"
              min={0}
              className="h-11 bg-card"
            />
          </div>
        </div>
      </section>

      <section className="space-y-2 border-t border-border pt-4">
        <h3 className="text-sm font-semibold text-foreground">Source</h3>
        <p className="text-sm text-muted-foreground">Leaves the contact&apos;s existing source untouched unless you pick one.</p>
        <SourceField
          value={dealSource}
          resetKey={selectedContact?.id ?? "none"}
          onCommit={setDealSource}
        />
      </section>

      <DialogFooter>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" disabled={submitting || !selectedContact || !stageId}>
          {submitting ? "Creating…" : "Create"}
        </Button>
      </DialogFooter>
    </form>
  );
}
