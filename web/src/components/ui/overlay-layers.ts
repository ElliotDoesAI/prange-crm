"use client"

import * as React from "react"

interface EscapeLayer {
  key: string
  onEscape: (e: KeyboardEvent) => void
}

const escapeLayers: EscapeLayer[] = []
let escapeAttached = false

function onDocumentKeyDown(e: KeyboardEvent) {
  if (e.key !== "Escape" && e.key !== "Esc") return

  if (e.defaultPrevented) return
  const top = escapeLayers[escapeLayers.length - 1]
  if (!top) return

  e.stopPropagation()
  top.onEscape(e)
}

export function registerEscapeLayer(key: string, onEscape: (e: KeyboardEvent) => void): () => void {
  if (typeof document === "undefined") return () => {}
  const existing = escapeLayers.find((l) => l.key === key)
  if (existing) existing.onEscape = onEscape
  else escapeLayers.push({ key, onEscape })
  if (!escapeAttached) {
    document.addEventListener("keydown", onDocumentKeyDown)
    escapeAttached = true
  }
  return () => {
    const i = escapeLayers.findIndex((l) => l.key === key)
    if (i >= 0) escapeLayers.splice(i, 1)
    if (escapeLayers.length === 0 && escapeAttached) {
      document.removeEventListener("keydown", onDocumentKeyDown)
      escapeAttached = false
    }
  }
}

let lockCount = 0
let prevOverflow = ""
let prevPaddingRight = ""

export function acquireScrollLock(): () => void {
  if (typeof document === "undefined") return () => {}
  if (lockCount === 0) {
    prevOverflow = document.body.style.overflow
    prevPaddingRight = document.body.style.paddingRight

    const scrollbar = window.innerWidth - document.documentElement.clientWidth
    document.body.style.overflow = "hidden"
    if (scrollbar > 0) {
      const current = parseFloat(getComputedStyle(document.body).paddingRight) || 0
      document.body.style.paddingRight = `${current + scrollbar}px`
    }
  }
  lockCount += 1
  let released = false
  return () => {
    if (released) return
    released = true
    lockCount = Math.max(0, lockCount - 1)
    if (lockCount === 0) {
      document.body.style.overflow = prevOverflow
      document.body.style.paddingRight = prevPaddingRight
    }
  }
}

const dialogRoots = new Set<HTMLElement>()
const dialogIdByRoot = new Map<HTMLElement, string>()

const priorInertState = new Map<HTMLElement, { inert: boolean; ariaHidden: string | null }>()

export const FloatingOwnerContext: React.Context<string | null> =
  React.createContext<string | null>(null)

export function registerDialogRoot(node: HTMLElement, ownerId?: string): () => void {
  dialogRoots.add(node)
  if (ownerId) {
    dialogIdByRoot.set(node, ownerId)
  }
  updateBackgroundInert()
  return () => {
    dialogRoots.delete(node)
    dialogIdByRoot.delete(node)
    updateBackgroundInert()
  }
}

function portalOwner(el: Element): string | null {
  return el instanceof HTMLElement ? el.getAttribute("data-floating-owner") : null
}

function topDialogRoot(): HTMLElement | null {
  let top: HTMLElement | null = null
  for (const root of dialogRoots) top = root
  return top
}

function isTopOwnedRoot(el: Element): boolean {
  if (!(el instanceof HTMLElement)) return false
  const top = topDialogRoot()
  if (!top) return false
  if (el === top) return true

  if (el.contains(top)) return true
  if (el.hasAttribute("data-floating-portal")) {

    const owner = portalOwner(el)
    const topId = dialogIdByRoot.get(top)
    if (owner && topId && owner === topId) return true
    return false
  }
  return false
}

export function updateBackgroundInert(): void {
  if (typeof document === "undefined") return
  const active = dialogRoots.size > 0
  for (const child of Array.from(document.body.children)) {
    if (!(child instanceof HTMLElement)) continue
    if (active && !isTopOwnedRoot(child)) {
      if (!priorInertState.has(child)) {
        priorInertState.set(child, {
          inert: child.inert,
          ariaHidden: child.getAttribute("aria-hidden"),
        })
      }
      if (!child.inert) child.inert = true
      if (child.getAttribute("aria-hidden") !== "true") child.setAttribute("aria-hidden", "true")
    } else {
      const prior = priorInertState.get(child)
      if (prior) {
        if (child.inert !== prior.inert) child.inert = prior.inert
        if (prior.ariaHidden === null) {
          if (child.getAttribute("aria-hidden") !== null) child.removeAttribute("aria-hidden")
        } else if (child.getAttribute("aria-hidden") !== prior.ariaHidden) {
          child.setAttribute("aria-hidden", prior.ariaHidden)
        }
        priorInertState.delete(child)
      }

    }
  }

  for (const el of Array.from(priorInertState.keys())) {
    if (!el.isConnected) priorInertState.delete(el)
  }
}

export const OVERLAY_FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"]):not([disabled])'

export function collectOverlayTrapTargets(panel: HTMLElement, ownerId: string): HTMLElement[] {
  const visible = (el: HTMLElement) =>
    !el.closest('[aria-hidden="true"], [inert]') &&
    (el.offsetParent !== null || el === document.activeElement)
  const inPanel = Array.from(panel.querySelectorAll<HTMLElement>(OVERLAY_FOCUSABLE)).filter(visible)
  const inPortals: HTMLElement[] = []
  for (const portal of Array.from(document.querySelectorAll("[data-floating-portal]"))) {
    if (!(portal instanceof HTMLElement)) continue

    if (portal.getAttribute("data-floating-owner") !== ownerId) continue
    for (const el of Array.from(portal.querySelectorAll<HTMLElement>(OVERLAY_FOCUSABLE))) {
      if (visible(el)) inPortals.push(el)
    }
  }
  return [...inPanel, ...inPortals]
}

export function useOverlayOpenerCapture(
  open: boolean,
  panelRef: React.RefObject<HTMLElement | null>,
  openerRef: React.MutableRefObject<Element | null>
): void {
  const lastOutsideRef = React.useRef<Element | null>(null)

  const isInsideOwnPanel = (el: Element | null): boolean => {
    if (!(el instanceof HTMLElement)) return false
    const panel = panelRef.current
    if (!panel) return false
    return panel.contains(el)
  }

  const isInsideAnyOverlay = (el: Element | null): boolean => {
    if (!(el instanceof HTMLElement)) return false
    return !!el.closest(
      '[data-slot="dialog-content"], [data-slot="slide-over-panel"]'
    )
  }

  if (typeof document !== "undefined" && open) {
    const cur = openerRef.current as HTMLElement | null
    if (!cur?.isConnected) {
      const active = document.activeElement as HTMLElement | null
      if (
        active &&
        active !== document.body &&
        active.isConnected &&
        !isInsideOwnPanel(active)
      ) {
        openerRef.current = active
        lastOutsideRef.current = active
      }
    }
  }

  React.useEffect(() => {
    if (open || typeof document === "undefined") return
    const snapshot = (el: Element | null) => {
      if (!el || el === document.body || !(el as HTMLElement).isConnected) return
      if (isInsideOwnPanel(el)) return
      const panel = panelRef.current
      if (panel && panel.contains(el)) return
      lastOutsideRef.current = el
    }
    snapshot(document.activeElement)
    const onFocusIn = (e: FocusEvent) => snapshot(e.target as Element | null)
    document.addEventListener("focusin", onFocusIn)
    return () => document.removeEventListener("focusin", onFocusIn)
  }, [open, panelRef])

  React.useLayoutEffect(() => {
    if (!open || typeof document === "undefined") return
    const current = openerRef.current as HTMLElement | null
    if (current?.isConnected) return
    const candidate = lastOutsideRef.current as HTMLElement | null
    if (candidate?.isConnected && !isInsideOwnPanel(candidate)) {
      const panel = panelRef.current
      if (!panel || !panel.contains(candidate)) {
        openerRef.current = candidate
        return
      }
    }
    const active = document.activeElement
    const panel = panelRef.current
    const activeGuarded = panel
      ? isInsideOwnPanel(active as Element | null)
      : isInsideAnyOverlay(active as Element | null)
    if (
      active &&
      active !== document.body &&
      (active as HTMLElement).isConnected &&
      !activeGuarded &&
      !panelRef.current?.contains(active)
    ) {
      openerRef.current = active
    }
  }, [open, panelRef, openerRef])
}
