"use client"

import * as React from "react"
import { Loader2 } from "lucide-react"

import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog"

export interface ConfirmDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description?: React.ReactNode

  confirmLabel?: string
  cancelLabel?: string

  destructive?: boolean

  onConfirm: () => void | Promise<void>

  confirmValue?: string

  confirmValueLabel?: string
}

function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  cancelLabel = "Cancel",
  destructive = false,
  onConfirm,
  confirmValue,
  confirmValueLabel,
}: ConfirmDialogProps) {
  const [typed, setTyped] = React.useState("")
  const [submitting, setSubmitting] = React.useState(false)
  const requiresTyping = typeof confirmValue === "string" && confirmValue.length > 0
  const canConfirm = !requiresTyping || typed === confirmValue

  React.useEffect(() => {
    if (open) {
      setTyped("")
      setSubmitting(false)
    }
  }, [open])

  const handleConfirm = async () => {
    if (!canConfirm || submitting) return
    setSubmitting(true)
    try {
      await onConfirm()
      onOpenChange(false)
    } catch {

    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>

        {requiresTyping && (
          <div className="space-y-1.5">
            <Label htmlFor="confirm-dialog-type-value">
              {confirmValueLabel ?? `Type "${confirmValue}" to confirm`}
            </Label>
            <Input
              id="confirm-dialog-type-value"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              placeholder={confirmValue}
              autoComplete="off"
              autoFocus
            />
          </div>
        )}

        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={submitting}
          >
            {cancelLabel}
          </Button>
          <Button
            type="button"
            variant={destructive ? "destructive" : "default"}
            onClick={handleConfirm}
            disabled={!canConfirm || submitting}
            className={cn(destructive && "gap-1.5")}
          >
            {submitting && <Loader2 className="size-4 animate-spin" />}
            {confirmLabel ?? (destructive ? "Delete" : "Confirm")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export { ConfirmDialog }
