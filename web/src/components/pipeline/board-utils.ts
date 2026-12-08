import { ApiError, getActiveOrgId } from "@/lib/api";

export interface OpportunityContact {
  id: string;
  full_name: string | null;
  phone: string | null;
  email: string | null;
  company: string | null;
  source: string | null;
  tags: string[];
  dnc: boolean;
}

export interface Opportunity {
  id: string;
  title: string;
  value: number | null;
  status: string;
  position: number;
  updated_at?: string | null;
  contact: OpportunityContact | null;

  forecast_probability?: number | null;
  lost_reason_id?: string | null;
}

export interface BoardStage {
  id: string;
  name: string;
  position: number;
  opportunities: Opportunity[];

  win_probability?: number | null;
  weighted_forecast?: number | null;
}

export interface Board {
  pipeline: { id: string; name: string };
  stages: BoardStage[];

  weighted_forecast_total?: number | null;
}

export interface ContactSearchResult {
  id: string;
  full_name: string | null;
  phone: string | null;
  company: string | null;
}

export function mapBoardOpp(
  b: Board,
  oppId: string,
  fn: (o: Opportunity) => Opportunity
): Board {
  return {
    ...b,
    stages: b.stages.map((s) => ({
      ...s,
      opportunities: s.opportunities.map((o) => (o.id === oppId ? fn(o) : o)),
    })),
  };
}

export function formatCurrency(value: number | null): string | null {
  if (value === null || value === undefined) return null;
  return value.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  });
}

export const STAGE_ACCENTS = [
  "bg-sky-400",
  "bg-violet-400",
  "bg-amber-400",
  "bg-emerald-400",
  "bg-cyan-400",
  "bg-teal-400",
  "bg-indigo-400",
  "bg-orange-400",
];

export type OppSort =
  | "manual"
  | "value_desc"
  | "value_asc"
  | "updated_desc"
  | "name_asc";

export const OPP_SORTS: { value: OppSort; label: string }[] = [
  { value: "manual", label: "Manual order" },
  { value: "value_desc", label: "Value: high → low" },
  { value: "value_asc", label: "Value: low → high" },
  { value: "updated_desc", label: "Recently updated" },
  { value: "name_asc", label: "Name: A → Z" },
];

const OPP_SORT_KEY = "pipeline_opp_sort";

export function loadOppSort(): OppSort {
  if (typeof window === "undefined") return "manual";
  const org = getActiveOrgId() ?? "anon";
  const raw = window.localStorage.getItem(`${OPP_SORT_KEY}:${org}`);
  return OPP_SORTS.some((s) => s.value === raw) ? (raw as OppSort) : "manual";
}

export function saveOppSort(sort: OppSort): void {
  if (typeof window === "undefined") return;
  const org = getActiveOrgId() ?? "anon";
  window.localStorage.setItem(`${OPP_SORT_KEY}:${org}`, sort);
}

export function sortOpps(opps: Opportunity[], sort: OppSort): Opportunity[] {
  if (sort === "manual") return opps;
  const copy = [...opps];
  switch (sort) {
    case "value_desc":
      return copy.sort((a, b) => (b.value ?? 0) - (a.value ?? 0));
    case "value_asc":
      return copy.sort((a, b) => (a.value ?? 0) - (b.value ?? 0));
    case "updated_desc":
      return copy.sort(
        (a, b) =>
          new Date(b.updated_at ?? 0).getTime() -
          new Date(a.updated_at ?? 0).getTime()
      );
    case "name_asc":
      return copy.sort((a, b) =>
        (a.contact?.company || a.contact?.full_name || a.title).localeCompare(
          b.contact?.company || b.contact?.full_name || b.title
        )
      );
    default:
      return copy;
  }
}

export interface PipelineSummary {
  id: string;
  name: string;
  is_default: boolean;
  stages: PipelineStageSummary[];
}

export interface PipelineStageSummary {
  id: string;
  name: string;
  position: number;

  win_probability?: number | null;
}
