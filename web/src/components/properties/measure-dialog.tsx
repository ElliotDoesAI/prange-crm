"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { ChevronDown, Plus, Trash2 } from "lucide-react";

import { ApiError } from "@/lib/api";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import {
  measureProperty,
  propertyAddress,
  type MeasuredAreas,
  type Property,
  type PropertyVertex,
} from "@/lib/properties";

const PropertyMapPicker = dynamic(
  () =>
    import("@/components/properties/property-map-picker").then(
      (m) => m.PropertyMapPicker
    ),
  {
    ssr: false,
    loading: () => (
      <p className="mt-2 text-xs text-muted-foreground">Loading map…</p>
    ),
  }
);

function messageOf(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        const d = (parsed as { detail: unknown }).detail;
        if (Array.isArray(d)) {
          const parts = d.map((e) => {
            if (typeof e === "string") return e;
            if (e !== null && typeof e === "object") {
              const m = (e as { msg?: unknown }).msg;
              const loc = (e as { loc?: unknown }).loc;
              const where = Array.isArray(loc) ? `${loc.slice(1).join(".")}: ` : "";
              return typeof m === "string" ? where + m : JSON.stringify(e);
            }
            return String(e);
          });
          return parts.join("; ") || body || err.message;
        }
        return String(d);
      }
    } catch {

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

function parseNum(raw: string): number | null {
  const t = raw.trim();
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
}

interface DraftVertex {
  key: number;
  lat: string;
  lng: string;
}

let vertexSeq = 0;
function blankVertex(lat = "", lng = ""): DraftVertex {
  vertexSeq += 1;
  return { key: vertexSeq, lat, lng };
}

interface MeasureDialogProps {
  open: boolean;
  onClose: () => void;
  property: Property;
  onMeasured: (property: Property) => void;
}

function MeasurementReadout({ m }: { m: MeasuredAreas }) {
  return (
    <dl className="grid grid-cols-3 gap-2">
      <div className="rounded-lg border border-border bg-background px-3 py-2">
        <dt className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
          Lawn
        </dt>
        <dd className="text-sm font-semibold text-foreground">
          {m.sqft.toLocaleString()} sq ft
        </dd>
      </div>
      <div className="rounded-lg border border-border bg-background px-3 py-2">
        <dt className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
          Acres
        </dt>
        <dd className="text-sm font-semibold text-foreground">{m.acres}</dd>
      </div>
      <div className="rounded-lg border border-border bg-background px-3 py-2">
        <dt className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
          Edge
        </dt>
        <dd className="text-sm font-semibold text-foreground">
          {m.perimeter_ft.toLocaleString()} ft
        </dd>
      </div>
    </dl>
  );
}

export function MeasureDialog({
  open,
  onClose,
  property,
  onMeasured,
}: MeasureDialogProps) {
  const [vertices, setVertices] = React.useState<DraftVertex[]>([]);
  const [mapOpen, setMapOpen] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [formError, setFormError] = React.useState<string | null>(null);
  const [result, setResult] = React.useState<MeasuredAreas | null>(null);

  const wasOpen = React.useRef(false);
  React.useEffect(() => {
    if (!open || wasOpen.current) {
      wasOpen.current = open;
      return;
    }
    wasOpen.current = true;
    const raw = property.polygon as unknown;
    const ring: PropertyVertex[] =
      raw !== null &&
      typeof raw === "object" &&
      Array.isArray((raw as { points?: unknown }).points)
        ? (raw as { points: PropertyVertex[] }).points
        : [];
    const seeded =
      ring.length >= 3
        ? ring.map((v) => blankVertex(String(v.lat), String(v.lng)))
        : [blankVertex(), blankVertex(), blankVertex()];
    setVertices(seeded);
    setMapOpen(false);
    setSaving(false);
    setFormError(null);
    setResult(null);
  }, [open, property]);

  const parsed = vertices.map((v) => ({
    key: v.key,
    lat: parseNum(v.lat),
    lng: parseNum(v.lng),
  }));
  const validCount = parsed.filter((v) => v.lat !== null && v.lng !== null).length;
  const distinctCount = new Set(
    parsed
      .filter((v) => v.lat !== null && v.lng !== null)
      .map((v) => `${v.lat},${v.lng}`)
  ).size;
  const canSubmit = !saving && validCount >= 3 && distinctCount >= 3;

  const mapPoints: PropertyVertex[] = parsed
    .filter(
      (v): v is { key: number; lat: number; lng: number } =>
        v.lat !== null && v.lng !== null
    )
    .map(({ lat, lng }) => ({ lat, lng }));

  function handleMapPoints(next: PropertyVertex[]) {
    if (next.length === 0) {
      setVertices([blankVertex()]);
      return;
    }
    setVertices(
      next.map((p, i) => {
        const existing = vertices[i];
        return existing
          ? { ...existing, lat: String(p.lat), lng: String(p.lng) }
          : blankVertex(String(p.lat), String(p.lng));
      })
    );
  }

  function setVertex(key: number, field: "lat" | "lng", value: string) {
    setVertices((prev) =>
      prev.map((v) => (v.key === key ? { ...v, [field]: value } : v))
    );
  }

  function removeVertex(key: number) {
    setVertices((prev) => (prev.length <= 1 ? prev : prev.filter((v) => v.key !== key)));
  }

  async function handleMeasure() {
    if (saving) return;
    const points = parsed.filter(
      (v): v is { key: number; lat: number; lng: number } =>
        v.lat !== null && v.lng !== null
    );
    if (points.length < 3) {
      setFormError("Add at least 3 boundary points before measuring.");
      return;
    }
    if (new Set(points.map((p) => `${p.lat},${p.lng}`)).size < 3) {
      setFormError("Use at least 3 different points; duplicates have no area.");
      return;
    }
    setSaving(true);
    setFormError(null);
    try {
      const out = await measureProperty(
        property.id,
        points.map((p) => ({ lat: p.lat, lng: p.lng }))
      );
      setResult(out.measurement);
      onMeasured(out.property);
    } catch (err) {

      setFormError(messageOf(err));
    } finally {
      setSaving(false);
    }
  }

  const inputClass =
    "min-h-11 w-full rounded-lg border border-input bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      title="Measure lawn"
      subtitle={propertyAddress(property)}
      width="md"
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="min-h-11 rounded-lg border border-input px-4 text-sm text-foreground hover:bg-muted disabled:opacity-50"
          >
            Close
          </button>
          <button
            type="button"
            onClick={handleMeasure}
            disabled={!canSubmit}
            className="min-h-11 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
          >
            {saving ? "Measuring…" : "Measure"}
          </button>
        </>
      }
    >
      <div className="rounded-xl border border-border bg-muted/30 p-4">
        <p className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
          Boundary points ({validCount} of {vertices.length} filled)
        </p>
        <p className="mt-1 text-xs text-muted-foreground">
          Type each corner of the lawn as latitude + longitude, or open the
          map picker below to click the boundary. Both edit the same points.
        </p>
        <div className="mt-2 space-y-2">
          {vertices.map((v, i) => (
            <div key={v.key} className="flex items-center gap-2">
              <span className="w-6 shrink-0 text-xs text-muted-foreground">
                {i + 1}
              </span>
              <label className="min-w-0 flex-1">
                <span className="sr-only">Point {i + 1} latitude</span>
                <input
                  className={inputClass}
                  value={v.lat}
                  onChange={(e) => setVertex(v.key, "lat", e.target.value)}
                  placeholder="Latitude"
                  inputMode="decimal"
                />
              </label>
              <label className="min-w-0 flex-1">
                <span className="sr-only">Point {i + 1} longitude</span>
                <input
                  className={inputClass}
                  value={v.lng}
                  onChange={(e) => setVertex(v.key, "lng", e.target.value)}
                  placeholder="Longitude"
                  inputMode="decimal"
                />
              </label>
              <button
                type="button"
                onClick={() => removeVertex(v.key)}
                disabled={vertices.length <= 1}
                aria-label={`Remove point ${i + 1}`}
                className="flex size-11 shrink-0 items-center justify-center rounded-lg border border-input text-muted-foreground hover:bg-muted disabled:opacity-40"
              >
                <Trash2 className="size-4" />
              </button>
            </div>
          ))}
        </div>
        <button
          type="button"
          onClick={() => setVertices((prev) => [...prev, blankVertex()])}
          className="mt-2 flex min-h-11 items-center gap-1.5 rounded-lg border border-dashed border-input px-3 text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <Plus className="size-4" /> Add point
        </button>
        <div className="mt-3 border-t border-border pt-2">
          <button
            type="button"
            onClick={() => setMapOpen((v) => !v)}
            aria-expanded={mapOpen}
            aria-controls="property-map-picker"
            className="flex min-h-11 w-full items-center gap-1.5 rounded-lg px-2 text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <ChevronDown
              className={`size-4 transition-transform ${mapOpen ? "rotate-180" : ""}`}
            />
            {mapOpen ? "Hide map picker" : "Show map picker"}
          </button>
          {mapOpen ? (
            <div id="property-map-picker" className="mt-2">
              <PropertyMapPicker
                points={mapPoints}
                onPointsChange={handleMapPoints}
              />
            </div>
          ) : (
            <p className="mt-1 px-2 text-xs text-muted-foreground">
              The typed list above is all you need; open the map only if you
              want to click the boundary. Nothing extra loads until you do.
            </p>
          )}
        </div>
      </div>

      {(result ?? property.measured_areas) && (
        <div className="mt-3 rounded-xl border border-border bg-muted/30 p-4">
          <p className="text-[0.7rem] font-medium uppercase tracking-wide text-muted-foreground">
            {result ? "New measurement" : "Stored measurement"}
          </p>
          <div className="mt-2">
            <MeasurementReadout m={(result ?? property.measured_areas)!} />
          </div>
          {property.measurement_source && (
            <p className="mt-1 text-xs text-muted-foreground">
              Source: {property.measurement_source}
            </p>
          )}
        </div>
      )}

      {formError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {formError}
        </p>
      )}
    </SlideOverPanel>
  );
}
