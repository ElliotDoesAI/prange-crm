"use client"

import * as React from "react"
import { ChevronDown, Check } from "lucide-react"

import { cn } from "@/lib/utils"
import { FloatingPortal, useFloating } from "@/components/ui/floating"
import { registerEscapeLayer } from "@/components/ui/overlay-layers"

interface SelectContextValue {
  value: string | undefined
  setValue: (v: string) => void
  open: boolean
  requestOpen: (opts?: { keyboard?: boolean }) => void
  requestClose: (reason: "select" | "escape" | "tab" | "outside" | "hidden" | "toggle") => void
  disabled: boolean
  triggerRef: React.RefObject<HTMLButtonElement | null>
  triggerId: string
  listId: string
  registerLabel: (value: string, label: string) => void
  labels: Record<string, string>
  highlighted: string | undefined
  setHighlighted: (v: string | undefined, opts?: { focus?: boolean }) => void
  handleMenuKey: (e: React.KeyboardEvent) => void
  consumeKeyboardCommit: () => boolean
  focusHighlighted: React.MutableRefObject<boolean>
  pendingSeed: React.MutableRefObject<string | null>
  registerOption: (value: string, node: HTMLElement | null, disabled: boolean) => void
  optionOrder: React.MutableRefObject<string[]>
  optionDisabled: React.MutableRefObject<Map<string, boolean>>
}

const SelectContext = React.createContext<SelectContextValue | null>(null)

function useSelect() {
  const ctx = React.useContext(SelectContext)
  if (!ctx) throw new Error("Select components must be used within <Select>")
  return ctx
}

export function selectTextFromChildren(node: React.ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return ""
  if (typeof node === "string" || typeof node === "number") return String(node)
  if (Array.isArray(node)) return node.map(selectTextFromChildren).join("")
  if (React.isValidElement(node)) {
    return selectTextFromChildren((node.props as { children?: React.ReactNode }).children)
  }
  return ""
}

export function normalizeSelectLabel(s: string): string {
  return s.replace(/\s+/g, " ").trim()
}

interface SelectProps {
  value?: string
  defaultValue?: string
  onValueChange?: (v: string) => void
  disabled?: boolean
  children: React.ReactNode
}

function Select({ value: controlledValue, defaultValue, onValueChange, disabled, children }: SelectProps) {
  const [uncontrolled, setUncontrolled] = React.useState(defaultValue)
  const [open, setOpen] = React.useState(false)
  const [labels, setLabels] = React.useState<Record<string, string>>({})
  const [highlighted, setHighlightedState] = React.useState<string | undefined>(undefined)
  const triggerRef = React.useRef<HTMLButtonElement | null>(null)
  const focusHighlighted = React.useRef(false)
  const pendingSeed = React.useRef<string | null>(null)
  const optionOrder = React.useRef<string[]>([])
  const optionDisabled = React.useRef<Map<string, boolean>>(new Map())
  const optionNodes = React.useRef<Map<string, HTMLElement>>(new Map())
  const value = controlledValue ?? uncontrolled

  const registerOption = React.useCallback((v: string, node: HTMLElement | null, isDisabled: boolean) => {
    if (node) {
      if (!optionOrder.current.includes(v)) optionOrder.current.push(v)
      optionNodes.current.set(v, node)
    } else {
      optionNodes.current.delete(v)
      optionOrder.current = optionOrder.current.filter((x) => x !== v)
    }
    if (isDisabled) optionDisabled.current.set(v, true)
    else optionDisabled.current.delete(v)
  }, [])

  const setValue = React.useCallback(
    (v: string) => {
      if (controlledValue === undefined) setUncontrolled(v)
      onValueChange?.(v)
    },
    [controlledValue, onValueChange]
  )

  const registerLabel = React.useCallback((v: string, label: string) => {
    setLabels((prev) => (prev[v] === label ? prev : { ...prev, [v]: label }))
  }, [])

  const setHighlighted = React.useCallback(
    (v: string | undefined, opts?: { focus?: boolean }) => {
      if (opts?.focus) focusHighlighted.current = true
      setHighlightedState(v)
    },
    []
  )

  const requestOpen = React.useCallback(
    (opts?: { keyboard?: boolean }) => {
      if (disabled) return
      focusHighlighted.current = !!opts?.keyboard
      setHighlightedState((cur) => cur ?? value)
      setOpen(true)
    },
    [disabled, value]
  )

  const typeahead = React.useRef<{ buf: string; t: number }>({ buf: "", t: 0 })

  const keyboardCommit = React.useRef(false)
  const consumeKeyboardCommit = React.useCallback(() => {
    if (!keyboardCommit.current) return false
    keyboardCommit.current = false
    return true
  }, [])

  const jumpTypeahead = React.useCallback(() => {
    const buf = typeahead.current.buf
    if (!buf) return
    const order = optionOrder.current.filter((v) => !optionDisabled.current.get(v))
    const start = highlighted ? order.indexOf(highlighted) : -1
    for (let step = 1; step <= order.length; step++) {
      const v = order[(start + step) % order.length]
      const label = (labels[v] ?? v).toLowerCase()
      if (label.startsWith(buf)) {
        focusHighlighted.current = true
        setHighlightedState(v)
        return
      }
    }
  }, [highlighted, labels])

  const requestClose = React.useCallback(
    (reason: "select" | "escape" | "tab" | "outside" | "hidden" | "toggle") => {
      setOpen(false)
      focusHighlighted.current = false

      if (reason === "select" || reason === "escape") {
        const focusedAtClose = document.activeElement
        requestAnimationFrame(() => {

          if (document.activeElement !== focusedAtClose && document.activeElement !== document.body) return
          if (triggerRef.current?.isConnected) triggerRef.current.focus({ preventScroll: true })
        })
      }
    },
    []
  )
  const commitValue = React.useCallback(
    (v: string) => {
      if (optionDisabled.current.get(v)) return
      setValue(v)
      requestClose("select")
    },
    [setValue, requestClose]
  )

  const handleMenuKey = React.useCallback(
    (e: React.KeyboardEvent) => {
      if (e.defaultPrevented) return
      const order = optionOrder.current
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault()
        focusHighlighted.current = true
        setHighlightedState(
          moveHighlight(order, optionDisabled.current, highlighted, e.key === "ArrowDown" ? 1 : -1)
        )
      } else if (e.key === "Home") {
        e.preventDefault()
        focusHighlighted.current = true
        setHighlightedState(order.find((v) => !optionDisabled.current.get(v)))
      } else if (e.key === "End") {
        e.preventDefault()
        focusHighlighted.current = true
        setHighlightedState([...order].reverse().find((v) => !optionDisabled.current.get(v)))
      } else if (e.key === "Enter" || e.key === " ") {
        e.preventDefault()
        if (highlighted) {
          keyboardCommit.current = true
          commitValue(highlighted)
        }
      } else if (e.key === "Tab") {

        requestClose("tab")
      } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault()
        const now = Date.now()
        if (now - typeahead.current.t > 600) typeahead.current.buf = ""
        typeahead.current = { buf: (typeahead.current.buf + e.key).toLowerCase(), t: now }
        jumpTypeahead()
      }
    },
    [highlighted, commitValue, jumpTypeahead]
  )

  React.useEffect(() => {
    if (!open) return
    if (pendingSeed.current) {
      typeahead.current = { buf: pendingSeed.current.toLowerCase(), t: Date.now() }
      pendingSeed.current = null
      jumpTypeahead()
    }

  }, [open])

  const baseId = React.useId()
  const triggerId = `${baseId}-trigger`
  const listId = `${baseId}-list`
  const ctx = React.useMemo<SelectContextValue>(
    () => ({
      value,
      setValue,
      open,
      requestOpen,
      requestClose,
      disabled: !!disabled,
      triggerRef,
      triggerId,
      listId,
      registerLabel,
      labels,
      highlighted,
      setHighlighted,
      handleMenuKey,
      consumeKeyboardCommit,
      focusHighlighted,
      pendingSeed,
      registerOption,
      optionOrder,
      optionDisabled,
    }),

    [value, setValue, open, requestOpen, requestClose, disabled, registerLabel, labels, highlighted, setHighlighted, handleMenuKey, registerOption]
  )

  return (
    <SelectContext.Provider value={ctx}>
      <div className="relative">{children}</div>
    </SelectContext.Provider>
  )
}

function SelectTrigger({
  className,
  children,
  disabled: triggerDisabled,
  onClick,
  onKeyDown,
  id,
  ref: consumerRef,
  ...props
}: React.ComponentProps<"button">) {
  const { open, requestOpen, requestClose, triggerRef, triggerId, listId, disabled, pendingSeed, handleMenuKey, consumeKeyboardCommit } = useSelect()
  const disabledAll = disabled || triggerDisabled

  const setMergedRef = React.useCallback(
    (node: HTMLButtonElement | null) => {
      triggerRef.current = node
      if (typeof consumerRef === "function") consumerRef(node)
      else if (consumerRef && typeof consumerRef === "object") {
        ;(consumerRef as React.MutableRefObject<HTMLButtonElement | null>).current = node
      }
    },
    [triggerRef, consumerRef]
  )
  return (
    <button
      type="button"
      ref={setMergedRef}
      id={id ?? triggerId}
      data-slot="select-trigger"
      aria-haspopup="listbox"
      aria-expanded={open}
      aria-controls={listId}
      disabled={disabledAll}
      onClick={(e: React.MouseEvent<HTMLButtonElement>) => {
        onClick?.(e)

        if (e.defaultPrevented || disabledAll) return
        if (e.detail === 0 && consumeKeyboardCommit()) return
        if (open) requestClose("toggle")
        else requestOpen()
      }}
      onKeyDown={(e: React.KeyboardEvent<HTMLButtonElement>) => {
        onKeyDown?.(e)
        if (e.defaultPrevented || disabledAll) return
        if (open) {

          handleMenuKey(e)
          return
        }
        if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter" || e.key === " ") {
          e.preventDefault()
          requestOpen({ keyboard: true })
        } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
          e.preventDefault()

          pendingSeed.current = e.key
          requestOpen({ keyboard: true })
        }
      }}
      className={cn(
        "flex h-11 min-h-[44px] w-full items-center justify-between gap-2 rounded-[10px] border border-input bg-card px-3 py-2.5 text-sm outline-none transition-colors hover:border-field-hover focus-visible:border-accent-text focus-visible:ring-3 focus-visible:ring-accent-ring disabled:pointer-events-none disabled:opacity-50 [&>span]:truncate",
        className
      )}
      {...props}
    >
      {children}
      <ChevronDown className="size-4 shrink-0 text-muted-foreground" />
    </button>
  )
}

function SelectValue({ placeholder }: { placeholder?: string }) {
  const { value, labels } = useSelect()
  const display = value !== undefined ? labels[value] ?? value : undefined
  return (
    <span data-slot="select-value" className={cn(!display && "text-muted-foreground")}>
      {display ?? placeholder}
    </span>
  )
}

function moveHighlight(
  order: string[],
  disabledMap: Map<string, boolean>,
  current: string | undefined,
  dir: 1 | -1
): string | undefined {
  const enabled = order.filter((v) => !disabledMap.get(v))
  if (enabled.length === 0) return undefined
  const i = current ? enabled.indexOf(current) : -1
  if (i === -1) return dir === 1 ? enabled[0] : enabled[enabled.length - 1]
  return enabled[(i + dir + enabled.length) % enabled.length]
}

function SelectContent({ className, children, ...props }: React.ComponentProps<"div">) {
  const { open, requestClose, triggerRef, listId, triggerId, handleMenuKey } = useSelect()

  const { floatingRef, setFloating, style } = useFloating({ open, triggerRef, matchWidth: true })

  const layerKey = React.useId()
  const requestCloseRef = React.useRef(requestClose)
  requestCloseRef.current = requestClose
  React.useEffect(() => {
    if (!open) return
    return registerEscapeLayer(`select-${layerKey}`, () => requestCloseRef.current("escape"))
  }, [open, layerKey])

  React.useEffect(() => {
    if (!open) return
    const trigger = triggerRef.current
    let observer: IntersectionObserver | null = null
    if (trigger && typeof IntersectionObserver !== "undefined") {
      observer = new IntersectionObserver(
        (entries) => {
          if (entries[0] && !entries[0].isIntersecting) requestClose("hidden")
        },
        { threshold: 0 }
      )
      observer.observe(trigger)
    }
    const onVis = () => {
      if (document.visibilityState === "hidden") requestClose("hidden")
    }
    document.addEventListener("visibilitychange", onVis)
    return () => {
      observer?.disconnect()
      document.removeEventListener("visibilitychange", onVis)
    }
  }, [open, requestClose, triggerRef])

  React.useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node
      if (floatingRef.current?.contains(t)) return
      if (triggerRef.current?.contains(t)) return
      requestClose("outside")
    }
    document.addEventListener("pointerdown", onDown)
    return () => document.removeEventListener("pointerdown", onDown)
  }, [open, requestClose, triggerRef, floatingRef])

  const onMenuKeyDown = handleMenuKey

  return (
    <FloatingPortal>
      <div
        ref={setFloating}
        style={{ ...style, ...(open ? {} : { pointerEvents: "none", visibility: "hidden" as const }) }}
        role="listbox"
        id={listId}
        aria-labelledby={triggerId}
        aria-hidden={!open}
        inert={!open}
        data-slot="select-content"
        tabIndex={-1}
        onKeyDown={open ? onMenuKeyDown : undefined}
        className={cn(
          "z-[60] overflow-y-auto rounded-[10px] border border-rule-strong bg-popover p-1.5 text-popover-foreground shadow-md animate-in zoom-in-95",
          className
        )}
        {...props}
      >
        <SelectHighlightFocus ready={style.visibility !== "hidden"} />
        {children}
      </div>
    </FloatingPortal>
  )
}

function SelectHighlightFocus({ ready }: { ready: boolean }) {
  const { open, highlighted, focusHighlighted, listId } = useSelect()
  React.useEffect(() => {

    if (!ready || !open || !highlighted || !focusHighlighted.current) return
    focusHighlighted.current = false
    const el = document.getElementById(listId)?.querySelector<HTMLElement>(`[data-select-option="${CSS.escape(highlighted)}"]`)
    el?.focus({ preventScroll: true })
  })
  return null
}

function SelectItem({
  value,
  className,
  children,
  disabled: itemDisabled,
  onClick,
  ...props
}: React.ComponentProps<"div"> & { value: string; disabled?: boolean }) {
  const { value: selected, setValue, registerLabel, registerOption, highlighted, setHighlighted, requestClose } = useSelect()
  const active = selected === value
  const isHighlighted = highlighted === value

  const label = React.useMemo(() => normalizeSelectLabel(selectTextFromChildren(children)), [children])
  const { open } = useSelect()

  React.useEffect(() => {
    registerLabel(value, label || value)
  }, [value, label, registerLabel])

  const nodeRef = React.useRef<HTMLDivElement | null>(null)
  React.useEffect(() => {
    registerOption(value, nodeRef.current, !!itemDisabled)
    return () => registerOption(value, null, !!itemDisabled)
  }, [value, itemDisabled, registerOption])

  React.useEffect(() => {
    if (open && active && !itemDisabled) setHighlighted(value)

  }, [open])

  return (
    <div
      ref={nodeRef}
      role="option"
      aria-selected={active}
      aria-disabled={!!itemDisabled}
      data-slot="select-item"
      data-select-option={value}
      data-disabled={itemDisabled ? "true" : undefined}
      tabIndex={isHighlighted && !itemDisabled ? 0 : -1}
      onMouseMove={() => {
        if (!itemDisabled) setHighlighted(value)
      }}
      onClick={(e: React.MouseEvent<HTMLDivElement>) => {
        onClick?.(e)
        if (e.defaultPrevented || itemDisabled) return
        setValue(value)
        requestClose("select")
      }}
      onKeyDown={(e: React.KeyboardEvent<HTMLDivElement>) => {

        if ((e.key === "Enter" || e.key === " ") && !e.defaultPrevented && !itemDisabled) {
          e.preventDefault()
          setValue(value)
          requestClose("select")
        }
      }}
      className={cn(
        "flex min-h-[44px] cursor-pointer select-none items-center justify-between gap-2 rounded-lg px-3 py-2.5 text-sm outline-none transition-colors hover:bg-muted focus-visible:bg-muted",
        active && "bg-muted text-accent-text",
        isHighlighted && "bg-muted",
        itemDisabled && "pointer-events-none opacity-50",
        className
      )}
      {...props}
    >
      <span className="truncate">{children}</span>
      {active && <Check className="size-4 shrink-0 text-accent-text" />}
    </div>
  )
}

export { Select, SelectTrigger, SelectValue, SelectContent, SelectItem }
