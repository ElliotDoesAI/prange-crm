"use client";
import { useRef, useState } from "react";
import type { PropertyVertex } from "@/lib/properties";

const size = 512;
function project(point: PropertyVertex, zoom: number) {
  const world = 256 * 2 ** zoom;
  const latitude =
    (Math.max(-85.05, Math.min(85.05, point.lat)) * Math.PI) / 180;
  return {
    x: ((point.lng + 180) * world) / 360,
    y: ((1 - Math.asinh(Math.tan(latitude)) / Math.PI) * world) / 2,
  };
}
function unproject(x: number, y: number, zoom: number): PropertyVertex {
  const world = 256 * 2 ** zoom;
  return {
    lng: (((((x / world) * 360) % 360) + 360) % 360) - 180,
    lat:
      (Math.atan(
        Math.sinh(
          Math.PI * (1 - (2 * Math.max(0, Math.min(world, y))) / world),
        ),
      ) *
        180) /
      Math.PI,
  };
}

export function PropertyMapPicker({
  points,
  onPointsChange,
}: {
  points: PropertyVertex[];
  onPointsChange: (points: PropertyVertex[]) => void;
}) {
  const [center, setCenter] = useState<PropertyVertex>(
    points[0] ?? { lat: 0, lng: 0 },
  );
  const [zoom, setZoom] = useState(points.length ? 16 : 2);
  const origin = project(center, zoom);
  const left = origin.x - size / 2,
    top = origin.y - size / 2;
  const tileTemplate = process.env.NEXT_PUBLIC_PROPERTY_TILE_URL?.trim();
  const attribution = process.env.NEXT_PUBLIC_PROPERTY_TILE_ATTRIBUTION?.trim();
  const tiles = [];
  for (
    let x = Math.floor(left / 256);
    tileTemplate && x <= Math.floor((left + size) / 256);
    x++
  ) {
    for (
      let y = Math.max(0, Math.floor(top / 256));
      y < Math.min(2 ** zoom, Math.floor((top + size) / 256) + 1);
      y++
    ) {
      const column = ((x % 2 ** zoom) + 2 ** zoom) % 2 ** zoom;
      tiles.push(
        <image
          key={x + "-" + y}
          href={tileTemplate.replace("{z}", String(zoom)).replace("{x}", String(column)).replace("{y}", String(y))}
          x={x * 256 - left}
          y={y * 256 - top}
          width="256"
          height="256"
        />,
      );
    }
  }
  const gesture = useRef<{ index: number; x: number; y: number } | null>(null);
  function coords(event: React.PointerEvent<SVGSVGElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.left) * size) / rect.width,
      y: ((event.clientY - rect.top) * size) / rect.height,
    };
  }
  const projected = points.map((point) => project(point, zoom));
  return (
    <div>
      <div className="flex gap-3">
        <button
          type="button"
          disabled={zoom === 19}
          onClick={() => setZoom(zoom + 1)}
        >
          Zoom in
        </button>
        <button
          type="button"
          disabled={zoom === 1}
          onClick={() => setZoom(zoom - 1)}
        >
          Zoom out
        </button>
      </div>
      <svg
        aria-label="Property boundary map"
        viewBox="0 0 512 512"
        className="aspect-square w-full max-w-lg touch-none border"
        onPointerDown={(event) => {
          const node = event.target as Element;
          gesture.current = {
            ...coords(event),
            index: Number(node.getAttribute("data-point") ?? -1),
          };
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerCancel={() => {
          gesture.current = null;
        }}
        onPointerUp={(event) => {
          const start = gesture.current;
          if (!start) return;
          gesture.current = null;
          const end = coords(event);
          const value = unproject(left + end.x, top + end.y, zoom);
          if (start.index >= 0)
            onPointsChange(
              points.map((point, index) =>
                index === start.index ? value : point,
              ),
            );
          else if (Math.hypot(end.x - start.x, end.y - start.y) < 5)
            onPointsChange([...points, value]);
          else
            setCenter(
              unproject(
                origin.x - end.x + start.x,
                origin.y - end.y + start.y,
                zoom,
              ),
            );
        }}
      >
        {tiles}
        <polygon
          points={projected
            .map((p) => p.x - left + "," + (p.y - top))
            .join(" ")}
          fill="rgba(30,64,175,0.15)"
          stroke="currentColor"
        />
        {projected.map((p, i) => (
          <circle
            key={i}
            data-point={i}
            cx={p.x - left}
            cy={p.y - top}
            r="6"
            fill="currentColor"
          />
        ))}
      </svg>
      <p>
        Click to add a point. Drag a point to move it or drag the map to pan.{" "}
        {tileTemplate && attribution}
      </p>
    </div>
  );
}
