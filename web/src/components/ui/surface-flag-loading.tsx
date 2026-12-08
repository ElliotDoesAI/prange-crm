import { cn } from "@/lib/utils";
export function SurfaceFlagLoading({
  rows = 1,
  className,
  label = "Checking what is available",
}: {
  rows?: number;
  className?: string;
  label?: string;
}) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-live="polite"
      data-slot="surface-flag-loading"
    >
      <span className="sr-only">{label}</span>
      {Array.from({ length: Math.max(1, rows) }).map((_, i) => (
        <div
          key={i}
          aria-hidden="true"
          className={cn(
            "surface-flag-loading skeleton-shimmer my-0.5 w-full rounded-lg bg-muted/60",
            className,
          )}
        />
      ))}
    </div>
  );
}
