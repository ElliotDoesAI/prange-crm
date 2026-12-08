"use client"

import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center rounded-xl border border-transparent text-sm font-semibold whitespace-nowrap transition-colors outline-none select-none focus-visible:border-accent-text focus-visible:ring-3 focus-visible:ring-accent-ring disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default:
          "bg-primary text-primary-foreground hover:bg-accent-hover",
        outline:
          "border-rule-strong bg-card text-foreground hover:bg-muted",
        secondary:
          "border-rule-strong bg-card text-foreground hover:bg-muted",
        ghost:
          "text-foreground hover:bg-muted",
        destructive:
          "border-rule-strong bg-card text-destructive hover:bg-muted",
        link: "text-accent-text underline-offset-4 hover:underline",
      },
      size: {
        default: "h-11 min-h-[44px] gap-1.5 px-4 py-2.5",
        sm: "h-7 gap-1 px-2.5 text-[0.8rem]",
        lg: "h-12 min-h-[44px] gap-1.5 px-4",
        icon: "size-11 min-h-[44px] min-w-[44px] rounded-[10px] p-0",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants>) {
  return (
    <button
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
