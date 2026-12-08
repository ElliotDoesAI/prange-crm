"use client";

import * as React from "react";

import { cn } from "@/lib/utils";

export interface LineSeries {
  label: string;

  points: number[];

  color?: string;

  area?: boolean;
}

interface LineChartProps {
  series: LineSeries[];

  xLabels: string[];
  height?: number;
  className?: string;
  formatValue?: (v: number) => string;

  legend?: boolean;
}

const PAD = { top: 12, right: 12, bottom: 22, left: 44 };

export function LineChart({
  series,
  xLabels,
  height = 240,
  className,
  formatValue = (v) => v.toLocaleString("en-US"),
  legend = true,
}: LineChartProps) {
  const [hover, setHover] = React.useState<number | null>(null);
  const [width, setWidth] = React.useState(640);
  const wrapRef = React.useRef<HTMLDivElement | null>(null);

  React.useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width;
      if (w) setWidth(Math.max(280, Math.floor(w)));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const n = Math.max(...series.map((s) => s.points.length), 0);
  const plotW = width - PAD.left - PAD.right;
  const plotH = height - PAD.top - PAD.bottom;

  const allVals = series.flatMap((s) => s.points);
  const max = allVals.length ? Math.max(...allVals, 0) : 1;
  const min = 0;
  const span = max - min || 1;

  const x = (i: number) => (n <= 1 ? PAD.left : PAD.left + (i / (n - 1)) * plotW);
  const y = (v: number) => PAD.top + plotH - ((v - min) / span) * plotH;

  const lineFor = (pts: number[]) =>
    pts
      .map((p, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(p).toFixed(1)}`)
      .join(" ");

  const areaFor = (pts: number[]) => {
    if (pts.length < 2) return "";
    const top = pts
      .map((p, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(p).toFixed(1)}`)
      .join(" ");
    return `${top} L${x(pts.length - 1).toFixed(1)},${y(min).toFixed(1)} L${x(0).toFixed(
      1,
    )},${y(min).toFixed(1)} Z`;
  };

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => min + f * span);

  const xStep = Math.max(1, Math.ceil(n / 6));

  return (
    <div ref={wrapRef} className={cn("w-full", className)}>
      {legend && series.length > 0 && (
        <div className="mb-2 flex flex-wrap items-center gap-3">
          {series.map((s) => (
            <span
              key={s.label}
              className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground"
            >
              <span
                className="inline-block size-2.5 rounded-full"
                style={{ background: s.color ?? `var(--primary)` }}
                aria-hidden
              />
              {s.label}
            </span>
          ))}
        </div>
      )}
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Time series chart"
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          if (n <= 1) return;
          const rel = e.clientX - rect.left - PAD.left;
          const idx = Math.round((rel / plotW) * (n - 1));
          setHover(Math.min(Math.max(idx, 0), n - 1));
        }}
      >

        {ticks.map((t, i) => (
          <g key={i}>
            <line
              x1={PAD.left}
              x2={width - PAD.right}
              y1={y(t)}
              y2={y(t)}
              stroke="currentColor"
              className="text-border"
              strokeWidth={1}
              strokeDasharray={i === 0 ? "0" : "3 3"}
              opacity={i === 0 ? 0.6 : 0.35}
            />
            <text
              x={PAD.left - 6}
              y={y(t) + 3}
              textAnchor="end"
              className="fill-muted-foreground text-[9px] tabular-nums"
            >
              {formatValue(t)}
            </text>
          </g>
        ))}

        {xLabels.map((lbl, i) =>
          i % xStep === 0 || i === xLabels.length - 1 ? (
            <text
              key={i}
              x={x(i)}
              y={height - 6}
              textAnchor="middle"
              className="fill-muted-foreground text-[9px]"
            >
              {lbl}
            </text>
          ) : null,
        )}

        {series[0]?.area && series[0].points.length > 1 && (
          <path
            d={areaFor(series[0].points)}
            fill={series[0].color ?? "var(--primary)"}
            opacity={0.08}
          />
        )}

        {series.map((s) => (
          <path
            key={s.label}
            d={lineFor(s.points)}
            fill="none"
            stroke={s.color ?? "var(--primary)"}
            strokeWidth={1.75}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ))}

        {hover !== null && n > 1 && (
          <>
            <line
              x1={x(hover)}
              x2={x(hover)}
              y1={PAD.top}
              y2={PAD.top + plotH}
              stroke="currentColor"
              className="text-foreground/30"
              strokeWidth={1}
            />
            {series.map((s) => {
              const v = s.points[hover];
              if (v === undefined) return null;
              return (
                <circle
                  key={s.label}
                  cx={x(hover)}
                  cy={y(v)}
                  r={3}
                  fill={s.color ?? "var(--primary)"}
                  stroke="var(--background)"
                  strokeWidth={1.5}
                />
              );
            })}
          </>
        )}
      </svg>

      {hover !== null && (
        <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md bg-muted/60 px-2.5 py-1.5 text-xs">
          <span className="font-medium text-foreground">{xLabels[hover] ?? ""}</span>
          {series.map((s) => (
            <span key={s.label} className="flex items-center gap-1.5 text-muted-foreground">
              <span
                className="inline-block size-2 rounded-full"
                style={{ background: s.color ?? "var(--primary)" }}
                aria-hidden
              />
              {s.label}:{" "}
              <span className="font-semibold tabular-nums text-foreground">
                {formatValue(s.points[hover] ?? 0)}
              </span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
