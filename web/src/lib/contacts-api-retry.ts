export function callerPinnedOrgId(headers?: HeadersInit): string | null {
  if (!headers) return null;
  if (headers instanceof Headers) {
    const value = headers.get("X-Org-Id") ?? headers.get("x-org-id");
    return value && value.trim() ? value : null;
  }
  if (Array.isArray(headers)) {
    const hit = headers.find(([key]) => key.toLowerCase() === "x-org-id");
    const value = hit?.[1];
    return value && value.trim() ? value : null;
  }
  const rec = headers as Record<string, string>;
  const key = Object.keys(rec).find((name) => name.toLowerCase() === "x-org-id");
  const value = key ? rec[key] : null;
  return value && value.trim() ? value : null;
}

export function shouldRetryOrgDeactivated(args: {
  alreadyRetried: boolean;
  status: number;
  body: string;
  method?: string | null;
  pinnedOrgId: string | null;
}): boolean {
  const method = (args.method ?? "GET").toUpperCase();
  return (
    !args.alreadyRetried &&
    args.status === 403 &&
    args.body.includes("org_deactivated") &&
    (method === "GET" || method === "HEAD") &&
    !args.pinnedOrgId
  );
}
