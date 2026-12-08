"use client";
import * as React from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatCurrency } from "@/lib/format";
import type { CheckoutOffer } from "@/lib/checkout-links";
function dollars(cents: number): string {
  return formatCurrency(cents / 100);
}
export function DownPaymentField({
  offer,
  value,
  onChange,
  testId = "down-payment",
}: {
  offer: CheckoutOffer | null | undefined;
  value: string;
  onChange: (dollarsRaw: string) => void;
  testId?: string;
}) {
  const fieldId = React.useId();
  return (
    <div className="space-y-1.5">
      <Label htmlFor={fieldId}>Down payment ($)</Label>
      <Input
        id={fieldId}
        type="number"
        min="1"
        placeholder="e.g. 500"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        data-testid={testId}
      />
      <p className="text-xs text-muted-foreground">
        Balance (
        {dollars(
          (offer?.monthly_cents ?? 0) - Math.round(Number(value || 0) * 100),
        )}
        ) is scheduled 30 days out.
      </p>
    </div>
  );
}
