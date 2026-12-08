
export const colors = {
  sidebar: "#0F172A", // dark slate
  primary: "#475569",
  primaryFg: "#fafafa",
  background: "#F8FAFC",
  card: "#fafafa",
  border: "#E2E8F0",
  foreground: "#0F172A",
  muted: "#64748B",
  mutedBg: "#F1F5F9",
  danger: "#E11D48",
  success: "#059669",
  warning: "#b45309",
  unreadDot: "#475569",

  suggestionBg: "#F5F3FF", // violet-50
  suggestionBorder: "#DDD6FE", // violet-200
  suggestionAccent: "#6D28D9", // violet-700
  suggestionAccentMuted: "#A78BFA", // violet-400
};

// Deterministic avatar tint (mirrors web tintFor).
const TINTS = [
  { bg: "#DBEAFE", fg: "#1D4ED8" },
  { bg: "#D1FAE5", fg: "#047857" },
  { bg: "#fffbeb", fg: "#B45309" },
  { bg: "#EDE9FE", fg: "#6D28D9" },
  { bg: "#FFE4E6", fg: "#BE123C" },
];

export function tintFor(s: string): { bg: string; fg: string } {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return TINTS[h % TINTS.length];
}

export function initialsOf(name?: string | null, fallback?: string | null): string {
  const base = (name?.trim() || fallback || "?").trim();
  const parts = base.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return base.slice(0, 2).toUpperCase();
}

export function relativeTime(iso: string | null): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const sec = Math.round((Date.now() - then) / 1000);
  if (sec < 60) return "now";
  const min = Math.round(sec / 60);
  if (min < 60) return `${min}m`;
  const hr = Math.round(min / 60);
  if (hr < 24) return `${hr}h`;
  const day = Math.round(hr / 24);
  if (day < 7) return `${day}d`;
  return new Date(iso).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

export function formatCurrency(value: number | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  return value.toLocaleString(undefined, {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  });
}
