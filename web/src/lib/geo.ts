"use client";
import { apiFetch } from "@/lib/api";
export interface GeoConfig {
  id: string;
  brand: string;
  aliases: string[];
  niche: string;
  state: string;
  domain: string;
  cities: string[];
  services: string[];
  competitors: string[];
  max_city_prompts: number;
  max_service_city_prompts: number;
  status: string;
}
export interface GeoConfigBody {
  brand: string;
  aliases: string[];
  niche: string;
  state: string;
  domain: string;
  cities: string[];
  services: string[];
  competitors: string[];
  max_city_prompts: number;
  max_service_city_prompts: number;
}
export type CompetitorCount = [string, number];
export interface GeoEngineSnapshot {
  engine: string;
  queries: number;
  presence_rate: number;
  avg_sov: number;
  citation_rate: number;
  avg_position: number | null;
  top_competitors: CompetitorCount[];
  as_of?: string;
}
export interface GeoOverview {
  engines: GeoEngineSnapshot[];
}
export interface GeoRun {
  id: string;
  engine: string;
  queries: number;
  presence_rate: number;
  avg_sov: number;
  citation_rate: number;
  avg_position: number | null;
  top_competitors: CompetitorCount[];
  created_at: string;
}
export interface GeoQueryResultRow {
  query: string;
  city: string;
  service: string;
  kind: string;
  brand_appeared: boolean;
  position: number | null;
  citation_present: boolean;
  sov: number;
  competitors_named: string[];
}
export interface GeoRunDetail {
  run: GeoRun;
  results: GeoQueryResultRow[];
}
export interface GeoRunResult {
  ran: boolean;
  reason?: string;
  prompts: number;
  runs: Array<{
    run_id: string;
    engine: string;
    queries: number;
    presence_rate: number;
    avg_sov: number;
    citation_rate: number;
    avg_position: number | null;
    top_competitors: CompetitorCount[];
  }>;
  engines?: string[];
}
export interface Core30Pillar {
  pillar: string;
  weight: number;
  a_looks_like: string;
}
export interface GeoLever {
  lever: string;
  detail: string;
}
export interface GeoChecklist {
  thesis: string;
  core30_pillars: Core30Pillar[];
  geo_levers: GeoLever[];
  grade_bands: string;
}
export const geoApi = {
  getConfig: () => apiFetch<GeoConfig | null>("/api/v1/geo/config"),
  putConfig: (body: GeoConfigBody) =>
    apiFetch<GeoConfig>("/api/v1/geo/config", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  run: (body?: { engines?: string[]; captures?: unknown[] }) =>
    apiFetch<GeoRunResult>("/api/v1/geo/run", {
      method: "POST",
      body: JSON.stringify(body ?? {}),
    }),
  overview: () => apiFetch<GeoOverview>("/api/v1/geo/overview"),
  runs: (engine?: string) =>
    apiFetch<{
      runs: GeoRun[];
    }>(
      `/api/v1/geo/runs${engine ? `?engine=${encodeURIComponent(engine)}` : ""}`,
    ),
  runDetail: (runId: string) =>
    apiFetch<GeoRunDetail>(`/api/v1/geo/runs/${runId}`),
  checklist: () =>
    apiFetch<{
      checklist: GeoChecklist;
    }>("/api/v1/geo/checklist"),
};
