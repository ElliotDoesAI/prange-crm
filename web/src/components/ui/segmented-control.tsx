"use client"

import * as React from "react"

import { cn } from "@/lib/utils"

export interface SegmentedOption<T extends string = string> {
  value: T
  label: React.ReactNode

  count?: number
  icon?: React.ReactNode
}

interface SegmentedControlProps<T extends string = string> {
  options: SegmentedOption<T>[]
  value?: T
  defaultValue?: T
  onValueChange?: (value: T) => void
  size?: "sm" | "default"
  className?: string
  "aria-label"?: string
}

export function SegmentedControl<T extends string = string>({
  options,
  value: controlledValue,
  defaultValue,
  onValueChange,
  size = "default",
  className,
  ...rest
}: SegmentedControlProps<T>) {
  const [uncontrolled, setUncontrolled] = React.useState<T | undefined>(
    defaultValue ?? options[0]?.value
  )
  const value = controlledValue ?? uncontrolled

  const select = (v: T) => {
    if (controlledValue === undefined) setUncontrolled(v)
    onValueChange?.(v)
  }

  return (
    <div
      role="tablist"
      aria-label={rest["aria-label"]}
      className={cn(
        "inline-flex min-h-[44px] flex-wrap items-center gap-1 rounded-lg text-muted-foreground",
        className
      )}
    >
      {options.map((opt) => {
        const active = opt.value === value
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => select(opt.value)}
            className={cn(
              "inline-flex items-center gap-1.5 whitespace-nowrap rounded-[8px] border border-transparent font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-accent-ring",
              size === "sm" ? "min-h-[36px] px-2.5 py-1.5 text-[13px]" : "min-h-[44px] px-3 py-2 text-sm",
              active
                ? "border-rule-strong bg-panel-3 text-foreground"
                : "hover:text-foreground"
            )}
          >
            {opt.icon}
            {opt.label}
            {opt.count !== undefined && (
              <span
                className={cn(
                  "rounded-full px-1.5 py-px text-xs font-semibold tabular-nums",
                  active
                    ? "bg-primary/10 text-primary"
                    : "bg-foreground/5 text-muted-foreground"
                )}
              >
                {opt.count}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
