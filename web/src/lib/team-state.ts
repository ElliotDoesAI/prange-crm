export const LEGACY_DRAFT_PREFIX = "team_draft:";
export const DRAFT_PREFIX = "team_draft_v2:";
export const LEGACY_DRAFT_LIMITATION =
  "Older drafts remain saved in this browser but are hidden because their author cannot be confirmed.";
export type TeamIdentity = {
  userId: string;
  teamOrgId: string;
};
export type ComposerTarget = {
  channelId: string;
  threadId?: string | null;
};
export type HistoryMessage = {
  id: string;
  seq: number;
  thread_root_id?: string | null;
};
export type DraftRecord = {
  targetId: string;
  threadId: string | null;
  text: string;
};
export type StorageLike = {
  length: number;
  key(index: number): string | null;
  getItem(key: string): string | null;
  setItem?(key: string, value: string): void;
  removeItem?(key: string): void;
};
export function draftStorageKey(
  identity: TeamIdentity,
  target: ComposerTarget,
): string {
  const thread = target.threadId ? `:thread:${target.threadId}` : "";
  return `${DRAFT_PREFIX}${identity.userId}:${identity.teamOrgId}:${target.channelId}${thread}`;
}
export function isLegacyDraftKey(key: string): boolean {
  return key.startsWith(LEGACY_DRAFT_PREFIX) && !key.startsWith(DRAFT_PREFIX);
}
export function composerIdentityKey(
  identity: TeamIdentity,
  target: ComposerTarget,
): string {
  return `${identity.userId}:${identity.teamOrgId}:${target.channelId}:${target.threadId || ""}`;
}
export function listVisibleDrafts(
  storage: StorageLike,
  identity: TeamIdentity,
  visibleChannelIds: Set<string>,
): DraftRecord[] {
  const prefix = `${DRAFT_PREFIX}${identity.userId}:${identity.teamOrgId}:`;
  const out: DraftRecord[] = [];
  for (let i = 0; i < storage.length; i++) {
    const key = storage.key(i);
    if (!key || isLegacyDraftKey(key) || !key.startsWith(prefix)) continue;
    const rest = key.slice(prefix.length);
    const threadAt = rest.indexOf(":thread:");
    const channelId = threadAt >= 0 ? rest.slice(0, threadAt) : rest;
    const threadId = threadAt >= 0 ? rest.slice(threadAt + 8) : null;
    if (!visibleChannelIds.has(channelId)) continue;
    const text = (storage.getItem(key) || "").trim();
    if (!text) continue;
    out.push({ targetId: channelId, threadId, text });
  }
  return out;
}
export function mergeLiveMessages<T extends HistoryMessage>(
  prev: T[],
  fresh: T[],
  liveSeq: number,
): {
  messages: T[];
  liveSeq: number;
} {
  const seen = new Set(prev.map((m) => m.id));
  const merged = [...prev, ...fresh.filter((m) => !seen.has(m.id))];
  merged.sort((a, b) => a.seq - b.seq);
  const maxIncoming = fresh.length
    ? Math.max(...fresh.map((m) => m.seq))
    : liveSeq;
  return { messages: merged, liveSeq: Math.max(liveSeq, maxIncoming) };
}
export function prependOlderMessages<T extends HistoryMessage>(
  prev: T[],
  older: T[],
  liveSeq: number,
): {
  messages: T[];
  liveSeq: number;
} {
  const seen = new Set(prev.map((m) => m.id));
  const merged = [...older.filter((m) => !seen.has(m.id)), ...prev];
  merged.sort((a, b) => a.seq - b.seq);
  return { messages: merged, liveSeq };
}
export function replyCounts(messages: HistoryMessage[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const msg of messages) {
    if (msg.thread_root_id) {
      counts.set(msg.thread_root_id, (counts.get(msg.thread_root_id) ?? 0) + 1);
    }
  }
  return counts;
}
export function pollCursorAfterSend(liveSeq: number, _sentSeq: number): number {
  return liveSeq;
}
export function resolveThreadRoot<
  T extends {
    id: string;
    thread_root_id?: string | null;
  },
>(
  messages: T[],
  reply: T,
): {
  available: boolean;
  root: T | null;
} {
  if (!reply.thread_root_id) return { available: true, root: reply };
  const root = messages.find((m) => m.id === reply.thread_root_id) ?? null;
  if (!root) return { available: false, root: null };
  return { available: true, root };
}
export function guardLateCompletion(
  snapshot: {
    channelId: string;
    userId?: string;
    teamOrgId?: string;
    threadId?: string | null;
  },
  current: {
    channelId: string;
    userId?: string;
    teamOrgId?: string;
    threadId?: string | null;
  },
): boolean {
  return (
    snapshot.channelId === current.channelId &&
    (snapshot.userId ?? "") === (current.userId ?? "") &&
    (snapshot.teamOrgId ?? "") === (current.teamOrgId ?? "") &&
    (snapshot.threadId ?? "") === (current.threadId ?? "")
  );
}
export function reconcileReorder<T>(args: {
  prior: T[];
  optimistic: T[];
  authoritative: T[];
  failed: boolean;
}): {
  channels: T[];
  error: string | null;
} {
  if (args.failed) {
    return {
      channels: args.authoritative,
      error: "Could not save channel order",
    };
  }
  return { channels: args.authoritative, error: null };
}
export function draftMatchesSent(
  stored: string | null,
  sentText: string,
): boolean {
  return (stored ?? "").trim() === sentText.trim();
}
export function clearDraftIfSent(
  storage: StorageLike,
  key: string,
  sentText: string,
): boolean {
  if (!draftMatchesSent(storage.getItem(key), sentText)) return false;
  storage.removeItem?.(key);
  return true;
}
export function parseDraftStorageKey(
  key: string,
  identity: TeamIdentity,
): {
  channelId: string;
  threadId: string | null;
} | null {
  const prefix = `${DRAFT_PREFIX}${identity.userId}:${identity.teamOrgId}:`;
  if (!key.startsWith(prefix) || isLegacyDraftKey(key)) return null;
  const rest = key.slice(prefix.length);
  const threadAt = rest.indexOf(":thread:");
  const channelId = threadAt >= 0 ? rest.slice(0, threadAt) : rest;
  const threadId = threadAt >= 0 ? rest.slice(threadAt + 8) : null;
  if (!channelId) return null;
  return { channelId, threadId };
}
