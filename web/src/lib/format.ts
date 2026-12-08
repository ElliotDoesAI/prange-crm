export function scoreColor(score: number | null): string {
  if (score === null) return "text-muted-foreground";
  if (score >= 80) return "text-green-500";
  if (score >= 60) return "text-yellow-500";
  return "text-destructive";
}

export function scoreBg(score: number | null): string {
  if (score === null) return "bg-muted";
  if (score >= 80) return "bg-green-500/10";
  if (score >= 60) return "bg-yellow-500/10";
  return "bg-destructive/10";
}

export function statusColor(status: string): string {
  switch (status) {
    case "completed":
      return "bg-green-500/10 text-green-700";
    case "analyzing":
      return "bg-yellow-500/10 text-yellow-700";
    case "pending":
      return "bg-blue-500/10 text-blue-700";
    case "failed":
      return "bg-destructive/10 text-destructive";
    case "skipped":
      return "bg-muted text-muted-foreground";
    default:
      return "bg-muted text-muted-foreground";
  }
}

export function formatCurrency(
  value: number | null | undefined,
  opts: { compact?: boolean } = {},
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return " - ";
  if (opts.compact && Math.abs(value) >= 1000) {
    return value.toLocaleString("en-US", {
      style: "currency",
      currency: "USD",
      notation: "compact",
      maximumFractionDigits: 1,
    });
  }
  return value.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: value % 1 === 0 ? 0 : 2,
  });
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return " - ";
  return value.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

export function formatMultiple(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return " - ";
  return `${value.toFixed(2)}x`;
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return " - ";
  return `${value.toFixed(value % 1 === 0 ? 0 : 1)}%`;
}

export function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

let displayTimeZone = "UTC";

export function setDisplayTimeZone(tz: string | null | undefined): void {
  if (tz && typeof tz === "string") displayTimeZone = tz;
}

export function getDisplayTimeZone(): string {
  return displayTimeZone;
}

export function formatDate(dateStr: string, timeZone?: string): string {
  return new Date(dateStr).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: timeZone ?? displayTimeZone,
  });
}

export function formatTime(dateStr: string, timeZone?: string): string {
  return new Date(dateStr).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: timeZone ?? displayTimeZone,
  });
}

export function formatRecentStamp(dateStr: string, timeZone?: string): string {
  const tz = timeZone ?? displayTimeZone;
  const d = new Date(dateStr);
  if (Number.isNaN(d.getTime())) return "";
  const time = formatTime(dateStr, tz);
  const dayKey = d.toLocaleDateString("en-US", { timeZone: tz });
  const todayKey = new Date().toLocaleDateString("en-US", { timeZone: tz });
  if (dayKey === todayKey) return time;
  const day = d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: tz,
  });
  return `${day}, ${time}`;
}

export function formatDateLong(dateStr: string, timeZone?: string): string {
  return new Date(dateStr).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: timeZone ?? displayTimeZone,
  });
}
