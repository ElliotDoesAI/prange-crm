"use client"

import * as React from "react"
import { createPortal } from "react-dom"
import { CheckCircle2, XCircle, Info, X } from "lucide-react"

import { cn } from "@/lib/utils"

type ToastVariant = "default" | "success" | "error"

interface ToastItem {
  id: number
  message: string
  description?: string
  variant: ToastVariant
}

type Listener = (toasts: ToastItem[]) => void

let toasts: ToastItem[] = []
let listeners: Listener[] = []
let counter = 0

function emit() {
  for (const l of listeners) l(toasts)
}

function push(message: string, variant: ToastVariant, description?: string) {
  const id = ++counter
  toasts = [...toasts, { id, message, variant, description }]
  emit()
  setTimeout(() => {
    toasts = toasts.filter((t) => t.id !== id)
    emit()
  }, 4000)
}

function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id)
  emit()
}

export const toast = Object.assign(
  (message: string, opts?: { description?: string }) => push(message, "default", opts?.description),
  {
    success: (message: string, opts?: { description?: string }) =>
      push(message, "success", opts?.description),
    error: (message: string, opts?: { description?: string }) =>
      push(message, "error", opts?.description),
  }
)

function ToastIcon({ variant }: { variant: ToastVariant }) {
  if (variant === "success") return <CheckCircle2 className="size-4 text-emerald-600" />
  if (variant === "error") return <XCircle className="size-4 text-destructive" />
  return <Info className="size-4 text-primary" />
}

export function Toaster() {
  const [items, setItems] = React.useState<ToastItem[]>(toasts)
  const [mounted, setMounted] = React.useState(false)

  React.useEffect(() => {
    setMounted(true)
    const listener: Listener = (next) => setItems([...next])
    listeners.push(listener)
    return () => {
      listeners = listeners.filter((l) => l !== listener)
    }
  }, [])

  if (!mounted) return null

  return createPortal(
    <div className="pointer-events-none fixed bottom-4 right-4 z-[100] flex w-full max-w-sm flex-col gap-2">
      {items.map((t) => (
        <div
          key={t.id}
          className={cn(
            "pointer-events-auto flex items-start gap-3 rounded-lg border bg-card p-3 shadow-lg animate-in fade-in slide-in-from-bottom-2",
            t.variant === "error" ? "border-destructive/30" : "border-border"
          )}
        >
          <ToastIcon variant={t.variant} />
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium text-foreground">{t.message}</p>
            {t.description && (
              <p className="mt-0.5 text-xs text-muted-foreground">{t.description}</p>
            )}
          </div>
          <button
            type="button"
            onClick={() => dismiss(t.id)}
            className="text-muted-foreground transition-colors hover:text-foreground"
            aria-label="Dismiss"
          >
            <X className="size-3.5" />
          </button>
        </div>
      ))}
    </div>,
    document.body
  )
}
