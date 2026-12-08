"use client";

import * as React from "react";
import { Plus, Trash2, Copy, CalendarPlus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import {
  WEEKDAY_LABELS,
  COMMON_TIMEZONES,
  type WeeklyWindow,
  type DateOverride,
  minuteToHHMM,
  hhmmToMinute,
} from "@/lib/scheduling";

const DEFAULT_OPEN = hhmmToMinute("09:00");
const DEFAULT_CLOSE = hhmmToMinute("17:00");

interface DayWindows {
  enabled: boolean;
  windows: { open: number; close: number }[];
}

const jsToPy = (js: number) => (js + 6) % 7;
const pyToJs = (py: number) => (py + 1) % 7;

function weeklyToDays(weekly: WeeklyWindow[]): DayWindows[] {
  const days: DayWindows[] = WEEKDAY_LABELS.map(() => ({
    enabled: false,
    windows: [],
  }));
  for (const w of weekly) {
    if (w.weekday < 0 || w.weekday > 6) continue;
    const js = pyToJs(w.weekday);
    days[js].enabled = true;
    days[js].windows.push({ open: w.open_minute, close: w.close_minute });
  }
  return days;
}

function daysToWeekly(days: DayWindows[]): WeeklyWindow[] {
  const out: WeeklyWindow[] = [];
  days.forEach((d, jsIdx) => {
    if (!d.enabled) return;
    for (const w of d.windows) {
      if (w.close > w.open) {
        out.push({
          weekday: jsToPy(jsIdx),
          open_minute: w.open,
          close_minute: w.close,
        });
      }
    }
  });
  return out;
}

export interface AvailabilityEditorValue {
  timezone: string;
  weekly: WeeklyWindow[];
  overrides: DateOverride[];
}

export function AvailabilityEditor({
  value,
  onChange,
}: {
  value: AvailabilityEditorValue;
  onChange: (next: AvailabilityEditorValue) => void;
}) {
  const days = React.useMemo(() => weeklyToDays(value.weekly), [value.weekly]);

  const commit = (nextDays: DayWindows[]) => {
    onChange({ ...value, weekly: daysToWeekly(nextDays) });
  };

  const toggleDay = (idx: number, enabled: boolean) => {
    const next = days.map((d, i) =>
      i === idx
        ? {
            enabled,
            windows:
              enabled && d.windows.length === 0
                ? [{ open: DEFAULT_OPEN, close: DEFAULT_CLOSE }]
                : d.windows,
          }
        : d
    );
    commit(next);
  };

  const setWindow = (
    dayIdx: number,
    winIdx: number,
    patch: Partial<{ open: number; close: number }>
  ) => {
    const next = days.map((d, i) =>
      i === dayIdx
        ? {
            ...d,
            windows: d.windows.map((w, j) =>
              j === winIdx ? { ...w, ...patch } : w
            ),
          }
        : d
    );
    commit(next);
  };

  const addWindow = (dayIdx: number) => {
    const next = days.map((d, i) =>
      i === dayIdx
        ? { ...d, windows: [...d.windows, { open: DEFAULT_OPEN, close: DEFAULT_CLOSE }] }
        : d
    );
    commit(next);
  };

  const removeWindow = (dayIdx: number, winIdx: number) => {
    const next = days.map((d, i) =>
      i === dayIdx
        ? { ...d, windows: d.windows.filter((_, j) => j !== winIdx) }
        : d
    );
    commit(next);
  };

  const copyToAll = (srcIdx: number) => {
    const src = days[srcIdx];
    const next = days.map((d, i) =>
      i === srcIdx
        ? d
        : {
            enabled: src.enabled,
            windows: src.windows.map((w) => ({ ...w })),
          }
    );
    commit(next);
  };

  const addOverride = () => {
    const today = new Date();
    const iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
    onChange({
      ...value,
      overrides: [...value.overrides, { date: iso, windows: [] }],
    });
  };

  const patchOverride = (idx: number, patch: Partial<DateOverride>) => {
    onChange({
      ...value,
      overrides: value.overrides.map((o, i) =>
        i === idx ? { ...o, ...patch } : o
      ),
    });
  };

  const removeOverride = (idx: number) => {
    onChange({
      ...value,
      overrides: value.overrides.filter((_, i) => i !== idx),
    });
  };

  return (
    <div className="space-y-8">

      <div className="space-y-2">
        <Label>Time zone</Label>
        <Select
          value={value.timezone}
          onValueChange={(tz) => onChange({ ...value, timezone: tz })}
        >
          <SelectTrigger aria-label="Availability time zone" className="bg-card">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {[value.timezone, ...COMMON_TIMEZONES]
              .filter((tz, i, arr) => arr.indexOf(tz) === i)
              .map((tz) => (
                <SelectItem key={tz} value={tz}>
                  {tz}
                </SelectItem>
              ))}
          </SelectContent>
        </Select>
      </div>

      <section aria-label="Weekly working hours" className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold">Weekly working hours</h3>
          <p className="mt-1 text-sm text-muted-foreground">Set the hours people can book each day.</p>
        </div>
        <div className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card">
          {WEEKDAY_LABELS.map((label, dayIdx) => {
            const d = days[dayIdx];
            return (
              <div key={label} className="grid gap-3 p-4 sm:grid-cols-[128px_minmax(0,1fr)]">
                <div className="flex items-center gap-3 self-start sm:pt-2.5">
                  <Switch
                    checked={d.enabled}
                    onCheckedChange={(v) => toggleDay(dayIdx, v)}
                    aria-label={`${label} enabled`}
                  />
                  <span className="text-sm font-medium text-foreground">
                    {label}
                  </span>
                </div>

                <div className="min-w-0 flex-1">
                  {!d.enabled ? (
                    <p className="text-sm text-muted-foreground sm:py-2.5">Unavailable</p>
                  ) : (
                    <div className="space-y-2">
                      {d.windows.map((w, winIdx) => (
                        <div key={winIdx} className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_32px] items-center gap-1 sm:gap-2">
                          <Input
                            type="time"
                            aria-label={`${label} start time ${winIdx + 1}`}
                            value={minuteToHHMM(w.open)}
                            onChange={(e) =>
                              setWindow(dayIdx, winIdx, {
                                open: hhmmToMinute(e.target.value),
                              })
                            }
                            className="min-w-0 px-2"
                          />
                          <span className="text-xs text-muted-foreground">to</span>
                          <Input
                            type="time"
                            aria-label={`${label} end time ${winIdx + 1}`}
                            value={minuteToHHMM(w.close)}
                            onChange={(e) =>
                              setWindow(dayIdx, winIdx, {
                                close: hhmmToMinute(e.target.value),
                              })
                            }
                            className="min-w-0 px-2"
                          />
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            onClick={() => removeWindow(dayIdx, winIdx)}
                            aria-label={`Remove ${label} interval ${winIdx + 1}`}
                          >
                            <Trash2 className="size-3.5" />
                          </Button>
                        </div>
                      ))}
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => addWindow(dayIdx)}
                        >
                          <Plus className="size-3.5" /> Add interval
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => copyToAll(dayIdx)}
                          title="Copy these hours to every day"
                        >
                          <Copy className="size-3.5" /> Copy to all
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section aria-label="Date-specific hours" className="space-y-3 border-t border-border pt-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">Date-specific hours</h3>
          <Button type="button" variant="outline" size="sm" onClick={addOverride}>
            <CalendarPlus className="size-3.5" /> Add date
          </Button>
        </div>
        <p className="text-sm text-muted-foreground">
          Replace weekly hours for a specific date, or mark the whole day unavailable.
        </p>
        {value.overrides.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border bg-muted/20 px-4 py-6 text-center text-sm text-muted-foreground">
            No date overrides. Weekly hours apply.
          </p>
        ) : (
          <div className="space-y-2">
            {value.overrides.map((o, idx) => (
              <OverrideRow
                key={idx}
                override={o}
                onChange={(patch) => patchOverride(idx, patch)}
                onRemove={() => removeOverride(idx)}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function OverrideRow({
  override,
  onChange,
  onRemove,
}: {
  override: DateOverride;
  onChange: (patch: Partial<DateOverride>) => void;
  onRemove: () => void;
}) {
  const unavailable = override.windows.length === 0;
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="flex flex-wrap items-center gap-3">
        <Input
          type="date"
          aria-label="Override date"
          value={override.date}
          onChange={(e) => onChange({ date: e.target.value })}
          className="min-w-0 flex-1 basis-36"
        />
        <div className="flex items-center gap-2">
          <Switch
            checked={!unavailable}
            onCheckedChange={(avail) =>
              onChange({
                windows: avail ? [[DEFAULT_OPEN, DEFAULT_CLOSE]] : [],
              })
            }
            aria-label="Available this day"
          />
          <span className="text-sm text-muted-foreground">
            {unavailable ? "Unavailable" : "Available"}
          </span>
        </div>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onRemove}
          aria-label="Remove date"
          className="ml-auto"
        >
          <Trash2 className="size-3.5" />
        </Button>
      </div>

      {!unavailable && (
        <div className="mt-4 space-y-2 border-t border-border pt-4">
          {override.windows.map((w, i) => (
            <div key={i} className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_32px] items-center gap-1 sm:gap-2">
              <Input
                type="time"
                aria-label={`Override start time ${i + 1}`}
                value={minuteToHHMM(w[0])}
                onChange={(e) =>
                  onChange({
                    windows: override.windows.map((win, j) =>
                      j === i ? [hhmmToMinute(e.target.value), win[1]] : win
                    ),
                  })
                }
                className="min-w-0 px-2"
              />
              <span className="text-xs text-muted-foreground">to</span>
              <Input
                type="time"
                aria-label={`Override end time ${i + 1}`}
                value={minuteToHHMM(w[1])}
                onChange={(e) =>
                  onChange({
                    windows: override.windows.map((win, j) =>
                      j === i ? [win[0], hhmmToMinute(e.target.value)] : win
                    ),
                  })
                }
                className="min-w-0 px-2"
              />
              <Button
                type="button"
                variant="ghost"
                size="icon"
                onClick={() =>
                  onChange({
                    windows: override.windows.filter((_, j) => j !== i),
                  })
                }
                aria-label={`Remove override interval ${i + 1}`}
              >
                <Trash2 className="size-3.5" />
              </Button>
            </div>
          ))}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              onChange({
                windows: [...override.windows, [DEFAULT_OPEN, DEFAULT_CLOSE]],
              })
            }
          >
            <Plus className="size-3.5" /> Add interval
          </Button>
        </div>
      )}
    </div>
  );
}
