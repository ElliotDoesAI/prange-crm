import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { X } from "lucide-react"

import { cn } from "@/lib/utils"

const pillBadgeVariants = cva(
  "inline-flex min-h-[28px] items-center gap-1 rounded-[8px] border border-transparent px-2.5 py-[3px] text-xs font-semibold leading-none transition-colors select-none",
  {
    variants: {
      tone: {
        neutral: "border-rule-strong bg-panel-2 text-muted-foreground",
        primary: "bg-primary/10 text-accent-text",
        success: "border-success-border bg-success-bg text-success-text",
        warning: "border-warning-border bg-warning-bg text-warning-text",
        danger: "border-warning-border bg-warning-bg text-warning-text",
        violet: "bg-violet-500/10 text-violet-600",
        outline: "border-rule-strong bg-card text-muted-foreground",
      },
      size: {
        sm: "px-2 py-[3px] text-xs",
        default: "px-2.5 py-[3px] text-xs",
      },
    },
    defaultVariants: { tone: "neutral", size: "default" },
  }
)

const DOT_TONE: Record<string, string> = {
  neutral: "bg-muted-foreground/60",
  primary: "bg-primary",
  success: "bg-emerald-500",
  warning: "bg-amber-500",
  danger: "bg-destructive",
  violet: "bg-violet-500",
  outline: "bg-muted-foreground/60",
}

interface PillBadgeProps
  extends React.ComponentProps<"span">,
    VariantProps<typeof pillBadgeVariants> {

  dot?: boolean

  onRemove?: () => void
}

function PillBadge({
  className,
  tone,
  size,
  dot,
  onRemove,
  children,
  ...props
}: PillBadgeProps) {
  return (
    <span
      data-slot="pill-badge"
      className={cn(pillBadgeVariants({ tone, size }), className)}
      {...props}
    >
      {dot && (
        <span
          aria-hidden
          className={cn("size-1.5 rounded-full", DOT_TONE[tone ?? "neutral"])}
        />
      )}
      {children}
      {onRemove && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            onRemove()
          }}
          className="-mr-0.5 ml-0.5 rounded-full opacity-70 transition-opacity hover:opacity-100"
          aria-label="Remove"
        >
          <X className="size-3" />
        </button>
      )}
    </span>
  )
}

export { PillBadge, pillBadgeVariants }
