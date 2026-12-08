import * as React from "react"
import { Inbox } from "lucide-react"

import { cn } from "@/lib/utils"

interface EmptyStateProps {
  icon?: React.ReactNode
  title: string
  description?: string

  action?: React.ReactNode

  compact?: boolean
  className?: string
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  compact,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2.5 px-6 text-center",
        compact ? "py-8" : "py-14",
        className
      )}
    >
      <span className="flex size-12 items-center justify-center rounded-xl border border-rule-strong bg-panel-2 text-muted-foreground">
        {icon ?? <Inbox className="size-5" />}
      </span>
      <p className="text-[18px] font-bold text-foreground">{title}</p>
      {description && (
        <p className="max-w-sm text-sm text-muted-foreground">{description}</p>
      )}
      {action && <div className="mt-1">{action}</div>}
    </div>
  )
}
