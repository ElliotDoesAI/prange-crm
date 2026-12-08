"use client";

import { useEffect, useState } from "react";

import { Input } from "@/components/ui/input";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";

export const SOURCE_NONE = "__none__";
export const SOURCE_OTHER = "__other__";
export const SOURCE_OPTIONS: { value: string; label: string }[] = [
  { value: "manual", label: "Manual entry" },
  { value: "referral", label: "Referral" },
  { value: "funnel", label: "Website funnel" },
  { value: "webchat", label: "Webchat" },
  { value: "form", label: "Form submission" },

  { value: "meta", label: "Meta ads" },
  { value: "google", label: "Google ads" },
  { value: "import", label: "Imported" },
];

export function SourceField({
  value,
  resetKey,
  onCommit,
  disabled,
}: {
  value: string;
  resetKey: string;
  onCommit: (v: string) => void;
  disabled?: boolean;
}) {
  const isKnown = (v: string) => v !== "" && SOURCE_OPTIONS.some((o) => o.value === v);
  const [sel, setSel] = useState<string>(
    value === "" ? SOURCE_NONE : isKnown(value) ? value : SOURCE_OTHER
  );
  const [other, setOther] = useState<string>(!isKnown(value) && value !== "" ? value : "");

  useEffect(() => {
    setSel(value === "" ? SOURCE_NONE : isKnown(value) ? value : SOURCE_OTHER);
    setOther(!isKnown(value) && value !== "" ? value : "");

  }, [resetKey]);

  return (
    <div className="space-y-2">
      <Select
        value={sel}
        onValueChange={(v) => {
          setSel(v);
          if (v === SOURCE_OTHER) return;
          onCommit(v === SOURCE_NONE ? "" : v);
        }}
      >
        <SelectTrigger aria-label="Source" disabled={disabled} className="h-11 bg-card">
          <SelectValue placeholder="Select source" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={SOURCE_NONE}>No source</SelectItem>
          {SOURCE_OPTIONS.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
          <SelectItem value={SOURCE_OTHER}>Other…</SelectItem>
        </SelectContent>
      </Select>
      {sel === SOURCE_OTHER && (
        <Input
          value={other}
          onChange={(e) => setOther(e.target.value)}
          onBlur={() => {
            const t = other.trim();
            if (t) onCommit(t);
          }}
          placeholder="Type a source…"
          disabled={disabled}
          className="h-11 bg-card"
        />
      )}
    </div>
  );
}
