"use client"

import * as React from "react"
import { createPortal } from "react-dom"
import { FloatingOwnerContext } from "@/components/ui/overlay-layers"

export type FloatingAlign = "start" | "end" | "center"

interface UseFloatingOptions {
  open: boolean
  triggerRef: React.RefObject<HTMLElement | null>

  align?: FloatingAlign

  gap?: number

  matchWidth?: boolean
}

const MARGIN = 8

export function useFloating({
  open,
  triggerRef,
  align = "start",
  gap = 4,
  matchWidth = false,
}: UseFloatingOptions) {
  const floatingRef = React.useRef<HTMLDivElement | null>(null)

  const [floatingEl, setFloatingEl] = React.useState<HTMLDivElement | null>(null)
  const setFloating = React.useCallback((node: HTMLDivElement | null) => {
    floatingRef.current = node
    setFloatingEl(node)
  }, [])
  const [style, setStyle] = React.useState<React.CSSProperties>({
    position: "fixed",
    top: 0,
    left: 0,
    visibility: "hidden",
  })

  const compute = React.useCallback(() => {
    const trigger = triggerRef.current
    const floating = floatingRef.current
    if (!trigger || !floating) return

    const t = trigger.getBoundingClientRect()
    const vw = window.innerWidth
    const vh = window.innerHeight

    const width = matchWidth ? t.width : floating.offsetWidth

    const naturalH = floating.scrollHeight

    const spaceBelow = vh - t.bottom - gap - MARGIN
    const spaceAbove = t.top - gap - MARGIN

    const placeAbove = naturalH > spaceBelow && spaceAbove > spaceBelow
    const avail = placeAbove ? spaceAbove : spaceBelow
    const maxHeight = Math.max(120, Math.min(naturalH, avail))
    const shownH = Math.min(naturalH, maxHeight)

    let top = placeAbove ? t.top - gap - shownH : t.bottom + gap
    top = Math.max(MARGIN, Math.min(top, vh - MARGIN - shownH))

    let left: number
    if (align === "end") left = t.right - width
    else if (align === "center") left = t.left + t.width / 2 - width / 2
    else left = t.left
    left = Math.max(MARGIN, Math.min(left, vw - width - MARGIN))

    setStyle({
      position: "fixed",
      top: Math.round(top),
      left: Math.round(left),
      maxHeight: Math.round(maxHeight),
      ...(matchWidth ? { width: Math.round(t.width) } : {}),
      visibility: "visible",
    })
  }, [triggerRef, align, gap, matchWidth])

  React.useLayoutEffect(() => {
    if (!open) {
      setStyle((s) => (s.visibility === "hidden" ? s : { ...s, visibility: "hidden" }))
      return
    }
    if (!floatingEl) return
    compute()
    const onReflow = () => compute()

    window.addEventListener("scroll", onReflow, true)
    window.addEventListener("resize", onReflow)
    return () => {
      window.removeEventListener("scroll", onReflow, true)
      window.removeEventListener("resize", onReflow)
    }
  }, [open, compute, floatingEl])

  return { floatingRef, setFloating, style }
}

export function FloatingPortal({ children }: { children: React.ReactNode }) {
  const [mounted, setMounted] = React.useState(false)
  const owner = React.useContext(FloatingOwnerContext)
  React.useEffect(() => setMounted(true), [])
  if (!mounted) return null

  return createPortal(
    <div
      data-floating-portal="true"
      {...(owner ? { "data-floating-owner": owner } : {})}
      style={{ display: "contents" }}
    >
      {children}
    </div>,
    document.body
  )
}
