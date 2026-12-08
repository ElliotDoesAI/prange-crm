import * as React from "react"
import { ArrowUpRight, TrendingDown, TrendingUp } from "lucide-react"

import { cn } from "@/lib/utils"

interface MetricDelta {

  value: number

  label?: string

  invert?: boolean
}

interface MetricCardProps {
  label: string
  value: React.ReactNode
  icon?: React.ReactNode

  iconClassName?: string

  accent?: string
  delta?: MetricDelta

  sparkline?: number[]

  sparklineClassName?: string
  hint?: string
  onClick?: () => void
  className?: string
}

function Sparkline({
  points,
  className,
}: {
  points: number[]
  className?: string
}) {
  if (points.length < 2) return null
  const w = 72
  const h = 24
  const min = Math.min(...points)
  const max = Math.max(...points)
  const span = max - min || 1
  const step = w / (points.length - 1)
  const d = points
    .map((p, i) => {
      const x = i * step
      const y = h - ((p - min) / span) * h
      return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(" ")
  return (
    <svg
      width={w}
      height={h}
      viewBox={`0 0 ${w} ${h}`}
      fill="none"
      className={cn("text-primary/70", className)}
      aria-hidden
    >
      <path
        d={d}
        stroke="currentColor"
        strokeWidth={1.5}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function DeltaPill({ delta }: { delta: MetricDelta }) {
  const positive = delta.value >= 0

  const good = delta.invert ? !positive : positive
  const Icon = positive ? TrendingUp : TrendingDown
  const label =
    delta.label ??
    `${positive ? "+" : ""}${delta.value.toLocaleString(undefined, {
      maximumFractionDigits: 1,
    })}%`
  return (
    <span
      className={cn(
        "inline-flex min-h-[28px] items-center gap-0.5 rounded-[8px] border border-transparent px-2 py-[3px] text-xs font-semibold leading-none",
        good
          ? "bg-emerald-500/10 text-emerald-600"
          : "bg-destructive/10 text-destructive"
      )}
    >
      <Icon className="size-3" />
      {label}
    </span>
  )
}

export function MetricCard({
  label,
  value,
  icon,
  iconClassName,
  accent,
  delta,
  sparkline,
  sparklineClassName,
  hint,
  onClick,
  className,
}: MetricCardProps) {
  const interactive = Boolean(onClick)
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={!interactive}
      data-slot="metric-card"
      className={cn(
        "group relative flex flex-col items-start overflow-hidden rounded-xl border border-border bg-card p-4 text-left transition-colors duration-200",
        interactive &&
          "cursor-pointer hover:bg-muted",
        className
      )}
    >
      {accent && (
        <span
          aria-hidden
          className={cn(
            "absolute inset-y-0 left-0 w-1 transition-opacity",
            accent,
            interactive ? "opacity-0 group-hover:opacity-100" : "opacity-100"
          )}
        />
      )}
      <div className="flex w-full items-center justify-between">
        {icon && (
          <span
            className={cn(
              "flex size-8 items-center justify-center rounded-lg ring-1 ring-inset ring-black/[0.04]",
              iconClassName ?? "bg-muted"
            )}
          >
            {icon}
          </span>
        )}
        {sparkline && sparkline.length > 1 ? (
          <Sparkline points={sparkline} className={sparklineClassName} />
        ) : interactive ? (
          <ArrowUpRight className="size-4 -translate-x-1 text-muted-foreground/0 transition-all group-hover:translate-x-0 group-hover:text-muted-foreground" />
        ) : null}
      </div>
      <span className="mt-3 text-2xl font-extrabold leading-none tabular-nums tracking-tight text-foreground">
        {value}
      </span>
      <div className="mt-1.5 flex w-full items-center justify-between gap-2">
        <span className="text-xs font-medium text-muted-foreground">{label}</span>
        {delta && <DeltaPill delta={delta} />}
      </div>
      {hint && <span className="mt-1 text-xs text-muted-foreground">{hint}</span>}
    </button>
  )
}
