"use client";

import { Suspense, useCallback, useEffect, useId, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Archive, CalendarPlus, ChevronLeft, MoreHorizontal, Phone, Plus, Search, Star, UserRound, X } from "lucide-react";
import { ApiError } from "@/lib/api";
import { ConversationIdentityBoundary, conversationsCanEdit, inboxLibrariesCanManage, mergeThreadMessages, useConversationTransport, withoutRetiredSuggestions } from "@/lib/conversations-state";
import { usePageData } from "@/lib/use-page-data";
import { useVisibleInterval } from "@/lib/use-visible-interval";
import { type Me } from "@/lib/use-me";
import { useFeatureFlags } from "@/lib/use-feature-flags";
import { ContentState } from "@/components/ui/content-state";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { PageHeader } from "@/components/page-header";
import { ConversationThread, type ThreadMessage, type SendOptions, type ComposerChannel } from "@/components/conversation-thread";
import { ConversationRightRail } from "@/components/conversation-right-rail";
import { ContactPicker } from "@/components/lean/contact-picker";
import type { ContactLite } from "@/lib/lean-fsm";
import { openPhone as openWith } from "@/lib/contact-phone";
import { QuickBookSlideOver } from "@/components/scheduling/quick-book-slide-over";
import { toast } from "@/components/ui/sonner";
import { ViewsBar } from "@/components/inbox/views-bar";
import { InboxListFilter } from "@/components/inbox/list-menu";
import { ViewManager } from "@/components/inbox/view-manager";
import { SnippetsManager } from "@/components/inbox/snippets-manager";
import { AssignDialog, BulkAssignDialog } from "@/components/inbox/assign-dialog";
import { InboxBulkBar } from "@/components/inbox/bulk-bar";
import type { Snippet } from "@/lib/snippets";
import { conversationDisplayName, EMPTY_INBOX_FILTER, loadLastView, saveLastView, loadInboxSort, saveInboxSort, type ConversationSummary, type ConversationListResponse, type InboxView, type ViewCounts, type InboxScope, type InboxSort, type InboxFilter, type SlaState } from "@/lib/inbox-views";
import { cn } from "@/lib/utils";

type Thread = { conversation: ConversationSummary; messages: ThreadMessage[]; has_more: boolean; next_before: string | null };
function relativeTime(iso: string | null): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const min = Math.round((Date.now() - then) / 60000);
  if (min < 1) return "now";
  if (min < 60) return `${min}m`;
  const hr = Math.round(min / 60);
  if (hr < 24) return `${hr}h`;
  const day = Math.round(hr / 24);
  if (day < 7) return `${day}d`;
  return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
}
function SlaDot({ state }: { state?: SlaState | null }) {
  if (state !== "overdue" && state !== "due_soon") return null;
  const overdue = state === "overdue";
  return <span title={overdue ? "Reply deadline overdue - awaiting your reply" : "Reply deadline due soon"} aria-label={overdue ? "Reply deadline overdue" : "Reply deadline due soon"} className={cn("inline-block size-2 shrink-0 rounded-full", overdue ? "bg-destructive" : "bg-amber-500")} />;
}
function InboxInner() {
  const router = useRouter();
  const params = useSearchParams();
  const mount = useId();
  const { request, lifetime } = useConversationTransport();
  const { flagOn } = useFeatureFlags();

  const [me, setMe] = useState<Me | null>(null);
  const [selected, setSelected] = useState<string | null>(params.get("conversation"));
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState<InboxScope>("team");
  const [view, setView] = useState("sys_all");
  const [overdue, setOverdue] = useState(false);
  const [archived, setArchived] = useState(false);

  const [sort, setSort] = useState<InboxSort>("newest");

  const effectiveOrg = me?.org_id ?? null;
  const onSortChange = useCallback((next: InboxSort) => { setSort(next); saveInboxSort(next, effectiveOrg); }, [effectiveOrg]);
  const [filter, setFilter] = useState<InboxFilter>(EMPTY_INBOX_FILTER);
  const [views, setViews] = useState<InboxView[]>([]);
  const [counts, setCounts] = useState<ViewCounts>({});
  const [viewsStatus, setViewsStatus] = useState("loading");
  const [overdueCount, setOverdueCount] = useState(0);
  const [prefsReady, setPrefsReady] = useState(false);
  const [snippets, setSnippets] = useState<Snippet[]>([]);
  const [snippetsStatus, setSnippetsStatus] = useState("loading");
  const [libraryRetry, setLibraryRetry] = useState(0);
  const [manager, setManager] = useState<"views" | "snippets" | null>(null);
  const [newView, setNewView] = useState(false);
  const listFilterRef = useRef<HTMLButtonElement | null>(null);

  const refocusListFilter = useCallback(() => {
    requestAnimationFrame(() => { if (listFilterRef.current?.isConnected) listFilterRef.current.focus({ preventScroll: true }); });
  }, []);
  const [compose, setCompose] = useState(false);
  const [assignment, setAssignment] = useState<ConversationSummary | null>(null);
  const [book, setBook] = useState<ConversationSummary | null>(null);
  const [ids, setIds] = useState<Set<string>>(new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkAssign, setBulkAssign] = useState(false);
  const [bulkResult, setBulkResult] = useState("");
  const bulkGeneration = useRef(0);

  const listFailedQuery = useRef<string | null>(null);

  const canEdit = conversationsCanEdit(me);
  const canManage = inboxLibrariesCanManage(me);
  const slaOn = flagOn("conversations.sla");
  const snippetsOn = flagOn("inbox.snippets");
  useEffect(() => { void request<Me>("/api/v1/me").then(setMe).catch(() => {}); }, [request]);
  useEffect(() => { const t = setTimeout(() => setQuery(search.trim()), 300); return () => clearTimeout(t); }, [search]);
  useEffect(() => {
    let live = true;
    setViewsStatus("loading"); setSnippetsStatus("loading");
    void request<InboxView[]>("/api/v1/conversations/views").then(v => { if (live) { setViews(v); setViewsStatus("ready"); } }).catch(() => { if (live) setViewsStatus("error"); });
    if (snippetsOn) void request<Snippet[]>("/api/v1/conversations/snippets").then(v => { if (live) { setSnippets(v); setSnippetsStatus("ready"); } }).catch(() => { if (live) setSnippetsStatus("error"); });
    return () => { live = false; };
  }, [request, libraryRetry, snippetsOn]);
  const refreshCounts = useCallback(() => { void request<ViewCounts>("/api/v1/conversations/views/counts").then(setCounts).catch(() => {}); }, [request]);
  useEffect(refreshCounts, [refreshCounts]);
  const refreshOverdue = useCallback(() => {
    if (!slaOn) { setOverdueCount(0); return; }
    void request<{ count: number }>("/api/v1/conversations/overdue/count").then(r => setOverdueCount(r.count)).catch(() => {});
  }, [request, slaOn]);
  useEffect(refreshOverdue, [refreshOverdue]);
  useEffect(() => {
    if (!me || viewsStatus !== "ready" || prefsReady) return;

    setSort(loadInboxSort(effectiveOrg));
    const remembered = loadLastView(effectiveOrg);
    if (remembered && views.some(v => v.id === remembered)) setView(remembered);
    setPrefsReady(true);
  }, [me, effectiveOrg, views, viewsStatus, prefsReady]);
  const selectView = useCallback((id: string) => {
    setView(id); saveLastView(id, effectiveOrg);
    if (id === "sys_all") { setOverdue(false); setArchived(false); setFilter(EMPTY_INBOX_FILTER); setSearch(""); }
  }, [effectiveOrg]);
  const handleViewsSaved = useCallback((next: InboxView[]) => {
    setViews(next);

    setView(prev => {
      if (next.some(v => v.id === prev)) return prev;
      const fallback = next.find(v => v.id === "sys_all") ?? next[0];
      const id = fallback ? fallback.id : "sys_all";
      saveLastView(id, effectiveOrg);
      return id;
    });
  }, [effectiveOrg]);
  const q = new URLSearchParams({ limit: "50", sort, scope, archived: String(archived), unread_only: String(!!filter.unreadOnly) });
  if (query) q.set("search", query);
  else {
    q.set("view_id", view);
    if (overdue && slaOn) q.set("overdue", "true");
    if (filter.channel) q.set("channel", filter.channel);
    if (filter.assignedTo) q.set("assigned_to", filter.assignedTo);
    if (filter.tag) q.set("tag", filter.tag);
  }
  const queryKey = q.toString();

  type TaggedList = ConversationListResponse & { __query: string };
  const list = usePageData<TaggedList>({
    cacheKey: `conversations:${mount}`,
    deps: [prefsReady ? queryKey : "pending-prefs"],
    pollMs: prefsReady ? 10000 : undefined,
    fetcher: signal => {
      if (!prefsReady) return new Promise<TaggedList>((_, reject) => {
        signal.addEventListener("abort", () => reject(new DOMException("prefs pending", "AbortError")));
      });
      const requested = queryKey;
      return request<ConversationListResponse>(`/api/v1/conversations?${requested}`, { signal }).then(data => ({ ...data, __query: requested })).catch((err: unknown) => { if ((err as Error)?.name !== "AbortError") listFailedQuery.current = requested; throw err; });
    },
  });
  const committed = list.status === "success" && list.data.__query === queryKey ? list.data : null;

  const gatedList: typeof list =
    committed || (list.status === "error" && listFailedQuery.current === queryKey) ? list : { status: "loading" };
  const [olderRows, setOlderRows] = useState<ConversationSummary[]>([]);
  const [moreBusy, setMoreBusy] = useState(false);
  const listGeneration = useRef(0);
  useEffect(() => { listGeneration.current++; bulkGeneration.current++; setOlderRows([]); setIds(new Set()); setBulkResult(""); }, [queryKey]);

  const rows = committed ? [...committed.conversations, ...olderRows.filter(r => !committed.conversations.some(c => c.id === r.id))] : [];
  const visibleIds = [...ids].filter(id => rows.some(r => r.id === id));
  const reload = useCallback(() => { listGeneration.current++; setOlderRows([]); if (list.status !== "loading") list.retry(); refreshCounts(); refreshOverdue(); }, [list, refreshCounts, refreshOverdue]);
  const select = (id: string | null) => { setSelected(id); router.replace(id ? `/dashboard/inbox?conversation=${id}` : "/dashboard/inbox", { scroll: false }); };
  const firstOpen = useRef(false);
  useEffect(() => {
    if (!firstOpen.current && rows.length && prefsReady) { firstOpen.current = true; if (!selected && window.matchMedia("(min-width: 1024px)").matches) setSelected(rows[0].id); }
  }, [rows, selected, prefsReady]);
  async function loadMore() {
    if (!lifetime.lock("more")) return;
    const generation = listGeneration.current; setMoreBusy(true);
    try {
      const res = await request<ConversationListResponse>(`/api/v1/conversations?${queryKey}&offset=${rows.length}`);
      if (generation === listGeneration.current) setOlderRows(prev => [...prev, ...res.conversations.filter(r => !prev.some(c => c.id === r.id))]);
    } catch { if (lifetime.current()) toast.error("Could not load more conversations. Retry."); }
    finally { lifetime.unlock("more"); if (lifetime.current()) setMoreBusy(false); }
  }
  async function mutate(c: ConversationSummary, action: string, body?: object, method = "POST") {
    if (!canEdit || !lifetime.lock(c.id)) return;
    try { await request(`/api/v1/conversations/${c.id}/${action}`, { method, body: body ? JSON.stringify(body) : undefined }); reload(); }
    catch { if (lifetime.current()) toast.error(`Could not update ${action}. Retry explicitly.`); }
    finally { lifetime.unlock(c.id); }
  }
  async function runBulk(action: "read" | "unread" | "archive" | "assign", assignedTo?: string | null) {
    if (!canEdit || !lifetime.lock("bulk")) return;
    const generation = bulkGeneration.current;
    const targets = [...visibleIds]; const failed: string[] = []; let done = 0;
    setBulkBusy(true);
    try {
      for (const id of targets) {
        if (!lifetime.current() || generation !== bulkGeneration.current) break;
        try { await request(`/api/v1/conversations/${id}/${action}`, { method: "POST", body: action === "assign" ? JSON.stringify({ assigned_to: assignedTo }) : action === "archive" ? JSON.stringify({ archived: !archived }) : undefined }); done++; }
        catch { failed.push(id); }
      }
      if (lifetime.current() && generation === bulkGeneration.current) {
        setIds(new Set(failed)); setBulkResult(`${done} updated; ${failed.length} failed. ${action === "archive" ? "Only selected conversations changed. A contact can remain through another conversation." : "Failed rows remain selected for explicit retry."}`); reload();
      }
    } finally { lifetime.unlock("bulk"); if (lifetime.current()) setBulkBusy(false); }
  }
  async function start(c: ContactLite | null) {
    if (!c || !canEdit || !lifetime.lock("start")) return;
    try { const row = await request<ConversationSummary>(`/api/v1/contacts/${c.id}/conversations`, { method: "POST" }); setCompose(false); select(row.id); reload(); }
    catch { if (lifetime.current()) toast.error("Could not start conversation"); }
    finally { lifetime.unlock("start"); }
  }

  const activeCustomView = views.find(v => v.id === view && !v.system);
  const viewPillLabel = scope !== "team" ? (scope === "mine" ? "Mine" : "Unassigned") : overdue && slaOn ? "Overdue" : view === "sys_recents" ? "Recents" : activeCustomView ? activeCustomView.name : null;
  const clearViewPill = () => { setScope("team"); setOverdue(false); selectView("sys_all"); };
  const pillTab = view === "sys_unread" ? "unread" : view === "sys_starred" ? "starred" : "all";
  const sortFooterLabel = sort === "newest" ? "Newest activity first" : sort === "oldest" ? "Oldest activity first" : sort === "unread" ? "Unread first" : "Name A-Z";
  return <>
    <PageHeader title="Conversations" />
    <div className="flex min-h-0 flex-1 p-2 sm:p-3 lg:p-5">
    <div data-testid="inbox-workspace" className="flex min-h-0 min-w-0 flex-1 overflow-hidden rounded-xl border border-border bg-card">
      <aside className={cn("shrink-0 flex-col border-r border-border bg-card lg:w-[300px]", selected ? "hidden lg:flex" : "flex w-full")}>
        <div className="space-y-2 border-b border-border p-3">
          <div data-testid="inbox-list-tools" className="flex items-center gap-2">
            <div className="relative min-w-0 flex-1"><Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search conversations" placeholder="Search conversations" className="h-11 w-full rounded-xl border border-border bg-card pl-9 pr-11 text-sm outline-none focus-visible:border-ring" value={search} onChange={e => setSearch(e.target.value)} />{viewsStatus === "ready" && <InboxListFilter triggerRef={listFilterRef} views={views} counts={counts} activeId={view} onSelect={selectView} canManage={canManage} onNewView={() => { setNewView(true); setManager("views"); }} onManage={() => { setNewView(false); setManager("views"); }} scope={scope} onScopeChange={setScope} slaEnabled={slaOn} overdueActive={overdue} overdueCount={overdueCount} onToggleOverdue={() => setOverdue(v => !v)} sort={sort} onSortChange={onSortChange} filter={filter} onFilterChange={setFilter} canSeeStaff={!!me && !me.is_client} selectChecked={visibleIds.length > 0 && visibleIds.length === rows.length} selectCount={committed ? committed.total : rows.length} onSelectVisible={checked => setIds(checked ? new Set(rows.map(r => r.id)) : new Set())} snippetsEnabled={canManage && snippetsOn} onOpenSnippets={() => setManager("snippets")} />}</div>
            {canEdit && <Button type="button" size="icon" className="size-11 shrink-0" aria-label="New conversation" title="New conversation" onClick={() => setCompose(true)}><Plus className="size-5" /></Button>}
          </div>
          {canEdit && visibleIds.length > 0 ? <InboxBulkBar count={visibleIds.length} busy={bulkBusy} onMarkRead={() => void runBulk("read")} onMarkUnread={() => void runBulk("unread")} onAssign={() => setBulkAssign(true)} onArchive={() => void runBulk("archive")} onClear={() => { bulkGeneration.current++; setIds(new Set()); }} selectChecked={visibleIds.length > 0 && visibleIds.length === rows.length} selectCount={committed ? committed.total : rows.length} onSelectVisible={checked => setIds(checked ? new Set(rows.map(r => r.id)) : new Set())} /> : viewsStatus === "ready" ? <ViewsBar tab={pillTab} archived={archived} unreadCount={counts["sys_unread"] ?? 0} viewPill={viewPillLabel} onSelectAll={() => { setScope("team"); setOverdue(false); selectView("sys_all"); }} onSelectUnread={() => { setArchived(false); selectView("sys_unread"); }} onSelectStarred={() => { setArchived(false); selectView("sys_starred"); }} onToggleArchived={() => setArchived(v => !v)} onClearView={clearViewPill} /> : <p className="text-xs">{viewsStatus === "loading" ? "Loading views…" : "Views unavailable."} {viewsStatus === "error" && <button onClick={() => setLibraryRetry(n => n + 1)}>Retry views</button>}</p>}
          {query && <p className="text-xs text-muted-foreground">Global search overrides saved view, channel, tag and overdue filters. Scope, unread and archive selection still apply.</p>}
        </div>
        {bulkResult && <p role="status" className="shrink-0 border-b border-border bg-muted/50 px-3 py-2 text-xs text-foreground">{bulkResult}</p>}
        <div className="min-h-0 flex-1 overflow-y-auto"><ContentState state={gatedList} variant="plain" empty={{ title: "No conversations", description: "No matches in this selection." }}>{() => <>
          {rows.map(c => {
            const primary = conversationDisplayName(c);
            const person = (c.contact_name ?? "").trim();
            const phone = (c.contact_phone ?? "").trim();
            const secondary = c.contact_company?.trim() ? (person && person !== c.contact_company?.trim() && person !== phone ? person : phone && phone !== primary ? phone : "") : (phone && phone !== primary ? phone : "");
            const checked = ids.has(c.id);
            const unreadLabel = c.unread_count > 0 ? `, ${c.unread_count} unread` : "";
            return <div key={c.id} data-testid={`conversation-row-${c.id}`} className={cn("group/row relative flex min-h-[72px] items-start gap-2.5 border-b border-border p-3", selected === c.id ? "bg-muted shadow-[inset_2px_0_0_var(--primary)]" : "hover:bg-muted/60")}>
            <span className="relative flex size-9 shrink-0 items-center justify-center">
              <span aria-hidden="true" className={cn("flex size-9 items-center justify-center rounded-full bg-secondary text-[13px] font-semibold group-hover/row:opacity-0 group-focus-within/row:opacity-0", (checked || visibleIds.length > 0) && "opacity-0")}>{primary.split(/\s+/).slice(0,2).map(part => part[0]).join("").toUpperCase()}</span>
              <input aria-label={`Select ${primary}`} className={cn("absolute inset-0 m-auto size-4 cursor-pointer accent-[var(--primary)]", checked || visibleIds.length > 0 ? "opacity-100" : "opacity-0 group-hover/row:opacity-100 group-focus-within/row:opacity-100 focus-visible:opacity-100")} type="checkbox" checked={checked} onChange={e => setIds(prev => { const next = new Set(prev); if (e.target.checked) next.add(c.id); else next.delete(c.id); return next; })}/>
            </span>
            <button onClick={() => select(c.id)} title={c.contact_name ?? undefined} aria-label={`Open conversation with ${primary}${unreadLabel}`} className="min-w-0 flex-1 text-left"><div className="flex items-baseline gap-2"><div className="min-w-0 flex-1 truncate text-sm font-semibold">{primary}</div><span className="flex shrink-0 items-center gap-1.5"><SlaDot state={c.sla_state} /><span className="text-xs text-muted-foreground">{relativeTime(c.last_message_at)}</span>{c.unread_count > 0 && <span aria-hidden="true" className="size-[9px] shrink-0 rounded-full bg-primary" />}</span></div>{secondary && <div className="truncate text-xs text-muted-foreground">{secondary}</div>}<p className="mt-0.5 truncate text-[13px] text-muted-foreground">{c.last_message_preview || "No messages"}</p><div className="sr-only">{c.channel} {c.unread_count > 0 && `· ${c.unread_count} unread`} {c.sla_state === "overdue" && "· overdue"} {c.sla_state === "due_soon" && "· due soon"}</div></button>
            {canEdit && <button aria-label={c.starred ? "Unstar conversation" : "Star conversation"} onClick={() => void mutate(c,"star",undefined,c.starred ? "DELETE" : "POST")} className={cn("absolute bottom-1.5 right-1.5 flex size-9 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", !c.starred && "opacity-0 group-hover/row:opacity-100 group-focus-within/row:opacity-100 focus-visible:opacity-100")}><Star className={cn("size-4", c.starred && "fill-amber-400 text-amber-400")}/></button>}
          </div>;})}
          {committed && rows.length < committed.total && <button className="min-h-11 w-full p-3 text-xs text-primary" disabled={moreBusy} onClick={() => void loadMore()}>{moreBusy ? "Loading…" : "Load more conversations"}</button>}
        </>}</ContentState></div>
        <footer className="flex shrink-0 items-center justify-between gap-2 border-t border-border px-3 py-2.5 text-xs text-muted-foreground"><span>{(() => { const n = committed ? committed.total : rows.length; return `${n} conversation${n === 1 ? "" : "s"}`; })()}</span><span>{sortFooterLabel}</span></footer>
      </aside>
      {selected ? <SelectedConversation key={selected} id={selected} summary={rows.find(c => c.id === selected)} onBack={() => select(null)} canEdit={canEdit} snippets={snippetsStatus === "ready" ? snippets : []} onChanged={reload} onRead={refreshCounts} onAssign={setAssignment} onBook={setBook} onCall={c => { if (c.contact_phone) void openWith({ phone:c.contact_phone, contactId:c.contact_id, name:conversationDisplayName(c) }); }} /> : <div className="hidden flex-1 items-center justify-center text-sm text-muted-foreground lg:flex">Select a conversation</div>}
    </div>
    </div>
    {snippetsStatus === "error" && snippetsOn && <div role="alert" className="border-t border-border p-2 text-xs">Saved replies unavailable. <button onClick={() => setLibraryRetry(n => n + 1)}>Retry snippets</button></div>}
    {canManage && manager === "views" && viewsStatus === "ready" && <ViewManager key="views-open" open onClose={() => { setManager(null); refocusListFilter(); }} views={views} initialNew={newView} onSaved={handleViewsSaved}/>}
    {canManage && manager === "snippets" && snippetsStatus === "ready" && <SnippetsManager key="snippets-open" open onClose={() => { setManager(null); refocusListFilter(); }} snippets={snippets} onSaved={setSnippets}/>}
    {assignment && <AssignDialog key={assignment.id} conv={assignment} onClose={() => setAssignment(null)} onAssigned={reload}/>}
    {bulkAssign && <BulkAssignDialog open count={visibleIds.length} onClose={() => setBulkAssign(false)} onConfirm={value => runBulk("assign",value)}/>}
    {book && <QuickBookSlideOver contactId={book.contact_id} contactName={conversationDisplayName(book)} onClose={() => setBook(null)} onSuccess={() => { setBook(null); reload(); }}/>}
    {compose && <div role="dialog" aria-modal="true" aria-label="New conversation" className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 p-4 pt-[10dvh]"><div className="relative max-h-[calc(100dvh-2rem)] w-full max-w-md overflow-y-auto rounded-xl border border-border bg-card p-5 shadow-lg sm:p-6"><button aria-label="Close new conversation" className="absolute right-3 top-3 flex size-9 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground" onClick={() => setCompose(false)}><X className="size-4" /></button><h3 className="pr-10 text-base font-semibold text-foreground">New conversation</h3><p className="mt-1 text-sm text-muted-foreground">Choose a contact to start a manual thread.</p><div className="mt-4"><ContactPicker value={null} onChange={start} /></div></div></div>}
  </>;
}

function SelectedConversation({ id, summary, onBack, canEdit, snippets, onChanged, onRead, onAssign, onBook, onCall }: { id: string; summary?: ConversationSummary; onBack: () => void; canEdit: boolean; snippets: Snippet[]; onChanged: () => void; onRead: () => void; onAssign: (c:ConversationSummary) => void; onBook:(c:ConversationSummary)=>void; onCall:(c:ConversationSummary)=>void }) {
  const {request,lifetime} = useConversationTransport(id);
  const [thread,setThread] = useState<Thread | null>(null);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState<string | null>(null);
  const [olderBusy,setOlderBusy] = useState(false);
  const [cursorInvalid,setCursorInvalid] = useState(false);
  const [sending,setSending] = useState(false);
  const [channel,setChannel] = useState<ComposerChannel>(summary?.channel === "email" ? "email" : "sms");
  const [subject,setSubject] = useState("");
  const channelInitialized = useRef(false);
  const [drawer,setDrawer] = useState(false);
  const [wide,setWide] = useState(false);
  const [reviewed,setReviewed] = useState<{body:string;nonce:number}|null>(null);
  const refreshGeneration = useRef(0);
  const retiredSuggestions = useRef(new Set<string>());
  useEffect(() => { const mq=window.matchMedia("(min-width: 1280px)"); const change=()=>setWide(mq.matches); change(); mq.addEventListener("change",change); return ()=>mq.removeEventListener("change",change); },[]);
  const load = useCallback(async (reset = false) => {
    if (sending || !lifetime.lock("history")) return;
    const generation=++refreshGeneration.current;
    try {
      const data=await request<Thread>(`/api/v1/conversations/${id}?limit=100`);
      if(generation!==refreshGeneration.current)return;
      if (!channelInitialized.current) { channelInitialized.current = true; setChannel(data.conversation.channel === "email" ? "email" : "sms"); }
      setThread(prev => !prev || reset ? { ...data, messages: withoutRetiredSuggestions(data.messages, retiredSuggestions.current) } : { ...data, messages:mergeThreadMessages(prev.messages.filter(m => !m.is_suggestion),withoutRetiredSuggestions(data.messages, retiredSuggestions.current)), has_more:prev.has_more, next_before:prev.next_before });
      setError(null); setCursorInvalid(false);

      onRead();
    } catch { if(lifetime.current())setError("History unavailable. Existing messages may be stale. Retry to refresh."); }
    finally { lifetime.unlock("history"); if(lifetime.current())setLoading(false); }
  },[id,request,lifetime,sending,onRead]);
  useEffect(()=>{void load();},[load]);
  useVisibleInterval(useCallback(()=>{if(!cursorInvalid)void load();},[load,cursorInvalid]),10000,true);
  async function older() {
    if(!thread?.next_before || !lifetime.lock("history"))return;

    const generation=refreshGeneration.current;
    setOlderBusy(true);
    try {const data=await request<Thread>(`/api/v1/conversations/${id}?limit=100&before=${encodeURIComponent(thread.next_before)}`);if(generation!==refreshGeneration.current)return;setThread(prev=>prev ? {...prev,messages:mergeThreadMessages(withoutRetiredSuggestions(data.messages,retiredSuggestions.current),prev.messages),has_more:data.has_more,next_before:data.next_before}:{...data,messages:withoutRetiredSuggestions(data.messages,retiredSuggestions.current)});setError(null);}
    catch(e){if(generation!==refreshGeneration.current)return;if(lifetime.current()){setCursorInvalid(e instanceof ApiError && e.status===422);setError(e instanceof ApiError && e.status===422 ? "History changed. Refresh latest history, then retry older messages." : "Older history unavailable. Retry older messages.");}}
    finally{lifetime.unlock("history");if(lifetime.current())setOlderBusy(false);}
  }
  async function send(body:string,opts?:SendOptions) {
    if(!thread || error || !canEdit || !lifetime.lock("send"))throw new Error("Send unavailable");
    setSending(true);const generation=++refreshGeneration.current;
    try {const msg=await request<ThreadMessage>(`/api/v1/conversations/${id}/messages`,{method:"POST",body:JSON.stringify({body,channel:opts?.channel ?? channel,subject:opts?.subject,media_urls:opts?.mediaUrls,cc:opts?.cc,bcc:opts?.bcc,from_account:opts?.fromAccount})});if(generation!==refreshGeneration.current)return;setThread(prev=>prev ? {...prev,messages:mergeThreadMessages(prev.messages,[msg])}:prev);setSubject("");onChanged();}
    catch(e){if(lifetime.current())toast.error("Acceptance was not confirmed. Draft kept. Check history before retrying. No automatic retry.");throw e;}
    finally{lifetime.unlock("send");if(lifetime.current())setSending(false);}
  }
  const c=thread?.conversation;
  async function action(name:string,body?:object){if(!c||!canEdit||!lifetime.lock("action"))return;try{const updated=await request<ConversationSummary>(`/api/v1/conversations/${id}/${name}`,{method:"POST",body:body?JSON.stringify(body):undefined});setThread(prev=>prev?{...prev,conversation:updated}:prev);onChanged();if(name==="archive")toast.success("Selected conversation updated. Another conversation may keep this contact in the list.");}catch{if(lifetime.current())toast.error("Could not update conversation");}finally{lifetime.unlock("action");}}
  return <>
    <section className="flex min-w-0 flex-1 flex-col bg-card">
      <header className="flex min-h-[68px] shrink-0 flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
        <Button variant="ghost" size="icon" className="size-11 lg:hidden" aria-label="Back to conversations" onClick={onBack}><ChevronLeft className="size-5"/></Button>
        {c && <span aria-hidden="true" className="flex size-[30px] shrink-0 items-center justify-center rounded-full border border-border bg-secondary text-xs font-semibold">{conversationDisplayName(c).split(/\s+/).slice(0,2).map(part=>part[0]).join("").toUpperCase()}</span>}
        <div className="min-w-0 flex-1"><h2 className="truncate text-base font-semibold">{c?conversationDisplayName(c):"Loading conversation…"}</h2>{c?.contact_name && c.contact_name !== conversationDisplayName(c) && <p className="truncate text-xs text-muted-foreground">{c.contact_name}</p>}</div>
        {c&&<div className="flex items-center gap-1">
          <Button variant="ghost" size="icon" title="Contact context" aria-label="Contact context" className="size-11 xl:hidden" onClick={()=>setDrawer(true)}><UserRound className="size-4"/></Button>
          {c.contact_phone&&<Button variant="ghost" size="icon" className="hidden size-11 sm:inline-flex" aria-label="Call contact" onClick={()=>onCall(c)}><Phone className="size-4"/></Button>}
          <Button variant="ghost" size="icon" className="hidden size-11 sm:inline-flex" aria-label="Add appointment" onClick={()=>onBook(c)}><CalendarPlus className="size-4"/></Button>
          {canEdit&&<Button variant="ghost" size="icon" className="hidden size-11 sm:inline-flex" aria-label={c.status==="archived"?"Restore conversation":"Archive conversation"} onClick={()=>void action("archive",{archived:c.status!=="archived"})}><Archive className="size-4"/></Button>}
          <DropdownMenu><DropdownMenuTrigger asChild><Button variant="ghost" size="icon" className="size-11" aria-label="More conversation actions"><MoreHorizontal className="size-4"/></Button></DropdownMenuTrigger><DropdownMenuContent align="end">
            {c.contact_phone&&<DropdownMenuItem className="sm:hidden" onClick={()=>onCall(c)}>Call contact</DropdownMenuItem>}
            <DropdownMenuItem className="sm:hidden" onClick={()=>onBook(c)}>Add appointment</DropdownMenuItem>
            {canEdit&&<DropdownMenuItem className="sm:hidden" onClick={()=>void action("archive",{archived:c.status!=="archived"})}>{c.status==="archived"?"Restore conversation":"Archive conversation"}</DropdownMenuItem>}
            {canEdit&&<><DropdownMenuItem onClick={()=>onAssign(c)}>Assign conversation</DropdownMenuItem><DropdownMenuItem onClick={()=>void action(c.unread_count?"read":"unread")}>{c.unread_count?"Mark read":"Mark unread"}</DropdownMenuItem></>}
            <DropdownMenuItem onClick={()=>void navigator.clipboard.writeText(window.location.href).then(()=>toast.success("Conversation link copied")).catch(()=>toast.error("Could not copy link"))}>Copy link</DropdownMenuItem>
          </DropdownMenuContent></DropdownMenu>
        </div>}
      </header>
      {error&&<div role="alert" className="border-b border-border p-2 text-xs text-destructive">{error} <button onClick={()=>void load(cursorInvalid)}>Refresh latest history</button></div>}
      {thread?.has_more&&<button className="border-b border-border p-2 text-xs text-primary" disabled={olderBusy||cursorInvalid} onClick={()=>void older()}>{olderBusy?"Loading older…":"Load older messages"}</button>}
      <ConversationThread messages={thread?.messages??[]} loading={loading} emptyLabel={error?"History could not be loaded":"No messages yet"} sending={sending} onSend={send} composerDisabled={!c||!!error||!canEdit} channel={channel} onChannelChange={setChannel} subject={subject} onSubjectChange={setSubject} recipientName={c?conversationDisplayName(c):undefined} recipientEmail={c?.contact_email??undefined} snippets={snippets} reviewedDraft={reviewed} onReviewedDraftConsumed={()=>setReviewed(null)}/>
    </section>
    {c&&(wide||drawer)&&<aside role={wide?undefined:"dialog"} aria-modal={wide?undefined:true} aria-label="Contact context" data-ui-surface="dark" className={wide?"w-[300px] shrink-0 overflow-y-auto border-l border-border bg-background text-foreground":"fixed inset-0 z-40 overflow-y-auto bg-background text-foreground"}>{!wide&&<div className="sticky top-0 z-10 flex min-h-14 items-center gap-2 border-b border-border bg-background px-3"><button aria-label="Back to conversation" className="flex min-h-11 items-center gap-1.5 rounded-lg px-2 text-sm text-muted-foreground hover:bg-muted hover:text-foreground" onClick={()=>setDrawer(false)}><ChevronLeft className="size-5" />Back</button><span className="min-w-0 flex-1 truncate text-sm font-semibold">Contact</span></div>}<ConversationRightRail key={c.contact_id} contactId={c.contact_id}/> </aside>}
  </>;
}
export default function InboxPage(){return <Suspense fallback={<div>Loading conversations…</div>}><ConversationIdentityBoundary><InboxInner/></ConversationIdentityBoundary></Suspense>;}
