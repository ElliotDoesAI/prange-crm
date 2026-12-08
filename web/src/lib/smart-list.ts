import { getActiveOrgId } from "@/lib/api"

export type FilterValueType = "string" | "number" | "date" | "tags" | "boolean" | "enum"

export type FilterOperator =
  | "is"
  | "is_not"
  | "contains"
  | "not_contains"
  | "any_of"
  | "none_of"
  | "empty"
  | "not_empty"
  | "eq"
  | "neq"
  | "gt"
  | "gte"
  | "lt"
  | "lte"
  | "between"
  | "is_true"
  | "is_false"

export interface OperatorMeta {
  op: FilterOperator
  label: string

  needsValue: boolean

  range?: boolean
}

export const OPERATORS_BY_TYPE: Record<FilterValueType, OperatorMeta[]> = {
  string: [
    { op: "is", label: "Is", needsValue: true },
    { op: "is_not", label: "Is not", needsValue: true },
    { op: "contains", label: "Contains", needsValue: true },
    { op: "not_contains", label: "Does not contain", needsValue: true },
    { op: "empty", label: "Is empty", needsValue: false },
    { op: "not_empty", label: "Is not empty", needsValue: false },
  ],
  number: [
    { op: "eq", label: "=", needsValue: true },
    { op: "neq", label: "≠", needsValue: true },
    { op: "gt", label: ">", needsValue: true },
    { op: "gte", label: "≥", needsValue: true },
    { op: "lt", label: "<", needsValue: true },
    { op: "lte", label: "≤", needsValue: true },
    { op: "between", label: "Between", needsValue: true, range: true },
    { op: "empty", label: "Is empty", needsValue: false },
    { op: "not_empty", label: "Is not empty", needsValue: false },
  ],
  date: [
    { op: "eq", label: "On", needsValue: true },
    { op: "gt", label: "After", needsValue: true },
    { op: "lt", label: "Before", needsValue: true },
    { op: "between", label: "Between", needsValue: true, range: true },
    { op: "empty", label: "Is empty", needsValue: false },
    { op: "not_empty", label: "Is not empty", needsValue: false },
  ],
  tags: [
    { op: "any_of", label: "Is any of", needsValue: true },
    { op: "none_of", label: "Is none of", needsValue: true },
    { op: "empty", label: "Has no tags", needsValue: false },
    { op: "not_empty", label: "Has tags", needsValue: false },
  ],
  enum: [
    { op: "is", label: "Is", needsValue: true },
    { op: "is_not", label: "Is not", needsValue: true },
    { op: "any_of", label: "Is any of", needsValue: true },
    { op: "none_of", label: "Is none of", needsValue: true },
  ],
  boolean: [
    { op: "is_true", label: "Is true", needsValue: false },
    { op: "is_false", label: "Is false", needsValue: false },
  ],
}

export interface FilterFieldDef {

  key: string
  label: string
  type: FilterValueType

  options?: { value: string; label: string; count?: number }[]

  serverPushable?: boolean
}

export type FilterFieldRegistry = FilterFieldDef[]

export interface FilterCondition {
  id: string
  field: string
  op: FilterOperator

  value?: string | string[] | [string, string] | null
}

export interface FilterGroup {
  id: string

  conditions: FilterCondition[]
}

export interface FilterQuery {

  groups: FilterGroup[]
}

export const EMPTY_QUERY: FilterQuery = { groups: [] }

let _idSeq = 0
export function nextId(prefix = "f"): string {
  _idSeq += 1
  return `${prefix}_${Date.now().toString(36)}_${_idSeq}`
}

export function newCondition(field: string, op: FilterOperator): FilterCondition {
  return { id: nextId("c"), field, op, value: null }
}

export function newGroup(condition?: FilterCondition): FilterGroup {
  return { id: nextId("g"), conditions: condition ? [condition] : [] }
}

export function countConditions(query: FilterQuery): number {
  return query.groups.reduce((acc, g) => acc + g.conditions.length, 0)
}

export function operatorsFor(
  registry: FilterFieldRegistry,
  fieldKey: string
): OperatorMeta[] {
  const def = registry.find((f) => f.key === fieldKey)
  return def ? OPERATORS_BY_TYPE[def.type] : []
}

export function fieldDef(
  registry: FilterFieldRegistry,
  fieldKey: string
): FilterFieldDef | undefined {
  return registry.find((f) => f.key === fieldKey)
}

export interface SerializedQuery {

  params: Record<string, string>

  clientSide: FilterCondition[]
}

export function serializeContactsQuery(query: FilterQuery): SerializedQuery {
  const params: Record<string, string> = {}
  const clientSide: FilterCondition[] = []

  const groups = query.groups.filter((g) => g.conditions.length > 0)
  const flat = groups.length <= 1

  for (const group of groups) {
    for (const cond of group.conditions) {
      if (!flat) {
        clientSide.push(cond)
        continue
      }
      const pushed = pushContactCondition(cond, params)
      if (!pushed) clientSide.push(cond)
    }
  }

  return { params, clientSide }
}

const SEARCHABLE_TEXT_FIELDS = new Set(["name", "email", "phone", "company"])

function pushContactCondition(
  cond: FilterCondition,
  params: Record<string, string>
): boolean {

  if (
    SEARCHABLE_TEXT_FIELDS.has(cond.field) &&
    (cond.op === "contains" || cond.op === "is") &&
    typeof cond.value === "string" &&
    cond.value.trim() &&
    !params.q
  ) {
    params.q = cond.value.trim()
    return true
  }

  if (cond.field === "tags" && cond.op === "any_of" && !params.tag) {
    const v = Array.isArray(cond.value) ? cond.value[0] : cond.value
    if (typeof v === "string" && v) {
      params.tag = v
      return true
    }
  }
  return false
}

function getFieldValue(row: Record<string, unknown>, field: string): unknown {

  if (field in row) return row[field]
  if (field === "name") return row.full_name ?? row.first_name ?? null
  return null
}

function asString(v: unknown): string {
  if (v == null) return ""
  if (Array.isArray(v)) return v.join(" ")
  return String(v)
}

export function evalCondition(
  cond: FilterCondition,
  row: Record<string, unknown>
): boolean {
  const raw = getFieldValue(row, cond.field)
  const text = asString(raw).toLowerCase()
  const v = cond.value
  const single = (Array.isArray(v) ? v[0] : v) ?? ""
  const singleStr = String(single).toLowerCase()

  switch (cond.op) {
    case "is":
      return text === singleStr
    case "is_not":
      return text !== singleStr
    case "contains":
      return text.includes(singleStr)
    case "not_contains":
      return !text.includes(singleStr)
    case "empty":
      return raw == null || (Array.isArray(raw) ? raw.length === 0 : text === "")
    case "not_empty":
      return !(raw == null || (Array.isArray(raw) ? raw.length === 0 : text === ""))
    case "any_of": {
      const wanted = (Array.isArray(v) ? v : [v]).map((x) => String(x).toLowerCase())
      const have = Array.isArray(raw) ? raw.map((x) => String(x).toLowerCase()) : [text]
      return wanted.some((w) => have.includes(w))
    }
    case "none_of": {
      const wanted = (Array.isArray(v) ? v : [v]).map((x) => String(x).toLowerCase())
      const have = Array.isArray(raw) ? raw.map((x) => String(x).toLowerCase()) : [text]
      return !wanted.some((w) => have.includes(w))
    }
    case "is_true":
      return raw === true
    case "is_false":
      return raw === false || raw == null
    case "eq":
    case "neq":
    case "gt":
    case "gte":
    case "lt":
    case "lte":
    case "between": {
      const n = Number(raw)
      if (Number.isNaN(n)) return false
      if (cond.op === "between" && Array.isArray(v)) {
        return n >= Number(v[0]) && n <= Number(v[1])
      }
      const cmp = Number(single)
      if (Number.isNaN(cmp)) return false
      if (cond.op === "eq") return n === cmp
      if (cond.op === "neq") return n !== cmp
      if (cond.op === "gt") return n > cmp
      if (cond.op === "gte") return n >= cmp
      if (cond.op === "lt") return n < cmp
      if (cond.op === "lte") return n <= cmp
      return true
    }
    default:
      return true
  }
}

export function applyClientSide<T extends object>(
  rows: T[],
  clientSide: FilterCondition[]
): T[] {
  if (clientSide.length === 0) return rows
  return rows.filter((row) =>
    clientSide.every((c) => evalCondition(c, row as Record<string, unknown>))
  )
}

export function applyQuery<T extends object>(rows: T[], query: FilterQuery): T[] {
  const groups = query.groups.filter((g) => g.conditions.length > 0)
  if (groups.length === 0) return rows
  return rows.filter((row) =>
    groups.some((g) =>
      g.conditions.every((c) => evalCondition(c, row as Record<string, unknown>))
    )
  )
}

export interface SavedView {
  id: string
  name: string
  query: FilterQuery
}

function savedViewsKey(object: string): string {
  return `smartlist_views::${object}::${getActiveOrgId() ?? "none"}`
}

export function loadSavedViews(object: string): SavedView[] {
  if (typeof window === "undefined") return []
  try {
    const raw = window.localStorage.getItem(savedViewsKey(object))
    return raw ? (JSON.parse(raw) as SavedView[]) : []
  } catch {
    return []
  }
}

export function persistSavedViews(object: string, views: SavedView[]): void {
  if (typeof window === "undefined") return
  try {
    window.localStorage.setItem(savedViewsKey(object), JSON.stringify(views))
  } catch {

  }
}

export function saveView(object: string, name: string, query: FilterQuery): SavedView {
  const views = loadSavedViews(object)
  const view: SavedView = { id: nextId("v"), name, query }
  persistSavedViews(object, [...views, view])
  return view
}

export function deleteView(object: string, id: string): SavedView[] {
  const next = loadSavedViews(object).filter((v) => v.id !== id)
  persistSavedViews(object, next)
  return next
}
