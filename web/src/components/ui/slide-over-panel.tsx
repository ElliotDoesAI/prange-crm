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

interface SlideOverPanelProps {
  open: boolean
  onClose: () => void
  title?: React.ReactNode
  subtitle?: React.ReactNode

  headerActions?: React.ReactNode

  footer?: React.ReactNode

  width?: "sm" | "md" | "lg"
  children: React.ReactNode
  className?: string
}

const WIDTHS = {
  sm: "max-w-sm",
  md: "max-w-md",
  lg: "max-w-xl",
}

export function SlideOverPanel({
  open,
  onClose,
  title,
  subtitle,
  headerActions,
  footer,
  width = "md",
  children,
  className,
}: SlideOverPanelProps) {
  const [mounted, setMounted] = React.useState(false)
  React.useEffect(() => setMounted(true), [])

  const drawerId = React.useId()
  const titleId = `${drawerId}-title`
  const openerRef = React.useRef<Element | null>(null)
  const panelRef = React.useRef<HTMLDivElement | null>(null)
  const wrapperRef = React.useRef<HTMLDivElement | null>(null)

  const layerKey = React.useId()
  const onCloseRef = React.useRef(onClose)
  onCloseRef.current = onClose
  React.useEffect(() => {
    if (!open) return
    return registerEscapeLayer(`slide-over-${layerKey}`, () => onCloseRef.current())
  }, [open, layerKey])

  useOverlayOpenerCapture(
    open,
    panelRef as React.RefObject<HTMLElement | null>,
    openerRef
  )

  React.useEffect(() => {
    if (!open || !mounted) return

    const releaseLock = acquireScrollLock()
    const unregisterRoot = wrapperRef.current ? registerDialogRoot(wrapperRef.current, drawerId) : () => {}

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
  }, [open, mounted, drawerId])

  const onKeyDownCapture = (e: React.KeyboardEvent) => {
    if (e.key !== "Tab" || e.defaultPrevented) return
    const panel = panelRef.current
    if (!panel) return
    const targets = collectOverlayTrapTargets(panel, drawerId)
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

  if (!mounted || !open) return null

  return createPortal(
    <FloatingOwnerContext.Provider value={drawerId}>
    <div
      ref={wrapperRef}
      data-overlay-root="slide-over"
      className="fixed inset-0 z-50"
    >
      <div
        className="absolute inset-0 bg-black/50 animate-in fade-in"
        onClick={onClose}
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={title ? titleId : undefined}
        aria-label={title ? undefined : "Details panel"}
        tabIndex={-1}
        data-slot="slide-over-panel"
        onKeyDownCapture={onKeyDownCapture}
        className={cn(
          "absolute inset-y-0 right-0 flex h-full w-full flex-col border-l bg-card shadow-xl animate-in slide-in-from-right focus-visible:outline-none",
          WIDTHS[width],
          className
        )}
      >

        <div className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
          <div className="min-w-0 flex-1">
            {title && (
              <h2 id={titleId} className="truncate text-base font-semibold text-foreground">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="mt-0.5 truncate text-xs text-muted-foreground">
                {subtitle}
              </p>
            )}
          </div>
          <div className="flex items-center gap-1">
            {headerActions}
            <button
              type="button"
              onClick={onClose}
              className="flex h-11 min-h-[44px] w-11 min-w-[44px] items-center justify-center rounded-md text-muted-foreground opacity-70 transition-opacity hover:bg-muted hover:opacity-100"
              aria-label="Close"
            >
              <X className="size-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>

        {footer && (
          <div className="flex items-center justify-end gap-2 border-t border-border bg-muted/40 px-5 py-3">
            {footer}
          </div>
        )}
      </div>
    </div>
    </FloatingOwnerContext.Provider>,
    document.body
  )
}

export function SlideOverField({
  label,
  children,
  className,
}: {
  label: string
  children: React.ReactNode
  className?: string
}) {
  return (
    <div className={cn("flex flex-col gap-0.5 py-1.5", className)}>
      <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </span>
      <span className="text-sm text-foreground">{children}</span>
    </div>
  )
}
