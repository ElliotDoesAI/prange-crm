"use client"

import * as React from "react"
import { createPortal } from "react-dom"
import { X } from "lucide-react"

import { cn } from "@/lib/utils"
import {
  acquireScrollLock,
  collectOverlayTrapTargets,
  FloatingOwnerContext,
  registerDialogRoot,
  registerEscapeLayer,
  useOverlayOpenerCapture,
} from "@/components/ui/overlay-layers"

interface DialogContextValue {
  open: boolean
  setOpen: (v: boolean) => void
  openerRef: React.MutableRefObject<Element | null>
  dialogId: string
  titleId: string
  descriptionId: string
  hasTitle: boolean
  setHasTitle: (v: boolean) => void
  hasDescription: boolean
  setHasDescription: (v: boolean) => void
}

const DialogContext = React.createContext<DialogContextValue | null>(null)

function useDialog() {
  const ctx = React.useContext(DialogContext)
  if (!ctx) throw new Error("Dialog components must be used within <Dialog>")
  return ctx
}

interface DialogProps {
  open?: boolean
  defaultOpen?: boolean
  onOpenChange?: (v: boolean) => void
  children: React.ReactNode
}

function Dialog({ open: controlledOpen, defaultOpen, onOpenChange, children }: DialogProps) {
  const [uncontrolled, setUncontrolled] = React.useState(defaultOpen ?? false)
  const open = controlledOpen ?? uncontrolled

  const openerRef = React.useRef<Element | null>(null)
  const setOpen = React.useCallback(
    (v: boolean) => {
      if (v === true && typeof document !== "undefined") {
        openerRef.current = document.activeElement
      }
      if (controlledOpen === undefined) setUncontrolled(v)
      onOpenChange?.(v)
    },
    [controlledOpen, onOpenChange]
  )
  const dialogId = React.useId()
  const titleId = `${dialogId}-title`
  const descriptionId = `${dialogId}-description`
  const [hasTitle, setHasTitle] = React.useState(false)
  const [hasDescription, setHasDescription] = React.useState(false)
  const value = React.useMemo(
    () => ({
      open,
      setOpen,
      openerRef,
      dialogId,
      titleId,
      descriptionId,
      hasTitle,
      setHasTitle,
      hasDescription,
      setHasDescription,
    }),

    [open, setOpen, dialogId, titleId, descriptionId, hasTitle, hasDescription]
  )
  return <DialogContext.Provider value={value}>{children}</DialogContext.Provider>
}

function DialogTrigger({
  asChild,
  children,
}: {
  asChild?: boolean
  children: React.ReactElement
}) {
  const { setOpen } = useDialog()
  const child = children as React.ReactElement<{ onClick?: (e: React.MouseEvent) => void }>
  return React.cloneElement(child, {
    onClick: (e: React.MouseEvent) => {
      child.props.onClick?.(e)

      if (e.defaultPrevented) return
      setOpen(true)
    },
  })
}

function DialogContent({
  className,
  children,
  ref: consumerRef,
  onKeyDownCapture: consumerCapture,
  ...props
}: React.ComponentProps<"div">) {
  const { open, setOpen, titleId, descriptionId, hasTitle, hasDescription, openerRef, dialogId } = useDialog()
  const [mounted, setMounted] = React.useState(false)
  const panelRef = React.useRef<HTMLDivElement | null>(null)
  const wrapperRef = React.useRef<HTMLDivElement | null>(null)

  React.useEffect(() => setMounted(true), [])

  const layerKey = React.useId()
  const setOpenRef = React.useRef(setOpen)
  setOpenRef.current = setOpen
  React.useEffect(() => {
    if (!open) return
    return registerEscapeLayer(`dialog-${layerKey}`, (e) => setOpenRef.current(false))
  }, [open, layerKey])

  useOverlayOpenerCapture(
    open,
    panelRef as React.RefObject<HTMLElement | null>,
    openerRef
  )

  React.useEffect(() => {
    if (!open || !mounted) return

    const releaseLock = acquireScrollLock()
    const unregisterRoot = wrapperRef.current ? registerDialogRoot(wrapperRef.current, dialogId) : () => {}

    const t = setTimeout(() => {
      const panel = panelRef.current
      if (!panel) return
      const explicit = panel.querySelector<HTMLElement>("[autofocus], [data-autofocus='true']")
      if (explicit) {
        explicit.focus({ preventScroll: true })
      } else if (!panel.contains(document.activeElement)) {
        panel.focus({ preventScroll: true })
      }
    }, 0)
    return () => {
      clearTimeout(t)
      unregisterRoot()
      releaseLock()

      const prev = openerRef.current
      openerRef.current = null
      const activeInside =
        panelRef.current?.contains(document.activeElement) ?? false
      const lost = document.activeElement === document.body
      if (prev instanceof HTMLElement && (activeInside || lost)) {
        requestAnimationFrame(() => {
          if (prev.isConnected) prev.focus({ preventScroll: true })
        })
      }
    }
  }, [open, mounted, dialogId])

  const trapTab = (e: React.KeyboardEvent) => {
    if (e.key !== "Tab" || e.defaultPrevented) return
    const panel = panelRef.current
    if (!panel) return
    const targets = collectOverlayTrapTargets(panel, dialogId)
    if (targets.length === 0) {
      e.preventDefault()
      panel.focus()
      return
    }
    const first = targets[0]
    const last = targets[targets.length - 1]
    const active = document.activeElement
    if (e.shiftKey && (active === first || !panel.contains(active))) {

      if (!targets.includes(active as HTMLElement)) {
        e.preventDefault()
        last.focus({ preventScroll: true })
      } else if (active === first) {
        e.preventDefault()
        last.focus({ preventScroll: true })
      }
    } else if (!e.shiftKey && active === last) {
      e.preventDefault()
      first.focus({ preventScroll: true })
    }
  }

  const setMergedRef = React.useCallback(
    (node: HTMLDivElement | null) => {
      panelRef.current = node
      if (typeof consumerRef === "function") consumerRef(node)
      else if (consumerRef && typeof consumerRef === "object") {
        ;(consumerRef as React.MutableRefObject<HTMLDivElement | null>).current = node
      }
    },
    [consumerRef]
  )
  const handleKeyDownCapture = (e: React.KeyboardEvent<HTMLDivElement>) => {
    ;(
      consumerCapture as ((e: React.KeyboardEvent<HTMLDivElement>) => void) | undefined
    )?.(e)
    if (e.defaultPrevented) return
    trapTab(e)
  }

  if (!mounted || !open) return null

  return createPortal(
    <FloatingOwnerContext.Provider value={dialogId}>
    <div
      ref={wrapperRef}
      data-overlay-root="dialog"
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
    >
      <div
        className="absolute inset-0 bg-[rgba(20,22,25,0.5)] animate-in fade-in"
        onClick={() => setOpen(false)}
      />
      <div
        ref={setMergedRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={hasTitle ? titleId : undefined}
        aria-describedby={hasDescription ? descriptionId : undefined}
        tabIndex={-1}
        data-slot="dialog-content"
        onKeyDownCapture={handleKeyDownCapture}
        className={cn(
          "relative z-10 grid max-h-[calc(100dvh-2rem)] w-full max-w-[560px] gap-4 overflow-y-auto rounded-[14px] border border-rule-strong bg-card p-4 shadow-lg animate-in fade-in zoom-in-95 focus-visible:outline-none",
          className
        )}
        {...props}
      >
        {children}
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="absolute right-4 top-4 flex h-11 min-h-[44px] w-11 min-w-[44px] items-center justify-center rounded-sm text-muted-foreground opacity-70 transition-opacity hover:opacity-100 focus-visible:outline-none"
          aria-label="Close"
        >
          <X className="size-4" />
        </button>
      </div>
    </div>
    </FloatingOwnerContext.Provider>,
    document.body
  )
}

function DialogHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="dialog-header" className={cn("flex flex-col gap-1.5", className)} {...props} />
}

function DialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dialog-footer"
      className={cn("flex flex-col-reverse gap-2 sm:flex-row sm:justify-end sm:items-center", className)}
      {...props}
    />
  )
}

function DialogTitle({ className, id, ...props }: React.ComponentProps<"h2">) {
  const { titleId, setHasTitle } = useDialog()
  React.useEffect(() => {
    setHasTitle(true)
    return () => setHasTitle(false)
  }, [setHasTitle])
  return (
    <h2
      id={id ?? titleId}
      data-slot="dialog-title"
      className={cn("text-[17px] font-semibold leading-tight text-foreground", className)}
      {...props}
    />
  )
}

function DialogDescription({ className, id, ...props }: React.ComponentProps<"p">) {
  const { descriptionId, setHasDescription } = useDialog()
  React.useEffect(() => {
    setHasDescription(true)
    return () => setHasDescription(false)
  }, [setHasDescription])
  return (
    <p
      id={id ?? descriptionId}
      data-slot="dialog-description"
      className={cn("text-[13px] text-muted-foreground", className)}
      {...props}
    />
  )
}

function DialogClose({
  asChild,
  children,
}: {
  asChild?: boolean
  children: React.ReactElement
}) {
  const { setOpen } = useDialog()
  const child = children as React.ReactElement<{ onClick?: (e: React.MouseEvent) => void }>
  return React.cloneElement(child, {
    onClick: (e: React.MouseEvent) => {
      child.props.onClick?.(e)
      if (e.defaultPrevented) return
      setOpen(false)
    },
  })
}

export {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
  DialogClose,
}
