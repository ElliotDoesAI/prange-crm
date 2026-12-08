"use client";

import * as React from "react";
import { ChevronDown, MapPin, Pencil, Plus, Ruler } from "lucide-react";

import { cn } from "@/lib/utils";
import { useMe } from "@/lib/use-me";
import { salesCanEdit, salesCanView } from "@/lib/sales-state";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import {
  listProperties,
  propertiesCacheKey,
  propertyAddress,
  type Property,
} from "@/lib/properties";
import { PropertyForm } from "./property-form";
import { MeasureDialog } from "./measure-dialog";
import { PropertyQuotePanel } from "./property-quote-panel";

export function PropertySection({ contactId }: { contactId: string }) {
  const { me, loading: meLoading } = useMe();
  const [expanded, setExpanded] = React.useState(true);
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const [formOpen, setFormOpen] = React.useState(false);
  const [editing, setEditing] = React.useState<Property | null>(null);
  const [measureOpen, setMeasureOpen] = React.useState(false);
  const [measuring, setMeasuring] = React.useState<Property | null>(null);

  const state = usePageData<{ items: Property[] }>({
    cacheKey: propertiesCacheKey(contactId),
    deps: [contactId],
    fetcher: async (signal) => ({
      items: await listProperties(contactId, signal),
    }),
  });

  const properties = state.status === "success" ? state.data.items : [];
  const selected =
    properties.find((p) => p.id === selectedId) ??
    properties[0] ??
    null;

  function openCreate() {
    setEditing(null);
    setFormOpen(true);
  }

  function openEdit(p: Property) {
    setEditing(p);
    setFormOpen(true);
  }

  function openMeasure(p: Property) {
    setMeasuring(p);
    setMeasureOpen(true);
  }

  function handleSaved(p: Property) {
    setSelectedId(p.id);
    if (state.status === "success" || state.status === "empty") {
      state.retry();
    }
  }

  if (meLoading) {
    return (
      <section aria-label="Properties and sites" className="px-4 py-3">
        <div className="h-11 animate-pulse rounded-lg bg-muted" />
      </section>
    );
  }

  if (!salesCanView(me)) {
    return (
      <section aria-label="Properties and sites" className="px-4 py-3">
        <p className="text-xs text-muted-foreground">
          Sites are restricted for your role.
        </p>
      </section>
    );
  }

  const canEdit = salesCanEdit(me);
  const count = state.status === "success" ? state.data.items.length : 0;

  return (
    <section aria-label="Properties and sites" className="px-4 py-3">
      <div className="flex min-h-11 items-center gap-2">
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
          className="flex min-h-11 flex-1 items-center gap-2 rounded-lg text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ChevronDown
            className={cn(
              "size-4 shrink-0 text-muted-foreground transition-transform",
              !expanded && "-rotate-90"
            )}
          />
          <span className="flex items-center gap-1.5 text-sm font-semibold text-foreground">
            <MapPin className="size-4 text-muted-foreground" />
            Properties / Sites
            {state.status === "success" && count > 0 && (
              <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground">
                {count}
              </span>
            )}
          </span>
        </button>
        {canEdit && (
          <button
            type="button"
            onClick={openCreate}
            className="flex min-h-11 items-center gap-1.5 rounded-lg border border-input px-3 text-sm text-foreground hover:bg-muted"
          >
            <Plus className="size-4" /> Add site
          </button>
        )}
      </div>

      {!expanded ? null : (
        <div className="mt-1">
          <ContentState
            state={state}
            variant="plain"
            skeletonRows={2}
            empty={{
              title: "No sites yet",
              description:
                "Add the service address to measure the lawn and price a draft quote.",
              action: canEdit ? (
                <button
                  type="button"
                  onClick={openCreate}
                  className="flex min-h-11 items-center gap-1.5 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90"
                >
                  <Plus className="size-4" /> Add site
                </button>
              ) : undefined,
            }}
          >
            {(data) => (
              <div className="space-y-2">
                <ul className="space-y-2">
                  {data.items.map((p) => {
                    const active = selected?.id === p.id;
                    return (
                      <li key={p.id}>
                        <div
                          className={cn(
                            "rounded-xl border p-3",
                            active
                              ? "border-primary/40 bg-muted/30"
                              : "border-border bg-muted/30"
                          )}
                        >
                          <button
                            type="button"
                            onClick={() =>
                              setSelectedId(active ? null : p.id)
                            }
                            aria-expanded={active}
                            className="flex min-h-11 w-full items-center gap-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          >
                            <span className="min-w-0 flex-1">
                              <span className="block truncate text-sm font-medium text-foreground">
                                {propertyAddress(p)}
                              </span>
                              <span className="block text-xs text-muted-foreground">
                                {p.lot_area_sqft
                                  ? `${p.lot_area_sqft.toLocaleString()} sq ft measured`
                                  : "Not measured yet"}
                              </span>
                            </span>
                            <ChevronDown
                              className={cn(
                                "size-4 shrink-0 text-muted-foreground transition-transform",
                                !active && "-rotate-90"
                              )}
                            />
                          </button>

                          {active && (
                            <div className="mt-2 border-t border-border pt-2">
                              <div className="grid gap-2 sm:grid-cols-2">
                                <div className="rounded-lg border border-border bg-background px-3 py-2">
                                  <p className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
                                    Address
                                  </p>
                                  <p className="mt-0.5 text-sm text-foreground">
                                    {propertyAddress(p)}
                                  </p>
                                </div>
                                <div className="rounded-lg border border-border bg-background px-3 py-2">
                                  <p className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
                                    Lawn
                                  </p>
                                  <p className="mt-0.5 text-sm text-foreground">
                                    {p.measured_areas
                                      ? `${p.measured_areas.sqft.toLocaleString()} sq ft · ${p.measured_areas.acres} ac · ${p.measured_areas.perimeter_ft.toLocaleString()} ft edge`
                                      : "Not measured yet"}
                                  </p>
                                </div>
                              </div>
                              {(p.access_notes || p.notes) && (
                                <div className="mt-2 rounded-lg border border-border bg-background px-3 py-2">
                                  <p className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
                                    Notes
                                  </p>
                                  {p.access_notes && (
                                    <p className="mt-0.5 text-sm text-foreground">
                                      Access: {p.access_notes}
                                    </p>
                                  )}
                                  {p.notes && (
                                    <p className="mt-0.5 text-sm text-foreground">
                                      {p.notes}
                                    </p>
                                  )}
                                </div>
                              )}
                              {canEdit && (
                                <div className="mt-2 flex flex-wrap gap-2">
                                  <button
                                    type="button"
                                    onClick={() => openEdit(p)}
                                    className="flex min-h-11 items-center gap-1.5 rounded-lg border border-input px-3 text-sm text-foreground hover:bg-muted"
                                  >
                                    <Pencil className="size-3.5" /> Edit
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => openMeasure(p)}
                                    className="flex min-h-11 items-center gap-1.5 rounded-lg border border-input px-3 text-sm text-foreground hover:bg-muted"
                                  >
                                    <Ruler className="size-3.5" /> Measure
                                  </button>
                                </div>
                              )}
                              <div className="mt-2 rounded-lg border border-border bg-background px-3 py-2">
                                <PropertyQuotePanel
                                  key={p.id}
                                  property={p}
                                />
                              </div>
                            </div>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
                {!canEdit && (
                  <p className="text-xs text-muted-foreground">
                    Your role can view sites but not change them.
                  </p>
                )}
              </div>
            )}
          </ContentState>
        </div>
      )}

      {formOpen && (
        <PropertyForm
          open={formOpen}
          onClose={() => setFormOpen(false)}
          contactId={contactId}
          initial={editing}
          onSaved={handleSaved}
        />
      )}
      {measureOpen && measuring && (
        <MeasureDialog
          open={measureOpen}
          onClose={() => setMeasureOpen(false)}
          property={measuring}
          onMeasured={(p) => {
            setMeasuring(p);
            handleSaved(p);
          }}
        />
      )}
    </section>
  );
}
