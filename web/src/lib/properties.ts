import { apiFetch } from "@/lib/api";

export interface PropertyVertex {
  lat: number;
  lng: number;
}

export interface MeasuredAreas {
  sqft: number;
  sqm: number;
  acres: number;
  perimeter_ft: number;
  vertices: number;
  method: string;
}

export interface Property {
  id: string;
  contact_id: string | null;
  address_line1: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  geo_lat: number | null;
  geo_lng: number | null;
  lot_area_sqft: number | null;
  measured_areas: MeasuredAreas | null;
  measurement_source: string | null;
  polygon: { type: string; points: PropertyVertex[] } | null;
  place_id: string | null;
  access_notes: string | null;
  notes: string | null;
  created_at: string | null;
}

export interface PropertyInput {
  contact_id?: string | null;
  address_line1?: string | null;
  city?: string | null;
  state?: string | null;
  postal_code?: string | null;
  geo_lat?: number | null;
  geo_lng?: number | null;
  place_id?: string | null;
  access_notes?: string | null;
  notes?: string | null;
}

export interface MeasureResult {
  property: Property;
  measurement: MeasuredAreas;
}

export interface QuoteOption {
  id: string;
  label: string;
  name: string | null;
  includes: string[];
  line_items: unknown;
  subtotal_cents: number;
  tax_cents: number;
  total_cents: number;
  is_recommended: boolean;
  sort_order: number;
}

export interface QuoteSummary {
  id: string;
  number: string;
  contact_id: string;
  title: string;
  status: string;
  total_cents: number;
  currency: string;
  meta: unknown;
}

export interface QuoteBundle {
  quote: QuoteSummary;
  options: QuoteOption[];
}

export function propertiesCacheKey(contactId: string): string {
  return `properties:property-section:${contactId}`;
}

function withSignal(signal?: AbortSignal): { signal: AbortSignal } | undefined {
  return signal ? { signal } : undefined;
}

export async function listProperties(
  contactId: string,
  signal?: AbortSignal
): Promise<Property[]> {
  const qs = new URLSearchParams({ contact_id: contactId });
  const data = await apiFetch<{ items: Property[] }>(
    `/api/v1/properties?${qs.toString()}`,
    withSignal(signal)
  );
  return data.items ?? [];
}

export async function createProperty(
  input: PropertyInput
): Promise<Property> {
  return apiFetch<Property>("/api/v1/properties", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getProperty(
  id: string,
  signal?: AbortSignal
): Promise<Property> {
  return apiFetch<Property>(
    `/api/v1/properties/${id}`,
    withSignal(signal)
  );
}

export async function updateProperty(
  id: string,
  input: PropertyInput
): Promise<Property> {
  return apiFetch<Property>(`/api/v1/properties/${id}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function measureProperty(
  id: string,
  points: PropertyVertex[]
): Promise<MeasureResult> {
  return apiFetch<MeasureResult>(`/api/v1/properties/${id}/measure`, {
    method: "POST",
    body: JSON.stringify({ points, source: "draw" }),
  });
}

export async function createPropertyQuote(id: string): Promise<QuoteBundle> {
  return apiFetch<QuoteBundle>(`/api/v1/properties/${id}/quote`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export async function getPropertyQuote(
  id: string,
  signal?: AbortSignal
): Promise<QuoteBundle> {
  return apiFetch<QuoteBundle>(
    `/api/v1/properties/${id}/quote`,
    withSignal(signal)
  );
}

export function propertyAddress(p: Property): string {
  const parts = [
    p.address_line1?.trim(),
    [p.city?.trim(), p.state?.trim()].filter(Boolean).join(", "),
    p.postal_code?.trim(),
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : "Unnamed site";
}

export function formatCents(cents: number, currency = "USD"): string {
  try {
    return (cents / 100).toLocaleString("en-US", {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    });
  } catch {
    return `$${(cents / 100).toFixed(2)}`;
  }
}
