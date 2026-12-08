import * as React from "react";

import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import type { ChannelMessage } from "@/lib/scheduling";

export function RowAction({
  label,
  onClick,
  children,
}: {
  label: string;
  onClick?: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
    >
      {children}
    </button>
  );
}

export const BOOKING_MESSAGE_TOKENS = "{{when}}, {{meet_link}}, {{contact_name}}, {{title}}";

export type TimedUnit = "min" | "hr";
export interface EditReminder extends ChannelMessage {
  value: number;
  unit: TimedUnit;
}
export interface EditNoShow extends ChannelMessage {
  value: number;
  unit: TimedUnit;
}

export function minutesToVU(minutes: number): { value: number; unit: TimedUnit } {
  return minutes >= 60 && minutes % 60 === 0
    ? { value: minutes / 60, unit: "hr" }
    : { value: minutes, unit: "min" };
}
export function vuToMinutes(value: number, unit: TimedUnit): number {
  const n = Number.isFinite(value) && value > 0 ? Math.round(value) : 1;
  return unit === "hr" ? n * 60 : n;
}

export function ChannelToggles({
  sms,
  email,
  onSms,
  onEmail,
  idPrefix,
}: {
  sms: boolean;
  email: boolean;
  onSms: (v: boolean) => void;
  onEmail: (v: boolean) => void;
  idPrefix: string;
}) {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
      <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm text-foreground">
        <Switch checked={sms} onCheckedChange={onSms} data-testid={`${idPrefix}-sms`} />
        SMS
      </label>
      <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm text-foreground">
        <Switch checked={email} onCheckedChange={onEmail} data-testid={`${idPrefix}-email`} />
        Email
      </label>
    </div>
  );
}

export function TimingInput({
  value,
  unit,
  onValue,
  onUnit,
  suffixLabel,
  idPrefix,
}: {
  value: number;
  unit: TimedUnit;
  onValue: (v: number) => void;
  onUnit: (u: TimedUnit) => void;
  suffixLabel: string;
  idPrefix: string;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Input
        type="number"
        min={1}
        value={value}
        onChange={(e) => onValue(parseInt(e.target.value, 10))}
        className="w-20 bg-card"
        aria-label={`Time ${suffixLabel}`}
        data-testid={`${idPrefix}-value`}
      />
      <Select value={unit} onValueChange={(u) => onUnit(u as TimedUnit)}>
        <SelectTrigger className="w-28 bg-card" aria-label={`Time unit ${suffixLabel}`} data-testid={`${idPrefix}-unit`}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="min">minutes</SelectItem>
          <SelectItem value="hr">hours</SelectItem>
        </SelectContent>
      </Select>
      <span className="text-sm text-muted-foreground">{suffixLabel}</span>
    </div>
  );
}

export function MessageTextarea({
  value,
  onChange,
  placeholder,
  testid,
  label,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  testid: string;
  label: string;
}) {
  const id = React.useId();
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="block text-sm font-medium">{label}</label>
      <textarea
        id={id}
        rows={3}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        data-testid={testid}
        className="block min-h-28 w-full resize-y rounded-lg border border-input bg-card px-3 py-3 text-sm leading-relaxed outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/30"
      />
    </div>
  );
}
