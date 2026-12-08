import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

const badgeVariants = cva(
  "inline-flex min-h-[28px] items-center gap-1 rounded-[8px] border px-2.5 py-[3px] text-xs font-semibold transition-colors select-none",
  {
    variants: {
      variant: {
        default: "border-rule-strong bg-panel-2 text-muted-foreground",
        secondary: "border-rule-strong bg-panel-2 text-muted-foreground",
        destructive: "border-warning-border bg-warning-bg text-warning-text",
        outline: "border-rule-strong bg-card text-foreground",
        success: "border-success-border bg-success-bg text-success-text",
        warning: "border-warning-border bg-warning-bg text-warning-text",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
)

function Badge({
  className,
  variant,
  ...props
}: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return (
    <span
      data-slot="badge"
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
