"use client"

import * as React from "react"

import { cn } from "@/lib/utils"
import { FloatingPortal, useFloating } from "@/components/ui/floating"
import { registerEscapeLayer } from "@/components/ui/overlay-layers"

interface DropdownContextValue {
  open: boolean
  setOpen: (v: boolean) => void
  triggerRef: React.RefObject<HTMLDivElement | null>
}

const DropdownContext = React.createContext<DropdownContextValue | null>(null)

function useDropdown() {
  const ctx = React.useContext(DropdownContext)
  if (!ctx) throw new Error("DropdownMenu components must be used within <DropdownMenu>")
  return ctx
}

function DropdownMenu({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = React.useState(false)
  const triggerRef = React.useRef<HTMLDivElement | null>(null)
  return (
    <DropdownContext.Provider value={{ open, setOpen, triggerRef }}>
      <div className="relative inline-block">{children}</div>
    </DropdownContext.Provider>
  )
}

function DropdownMenuTrigger({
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
  const { open, setOpen, triggerRef } = useDropdown()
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

function DropdownMenuContent({
  className,
  align = "end",
  children,
  ...props
}: React.ComponentProps<"div"> & { align?: "start" | "end" }) {
  const { open, setOpen, triggerRef } = useDropdown()

  const { floatingRef, setFloating, style } = useFloating({ open, triggerRef, align })

  const layerKey = React.useId()
  const setOpenRef = React.useRef(setOpen)
  setOpenRef.current = setOpen
  React.useEffect(() => {
    if (!open) return
    return registerEscapeLayer(`dropdown-${layerKey}`, () => setOpenRef.current(false))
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
        data-slot="dropdown-menu-content"
        className={cn(
          "z-[60] min-w-[10rem] overflow-y-auto rounded-[10px] border border-rule-strong bg-popover p-1.5 text-popover-foreground shadow-md animate-in zoom-in-95",
          className
        )}
        onClick={() => setOpen(false)}
        {...props}
      >
        {children}
      </div>
    </FloatingPortal>
  )
}

function DropdownMenuItem({
  className,
  inset,
  ...props
}: React.ComponentProps<"button"> & { inset?: boolean }) {
  return (
    <button
      type="button"
      data-slot="dropdown-menu-item"
      className={cn(
        "flex min-h-[44px] w-full cursor-pointer select-none items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm outline-none transition-colors hover:bg-muted focus:bg-muted disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0",
        inset && "pl-8",
        className
      )}
      {...props}
    />
  )
}

function DropdownMenuLabel({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dropdown-menu-label"
      className={cn("px-2 py-1.5 text-xs font-medium text-muted-foreground", className)}
      {...props}
    />
  )
}

function DropdownMenuSeparator({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dropdown-menu-separator"
      className={cn("-mx-1 my-1 h-px bg-border", className)}
      {...props}
    />
  )
}

export {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
}
