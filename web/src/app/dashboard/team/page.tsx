"use client";
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ContentState } from "@/components/ui/content-state";
import { usePageData } from "@/lib/use-page-data";
import { createClient } from "@/lib/supabase/client";
import {
  Hash,
  Lock,
  Search,
  CornerDownRight,
  X,
  Plus,
  MessagesSquare,
  FileText,
  UserPlus,
  Bell,
  BellOff,
} from "lucide-react";
import { initials } from "@/components/team/chat-markdown";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { cn } from "@/lib/utils";
import {
  teamApi,
  createTeamClient,
  type TeamChannel,
  type TeamMessage,
  type TeamAttachment,
  type TeamDm,
  type DirectoryEntry,
} from "@/lib/team";
import {
  DRAFT_PREFIX,
  LEGACY_DRAFT_LIMITATION,
  clearDraftIfSent,
  composerIdentityKey,
  draftStorageKey,
  guardLateCompletion,
  listVisibleDrafts,
  parseDraftStorageKey,
  mergeLiveMessages,
  pollCursorAfterSend,
  prependOlderMessages,
  reconcileReorder,
  replyCounts as countReplies,
  resolveThreadRoot,
  type DraftRecord,
  type TeamIdentity,
} from "@/lib/team-state";
import { enableWebPush } from "@/lib/web-push";
import { useVisibleInterval } from "@/lib/use-visible-interval";
import { toast } from "@/components/ui/sonner";
import { PageHeader } from "@/components/page-header";
import { appName } from "@/lib/brand";
import { MessageRow } from "@/components/team/message-row";
import { Composer } from "@/components/team/composer";
import {
  DirectoryPicker,
  DmRow,
  ChannelRow,
  SidebarGroup,
} from "@/components/team/sidebar";
function principalUuid(principal: string | null): string | null {
  if (!principal || !principal.startsWith("user:")) return null;
  return principal.slice(5) || null;
}
type Collapsed = {
  channels: boolean;
  notifications: boolean;
  dms: boolean;
};
const COLLAPSE_KEY = "team_sidebar_collapsed";
export default function TeamPage() {
  const mountId = useId();
  const [subject, setSubject] = useState<string | null>(null);
  const [authGen, setAuthGen] = useState(0);
  const [authReady, setAuthReady] = useState(false);
  useEffect(() => {
    const supabase = createClient();
    let cancelled = false;
    void supabase.auth.getSession().then(({ data }) => {
      if (cancelled) return;
      setSubject(data.session?.user?.id ?? null);
      setAuthReady(true);
    });
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      setAuthGen((g) => g + 1);
      setSubject(session?.user?.id ?? null);
      setAuthReady(true);
    });
    return () => {
      cancelled = true;
      data.subscription.unsubscribe();
    };
  }, []);
  const contextState = usePageData({
    cacheKey: "team:context",
    deps: [subject ?? "signed-out", authGen, mountId],
    fetcher: async () => {
      if (!subject) throw new Error("Not authenticated");
      const ctx = await teamApi.getContext();
      if (ctx.user_id !== subject) throw new Error("Team identity changed");
      return ctx;
    },
  });
  if (!authReady) {
    return (
      <ContentState
        state={{ status: "loading" }}
        empty={{ title: "Team chat unavailable" }}
        variant="plain"
      >
        {() => null}
      </ContentState>
    );
  }
  if (!subject) {
    return (
      <div
        className="p-6 text-sm text-destructive"
        data-testid="team-context-error"
      >
        Not authenticated
      </div>
    );
  }
  if (
    contextState.status !== "success" ||
    contextState.data.user_id !== subject
  ) {
    return (
      <div
        data-testid={
          contextState.status === "error" || contextState.status === "empty"
            ? "team-context-error"
            : undefined
        }
      >
        <ContentState
          state={
            contextState.status === "success"
              ? {
                  status: "error",
                  error: "Team identity changed",
                  retry: contextState.retry,
                }
              : contextState
          }
          empty={{ title: "Team chat unavailable" }}
          variant="plain"
        >
          {() => null}
        </ContentState>
      </div>
    );
  }
  return (
    <ContentState
      state={contextState}
      empty={{ title: "Team chat unavailable" }}
      variant="plain"
      className="flex min-h-0 flex-1 flex-col"
    >
      {(ctx) => (
        <TeamWorkspace
          key={`${ctx.user_id}:${ctx.team_org_id}:${authGen}`}
          userId={ctx.user_id}
          teamOrgId={ctx.team_org_id}
        />
      )}
    </ContentState>
  );
}
function TeamWorkspace({
  userId,
  teamOrgId,
}: {
  userId: string;
  teamOrgId: string;
}) {
  const identity = useMemo<TeamIdentity>(
    () => ({ userId, teamOrgId }),
    [userId, teamOrgId],
  );
  const client = useMemo(
    () => createTeamClient({ userId, teamOrgId }),
    [userId, teamOrgId],
  );
  const productName = appName;
  const [channels, setChannels] = useState<TeamChannel[]>([]);
  const [dms, setDms] = useState<TeamDm[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<TeamMessage[]>([]);
  const [threadRoot, setThreadRoot] = useState<TeamMessage | null>(null);
  const [threadUnavailable, setThreadUnavailable] = useState<{
    channelId: string;
    threadId: string;
  } | null>(null);
  const [threadMsgs, setThreadMsgs] = useState<TeamMessage[]>([]);
  const [searchQ, setSearchQ] = useState("");
  const [searchResults, setSearchResults] = useState<TeamMessage[] | null>(
    null,
  );
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchEmpty, setSearchEmpty] = useState(false);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [channelStatus, setChannelStatus] = useState<
    "loading" | "error" | "empty" | "success"
  >("loading");
  const [msgStatus, setMsgStatus] = useState<
    "loading" | "error" | "empty" | "success"
  >("loading");
  const [msgError, setMsgError] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [hasOlder, setHasOlder] = useState(true);
  const [olderError, setOlderError] = useState<string | null>(null);
  const [reorderError, setReorderError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [collapsed, setCollapsed] = useState<Collapsed>({
    channels: false,
    notifications: true,
    dms: false,
  });
  const [directory, setDirectory] = useState<DirectoryEntry[]>([]);
  const [picker, setPicker] = useState<null | "dm" | "invite">(null);
  const [mobilePicker, setMobilePicker] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newChannelName, setNewChannelName] = useState("");
  const [toDelete, setToDelete] = useState<TeamChannel | null>(null);
  const [drafts, setDrafts] = useState<DraftRecord[]>([]);
  const [specialView, setSpecialView] = useState<null | "threads" | "drafts">(
    null,
  );
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [notifPerm, setNotifPerm] = useState<
    NotificationPermission | "unsupported"
  >("default");
  const prevUnreadRef = useRef<Record<string, number>>({});
  const seededUnreadRef = useRef(false);
  const lastSeqRef = useRef(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickBottomRef = useRef(true);
  const pendingAnchorRef = useRef<{
    scrollTop: number;
    height: number;
    gen: number;
  } | null>(null);
  const olderLoadingRef = useRef(false);
  const activeIdRef = useRef<string | null>(null);
  const identityRef = useRef(identity);
  const threadRootIdRef = useRef<string | null>(null);
  const channelGenRef = useRef(0);
  const threadGenRef = useRef(0);
  const searchGenRef = useRef(0);
  const overlayFocusRef = useRef<HTMLElement | null>(null);
  const rememberOverlayFocus = () => {
    overlayFocusRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
  };
  const restoreOverlayFocus = () => {
    const el = overlayFocusRef.current;
    overlayFocusRef.current = null;
    if (el && typeof el.focus === "function") {
      requestAnimationFrame(() => el.focus());
    }
  };
  const dismissSearch = useCallback(() => {
    searchGenRef.current += 1;
    setSearchResults(null);
    setSearchError(null);
    setSearchEmpty(false);
  }, []);
  const [msgEpoch, setMsgEpoch] = useState(0);
  const [threadError, setThreadError] = useState<string | null>(null);
  const [threadEpoch, setThreadEpoch] = useState(0);
  identityRef.current = identity;
  activeIdRef.current = activeId;
  threadRootIdRef.current = threadRoot?.id ?? null;
  const activeChannel = useMemo(
    () =>
      channels.find((c) => c.id === activeId) ||
      dms.find((d) => d.id === activeId) ||
      null,
    [channels, dms, activeId],
  );
  const activeIsDm = useMemo(
    () => dms.some((d) => d.id === activeId),
    [dms, activeId],
  );
  useEffect(() => {
    try {
      const raw = localStorage.getItem(COLLAPSE_KEY);
      if (raw) setCollapsed((c) => ({ ...c, ...JSON.parse(raw) }));
    } catch {}
  }, []);
  const hydrateDrafts = useCallback(() => {
    try {
      const visible = new Set(
        [...channels, ...dms].filter((c) => !c.is_archived).map((c) => c.id),
      );
      const listed = listVisibleDrafts(localStorage, identity, visible);
      setDrafts(listed);
    } catch {
      setDrafts([]);
    }
  }, [channels, dms, identity]);
  useEffect(() => {
    hydrateDrafts();
  }, [hydrateDrafts]);
  const toggleGroup = useCallback((key: keyof Collapsed) => {
    setCollapsed((c) => {
      const next = { ...c, [key]: !c[key] };
      try {
        localStorage.setItem(COLLAPSE_KEY, JSON.stringify(next));
      } catch {}
      return next;
    });
  }, []);
  const onDraftChange = useCallback(
    (key: string, text: string) => {
      const parsed = parseDraftStorageKey(key, identity);
      if (!parsed) return;
      setDrafts((rows) => {
        const rest = rows.filter(
          (row) =>
            !(
              row.targetId === parsed.channelId &&
              (row.threadId || null) === (parsed.threadId || null)
            ),
        );
        if (!text) return rest;
        return [
          ...rest,
          { targetId: parsed.channelId, threadId: parsed.threadId, text },
        ];
      });
    },
    [identity],
  );
  const loadChannels = useCallback(async () => {
    try {
      const [{ channels: chans }, { dms: dmRows }] = await Promise.all([
        client.listChannels(),
        client.listDms(),
      ]);
      setChannels(chans);
      setDms(dmRows);
      setActiveId((cur) => cur ?? chans[0]?.id ?? dmRows[0]?.id ?? null);
      setLoadErr(null);
      setChannelStatus(
        chans.length === 0 && dmRows.length === 0 ? "empty" : "success",
      );
    } catch (e) {
      setLoadErr(e instanceof Error ? e.message : "Failed to load channels");
      setChannelStatus((prev) =>
        prev === "success" || prev === "empty" ? prev : "error",
      );
    }
  }, [client]);
  const ensureDirectory = useCallback(async () => {
    if (directory.length > 0) return;
    try {
      const { members } = await client.directory();
      setDirectory(members);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load members");
    }
  }, [client, directory.length]);
  const startDm = useCallback(
    async (m: DirectoryEntry) => {
      const uid = principalUuid(m.principal);
      if (!uid) {
        toast.error("Can only DM a team member");
        return;
      }
      try {
        const dm = await client.createDm(uid);
        setDms((prev) => [...prev.filter((d) => d.id !== dm.id), dm]);
        setActiveId(dm.id);
        setThreadRoot(null);
        setThreadUnavailable(null);
        dismissSearch();
        setSpecialView(null);
        setPicker(null);
        setMobilePicker(false);
        restoreOverlayFocus();
        setCollapsed((c) => ({ ...c, dms: false }));
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Could not start DM");
      }
    },
    [client, dismissSearch],
  );
  const createChannel = useCallback(async () => {
    const name = newChannelName.trim();
    if (!name) return;
    try {
      const ch = await client.createChannel({ name });
      await loadChannels();
      setActiveId(ch.id);
      setNewChannelName("");
      setCreating(false);
      setSpecialView(null);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not create channel");
    }
  }, [newChannelName, loadChannels, client]);
  const reorderChannel = useCallback(
    async (
      draggedId: string,
      targetGroup: "channels" | "notifications",
      beforeId: string | null,
    ) => {
      if (!draggedId || draggedId === beforeId) return;
      const dragged = channels.find((c) => c.id === draggedId);
      if (!dragged) return;
      const prior = channels;
      const groupOf = (c: TeamChannel) =>
        c.category === "notifications" ? "notifications" : "channels";
      const groupChans = channels
        .filter((c) => !c.is_archived && c.kind !== "dm" && c.kind !== "system")
        .filter((c) => groupOf(c) === targetGroup && c.id !== draggedId)
        .sort(
          (a, b) =>
            a.sort_order - b.sort_order ||
            (a.display_name || a.name).localeCompare(b.display_name || b.name),
        );
      let insertAt = beforeId
        ? groupChans.findIndex((c) => c.id === beforeId)
        : groupChans.length;
      if (insertAt < 0) insertAt = groupChans.length;
      const ordered = [...groupChans];
      ordered.splice(insertAt, 0, dragged);
      const updates = ordered.map((c, i) => ({
        id: c.id,
        sort_order: (i + 1) * 10,
      }));
      setChannels((prev) =>
        prev.map((c) => {
          const u = updates.find((x) => x.id === c.id);
          if (!u) return c;
          return { ...c, sort_order: u.sort_order, category: targetGroup };
        }),
      );
      setReorderError(null);
      const results = await Promise.allSettled(
        updates
          .map((u) => {
            const cur = channels.find((c) => c.id === u.id);
            if (
              cur &&
              cur.sort_order === u.sort_order &&
              groupOf(cur) === targetGroup
            )
              return null;
            return client.updateChannel(u.id, {
              sort_order: u.sort_order,
              category: targetGroup,
            });
          })
          .filter(Boolean) as Promise<unknown>[],
      );
      const failed = results.some((r) => r.status === "rejected");
      try {
        const { channels: authoritative } = await client.listChannels();
        const reconciled = reconcileReorder({
          prior,
          optimistic: channels,
          authoritative,
          failed,
        });
        setChannels(reconciled.channels);
        setReorderError(reconciled.error);
        if (reconciled.error) toast.error(reconciled.error);
      } catch (e) {
        setChannels(prior);
        setReorderError(
          e instanceof Error ? e.message : "Could not save channel order",
        );
        toast.error("Could not save channel order");
      }
    },
    [channels, client],
  );
  useEffect(() => {
    void loadChannels();
  }, [loadChannels]);
  useVisibleInterval(() => void loadChannels(), 8000);
  useEffect(() => {
    if (typeof window === "undefined" || !("Notification" in window)) {
      setNotifPerm("unsupported");
      return;
    }
    setNotifPerm(Notification.permission);
  }, []);
  const requestNotif = useCallback(async () => {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    const res = await enableWebPush();
    if (!res.ok) await Notification.requestPermission();
    setNotifPerm(Notification.permission);
    if (res.ok)
      toast.success("Desktop notifications on - even with this tab closed");
  }, []);
  useEffect(() => {
    const all = [
      ...channels
        .filter((c) => !c.is_archived)
        .map((c) => ({
          id: c.id,
          unread: c.unread ?? 0,
          label: `#${c.display_name || c.name}`,
          isDm: false,
        })),
      ...dms.map((d) => ({
        id: d.id,
        unread: d.unread ?? 0,
        label: d.display_name || "Direct message",
        isDm: true,
      })),
    ];
    const total = all.reduce((n, x) => n + x.unread, 0);
    if (typeof document !== "undefined") {
      document.title =
        total > 0 ? `(${total}) Team · ${productName}` : productName;
    }
    const prev = prevUnreadRef.current;
    const next: Record<string, number> = {};
    for (const x of all) next[x.id] = x.unread;
    if (!seededUnreadRef.current) {
      prevUnreadRef.current = next;
      seededUnreadRef.current = true;
      return;
    }
    if (
      notifPerm === "granted" &&
      typeof window !== "undefined" &&
      "Notification" in window
    ) {
      for (const x of all) {
        if (x.unread > (prev[x.id] ?? 0) && x.id !== activeId) {
          void client
            .getMessages(x.id, { limit: 1 })
            .then(({ messages }) => {
              const m = messages[messages.length - 1];
              const who = m?.author_name || "New message";
              const preview = (m?.body || "").slice(0, 140) || "sent a message";
              const n = new Notification(
                x.isDm ? `${who} (DM)` : `${who} in ${x.label}`,
                {
                  body: preview,
                  tag: `team-${x.id}`,
                  icon: "/icon.png",
                },
              );
              n.onclick = () => {
                window.focus();
                selectChannel(x.id);
                n.close();
              };
            })
            .catch(() => {});
          try {
            const Ctx =
              window.AudioContext ||
              (
                window as unknown as {
                  webkitAudioContext: typeof AudioContext;
                }
              ).webkitAudioContext;
            const ctx = new Ctx();
            const o = ctx.createOscillator();
            const g = ctx.createGain();
            o.connect(g);
            g.connect(ctx.destination);
            o.frequency.value = 660;
            g.gain.setValueAtTime(0.06, ctx.currentTime);
            g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.25);
            o.start();
            o.stop(ctx.currentTime + 0.26);
          } catch {}
        }
      }
    }
    prevUnreadRef.current = next;
  }, [channels, dms, activeId, notifPerm, client, productName]);
  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      setHasOlder(false);
      setMsgStatus("empty");
      setMsgError(null);
      setRefreshError(null);
      return;
    }
    let cancelled = false;
    const gen = ++channelGenRef.current;
    lastSeqRef.current = 0;
    setMessages([]);
    setHasOlder(true);
    setMsgStatus("loading");
    setMsgError(null);
    setRefreshError(null);
    setOlderError(null);
    const snapshot = {
      channelId: activeId,
      userId: identity.userId,
      teamOrgId: identity.teamOrgId,
    };
    const stillMine = () =>
      !cancelled &&
      gen === channelGenRef.current &&
      guardLateCompletion(snapshot, {
        channelId: activeIdRef.current || "",
        userId: identityRef.current.userId,
        teamOrgId: identityRef.current.teamOrgId,
      });
    const tick = async (initial = false) => {
      if (
        typeof document !== "undefined" &&
        document.visibilityState === "hidden"
      )
        return;
      try {
        const after = lastSeqRef.current;
        const { messages: fresh } = await client.getMessages(
          snapshot.channelId,
          {
            after_seq: after || undefined,
            include_replies: true,
            limit: after ? 100 : 60,
          },
        );
        if (!stillMine()) return;
        if (fresh.length === 0) {
          setRefreshError(null);
          setMessages((prev) => {
            if (prev.length === 0) setMsgStatus("empty");
            else setMsgStatus("success");
            return prev;
          });
          return;
        }
        setMessages((prev) => {
          const merged = mergeLiveMessages(prev, fresh, lastSeqRef.current);
          lastSeqRef.current = merged.liveSeq;
          return merged.messages;
        });
        setMsgStatus("success");
        setRefreshError(null);
        const maxSeq = Math.max(...fresh.map((m) => m.seq));
        void client.markRead(snapshot.channelId, maxSeq).catch(() => {});
      } catch (e) {
        if (!stillMine()) return;
        const message =
          e instanceof Error ? e.message : "Failed to load messages";
        setMessages((prev) => {
          if (prev.length > 0) {
            setRefreshError(message);
            setMsgStatus("success");
            return prev;
          }
          setMsgStatus("error");
          setMsgError(message);
          return prev;
        });
      }
    };
    void tick(true);
    const t = setInterval(() => void tick(false), 3000);
    const onVisible = () => {
      if (document.visibilityState === "visible") void tick(false);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      clearInterval(t);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [activeId, client, identity.userId, identity.teamOrgId, msgEpoch]);
  useEffect(() => {
    stickBottomRef.current = true;
    pendingAnchorRef.current = null;
  }, [activeId]);
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const pending = pendingAnchorRef.current;
    if (pending) {
      pendingAnchorRef.current = null;
      if (pending.gen !== channelGenRef.current) return;
      el.scrollTop = pending.scrollTop + (el.scrollHeight - pending.height);
      stickBottomRef.current =
        el.scrollHeight - el.scrollTop - el.clientHeight < 200;
      return;
    }
    if (stickBottomRef.current) el.scrollTop = el.scrollHeight;
  }, [messages]);
  useEffect(() => {
    if (!threadRoot || !activeId) return;
    const gen = ++threadGenRef.current;
    setThreadMsgs([]);
    setThreadError(null);
    if (threadRoot.deleted_at) {
      setThreadError("This thread is no longer available.");
      return;
    }
    let cancelled = false;
    const snapshot = {
      channelId: activeId,
      threadId: threadRoot.id,
      userId: identity.userId,
    };
    const stillMine = () =>
      !cancelled &&
      gen === threadGenRef.current &&
      guardLateCompletion(snapshot, {
        channelId: activeIdRef.current || "",
        threadId: threadRootIdRef.current,
        userId: identityRef.current.userId,
      });
    const tick = async () => {
      if (
        typeof document !== "undefined" &&
        document.visibilityState === "hidden"
      )
        return;
      try {
        const { messages } = await client.getMessages(snapshot.channelId, {
          thread_root_id: snapshot.threadId,
          limit: 200,
        });
        if (!stillMine()) return;
        setThreadMsgs(messages);
        setThreadError(null);
      } catch (e) {
        if (!stillMine()) return;
        setThreadError(
          e instanceof Error ? e.message : "Could not load thread",
        );
      }
    };
    void tick();
    const t = setInterval(tick, 3000);
    const onVisible = () => {
      if (document.visibilityState === "visible") void tick();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      clearInterval(t);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [threadRoot, activeId, client, identity.userId, threadEpoch]);
  const replyCounts = useMemo(() => countReplies(messages), [messages]);
  const sendToChannel = async (text: string, attachments: TeamAttachment[]) => {
    if (!activeId) return;
    const snapshot = {
      channelId: activeId,
      userId: identity.userId,
      teamOrgId: identity.teamOrgId,
    };
    const msg = await client.postMessage(snapshot.channelId, {
      body: text,
      attachments,
    });
    if (
      !guardLateCompletion(snapshot, {
        channelId: activeIdRef.current || "",
        userId: identityRef.current.userId,
        teamOrgId: identityRef.current.teamOrgId,
      })
    ) {
      return;
    }
    setMessages(
      (prev) => mergeLiveMessages(prev, [msg], lastSeqRef.current).messages,
    );
    lastSeqRef.current = pollCursorAfterSend(lastSeqRef.current, msg.seq);
  };
  const sendToThread = async (text: string, attachments: TeamAttachment[]) => {
    if (!activeId || !threadRoot || threadRoot.deleted_at) return;
    const snapshot = {
      channelId: activeId,
      threadId: threadRoot.id,
      userId: identity.userId,
    };
    const gen = threadGenRef.current;
    const msg = await client.postMessage(snapshot.channelId, {
      body: text,
      thread_root_id: snapshot.threadId,
      attachments,
    });
    if (
      gen !== threadGenRef.current ||
      !guardLateCompletion(snapshot, {
        channelId: activeIdRef.current || "",
        threadId: threadRootIdRef.current,
        userId: identityRef.current.userId,
      })
    ) {
      return;
    }
    setThreadMsgs((prev) =>
      [...prev.filter((m) => m.id !== msg.id), msg].sort(
        (a, b) => a.seq - b.seq,
      ),
    );
  };
  const loadOlder = async () => {
    if (!activeId || messages.length === 0 || olderLoadingRef.current) return;
    const snapshot = { channelId: activeId, userId: identity.userId };
    const gen = channelGenRef.current;
    const minSeq = Math.min(...messages.map((m) => m.seq));
    olderLoadingRef.current = true;
    setOlderError(null);
    try {
      const { messages: older } = await client.getMessages(snapshot.channelId, {
        before_seq: minSeq,
        include_replies: true,
        limit: 60,
      });
      if (gen !== channelGenRef.current) return;
      if (
        !guardLateCompletion(snapshot, {
          channelId: activeIdRef.current || "",
          userId: identityRef.current.userId,
        })
      ) {
        return;
      }
      if (older.length === 0) {
        setHasOlder(false);
        return;
      }
      const scroller = scrollRef.current;
      if (scroller) {
        pendingAnchorRef.current = {
          scrollTop: scroller.scrollTop,
          height: scroller.scrollHeight,
          gen,
        };
      }
      setMessages(
        (prev) =>
          prependOlderMessages(prev, older, lastSeqRef.current).messages,
      );
      if (older.length < 60) setHasOlder(false);
    } catch (e) {
      if (gen !== channelGenRef.current) return;
      setOlderError(
        e instanceof Error ? e.message : "Could not load older messages",
      );
    } finally {
      olderLoadingRef.current = false;
    }
  };
  const runSearch = async () => {
    const q = searchQ.trim();
    const gen = ++searchGenRef.current;
    if (!q) {
      setSearchResults(null);
      setSearchError(null);
      setSearchEmpty(false);
      return;
    }
    setSpecialView(null);
    setSearchError(null);
    setSearchEmpty(false);
    try {
      const { results } = await client.search(q);
      if (gen !== searchGenRef.current) return;
      setSearchResults(results);
      setSearchEmpty(results.length === 0);
    } catch (e) {
      if (gen !== searchGenRef.current) return;
      setSearchResults(null);
      setSearchEmpty(false);
      setSearchError(e instanceof Error ? e.message : "Search failed");
    }
  };
  const f = filter.trim().toLowerCase();
  const matches = (c: TeamChannel) =>
    !f ||
    (c.display_name || c.name).toLowerCase().includes(f) ||
    c.name.toLowerCase().includes(f);
  const byCat = useMemo(() => {
    const rooms = channels.filter(
      (c) => !c.is_archived && c.kind !== "dm" && c.kind !== "system",
    );
    const sortFn = (a: TeamChannel, b: TeamChannel) =>
      a.sort_order - b.sort_order ||
      (a.display_name || a.name).localeCompare(b.display_name || b.name);
    return {
      channels: rooms
        .filter((c) => c.category !== "notifications")
        .sort(sortFn),
      notifications: rooms
        .filter((c) => c.category === "notifications")
        .sort(sortFn),
    };
  }, [channels]);
  const filteredDms = dms.filter(
    (d) => !f || (d.display_name || "").toLowerCase().includes(f),
  );
  const threadRoots = useMemo(
    () =>
      messages.filter((m) => !m.deleted_at && (replyCounts.get(m.id) ?? 0) > 0),
    [messages, replyCounts],
  );
  const selectChannel = (id: string) => {
    setActiveId(id);
    setThreadRoot(null);
    setThreadUnavailable(null);
    dismissSearch();
    setSpecialView(null);
    setMobilePicker(false);
  };
  const openDraft = (draft: DraftRecord) => {
    dismissSearch();
    setActiveId(draft.targetId);
    setSpecialView(null);
    setMobilePicker(false);
    if (!draft.threadId) {
      setThreadRoot(null);
      setThreadUnavailable(null);
      return;
    }
    const existing = messages.find((m) => m.id === draft.threadId) ?? null;
    if (!existing) {
      setThreadRoot(null);
      setThreadUnavailable({
        channelId: draft.targetId,
        threadId: draft.threadId,
      });
      return;
    }
    setThreadUnavailable(null);
    setThreadRoot(existing);
  };
  const overlayOpen = !!picker || mobilePicker;
  useEffect(() => {
    if (!overlayOpen && !threadRoot && !threadUnavailable) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPicker(null);
        setMobilePicker(false);
        setThreadRoot(null);
        setThreadUnavailable(null);
        restoreOverlayFocus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      document.removeEventListener("keydown", onKey);
    };
  }, [overlayOpen, threadRoot, threadUnavailable]);
  const rail = (
    <>
      <div className="flex items-center justify-between border-b border-border px-3 py-3">
        <h2 className="text-sm font-semibold text-foreground">Team</h2>
        <div className="flex items-center gap-1">
          {notifPerm !== "unsupported" && (
            <button
              onClick={() => void requestNotif()}
              title={
                notifPerm === "granted"
                  ? "Desktop notifications on"
                  : notifPerm === "denied"
                    ? "Notifications blocked - enable them in your browser site settings"
                    : "Enable desktop notifications"
              }
              data-testid="team-notif-toggle"
              className={cn(
                "flex size-11 items-center justify-center rounded-lg hover:bg-muted",
                notifPerm === "granted"
                  ? "text-emerald-600"
                  : "text-amber-600 hover:text-amber-700",
              )}
            >
              {notifPerm === "granted" ? (
                <Bell className="h-4 w-4" />
              ) : (
                <BellOff className="h-4 w-4" />
              )}
            </button>
          )}
          <button
            onClick={() => {
              setCreating((v) => !v);
              setNewChannelName("");
            }}
            title="Create channel"
            data-testid="team-create-toggle"
            className="flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <Plus className="h-4 w-4" />
          </button>
        </div>
      </div>
      <div className="border-b border-border px-3 py-2.5">
        <div className="flex items-center gap-2 rounded-xl border border-border bg-card px-2.5">
          <Search className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Find channel"
            aria-label="Find channel"
            data-testid="team-find-channel"
            className="h-11 w-full bg-transparent text-sm text-foreground outline-none placeholder:text-muted-foreground"
          />
        </div>
      </div>
      <div className="flex-1 overflow-y-auto pb-3">
        {creating && (
          <div
            className="border-b border-border px-3 py-2.5"
            data-testid="team-create-form"
          >
            <label
              htmlFor="team-create-input"
              className="text-xs font-medium text-foreground"
            >
              New channel
            </label>
            <input
              id="team-create-input"
              autoFocus
              value={newChannelName}
              onChange={(e) => setNewChannelName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void createChannel();
                if (e.key === "Escape") setCreating(false);
              }}
              placeholder="new-channel-name"
              data-testid="team-create-input"
              className="mt-1.5 h-11 w-full rounded-xl border border-border bg-card px-2.5 text-sm text-foreground outline-none placeholder:text-muted-foreground focus-visible:border-ring"
            />
            <div className="mt-2 flex gap-2">
              <Button
                size="sm"
                className="min-h-11"
                onClick={() => void createChannel()}
              >
                Create
              </Button>
              <Button
                size="sm"
                variant="outline"
                className="min-h-11"
                onClick={() => setCreating(false)}
              >
                Cancel
              </Button>
            </div>
          </div>
        )}
        <div className="px-2 pt-2">
          <button
            onClick={() => {
              setSpecialView("threads");
              dismissSearch();
              setMobilePicker(false);
            }}
            data-testid="team-pin-threads"
            className={cn(
              "relative flex min-h-11 w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-foreground hover:bg-muted",
              specialView === "threads" &&
                "bg-panel-2 font-medium ring-1 ring-inset ring-rule-strong",
            )}
          >
            <MessagesSquare className="h-4 w-4 text-muted-foreground" />
            <span className="flex-1 text-left">Threads</span>
            {threadRoots.length > 0 && (
              <span
                className="rounded-full bg-muted-foreground/20 px-1.5 text-xs font-semibold"
                data-testid="team-threads-count"
              >
                {threadRoots.length}
              </span>
            )}
          </button>
          <button
            onClick={() => {
              setSpecialView("drafts");
              dismissSearch();
              setMobilePicker(false);
            }}
            data-testid="team-pin-drafts"
            className={cn(
              "relative flex min-h-11 w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-foreground hover:bg-muted",
              specialView === "drafts" &&
                "bg-panel-2 font-medium ring-1 ring-inset ring-rule-strong",
            )}
          >
            <FileText className="h-4 w-4 text-muted-foreground" />
            <span className="flex-1 text-left">Drafts</span>
            {drafts.length > 0 && (
              <span className="rounded-full bg-primary px-1.5 text-xs font-semibold text-primary-foreground">
                {drafts.length}
              </span>
            )}
          </button>
        </div>
        <SidebarGroup
          title="Channels"
          collapsed={collapsed.channels && !f}
          onToggle={() => toggleGroup("channels")}
          testid="team-group-channels"
        >
          {byCat.channels.filter(matches).map((c) => (
            <ChannelRow
              key={c.id}
              ch={c}
              active={c.id === activeId && !specialView}
              onClick={() => selectChannel(c.id)}
              dragging={draggingId === c.id}
              onDragStart={() => setDraggingId(c.id)}
              onDragEnd={() => setDraggingId(null)}
              onDropBefore={() => {
                if (draggingId)
                  void reorderChannel(draggingId, "channels", c.id);
                setDraggingId(null);
              }}
              onDelete={c.kind !== "dm" ? () => setToDelete(c) : undefined}
            />
          ))}
          <button
            onClick={() => setCreating(true)}
            onDragOver={(e) => {
              if (draggingId) {
                e.preventDefault();
                e.stopPropagation();
              }
            }}
            onDrop={(e) => {
              e.preventDefault();
              e.stopPropagation();
              if (draggingId) void reorderChannel(draggingId, "channels", null);
              setDraggingId(null);
            }}
            data-testid="team-add-channels"
            className="flex min-h-11 w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add channels</span>
          </button>
        </SidebarGroup>
        <SidebarGroup
          title="Notifications"
          collapsed={collapsed.notifications && !f}
          onToggle={() => toggleGroup("notifications")}
          testid="team-group-notifications"
          count={byCat.notifications
            .filter(matches)
            .reduce((n, c) => n + (c.unread ?? 0), 0)}
          onDrop={() => {
            if (draggingId)
              void reorderChannel(draggingId, "notifications", null);
            setDraggingId(null);
          }}
        >
          {byCat.notifications.filter(matches).map((c) => (
            <ChannelRow
              key={c.id}
              ch={c}
              active={c.id === activeId && !specialView}
              onClick={() => selectChannel(c.id)}
              dragging={draggingId === c.id}
              onDragStart={() => setDraggingId(c.id)}
              onDragEnd={() => setDraggingId(null)}
              onDropBefore={() => {
                if (draggingId)
                  void reorderChannel(draggingId, "notifications", c.id);
                setDraggingId(null);
              }}
              onDelete={c.kind !== "dm" ? () => setToDelete(c) : undefined}
            />
          ))}
        </SidebarGroup>
        <SidebarGroup
          title="Direct Messages"
          collapsed={collapsed.dms && !f}
          onToggle={() => toggleGroup("dms")}
          testid="team-group-dms"
          action={
            <button
              onClick={() => {
                rememberOverlayFocus();
                void ensureDirectory();
                setPicker("dm");
              }}
              title="Start a direct message"
              data-testid="team-start-dm"
              className="flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          }
        >
          {filteredDms.map((d) => (
            <DmRow
              key={d.id}
              dm={d}
              active={d.id === activeId && !specialView}
              onClick={() => selectChannel(d.id)}
            />
          ))}
          <button
            onClick={() => {
              rememberOverlayFocus();
              void ensureDirectory();
              setPicker("invite");
            }}
            data-testid="team-members"
            className="flex min-h-11 w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <UserPlus className="h-3.5 w-3.5" />
            <span>Members</span>
          </button>
        </SidebarGroup>
        {channelStatus === "loading" &&
          channels.length === 0 &&
          dms.length === 0 &&
          !loadErr && (
            <div
              className="px-4 py-2 text-xs text-muted-foreground"
              data-testid="team-channels-loading"
            >
              Loading channels…
            </div>
          )}
        {channelStatus === "empty" && (
          <div
            className="px-4 py-2 text-xs text-muted-foreground"
            data-testid="team-channels-empty"
          >
            No channels yet
          </div>
        )}
        {loadErr && (
          <div
            className="px-4 py-2 text-xs text-destructive"
            data-testid="team-channels-error"
          >
            {loadErr}{" "}
            <button
              className="underline"
              data-testid="team-channels-retry"
              onClick={() => void loadChannels()}
            >
              Retry
            </button>
          </div>
        )}
        {reorderError && (
          <div
            className="px-4 py-2 text-xs text-destructive"
            data-testid="team-reorder-error"
          >
            {reorderError}
          </div>
        )}
      </div>
    </>
  );
  const mainDraftKey = activeId
    ? draftStorageKey(identity, { channelId: activeId })
    : undefined;
  const threadDraftKey =
    activeId && threadRoot
      ? draftStorageKey(identity, {
          channelId: activeId,
          threadId: threadRoot.id,
        })
      : undefined;
  return (
    <>
      <PageHeader title="Team" />
      <div className="flex min-h-0 flex-1 p-2 sm:p-3 lg:p-5">
        <div
          data-testid="team-workspace"
          className="flex min-h-0 min-w-0 flex-1 overflow-hidden rounded-xl border border-border bg-card"
        >
          {mobilePicker && (
            <div
              className="fixed inset-0 z-40 bg-black/50 md:hidden"
              data-testid="team-overlay-backdrop"
              onClick={() => {
                setMobilePicker(false);
                restoreOverlayFocus();
              }}
            />
          )}
          <aside
            className={cn(
              "w-[300px] shrink-0 flex-col border-r border-border bg-card text-foreground",
              mobilePicker
                ? "fixed inset-y-0 left-0 z-50 flex w-72 max-md:shadow-lg"
                : "hidden md:flex",
            )}
            data-testid={mobilePicker ? "team-channel-picker" : "team-sidebar"}
            role={mobilePicker ? "dialog" : undefined}
            aria-modal={mobilePicker ? true : undefined}
          >
            {mobilePicker && (
              <div className="flex items-center justify-between border-b px-3 py-3 md:hidden">
                <span className="text-sm font-semibold">Channels</span>
                <button
                  data-testid="team-overlay-close"
                  aria-label="Close channels"
                  className="flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
                  onClick={() => {
                    setMobilePicker(false);
                    restoreOverlayFocus();
                  }}
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            )}
            {rail}
          </aside>

          {picker && (
            <DirectoryPicker
              mode={picker}
              members={directory}
              onClose={() => {
                setPicker(null);
                restoreOverlayFocus();
              }}
              onPick={(m) => {
                if (picker === "dm") void startDm(m);
                else {
                  setPicker(null);
                  restoreOverlayFocus();
                }
              }}
            />
          )}

          <main className="flex min-w-0 flex-1 flex-col bg-card">
            <div className="flex min-h-14 items-center gap-2 border-b border-border bg-card px-4 py-3">
              <button
                className="flex size-11 shrink-0 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted md:hidden"
                aria-label="Open channels"
                data-testid="team-mobile-picker-open"
                onClick={() => {
                  rememberOverlayFocus();
                  setMobilePicker(true);
                }}
              >
                <Hash className="h-4 w-4" />
              </button>
              {specialView === "threads" ? (
                <>
                  <MessagesSquare className="h-4 w-4 text-muted-foreground" />
                  <span className="text-sm font-semibold">Threads</span>
                </>
              ) : specialView === "drafts" ? (
                <>
                  <FileText className="h-4 w-4 text-muted-foreground" />
                  <span className="text-sm font-semibold">Drafts</span>
                </>
              ) : (
                <>
                  <span className="flex size-[30px] shrink-0 items-center justify-center rounded-md border border-rule-strong bg-panel-2 text-muted-foreground">
                    {activeIsDm || activeChannel?.is_private ? (
                      <Lock className="h-4 w-4" />
                    ) : (
                      <Hash className="h-4 w-4" />
                    )}
                  </span>
                  <span
                    className="min-w-0 truncate text-base font-semibold"
                    title={
                      activeChannel?.display_name ||
                      activeChannel?.name ||
                      undefined
                    }
                  >
                    {activeChannel?.display_name ||
                      activeChannel?.name ||
                      "Select a channel"}
                  </span>
                  <span
                    className="hidden truncate text-xs text-muted-foreground md:inline"
                    data-testid="team-channel-description"
                  >
                    {activeChannel?.description}
                  </span>
                </>
              )}
              <div className="ml-auto flex shrink-0 items-center gap-2 rounded-xl border border-border bg-card px-2.5">
                <Search className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                <input
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && void runSearch()}
                  placeholder="Search messages…"
                  aria-label="Search messages"
                  data-testid="team-search-input"
                  className="h-11 w-28 bg-transparent text-sm text-foreground outline-none placeholder:text-muted-foreground md:w-44"
                />
              </div>
            </div>

            {specialView === "threads" ? (
              <div
                className="flex-1 overflow-y-auto"
                data-testid="team-threads-view"
              >
                <div className="flex min-h-11 items-center justify-between gap-2 border-b border-border bg-muted/40 px-4 py-2 text-xs">
                  <span data-testid="team-threads-scope">
                    {threadRoots.length} thread(s) in{" "}
                    {activeChannel?.display_name || "this channel"} (loaded
                    messages)
                  </span>
                  <button
                    onClick={() => setSpecialView(null)}
                    className="text-primary hover:underline"
                  >
                    Back
                  </button>
                </div>
                {threadRoots.length === 0 && (
                  <div className="p-6 text-center text-sm text-muted-foreground">
                    No threads in this channel yet.
                  </div>
                )}
                {threadRoots.map((m) => (
                  <button
                    type="button"
                    key={m.id}
                    className="group w-full cursor-pointer text-left"
                    data-testid={`team-thread-root-${m.id}`}
                    onClick={() => {
                      setThreadRoot(m);
                      setSpecialView(null);
                    }}
                  >
                    <MessageRow m={m} replyCount={replyCounts.get(m.id) ?? 0} />
                  </button>
                ))}
              </div>
            ) : specialView === "drafts" ? (
              <div
                className="flex-1 overflow-y-auto"
                data-testid="team-drafts-view"
              >
                <div className="flex min-h-11 items-center justify-between gap-2 border-b border-border bg-muted/40 px-4 py-2 text-xs">
                  <span>{drafts.length} draft(s)</span>
                  <button
                    onClick={() => setSpecialView(null)}
                    className="text-primary hover:underline"
                  >
                    Back
                  </button>
                </div>
                {drafts.length === 0 && (
                  <div className="p-6 text-center text-sm text-muted-foreground">
                    No saved drafts - start typing in a channel and your unsent
                    text is kept here.
                  </div>
                )}
                {drafts.map((draft) => {
                  const ch =
                    channels.find((c) => c.id === draft.targetId) ||
                    dms.find((d) => d.id === draft.targetId);
                  const title = draft.threadId
                    ? `${ch?.display_name || ch?.name || "Channel"} (thread)`
                    : ch?.display_name || ch?.name || "Channel";
                  return (
                    <button
                      key={`${draft.targetId}:${draft.threadId || ""}`}
                      data-testid="team-draft-item"
                      data-channel={draft.targetId}
                      data-thread={draft.threadId || ""}
                      onClick={() => openDraft(draft)}
                      className="flex w-full flex-col items-start border-b px-4 py-2 text-left hover:bg-muted/40"
                    >
                      <span className="text-sm font-medium">{title}</span>
                      <span className="line-clamp-2 text-xs text-muted-foreground">
                        {draft.text}
                      </span>
                    </button>
                  );
                })}
                <p className="px-4 py-2 text-xs text-muted-foreground">
                  {LEGACY_DRAFT_LIMITATION}
                </p>
              </div>
            ) : searchError ? (
              <div
                className="flex-1 overflow-y-auto"
                data-testid="team-search-error"
              >
                <div className="flex min-h-11 items-center justify-between gap-2 border-b border-border bg-muted/40 px-4 py-2 text-xs">
                  <span>Search failed</span>
                  <button
                    data-testid="team-search-retry"
                    onClick={() => void runSearch()}
                    className="text-primary hover:underline"
                  >
                    Retry
                  </button>
                </div>
                <div className="p-6 text-center text-sm text-destructive">
                  {searchError}
                </div>
              </div>
            ) : searchResults !== null ? (
              <div className="flex-1 overflow-y-auto">
                <div className="flex min-h-11 items-center justify-between gap-2 border-b border-border bg-muted/40 px-4 py-2 text-xs">
                  <span>
                    {searchEmpty ? (
                      <span data-testid="team-search-empty">
                        No results for “{searchQ}”
                      </span>
                    ) : (
                      <>
                        {searchResults.length} result(s) for “{searchQ}”
                      </>
                    )}
                  </span>
                  <button
                    data-testid="team-search-clear"
                    onClick={() => {
                      dismissSearch();
                      setSearchQ("");
                    }}
                    className="text-primary hover:underline"
                  >
                    Clear
                  </button>
                </div>
                {searchResults.map((m) => (
                  <MessageRow key={m.id} m={m} />
                ))}
              </div>
            ) : (
              <div
                ref={scrollRef}
                className="flex-1 overflow-y-auto"
                data-testid="team-messages-scroller"
                onScroll={() => {
                  const el = scrollRef.current;
                  if (!el || pendingAnchorRef.current) return;
                  stickBottomRef.current =
                    el.scrollHeight - el.scrollTop - el.clientHeight < 200;
                }}
              >
                {hasOlder && msgStatus !== "loading" && messages.length > 0 && (
                  <div className="flex justify-center py-2">
                    <Button
                      size="sm"
                      variant="outline"
                      data-testid="team-load-older"
                      onClick={() => void loadOlder()}
                    >
                      Load older messages
                    </Button>
                  </div>
                )}
                {olderError && (
                  <div className="px-4 text-center text-xs text-destructive">
                    {olderError}{" "}
                    <button
                      className="underline"
                      onClick={() => void loadOlder()}
                    >
                      Retry
                    </button>
                  </div>
                )}
                {refreshError && (
                  <div
                    className="px-4 py-2 text-xs text-destructive"
                    data-testid="team-refresh-error"
                  >
                    {refreshError}{" "}
                    <button
                      className="underline"
                      data-testid="team-messages-retry"
                      onClick={() => setMsgEpoch((n) => n + 1)}
                    >
                      Retry
                    </button>
                  </div>
                )}
                {msgStatus === "loading" && (
                  <div
                    className="p-6 text-center text-sm text-muted-foreground"
                    data-testid="team-messages-loading"
                  >
                    Loading messages…
                  </div>
                )}
                {msgStatus === "error" && (
                  <div
                    className="p-6 text-center text-sm text-destructive"
                    data-testid="team-messages-error"
                  >
                    {msgError}{" "}
                    <button
                      className="underline"
                      data-testid="team-messages-retry"
                      onClick={() => setMsgEpoch((n) => n + 1)}
                    >
                      Retry
                    </button>
                  </div>
                )}
                {msgStatus === "empty" && activeChannel && (
                  <div
                    className="flex h-full items-center justify-center text-sm text-muted-foreground"
                    data-testid="team-messages-empty"
                  >
                    No messages yet - say hello 👋
                  </div>
                )}
                {messages
                  .filter(
                    (m) =>
                      m.deleted_at ||
                      (m.body && m.body.trim()) ||
                      (m.attachments && m.attachments.length > 0),
                  )
                  .map((m, i, arr) => {
                    const prev = arr[i - 1];
                    const isReply = !!m.thread_root_id;
                    const grouped =
                      !!prev &&
                      prev.author === m.author &&
                      !m.thread_root_id &&
                      !prev.thread_root_id &&
                      !m.deleted_at &&
                      !!m.created_at &&
                      !!prev.created_at &&
                      new Date(m.created_at).getTime() -
                        new Date(prev.created_at).getTime() <
                        5 * 60 * 1000;
                    const resolved = isReply
                      ? resolveThreadRoot(messages, m)
                      : { available: true, root: m };
                    const showThreadHint =
                      isReply &&
                      (!prev || prev.thread_root_id !== m.thread_root_id);
                    return (
                      <div
                        key={m.id}
                        className="group"
                        data-message-id={m.id}
                        data-testid={`team-message-${m.id}`}
                      >
                        {showThreadHint && (
                          <div className="flex items-center gap-1 px-4 pl-14 pt-1 text-xs text-muted-foreground">
                            <CornerDownRight className="h-3 w-3" />
                            <span>thread reply</span>
                          </div>
                        )}
                        <div
                          className={cn(
                            isReply && "ml-7 border-l-2 border-muted/70",
                          )}
                        >
                          <MessageRow
                            m={m}
                            grouped={grouped}
                            replyCount={
                              isReply ? 0 : (replyCounts.get(m.id) ?? 0)
                            }
                            onOpenThread={
                              m.deleted_at
                                ? undefined
                                : resolved.available &&
                                    resolved.root &&
                                    !resolved.root.deleted_at
                                  ? () => setThreadRoot(resolved.root)
                                  : undefined
                            }
                          />
                        </div>
                      </div>
                    );
                  })}
              </div>
            )}

            {activeChannel &&
              !specialView &&
              searchResults === null &&
              !searchError && (
                <Composer
                  key={composerIdentityKey(identity, {
                    channelId: activeChannel.id,
                  })}
                  placeholder={
                    activeIsDm
                      ? `Message ${activeChannel.display_name ?? ""}`
                      : `Message #${activeChannel.name ?? ""}`
                  }
                  onSend={sendToChannel}
                  channelId={activeChannel.id}
                  uploadFile={(file) =>
                    client.uploadFile(activeChannel.id, file)
                  }
                  members={directory}
                  onNeedDirectory={ensureDirectory}
                  draftKey={mainDraftKey}
                  onDraftChange={onDraftChange}
                />
              )}
          </main>

          {threadUnavailable && !threadRoot && (
            <aside
              className="flex w-full max-w-md shrink-0 flex-col border-l border-border bg-card max-xl:fixed max-xl:inset-0 max-xl:z-50 max-xl:max-w-none"
              data-testid="team-thread-unavailable"
            >
              <div className="flex min-h-14 items-center justify-between border-b border-border px-4 py-3">
                <span className="text-sm font-semibold text-foreground">
                  Thread
                </span>
                <button
                  data-testid="team-thread-close"
                  onClick={() => setThreadUnavailable(null)}
                  className="flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="p-4 text-sm text-muted-foreground">
                This thread isn't loaded yet. Load older messages in this
                channel, then open the draft again.
              </div>
            </aside>
          )}

          {threadRoot && (
            <aside
              className="flex w-full max-w-md shrink-0 flex-col border-l border-border bg-card max-xl:fixed max-xl:inset-0 max-xl:z-50 max-xl:max-w-none"
              data-testid="team-thread-panel"
            >
              <div className="flex min-h-14 items-center justify-between border-b border-border px-4 py-3">
                <span className="text-sm font-semibold text-foreground">
                  Thread
                </span>
                <button
                  data-testid="team-thread-close"
                  onClick={() => setThreadRoot(null)}
                  className="flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="flex-1 overflow-y-auto">
                <div className="border-b bg-muted/30">
                  <MessageRow m={threadRoot} />
                </div>
                {threadError && (
                  <div
                    className="p-4 text-sm text-destructive"
                    data-testid="team-thread-error"
                  >
                    {threadError}{" "}
                    <button
                      className="underline"
                      onClick={() => setThreadEpoch((n) => n + 1)}
                    >
                      Retry
                    </button>
                  </div>
                )}
                {threadMsgs.map((m) => (
                  <MessageRow key={m.id} m={m} />
                ))}
              </div>
              {!threadRoot.deleted_at && activeChannel && (
                <Composer
                  key={composerIdentityKey(identity, {
                    channelId: activeChannel.id,
                    threadId: threadRoot.id,
                  })}
                  placeholder="Reply…"
                  onSend={sendToThread}
                  channelId={activeChannel.id}
                  uploadFile={(file) =>
                    client.uploadFile(activeChannel.id, file)
                  }
                  members={directory}
                  onNeedDirectory={ensureDirectory}
                  draftKey={threadDraftKey}
                  onDraftChange={onDraftChange}
                />
              )}
            </aside>
          )}

          <ConfirmDialog
            open={!!toDelete}
            onOpenChange={(o) => !o && setToDelete(null)}
            title="Delete channel"
            description={
              toDelete
                ? `Permanently delete "#${toDelete.display_name || toDelete.name}" and all its messages. This cannot be undone.`
                : ""
            }
            destructive
            onConfirm={async () => {
              if (!toDelete) return;
              const deletedId = toDelete.id;
              try {
                await client.deleteChannel(deletedId);
                toast.success("Channel deleted");
                setToDelete(null);
                if (activeId === deletedId) setActiveId(null);
                await loadChannels();
              } catch (err) {
                toast.error(
                  err instanceof Error
                    ? err.message.slice(0, 160)
                    : "Failed to delete",
                );
                throw err;
              }
            }}
          />
        </div>
      </div>
    </>
  );
}
