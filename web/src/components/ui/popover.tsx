"use client"

import * as React from "react"

import { cn } from "@/lib/utils"
import { FloatingPortal, useFloating } from "@/components/ui/floating"
import { registerEscapeLayer } from "@/components/ui/overlay-layers"

interface PopoverContextValue {
  open: boolean
  setOpen: (v: boolean) => void
  triggerRef: React.RefObject<HTMLDivElement | null>
}

const PopoverContext = React.createContext<PopoverContextValue | null>(null)

function usePopover() {
  const ctx = React.useContext(PopoverContext)
  if (!ctx) throw new Error("Popover components must be used within <Popover>")
  return ctx
}

interface PopoverProps {
  open?: boolean
  defaultOpen?: boolean
  onOpenChange?: (v: boolean) => void
  children: React.ReactNode

  className?: string
}

function Popover({ open: controlledOpen, defaultOpen, onOpenChange, children, className }: PopoverProps) {
  const [uncontrolled, setUncontrolled] = React.useState(defaultOpen ?? false)
  const triggerRef = React.useRef<HTMLDivElement | null>(null)
  const open = controlledOpen ?? uncontrolled
  const setOpen = React.useCallback(
    (v: boolean) => {
      if (controlledOpen === undefined) setUncontrolled(v)
      onOpenChange?.(v)
    },
    [controlledOpen, onOpenChange]
  )
  return (
    <PopoverContext.Provider value={{ open, setOpen, triggerRef }}>
      <div className={cn("relative inline-block", className)}>{children}</div>
    </PopoverContext.Provider>
  )
}

function PopoverTrigger({
  asChild,
  children,
  className,
  title,
  "aria-label": ariaLabel,
}: {
  asChild?: boolean
  children: React.ReactNode
  className?: string
  title?: string
  "aria-label"?: string
}) {
  const { open, setOpen, triggerRef } = usePopover()
  return (
    <div
      ref={triggerRef}
      className={cn("inline-block", className)}
      onClick={(e: React.MouseEvent) => {

        if (e.defaultPrevented) return
        setOpen(!open)
      }}
      title={title}
      aria-label={ariaLabel}
    >
      {children}
    </div>
  )
}

function PopoverContent({
  className,
  align = "start",
  children,
  ...props
}: React.ComponentProps<"div"> & { align?: "start" | "end" | "center" }) {
  const { open, setOpen, triggerRef } = usePopover()
  const { floatingRef, setFloating, style } = useFloating({ open, triggerRef, align })

  const layerKey = React.useId()
  const setOpenRef = React.useRef(setOpen)
  setOpenRef.current = setOpen
  React.useEffect(() => {
    if (!open) return
    return registerEscapeLayer(`popover-${layerKey}`, () => setOpenRef.current(false))
  }, [open, layerKey])

  React.useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node
      if (floatingRef.current?.contains(t)) return
      if (triggerRef.current?.contains(t)) return
      setOpen(false)
    }
    document.addEventListener("pointerdown", onDown)
    return () => {
      document.removeEventListener("pointerdown", onDown)
    }
  }, [open, setOpen, triggerRef, floatingRef])

  if (!open) return null

  return (
    <FloatingPortal>
      <div
        ref={setFloating}
        style={style}
        data-slot="popover-content"
        className={cn(
          "z-[60] min-w-[12rem] overflow-y-auto rounded-[10px] border border-rule-strong bg-popover p-1.5 text-popover-foreground shadow-md animate-in zoom-in-95",
          className
        )}
        {...props}
      >
        {children}
      </div>
    </FloatingPortal>
  )
}

export { Popover, PopoverTrigger, PopoverContent }
