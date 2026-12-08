"use client";
import * as React from "react";
import { formatCurrency } from "@/lib/format";
import type { BillingMode } from "@/lib/checkout-links";
function dollars(cents: number | null | undefined): string {
  return formatCurrency((cents ?? 0) / 100);
}
export function DueNowLine({
  dueNowCents,
  mode,
  baseCents,
  addonCents,
  addonCount,
  onetimeCents,
  onetimeCount,
}: {
  dueNowCents: number;
  mode: BillingMode;
  baseCents: number;
  addonCents: number;
  addonCount: number;
  onetimeCents: number;
  onetimeCount: number;
}) {
  return (
    <div
      className="rounded-xl border border-primary/20 bg-primary/5 p-4 text-sm"
      data-testid="due-now-line"
    >
      <span className="font-semibold text-foreground">
        Due now: {dollars(dueNowCents)}
      </span>
      {onetimeCount > 0 && (
        <span className="text-muted-foreground">
          {" "}
          - incl. {dollars(onetimeCents)} one-time add-on
          {onetimeCount > 1 ? "s" : ""}.
        </span>
      )}

      {addonCount > 0 && mode === "monthly" && (
        <span className="text-muted-foreground">
          {" "}
          - {dollars(baseCents)} core + {dollars(addonCents)} add-on, billed
          monthly.
        </span>
      )}
    </div>
  );
}
