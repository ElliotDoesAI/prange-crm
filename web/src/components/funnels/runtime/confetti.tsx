"use client";

import * as React from "react";

interface Particle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  rot: number;
  vr: number;
  color: string;
  size: number;
}

const COLORS = ["#334155", "#059669", "#f59e0b", "#ef4444", "#8b5cf6", "#ec4899"];

export function Confetti({ colors = COLORS }: { colors?: string[] }) {
  const ref = React.useRef<HTMLCanvasElement>(null);

  React.useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    if (
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
    )
      return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const W = (canvas.width = canvas.offsetWidth);
    const H = (canvas.height = canvas.offsetHeight);
    const count = 120;
    const parts: Particle[] = Array.from({ length: count }, (_, i) => ({
      x: W / 2,
      y: H / 3,
      vx: (((i * 9301 + 49297) % 233280) / 233280 - 0.5) * 12,
      vy: -6 - (((i * 4243 + 12345) % 1000) / 1000) * 8,
      rot: 0,
      vr: (((i * 7) % 20) - 10) / 20,
      color: colors[i % colors.length],
      size: 5 + ((i * 3) % 5),
    }));

    let raf = 0;
    let frame = 0;
    const tick = () => {
      frame++;
      ctx.clearRect(0, 0, W, H);
      for (const p of parts) {
        p.vy += 0.28;
        p.x += p.vx;
        p.y += p.vy;
        p.rot += p.vr;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.color;
        ctx.fillRect(-p.size / 2, -p.size / 2, p.size, p.size * 0.6);
        ctx.restore();
      }
      if (frame < 140) raf = requestAnimationFrame(tick);
      else ctx.clearRect(0, 0, W, H);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [colors]);

  return (
    <canvas
      ref={ref}
      className="pointer-events-none absolute inset-0 z-30 h-full w-full"
      aria-hidden
    />
  );
}
