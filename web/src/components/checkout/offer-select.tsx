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
import { formatCurrency } from "@/lib/format";
import type { CheckoutOffer } from "@/lib/checkout-links";
export function OfferSelect({
  offers,
  value,
  onChange,
  label = "Offer",
  placeholder = "Pick an offer",
  testId = "offer-select",
}: {
  offers: CheckoutOffer[];
  value: string;
  onChange: (offerId: string) => void;
  label?: string;
  placeholder?: string;
  testId?: string;
}) {
  const fieldId = React.useId();
  return (
    <div className="space-y-1.5">
      <Label htmlFor={fieldId}>{label}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger data-testid={testId} id={fieldId}>
          <SelectValue placeholder={placeholder} />
        </SelectTrigger>
        <SelectContent>
          {offers.map((o) => (
            <SelectItem key={o.id} value={o.id}>
              {`${o.name} - ${formatCurrency(o.monthly_cents / 100)}/mo`}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
