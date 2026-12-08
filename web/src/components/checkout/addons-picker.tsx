"use client";
import * as React from "react";
import { Switch } from "@/components/ui/switch";
import { formatCurrency } from "@/lib/format";
import {
  onetimePriceCents,
  type BillingMode,
  type CheckoutAddon,
  type CheckoutOneTimeAddon,
} from "@/lib/checkout-links";
function dollars(cents: number | null | undefined): string {
  return formatCurrency((cents ?? 0) / 100);
}
export function AddonsPicker({
  addons,
  onetimeAddons,
  mode,
  selectedAddons,
  onSelectedAddonsChange,
  selectedOnetime,
  onSelectedOnetimeChange,
}: {
  addons: CheckoutAddon[];
  onetimeAddons: CheckoutOneTimeAddon[];
  mode: BillingMode;
  selectedAddons: string[];
  onSelectedAddonsChange: (keys: string[]) => void;
  selectedOnetime: string[];
  onSelectedOnetimeChange: (keys: string[]) => void;
}) {
  const availableAddons = React.useMemo(
    () => addons.filter((a) => a.allowed_modes.includes(mode)),
    [addons, mode],
  );
  React.useEffect(() => {
    if (selectedAddons.some((k) => !availableAddons.some((a) => a.key === k))) {
      onSelectedAddonsChange(
        selectedAddons.filter((k) => availableAddons.some((a) => a.key === k)),
      );
    }
  }, [availableAddons]);
  function toggleAddon(key: string) {
    onSelectedAddonsChange(
      selectedAddons.includes(key)
        ? selectedAddons.filter((k) => k !== key)
        : [...selectedAddons, key],
    );
  }
  function toggleOnetime(key: string) {
    onSelectedOnetimeChange(
      selectedOnetime.includes(key)
        ? selectedOnetime.filter((k) => k !== key)
        : [...selectedOnetime, key],
    );
  }
  if (availableAddons.length === 0 && onetimeAddons.length === 0) return null;
  return (
    <>
      {availableAddons.length > 0 && (
        <div className="space-y-3 border-t border-border pt-4">
          <div className="space-y-0.5">
            <p className="text-[13px] font-semibold text-foreground">Add-ons</p>
            <p className="text-xs text-muted-foreground">
              Monthly services added to this checkout.
            </p>
          </div>
          {availableAddons.map((a) => (
            <div
              key={a.key}
              className="flex items-center justify-between gap-4 py-0.5"
              data-testid={`picker-addon-${a.key}`}
            >
              <div className="min-w-0">
                <p className="text-sm font-medium text-foreground">
                  {a.name} - {dollars(a.monthly_cents)}/mo
                </p>
                <p className="break-words text-xs leading-relaxed text-muted-foreground">
                  {a.summary}
                </p>
              </div>
              <Switch
                aria-label={a.name}
                checked={selectedAddons.includes(a.key)}
                onCheckedChange={() => toggleAddon(a.key)}
              />
            </div>
          ))}
        </div>
      )}

      {onetimeAddons.length > 0 && (
        <div className="space-y-3 border-t border-border pt-4">
          <div className="space-y-0.5">
            <p className="text-[13px] font-semibold text-foreground">
              Add-ons (one-time)
            </p>
            <p className="text-xs text-muted-foreground">
              One-time extras, priced for this payment plan.
            </p>
          </div>
          {onetimeAddons.map((a) => {
            const on = selectedOnetime.includes(a.key);
            const prepay = a.prepay_modes.includes(mode);
            return (
              <div
                key={a.key}
                className="space-y-1.5"
                data-testid={`picker-onetime-${a.key}`}
              >
                <div className="flex items-center justify-between gap-4">
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-foreground">
                      {a.name} - {dollars(onetimePriceCents(a, mode))} one-time
                      {prepay ? " · Prepay price" : ""}
                    </p>
                    <p className="break-words text-xs leading-relaxed text-muted-foreground">
                      {a.summary}
                    </p>
                  </div>
                  <Switch
                    aria-label={a.name}
                    checked={on}
                    onCheckedChange={() => toggleOnetime(a.key)}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}
