"use client";
import * as React from "react";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  BILLING_MODE_LABELS,
  type BillingMode,
  type CheckoutOffer,
} from "@/lib/checkout-links";
export function BillingModeSelect({
  offer,
  value,
  onChange,
  label = "Billing mode",
  testId = "billing-mode-select",
}: {
  offer: CheckoutOffer | null | undefined;
  value: BillingMode;
  onChange: (mode: BillingMode) => void;
  label?: string;
  testId?: string;
}) {
  const modes = offer?.billing_modes ?? [];
  React.useEffect(() => {
    if (offer && !offer.billing_modes.includes(value)) {
      onChange(offer.billing_modes[0] ?? "monthly");
    }
  }, [offer?.id]);
  const fieldId = React.useId();
  return (
    <div className="space-y-1.5">
      <Label htmlFor={fieldId}>{label}</Label>
      <Select value={value} onValueChange={(v) => onChange(v as BillingMode)}>
        <SelectTrigger data-testid={testId} id={fieldId}>
          <SelectValue placeholder="Pick a mode" />
        </SelectTrigger>
        <SelectContent>
          {modes.map((m) => (
            <SelectItem key={m} value={m}>
              {BILLING_MODE_LABELS[m] ?? m}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
