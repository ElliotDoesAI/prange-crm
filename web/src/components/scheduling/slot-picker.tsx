"use client";

import * as React from "react";
import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";

import { cn } from "@/lib/utils";
import { groupSlotsByDay, ymd, type Slot } from "@/lib/scheduling";

function startOfMonth(d: Date): Date {
  return new Date(d.getFullYear(), d.getMonth(), 1);
}
function monthLabel(d: Date): string {
  return d.toLocaleDateString("en-US", { month: "long", year: "numeric" });
}

const WEEKDAYS_FULL = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const WEEKDAYS_SHORT = ["S", "M", "T", "W", "T", "F", "S"];

export interface SlotPickerProps {

  slots: Slot[] | null;

  selected: string;
  onSelect: (slot: Slot) => void;

  emptyMessage?: string;

  variant?: "compact" | "operator" | "public";
  className?: string;

  monthLoading?: boolean;

  month?: Date;
  onMonthChange?: (d: Date) => void;
}

export function SlotPicker({
  slots,
  selected,
  onSelect,
  emptyMessage = "No open slots in this window.",
  variant = "compact",
  className,
  monthLoading = false,
  month: monthProp,
  onMonthChange,
}: SlotPickerProps) {
  const isPublic = variant === "public";
  const isOperator = variant === "operator";
  const isControlled = monthProp !== undefined && onMonthChange !== undefined;
  const [internalMonth, setInternalMonth] = React.useState<Date>(() => startOfMonth(new Date()));
  const month = isControlled ? monthProp! : internalMonth;
  const setMonth = isControlled ? onMonthChange! : setInternalMonth;

  const [selectedDay, setSelectedDay] = React.useState<string | null>(null);

  const byDay = React.useMemo(() => (slots ? groupSlotsByDay(slots) : {}), [slots]);

  React.useEffect(() => {
    if (slots === null) {
      setSelectedDay(null);
      return;
    }
    const days = Object.keys(byDay).sort();
    if (!selectedDay || !byDay[selectedDay]?.length) {
      const first = days[0] ?? null;
      setSelectedDay(first);
      if (first && !isControlled) setInternalMonth(startOfMonth(new Date(`${first}T00:00:00`)));
    }

  }, [slots]);

  if (slots === null && !isPublic) {
    return (
      <div
        className={cn(
          "flex items-center gap-2",
          isPublic ? "text-slate-400" : "text-muted-foreground",
          isOperator && "rounded-xl border border-border bg-muted/20 p-5 text-sm",
          className
        )}
      >
        <Loader2 className="size-4 animate-spin" /> Loading times…
      </div>
    );
  }

  const days = Object.keys(byDay).sort();

  if (days.length === 0 && !isPublic) {
    return (
      <p className={cn("text-muted-foreground", isOperator && "rounded-xl border border-dashed border-border bg-muted/20 p-5 text-sm", className)}>{emptyMessage}</p>
    );
  }

  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const firstOfMonth = startOfMonth(month);
  const startWeekday = firstOfMonth.getDay();
  const daysInMonth = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cells: (Date | null)[] = [];
  for (let i = 0; i < startWeekday; i++) cells.push(null);
  for (let d = 1; d <= daysInMonth; d++) cells.push(new Date(month.getFullYear(), month.getMonth(), d));

  const prevDisabled =
    month.getFullYear() === today.getFullYear() && month.getMonth() === today.getMonth();
  const daySlots = selectedDay ? (byDay[selectedDay] ?? []) : [];
  const weekdayLabels = isPublic || isOperator ? WEEKDAYS_FULL : WEEKDAYS_SHORT;

  const cellSizeCls = isPublic ? "size-9" : isOperator ? "size-10" : "size-7";

  return (
    <div className={cn("flex flex-col gap-4 sm:flex-row", isOperator && "rounded-xl border border-border bg-card p-3 sm:p-4", className)}>

      <div className="shrink-0">
        <div className="mb-2 flex items-center justify-center gap-3">
          <button
            type="button"
            disabled={prevDisabled}
            onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}
            aria-label="Previous month"
            className={cn(
              "flex size-7 items-center justify-center rounded-full transition-colors disabled:opacity-30",
              isOperator && "size-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              isPublic ? "text-slate-500 hover:bg-slate-100" : "text-muted-foreground hover:bg-muted"
            )}
          >
            <ChevronLeft className="size-4" />
          </button>
          <p
            className={cn(
              "min-w-[110px] text-center font-semibold",
              isPublic ? "text-base text-slate-900" : isOperator ? "text-sm text-foreground" : "text-xs text-foreground"
            )}
          >
            {monthLabel(month)}
          </p>
          <button
            type="button"
            onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}
            aria-label="Next month"
            className={cn(
              "flex size-7 items-center justify-center rounded-full transition-colors",
              isOperator && "size-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              isPublic ? "bg-primary/10 text-primary hover:bg-primary/20" : "text-muted-foreground hover:bg-muted"
            )}
          >
            <ChevronRight className="size-4" />
          </button>
        </div>

        <div
          className={cn(
            "grid grid-cols-7 gap-0.5 text-center font-medium",
            isPublic ? "text-xs text-slate-500" : isOperator ? "text-xs text-muted-foreground" : "text-[0.65rem] text-muted-foreground"
          )}
        >
          {weekdayLabels.map((d, i) => (
            <div key={i} className="py-0.5">
              {d}
            </div>
          ))}
        </div>
        <div className="mt-0.5 grid grid-cols-7 gap-0.5">
          {cells.map((cell, i) => {
            if (!cell) return <div key={i} />;
            const key = ymd(cell);
            const past = cell < today;
            const hasSlots = (byDay[key]?.length ?? 0) > 0;
            const isSelected = key === selectedDay;
            const isToday = key === ymd(today);
            return (
              <button
                key={i}
                type="button"
                data-testid="slot-day"
                aria-label={isOperator ? cell.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }) : undefined}
                aria-pressed={isOperator ? isSelected : undefined}
                disabled={past || !hasSlots}
                onClick={() => setSelectedDay(key)}
                className={cn(
                  "relative flex items-center justify-center rounded-full text-xs transition-colors",
                  cellSizeCls,
                  isOperator && "text-sm disabled:cursor-not-allowed disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  isSelected
                    ? "bg-primary font-semibold text-primary-foreground"
                    : hasSlots && !past
                      ? isPublic
                        ? "font-medium text-primary hover:bg-primary/10"
                        : "text-foreground hover:bg-muted"
                      : isPublic
                        ? "text-slate-300"
                        : "text-muted-foreground/40"
                )}
              >
                {cell.getDate()}
                {hasSlots && !past && !isSelected && (
                  <span className="absolute bottom-0.5 size-1 rounded-full bg-primary" />
                )}
                {isToday && !isSelected && !hasSlots && (
                  <span
                    className={cn(
                      "absolute bottom-0.5 size-1 rounded-full",
                      isPublic ? "bg-slate-300" : "bg-muted-foreground/40"
                    )}
                  />
                )}
              </button>
            );
          })}
        </div>

        {monthLoading && (
          <p
            className={cn(
              "mt-2 flex items-center gap-1.5 text-xs",
              "text-muted-foreground"
            )}
          >
            <Loader2 className="size-3 animate-spin" /> Loading availability…
          </p>
        )}
      </div>

      <div className="min-w-0 flex-1">
        {!selectedDay ? (
          days.length === 0 && isPublic && slots !== null && !monthLoading ? (
            <p role="status" className="text-xs text-muted-foreground">{emptyMessage}</p>
          ) : (
          <div
            className={cn(
              "flex h-full min-h-[80px] items-center justify-center text-center text-xs",
              "text-muted-foreground"
            )}
          >
            Pick a day to see times
          </div>
          )
        ) : daySlots.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            No times available.
          </p>
        ) : (
          <>
            <p
              className={cn(
                "mb-1.5 font-medium",
                isPublic ? "text-sm text-slate-900" : isOperator ? "text-sm text-foreground" : "text-xs text-foreground"
              )}
            >
              {new Date(`${selectedDay}T00:00:00`).toLocaleDateString(undefined, {
                weekday: "short",
                month: "short",
                day: "numeric",
              })}
            </p>
            <div className={cn("flex max-h-[220px] flex-col gap-1.5 overflow-y-auto pr-1", isOperator && "max-h-[300px] gap-2")}>
              {daySlots.map((s) => {
                const isSel = selected === s.start;
                return (
                  <button
                    key={s.start}
                    type="button"
                    data-testid="slot-option"
                    aria-pressed={isOperator ? isSel : undefined}
                    onClick={() => onSelect(s)}
                    className={cn(
                      "rounded-md border px-2.5 py-1.5 text-left text-xs font-medium transition-colors",
                      isSel
                        ? "border-primary bg-primary text-primary-foreground"
                        : isPublic
                          ? "border-primary/40 text-primary hover:border-primary hover:bg-primary hover:text-primary-foreground"
                          : "border-input text-foreground hover:bg-muted",

                      (isPublic || isOperator) && "min-h-[44px]",
                      isOperator && "rounded-lg text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    )}
                  >
                    {new Date(s.start).toLocaleTimeString(undefined, {
                      hour: "numeric",
                      minute: "2-digit",
                    })}
                    {s.seats_remaining > 1 && (
                      <span className="ml-1 opacity-70">({s.seats_remaining} left)</span>
                    )}
                  </button>
                );
              })}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
