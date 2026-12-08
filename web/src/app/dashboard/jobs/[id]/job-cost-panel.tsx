"use client";

import { useCallback, useRef, useState, type ReactNode } from "react";
import { Calculator, Plus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import { ContentState } from "@/components/ui/content-state";
import { toast } from "@/components/ui/sonner";
import { usePageData } from "@/lib/use-page-data";
import { useEffect } from "react";
import { useSalesCacheScope, useSalesTransport, createSubmitGuard } from "@/lib/sales-state";
import {
  dollarsToCents,
  formatCents,
  humanizeStatus,
  leanApi,
  leanApiMessage,
  type JobCostSummary,
  type JobLaborEntry,
  type JobMargin,
  type JobMaterialEntry,
  type JobPurchaseOrder,
  type PillTone,
  type PurchaseOrderStatus,
} from "@/lib/lean-fsm";

const PO_TONE: Record<PurchaseOrderStatus, PillTone> = {
  ordered: "primary",
  received: "success",
  void: "danger",
};

type CostRow = { id: string; supersedes_id: string | null };

function supersededIds(rows: CostRow[]): Set<string> {
  const ids = new Set<string>();
  for (const row of rows) {
    if (row.supersedes_id) ids.add(row.supersedes_id);
  }
  return ids;
}

function chainRows<T extends CostRow>(rows: T[]): T[] {
  const byId = new Map(rows.map((row) => [row.id, row]));
  const successor = new Map<string, T>();
  for (const row of rows) {
    if (row.supersedes_id) successor.set(row.supersedes_id, row);
  }
  const seen = new Set<string>();
  const out: T[] = [];
  const roots = rows.filter((row) => !row.supersedes_id || !byId.has(row.supersedes_id));
  for (const root of roots) {
    let current: T | undefined = root;
    while (current && !seen.has(current.id)) {
      out.push(current);
      seen.add(current.id);
      current = successor.get(current.id);
    }
  }
  for (const row of rows) {
    if (!seen.has(row.id)) out.push(row);
  }
  return out;
}

function rowClass(id: string, struck: Set<string>): string {
  return struck.has(id) ? "line-through text-muted-foreground" : "text-foreground";
}

interface JobCostPanelProps {
  jobId: string;
  canEdit: boolean;
}

export function JobCostPanel({ jobId, canEdit }: JobCostPanelProps) {

  const refetchRef = useRef<(() => void) | null>(null);
  const salesScope = useSalesCacheScope();

  const transport = useSalesTransport(`costs:${jobId}`);
  const { lifetime } = transport;
  const generation = lifetime.current();

  const state = usePageData<{ costs: JobCostSummary; margin: JobMargin }>({
    cacheKey: "app/dashboard/jobs/[id]/job-cost-panel.tsx#1",
    deps: [jobId, salesScope],
    refetchRef,
    fetcher: async (signal) => {
      const myGen = generation;
      const [costs, margin] = await Promise.all([
        transport.read<JobCostSummary>(`/api/v1/jobs/${jobId}/costs`),
        transport.read<JobMargin>(`/api/v1/jobs/${jobId}/margin`),
      ]);

      if (signal.aborted || !lifetime.isCurrent(myGen)) {
        throw new DOMException("Sales target changed", "AbortError");
      }
      return { costs, margin };
    },
  });

  return (
    <section aria-label="Job costs" className="border-t border-border pt-6">
      <div className="space-y-0.5 pb-4">
        <h3 className="text-[15px] font-semibold text-foreground">Job costs</h3>
        <p className="text-xs text-muted-foreground">
          Labor, materials and purchase orders. A correction keeps the original in history and links the replacement to it.
        </p>
      </div>
      <div className="border-t border-border pt-4">
        <ContentState
          state={state}
          variant="table"
          empty={{
            icon: <Calculator className="size-5" />,
            title: "No costs yet",
            description: "Add labor, materials, or a purchase order.",
          }}
        >
          {(data) => <CostBody jobId={jobId} data={data} canEdit={canEdit} onChanged={() => refetchRef.current?.()} />}
        </ContentState>
      </div>
    </section>
  );
}

function CostBody({
  jobId,
  data,
  canEdit,
  onChanged,
}: {
  jobId: string;
  data: { costs: JobCostSummary; margin: JobMargin };
  canEdit: boolean;
  onChanged: () => void;
}) {
  const labor = chainRows(data.costs.labor ?? []);
  const materials = chainRows(data.costs.materials ?? []);
  const pos = chainRows(data.costs.purchase_orders ?? []);
  const struckLabor = supersededIds(labor);
  const struckMaterials = supersededIds(materials);
  const struckPos = supersededIds(pos);

  const [busy, setBusy] = useState(false);
  const [minutes, setMinutes] = useState("");
  const [rate, setRate] = useState("");
  const [laborSupersedes, setLaborSupersedes] = useState<string | null>(null);
  const [description, setDescription] = useState("");
  const [qty, setQty] = useState("1");
  const [unitCost, setUnitCost] = useState("");
  const [materialSupersedes, setMaterialSupersedes] = useState<string | null>(null);
  const [vendor, setVendor] = useState("");
  const [poAmount, setPoAmount] = useState("");

  const transport = useSalesTransport(`costs:${jobId}:write`);
  const { lifetime } = transport;

  const guardRef = useRef(createSubmitGuard());

  const run = async (fn: () => Promise<unknown>, ok: string): Promise<boolean> => {
    if (!canEdit) return false;
    if (!guardRef.current.tryBegin()) return false;
    if (!lifetime.isCurrent(lifetime.current())) {
      guardRef.current.end();
      return false;
    }
    const myGen = lifetime.current();
    setBusy(true);
    try {
      await fn();
      if (!lifetime.isCurrent(myGen)) return false;
      toast.success(ok);
      onChanged();
      return true;
    } catch (err) {
      if (!lifetime.isCurrent(myGen)) return false;
      toast.error(leanApiMessage(err));
      return false;
    } finally {
      guardRef.current.end();
      if (lifetime.isCurrent(myGen)) setBusy(false);
    }
  };

  const addLabor = async () => {
    if (!canEdit) return;

    const snapMinutes = minutes;
    const snapRate = rate;
    const snapSupersedes = laborSupersedes;
    const ok = await run(
      () =>
        transport.request<JobLaborEntry>(`/api/v1/jobs/${jobId}/costs/labor`, {
          method: "POST",
          body: JSON.stringify({
            minutes: parseInt(minutes, 10) || 0,
            rate_cents: dollarsToCents(rate),
            supersedes_id: laborSupersedes,
          }),
        }),
      laborSupersedes ? "Labor corrected" : "Labor added",
    );
    if (!ok) return;
    if (!lifetime.isCurrent(lifetime.current())) return;
    if (minutes === snapMinutes && rate === snapRate && laborSupersedes === snapSupersedes) {
      setMinutes("");
      setRate("");
      setLaborSupersedes(null);
    }
  };

  const addMaterial = async () => {
    if (!canEdit) return;
    const snapDescription = description;
    const snapQty = qty;
    const snapUnitCost = unitCost;
    const snapSupersedes = materialSupersedes;
    const ok = await run(
      () =>
        transport.request<JobMaterialEntry>(`/api/v1/jobs/${jobId}/costs/materials`, {
          method: "POST",
          body: JSON.stringify({
            description: description.trim(),
            qty: parseInt(qty, 10) || 0,
            unit_cost_cents: dollarsToCents(unitCost),
            supersedes_id: materialSupersedes,
          }),
        }),
      materialSupersedes ? "Material corrected" : "Material added",
    );
    if (!ok) return;
    if (!lifetime.isCurrent(lifetime.current())) return;
    if (description === snapDescription && qty === snapQty && unitCost === snapUnitCost && materialSupersedes === snapSupersedes) {
      setDescription("");
      setQty("1");
      setUnitCost("");
      setMaterialSupersedes(null);
    }
  };

  const addPo = async () => {
    if (!canEdit) return;
    const snapVendor = vendor;
    const snapPoAmount = poAmount;
    const ok = await run(
      () =>
        transport.request<JobPurchaseOrder>(`/api/v1/jobs/${jobId}/costs/purchase-orders`, {
          method: "POST",
          body: JSON.stringify({
            vendor: vendor.trim(),
            amount_cents: dollarsToCents(poAmount),
          }),
        }),
      "Purchase order added",
    );
    if (!ok) return;
    if (!lifetime.isCurrent(lifetime.current())) return;
    if (vendor === snapVendor && poAmount === snapPoAmount) {
      setVendor("");
      setPoAmount("");
    }
  };

  const margin = data.margin;
  const marginLabel =
    margin.margin_bp == null
      ? "n/a"
      : `${(margin.margin_bp / 100).toFixed(1)}%`;

  return (
    <div className="space-y-6 px-5 py-5 sm:px-6">
      <section className="space-y-2">
        <p className="text-[13px] font-semibold text-foreground">
          Summary
        </p>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Metric label="Revenue" value={formatCents(margin.revenue_cents)} />
          <Metric label="Cost" value={formatCents(margin.cost_cents ?? data.costs.cost_cents)} />
          <Metric label="Margin" value={formatCents(margin.margin_cents)} />
          <Metric label="Margin %" value={marginLabel} />
        </div>
      </section>

      <Section title="Labor" description="Time spent on this job. Each row shows minutes, rate and total.">
        {labor.length === 0 ? (
          <p className="text-xs text-muted-foreground">No labor entries.</p>
        ) : (
          <ul className="divide-y divide-border">
            {labor.map((row: JobLaborEntry) => (
              <li key={row.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 py-3">
                <div className={rowClass(row.id, struckLabor)}>
                  <p className="text-sm tabular-nums">
                    {row.minutes} min @ {formatCents(row.rate_cents)}/hr
                  </p>
                  <p className="text-xs text-muted-foreground">{formatCents(row.total_cents)}</p>
                </div>
                {canEdit && !struckLabor.has(row.id) && (
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={busy}
                    onClick={() => {
                      setMinutes(String(row.minutes));
                      setRate((row.rate_cents / 100).toFixed(2));
                      setLaborSupersedes(row.id);
                    }}
                  >
                    Correct
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        {canEdit && (
        <>
        {laborSupersedes && (
          <p className="rounded-lg border border-border px-3 py-2 text-xs text-muted-foreground">
            Correcting the selected labor entry. Saving keeps the original in history.
          </p>
        )}
        <form
          className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault();
            void addLabor();
          }}
        >
          <div className="space-y-1">
            <Label htmlFor="cost-minutes">Minutes</Label>
            <Input
              id="cost-minutes"
              type="number"
              min={0}
              value={minutes}
              onChange={(e) => setMinutes(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="cost-rate">Hourly rate</Label>
            <Input
              id="cost-rate"
              type="number"
              min={0}
              step="0.01"
              value={rate}
              onChange={(e) => setRate(e.target.value)}
            />
          </div>
          <div className="flex items-end sm:col-span-2">
            <Button type="submit" disabled={busy || !minutes || !rate}>
              <Plus className="size-4" />
              {laborSupersedes ? "Save correction" : "Add labor"}
            </Button>
          </div>
        </form>
        </>
        )}
      </Section>

      <Section title="Materials" description="Parts and supplies used on this job.">
        {materials.length === 0 ? (
          <p className="text-xs text-muted-foreground">No material entries.</p>
        ) : (
          <ul className="divide-y divide-border">
            {materials.map((row: JobMaterialEntry) => (
              <li key={row.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 py-3">
                <div className={rowClass(row.id, struckMaterials)}>
                  <p className="text-sm">
                    {row.description} × {row.qty}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {formatCents(row.unit_cost_cents)} each · {formatCents(row.total_cents)}
                  </p>
                </div>
                {canEdit && !struckMaterials.has(row.id) && (
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={busy}
                    onClick={() => {
                      setDescription(row.description);
                      setQty(String(row.qty));
                      setUnitCost((row.unit_cost_cents / 100).toFixed(2));
                      setMaterialSupersedes(row.id);
                    }}
                  >
                    Correct
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        {canEdit && (
        <>
        {materialSupersedes && (
          <p className="rounded-lg border border-border px-3 py-2 text-xs text-muted-foreground">
            Correcting the selected material entry. Saving keeps the original in history.
          </p>
        )}
        <form
          className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault();
            void addMaterial();
          }}
        >
          <div className="space-y-1 sm:col-span-2">
            <Label htmlFor="cost-desc">Description</Label>
            <Input
              id="cost-desc"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="cost-qty">Qty</Label>
            <Input
              id="cost-qty"
              type="number"
              min={0}
              value={qty}
              onChange={(e) => setQty(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="cost-unit">Unit cost</Label>
            <Input
              id="cost-unit"
              type="number"
              min={0}
              step="0.01"
              value={unitCost}
              onChange={(e) => setUnitCost(e.target.value)}
            />
          </div>
          <div className="flex items-end sm:col-span-4">
            <Button type="submit" disabled={busy || !description.trim()}>
              <Plus className="size-4" />
              {materialSupersedes ? "Save correction" : "Add material"}
            </Button>
          </div>
        </form>
        </>
        )}
      </Section>

      <Section title="Purchase orders" description="Outside orders placed for this job. Receiving and voiding act on the current entry.">
        {pos.length === 0 ? (
          <p className="text-xs text-muted-foreground">No purchase orders.</p>
        ) : (
          <ul className="divide-y divide-border">
            {pos.map((row: JobPurchaseOrder) => (
              <li key={row.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 py-3">
                <div className={rowClass(row.id, struckPos)}>
                  <p className="text-sm">
                    {row.vendor} · {formatCents(row.amount_cents)}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <PillBadge tone={PO_TONE[row.status] ?? "neutral"} size="sm">
                    {humanizeStatus(row.status)}
                  </PillBadge>

                  {canEdit && !struckPos.has(row.id) && row.status === "ordered" && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busy}
                      onClick={() =>
                        void run(
                          () =>
                            transport.request<JobPurchaseOrder>(
                              `/api/v1/jobs/${jobId}/costs/purchase-orders/${row.id}/receive`,
                              { method: "POST" },
                            ),
                          "Purchase order received",
                        )
                      }
                    >
                      Receive
                    </Button>
                  )}
                  {canEdit &&
                    !struckPos.has(row.id) &&
                    (row.status === "ordered" || row.status === "received") && (
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={busy}
                        onClick={() =>
                          void run(
                            () =>
                            transport.request<JobPurchaseOrder>(
                              `/api/v1/jobs/${jobId}/costs/purchase-orders/${row.id}/void`,
                              { method: "POST" },
                            ),
                            "Purchase order voided",
                          )
                        }
                      >
                        Void
                      </Button>
                    )}
                </div>
              </li>
            ))}
          </ul>
        )}
        {canEdit && (
        <form
          className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3"
          onSubmit={(e) => {
            e.preventDefault();
            void addPo();
          }}
        >
          <div className="space-y-1 sm:col-span-2">
            <Label htmlFor="cost-vendor">Vendor</Label>
            <Input
              id="cost-vendor"
              value={vendor}
              onChange={(e) => setVendor(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="cost-po-amount">Amount</Label>
            <Input
              id="cost-po-amount"
              type="number"
              min={0}
              step="0.01"
              value={poAmount}
              onChange={(e) => setPoAmount(e.target.value)}
            />
          </div>
          <div className="flex items-end sm:col-span-3">
            <Button type="submit" disabled={busy || !vendor.trim()}>
              <Plus className="size-4" /> Add purchase order
            </Button>
          </div>
        </form>
        )}
      </Section>
    </div>
  );
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="border-t border-border pt-5">
      <div className="mb-2 space-y-0.5">
        <h3 className="text-[13px] font-semibold text-foreground">
          {title}
        </h3>
        {description && <p className="text-xs text-muted-foreground">{description}</p>}
      </div>
      {children}
    </section>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-border px-4 py-3">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-0.5 text-lg font-bold tabular-nums text-foreground">{value}</p>
    </div>
  );
}
