
export const RESERVED = ["authorization", "x-org-id", "x-impersonate-token"];

type CallerHeaders = HeadersInit | undefined | null;

function isReserved(name: string): boolean {
  return RESERVED.includes(name.toLowerCase());
}

function callerEntries(callerHeaders: CallerHeaders): Array<[string, string]> {
  if (callerHeaders == null) return [];
  if (typeof Headers !== "undefined" && callerHeaders instanceof Headers) {
    return Array.from(callerHeaders.entries());
  }
  if (Array.isArray(callerHeaders)) {
    const out: Array<[string, string]> = [];
    for (const pair of callerHeaders) {
      if (
        Array.isArray(pair) &&
        typeof pair[0] === "string" &&
        typeof pair[1] === "string"
      ) {
        out.push([pair[0], pair[1]]);
      }
    }
    return out;
  }
  return Object.entries(callerHeaders as Record<string, unknown>).filter(
    (entry): entry is [string, string] => typeof entry[1] === "string",
  );
}

function dropInsensitive(bag: Record<string, string>, name: string): void {
  const needle = name.toLowerCase();
  for (const key of Object.keys(bag)) {
    if (key.toLowerCase() === needle) delete bag[key];
  }
}

function hasInsensitive(bag: Record<string, string>, name: string): boolean {
  const needle = name.toLowerCase();
  return Object.keys(bag).some((key) => key.toLowerCase() === needle);
}

/**
 * Merge caller headers under auth identity headers.
 *
 * Caller headers go first with any RESERVED key stripped case-insensitively.
 * Auth headers are applied last for reserved identity keys. Non-reserved
 * caller headers (including Content-Type) keep their values.
 */
export function mergeRequestHeaders(
  callerHeaders: CallerHeaders,
  authHeaders: Record<string, string>,
): Record<string, string> {
  const merged: Record<string, string> = {};

  for (const [key, value] of callerEntries(callerHeaders)) {
    if (isReserved(key)) continue;
    dropInsensitive(merged, key);
    merged[key] = value;
  }

  for (const [key, value] of Object.entries(authHeaders)) {
    if (isReserved(key)) {
      dropInsensitive(merged, key);
      merged[key] = value;
      continue;
    }
    if (!hasInsensitive(merged, key)) {
      merged[key] = value;
    }
  }

  return merged;
}
