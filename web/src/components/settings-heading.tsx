export function SettingsHeading({ label, description }: { label: string; description?: string }) {
  return (
    <div className="border-b border-border pb-4">
      <h2 className="text-lg font-bold tracking-tight text-foreground">
        {label}
      </h2>
      {description ? (
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      ) : null}
    </div>
  );
}
