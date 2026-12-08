"use client"

import * as React from "react"
import { Plus, Trash2, X } from "lucide-react"

import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { PillBadge } from "@/components/ui/pill-badge"
import {
  type FilterCondition,
  type FilterFieldRegistry,
  type FilterGroup,
  type FilterQuery,
  fieldDef,
  newCondition,
  newGroup,
  operatorsFor,
} from "@/lib/smart-list"

interface FilterPanelProps {
  registry: FilterFieldRegistry
  query: FilterQuery
  onChange: (query: FilterQuery) => void
  className?: string
}

export function FilterPanel({
  registry,
  query,
  onChange,
  className,
}: FilterPanelProps) {
  const firstField = registry[0]
  const firstOp = firstField ? operatorsFor(registry, firstField.key)[0]?.op : undefined

  const addGroup = () => {
    if (!firstField || !firstOp) return
    onChange({
      groups: [...query.groups, newGroup(newCondition(firstField.key, firstOp))],
    })
  }

  const updateGroup = (groupId: string, next: FilterGroup) => {
    onChange({
      groups: query.groups.map((g) => (g.id === groupId ? next : g)),
    })
  }

  const removeGroup = (groupId: string) => {
    onChange({ groups: query.groups.filter((g) => g.id !== groupId) })
  }

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      {query.groups.map((group, gi) => (
        <React.Fragment key={group.id}>
          {gi > 0 && (
            <div className="flex items-center gap-2">
              <span className="h-px flex-1 bg-border" />
              <PillBadge tone="primary" size="sm">
                OR
              </PillBadge>
              <span className="h-px flex-1 bg-border" />
            </div>
          )}
          <GroupEditor
            registry={registry}
            group={group}
            onChange={(next) => updateGroup(group.id, next)}
            onRemove={() => removeGroup(group.id)}
          />
        </React.Fragment>
      ))}

      <div>
        <Button variant="outline" size="sm" onClick={addGroup}>
          <Plus className="size-3.5" /> {query.groups.length === 0 ? "Add filter" : "OR group"}
        </Button>
      </div>
    </div>
  )
}

function GroupEditor({
  registry,
  group,
  onChange,
  onRemove,
}: {
  registry: FilterFieldRegistry
  group: FilterGroup
  onChange: (group: FilterGroup) => void
  onRemove: () => void
}) {
  const firstField = registry[0]
  const firstOp = firstField ? operatorsFor(registry, firstField.key)[0]?.op : undefined

  const addCondition = () => {
    if (!firstField || !firstOp) return
    onChange({
      ...group,
      conditions: [...group.conditions, newCondition(firstField.key, firstOp)],
    })
  }

  const updateCondition = (id: string, next: FilterCondition) => {
    onChange({
      ...group,
      conditions: group.conditions.map((c) => (c.id === id ? next : c)),
    })
  }

  const removeCondition = (id: string) => {
    const remaining = group.conditions.filter((c) => c.id !== id)
    if (remaining.length === 0) {
      onRemove()
      return
    }
    onChange({ ...group, conditions: remaining })
  }

  return (
    <div className="rounded-lg border border-border bg-muted/30 p-2.5">
      <div className="flex flex-col gap-2">
        {group.conditions.map((cond, ci) => (
          <div key={cond.id} className="flex items-center gap-1.5">
            <span className="w-9 shrink-0 text-center text-xs font-semibold uppercase text-muted-foreground">
              {ci === 0 ? "Where" : "And"}
            </span>
            <ConditionRow
              registry={registry}
              condition={cond}
              onChange={(next) => updateCondition(cond.id, next)}
              onRemove={() => removeCondition(cond.id)}
            />
          </div>
        ))}
      </div>
      <div className="mt-2 flex items-center justify-between pl-9">
        <button
          type="button"
          onClick={addCondition}
          className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
        >
          <Plus className="size-3" /> Add condition
        </button>
        <button
          type="button"
          onClick={onRemove}
          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-destructive"
          aria-label="Remove group"
        >
          <Trash2 className="size-3" /> Remove group
        </button>
      </div>
    </div>
  )
}

function ConditionRow({
  registry,
  condition,
  onChange,
  onRemove,
}: {
  registry: FilterFieldRegistry
  condition: FilterCondition
  onChange: (condition: FilterCondition) => void
  onRemove: () => void
}) {
  const def = fieldDef(registry, condition.field)
  const operators = operatorsFor(registry, condition.field)
  const opMeta = operators.find((o) => o.op === condition.op) ?? operators[0]

  const onFieldChange = (fieldKey: string) => {
    const ops = operatorsFor(registry, fieldKey)
    onChange({ ...condition, field: fieldKey, op: ops[0]?.op ?? condition.op, value: null })
  }

  return (
    <div className="flex flex-1 items-center gap-1.5">

      <Select value={condition.field} onValueChange={onFieldChange}>
        <SelectTrigger className="h-8 w-40 text-xs">
          <SelectValue placeholder="Field" />
        </SelectTrigger>
        <SelectContent>
          {registry.map((f) => (
            <SelectItem key={f.key} value={f.key}>
              {f.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      <Select
        value={condition.op}
        onValueChange={(op) => onChange({ ...condition, op: op as FilterCondition["op"] })}
      >
        <SelectTrigger className="h-8 w-32 text-xs">
          <SelectValue placeholder="Operator" />
        </SelectTrigger>
        <SelectContent>
          {operators.map((o) => (
            <SelectItem key={o.op} value={o.op}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      {opMeta?.needsValue && (
        <ValueInput def={def} condition={condition} isRangeOperator={opMeta.range} onChange={onChange} />
      )}

      <button
        type="button"
        onClick={onRemove}
        className="ml-auto shrink-0 rounded p-1 text-muted-foreground hover:bg-muted hover:text-destructive"
        aria-label="Remove condition"
      >
        <X className="size-3.5" />
      </button>
    </div>
  )
}

function ValueInput({
  def,
  condition,
  isRangeOperator,
  onChange,
}: {
  def: ReturnType<typeof fieldDef>
  condition: FilterCondition
  isRangeOperator?: boolean
  onChange: (condition: FilterCondition) => void
}) {

  if (def && (def.type === "tags" || def.type === "enum") && def.options) {
    const selected = new Set(
      Array.isArray(condition.value) ? (condition.value as string[]) : []
    )
    const toggle = (value: string) => {
      const next = new Set(selected)
      if (next.has(value)) next.delete(value)
      else next.add(value)
      onChange({ ...condition, value: Array.from(next) })
    }
    return (
      <div className="flex flex-1 flex-wrap items-center gap-1">
        {def.options.map((opt) => {
          const on = selected.has(opt.value)
          return (
            <button
              key={opt.value}
              type="button"
              onClick={() => toggle(opt.value)}
              className={cn(
                "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium transition-colors",
                on
                  ? "bg-primary text-primary-foreground"
                  : "bg-card text-muted-foreground ring-1 ring-inset ring-border hover:text-foreground"
              )}
            >
              {opt.label}
              {opt.count !== undefined && (
                <span className={cn("tabular-nums", on ? "opacity-80" : "opacity-60")}>
                  {opt.count}
                </span>
              )}
            </button>
          )
        })}
        {def.options.length === 0 && (
          <span className="text-xs text-muted-foreground">No options</span>
        )}
      </div>
    )
  }

  const inputType = def?.type === "number" ? "number" : def?.type === "date" ? "date" : "text"

  if (isRangeOperator) {
    const arr = Array.isArray(condition.value) ? (condition.value as string[]) : ["", ""]
    return (
      <div className="flex flex-1 items-center gap-1">
        <Input
          type={inputType}
          value={arr[0] ?? ""}
          onChange={(e) => onChange({ ...condition, value: [e.target.value, arr[1] ?? ""] })}
          className="h-8 text-xs"
          placeholder="From"
        />
        <span className="text-xs text-muted-foreground">-</span>
        <Input
          type={inputType}
          value={arr[1] ?? ""}
          onChange={(e) => onChange({ ...condition, value: [arr[0] ?? "", e.target.value] })}
          className="h-8 text-xs"
          placeholder="To"
        />
      </div>
    )
  }

  return (
    <Input
      type={inputType}
      value={typeof condition.value === "string" ? condition.value : ""}
      onChange={(e) => onChange({ ...condition, value: e.target.value })}
      className="h-8 flex-1 text-xs"
      placeholder="Value"
    />
  )
}
