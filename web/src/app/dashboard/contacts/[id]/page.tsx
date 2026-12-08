"use client";

import { Suspense, useCallback, useEffect, useId, useRef, useState } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import dynamic from "next/dynamic";
import { ArrowLeft, Phone, CalendarPlus, UserRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { cn } from "@/lib/utils";
import { useDiscardGuard } from "@/lib/use-discard-guard";

import { PageHeader } from "@/components/page-header";
import { openPhone as openWith } from "@/lib/contact-phone";
import { ContactPanel } from "@/components/contact-panel";
import { ContactLeanSections } from "@/components/lean/contact-lean-sections";
import {
  ConversationThread,
  type ThreadMessage,
  type SendOptions,
} from "@/components/conversation-thread";


const QuickBookSlideOver = dynamic(
  () =>
    import("@/components/scheduling/quick-book-slide-over").then(
      (m) => m.QuickBookSlideOver
    ),
  { ssr: false }
);
import { ActivityTimeline } from "@/components/activity-timeline";
import { ContactTasks } from "@/components/contacts/contact-tasks";
import { SmsDrafts } from "@/components/contacts/sms-drafts";
import { PropertySection } from "@/components/properties/property-section";
import { apiFetch, ApiError, getActiveOrgId, setActiveOrgId, ACTIVE_ORG_EVENT } from "@/lib/api";
import { ConversationIdentityBoundary, useConversationTransport } from "@/lib/conversations-state";
import { safeContactsReturn, type TaskBucket } from "@/lib/contacts-workflow";
import { pinActiveOrgForLoad } from "@/lib/use-orgs";
import { toast } from "@/components/ui/sonner";
import { usePageData } from "@/lib/use-page-data";
import { useVisibleInterval } from "@/lib/use-visible-interval";
import type { Activity, ActivityListResponse, Org } from "@/lib/types";

interface Contact {
  id: string;
  first_name: string | null;
  last_name: string | null;
  full_name: string | null;
  phone: string | null;
}

async function fetchContactResolvingOrg(
  id: string,
  signal: AbortSignal,
  read: typeof apiFetch = apiFetch
): Promise<Contact> {

  const current = getActiveOrgId();
  try {
    const contact = await read<Contact>(`/api/v1/contacts/${id}`, { signal });

    if (current) {
      pinActiveOrgForLoad(current);
      setActiveOrgId(current);
    }
    return contact;
  } catch (err) {
    if (!(err instanceof ApiError) || err.status !== 404) throw err;

    let orgs: Org[];
    try {
      orgs = await read<Org[]>("/api/v1/orgs", { signal });
    } catch {
      throw err;
    }

    for (const o of orgs) {
      if (o.id === current) continue;
      try {
        const contact = await read<Contact>(`/api/v1/contacts/${id}`, {
          signal,
          headers: { "X-Org-Id": o.id },
        });

        pinActiveOrgForLoad(o.id);
        setActiveOrgId(o.id);
        return contact;
      } catch (retryErr) {
        if (retryErr instanceof ApiError && retryErr.status === 404) continue;

        throw err;
      }
    }
    throw err;
  }
}

function nameOf(c: Contact): string {
  return (
    c.full_name?.trim() ||
    [c.first_name, c.last_name].filter(Boolean).join(" ").trim() ||
    c.phone ||
    "Unnamed contact"
  );
}

function apiMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String((parsed as { detail: unknown }).detail);
      }
    } catch {

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

const ACTIVITY_PAGE = 25;

function ContactDetailInner() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const id = params.id;
  const backHref = safeContactsReturn(searchParams.get("from")) ?? "/dashboard/contacts";
  return <ContactDetailBody key={id} id={id} backHref={backHref} />;
}

function ContactDetailBody({ id, backHref }: { id: string; backHref: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();

  const mount = useId();

  const orgId = getActiveOrgId() ?? "none";
  const [view, setView] = useState(() => {

    const initial = searchParams.get("view");
    return initial === "activity" ||
      initial === "tasks" ||
      initial === "sales" ||
      initial === "drafts" ||
      initial === "properties"
      ? initial
      : "messages";
  });
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [taskBucket, setTaskBucket] = useState<TaskBucket>("open");
  const [taskPage, setTaskPage] = useState(0);
  const [reviewed, setReviewed] = useState<{
    org: string;
    contact: string;
    body: string;
    nonce: number;
  } | null>(null);
  const scopedDraft =
    reviewed && reviewed.org === orgId && reviewed.contact === id
      ? { body: reviewed.body, nonce: reviewed.nonce }
      : null;

  const { read: resolverRead } = useConversationTransport(`contact-resolver:${id}`);
  const contactState = usePageData<Contact>({ cacheKey: `app/dashboard/contacts/[id]/page.tsx#${mount}`,
    deps: [id],
    fetcher: (signal) => fetchContactResolvingOrg(id, signal, resolverRead),
  });
  const contact = contactState.status === "success" ? contactState.data : null;
  const loadError = contactState.status === "error" ? contactState.error : null;
  const loadRetry = contactState.status === "error" ? contactState.retry : null;

  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ThreadMessage[]>([]);
  const [threadLoading, setThreadLoading] = useState(true);
  const [sending, setSending] = useState(false);

  const [bookingOpen, setBookingOpen] = useState(false);

  const bookingDiscard = useDiscardGuard({
    isDirty: false,
    onClose: () => setBookingOpen(false),
    description: "Your booking details will be lost.",
  });

  const [activities, setActivities] = useState<Activity[]>([]);
  const [activitiesLoading, setActivitiesLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);

  const [orgEpoch, setOrgEpoch] = useState(0);
  useEffect(() => {
    const bump = () => setOrgEpoch((n) => n + 1);
    window.addEventListener(ACTIVE_ORG_EVENT, bump);
    return () => window.removeEventListener(ACTIVE_ORG_EVENT, bump);
  }, []);
  const resolvedContactId = contact?.id ?? null;
  const threadKey = resolvedContactId ? `${orgEpoch}:${resolvedContactId}` : "unresolved";
  const { request: scopedRequest, lifetime: scopedLifetime } = useConversationTransport(threadKey);
  const threadKeyRef = useRef(threadKey);
  threadKeyRef.current = threadKey;
  const loadActivities = useCallback(
    async (before?: string) => {
      const key = threadKeyRef.current;
      if (before) setLoadingMore(true);
      else setActivitiesLoading(true);
      try {
        const qs = new URLSearchParams({ limit: String(ACTIVITY_PAGE) });
        if (before) qs.set("before", before);
        const data = await scopedRequest<ActivityListResponse>(
          `/api/v1/contacts/${id}/activities?${qs.toString()}`
        );
        if (!scopedLifetime.current() || key !== threadKeyRef.current) return;
        const items = data.items ?? [];
        setHasMore(items.length === ACTIVITY_PAGE);
        setActivities((prev) => (before ? [...prev, ...items] : items));
      } catch {
        if (!before && scopedLifetime.current() && key === threadKeyRef.current) setActivities([]);
      } finally {
        if (scopedLifetime.current() && key === threadKeyRef.current) {
          setActivitiesLoading(false);
          setLoadingMore(false);
        }
      }
    },
    [id, scopedRequest, scopedLifetime]
  );

  const threadLoadedRef = useRef(false);
  const loadThread = useCallback(async () => {
    const key = threadKeyRef.current;
    if (!threadLoadedRef.current) setThreadLoading(true);
    try {
      const conv = await scopedRequest<{ id: string }>(
        `/api/v1/contacts/${id}/conversations`,
        { method: "POST" }
      );
      const msgs = await scopedRequest<ThreadMessage[]>(
        `/api/v1/conversations/${conv.id}/messages`
      );
      if (!scopedLifetime.current() || key !== threadKeyRef.current) return;
      setConversationId(conv.id);
      setMessages(msgs);
      threadLoadedRef.current = true;
    } catch {
      if (!scopedLifetime.current() || key !== threadKeyRef.current) return;
      setConversationId(null);
      setMessages([]);
    } finally {
      if (scopedLifetime.current() && key === threadKeyRef.current) setThreadLoading(false);
    }
  }, [id, scopedRequest, scopedLifetime]);

  useEffect(() => {
    setMessages([]);
    setActivities([]);
    setConversationId(null);
    setHasMore(false);
    threadLoadedRef.current = false;
  }, [id]);

  useEffect(() => {
    if (!resolvedContactId) return;
    threadLoadedRef.current = false;
    void loadActivities();
    void loadThread();
  }, [resolvedContactId, loadActivities, loadThread]);

  useVisibleInterval(loadThread, 8000, !!resolvedContactId);

  const handleSend = async (body: string, opts?: SendOptions) => {
    if (!conversationId) throw new Error("Conversation unavailable");
    const key = threadKeyRef.current;
    setSending(true);
    try {
      const reqBody: { body: string; media_urls?: string[] } = { body };
      if (opts?.mediaUrls?.length) reqBody.media_urls = opts.mediaUrls;
      const msg = await scopedRequest<ThreadMessage>(
        `/api/v1/conversations/${conversationId}/messages`,
        { method: "POST", body: JSON.stringify(reqBody) }
      );
      if (!scopedLifetime.current() || key !== threadKeyRef.current) return;
      setMessages((prev) => [...prev, msg]);
      void loadActivities();
    } catch (err) {
      if (!scopedLifetime.current() || key !== threadKeyRef.current) return;
      toast.error(apiMessage(err));
      throw err;
    } finally {
      if (scopedLifetime.current() && key === threadKeyRef.current) setSending(false);
    }
  };

  if (loadError) {
    return (
      <>
        <PageHeader title="Contact" />
        <div className="flex-1 overflow-y-auto p-6">
          <button
            type="button"
            onClick={() => router.push(backHref)}
            className="mb-4 flex min-h-11 items-center gap-1.5 rounded-lg px-2 text-sm text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ArrowLeft className="size-4" /> Contacts
          </button>
          <p className="text-sm text-destructive">{loadError}</p>
          {loadRetry && <button type="button" onClick={() => loadRetry()} className="mt-2 min-h-9 rounded-md border border-border px-3 text-sm hover:bg-muted">Retry</button>}
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Contacts" />
      <div className="flex min-h-0 flex-1 flex-col gap-2 p-2 sm:p-3 lg:p-5">
        <div className="shrink-0 md:hidden">
          <Button variant="outline" className="w-full" aria-expanded={detailsOpen} onClick={() => setDetailsOpen(open => !open)}><UserRound className="size-4" />{detailsOpen ? "Back to record" : "Contact details"}</Button>
        </div>
        <div key={id} data-testid="contact-record-workspace" className="flex min-h-0 min-w-0 flex-1 overflow-hidden rounded-xl border border-border bg-card">

          <aside data-ui-surface="dark" aria-label="Contact details" className={cn("min-h-0 shrink-0 flex-col bg-background text-foreground md:flex md:w-[300px] md:border-r md:border-border", detailsOpen ? "flex w-full" : "hidden")}>
            <button type="button" onClick={() => router.push(backHref)} className="flex min-h-11 shrink-0 items-center gap-2 rounded-none border-b border-border px-3 text-xs text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"><ArrowLeft className="size-4" />Back to contacts</button>
            <div className="min-h-0 flex-1 overflow-y-auto">
              {contact && <ContactPanel contactId={id} />}
            </div>
          </aside>

          <section className={cn("min-h-0 min-w-0 flex-1 flex-col md:flex", detailsOpen ? "hidden" : "flex")}>
            <header className="flex min-h-14 shrink-0 items-center gap-2 border-b border-border px-4">
              <h2 className="min-w-0 flex-1 truncate text-base font-semibold text-foreground">{contact ? nameOf(contact) : "Loading contact…"}</h2>
              {contact?.phone && <Button variant="ghost" size="icon" aria-label={`Call ${nameOf(contact)}`} onClick={() => {
                if (!contact?.phone) return;
                void openWith({ phone: contact.phone, contactId: id, name: nameOf(contact) });
              }}><Phone className="size-4" /></Button>}
              {contact && <Button variant="ghost" size="icon" aria-label="Add appointment" onClick={() => setBookingOpen(true)}><CalendarPlus className="size-4" /></Button>}
            </header>
            <nav aria-label="Contact record views" className="flex shrink-0 gap-1 overflow-x-auto border-b border-border px-3 pb-2">
              {([['messages', 'Messages'], ['activity', 'Activity'], ['tasks', 'Tasks'], ['sales', 'Sales'], ['drafts', 'Drafts'], ['properties', 'Properties']] as const).map(([key, label]) => <button key={key} type="button" aria-pressed={view === key} onClick={() => setView(key)} className={cn("min-h-11 shrink-0 rounded-lg border px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring", view === key ? "border-rule-strong bg-panel-3 font-medium text-foreground" : "border-transparent text-muted-foreground hover:bg-muted hover:text-foreground")}>{label}</button>)}
            </nav>

            <div data-testid="contact-messages-view" className={cn("min-h-0 flex-1 flex-col", view === "messages" ? "flex" : "hidden")}>
              <ConversationThread
                key={`${orgId}:${id}`}
                messages={messages}
                loading={threadLoading}
                sending={sending}
                onSend={handleSend}
                composerDisabled={!conversationId || !contact?.phone}
                composerPlaceholder={contact?.phone ? "Type a message…" : "No phone number on file"}
                emptyLabel="No messages yet"
                reviewedDraft={scopedDraft}
                onReviewedDraftConsumed={() => setReviewed(null)}
              />
            </div>
            <div className={cn("min-h-0 flex-1 overflow-y-auto p-4 sm:p-6", view === "activity" ? "block" : "hidden")}>
              <ActivityTimeline
                activities={activities.filter((a) => a.kind !== "sms" && a.kind !== "email")}
                loading={activitiesLoading}
                hasMore={hasMore}
                loadingMore={loadingMore}
                onLoadMore={() => {
                  const last = activities[activities.length - 1];
                  if (last) void loadActivities(last.created_at);
                }}
              />
            </div>
            {contact && <>
              <div className={cn("min-h-0 flex-1 overflow-y-auto p-4 sm:p-6", view === "tasks" ? "block" : "hidden")}>
                <ContactTasks mode="contact" contactId={id} bucket={taskBucket} page={taskPage} onBucketChange={next => { setTaskBucket(next); setTaskPage(0); }} onPageChange={setTaskPage} cacheKey={`contact-record-tasks:${id}`} />
              </div>
              <div className={cn("min-h-0 flex-1 overflow-y-auto p-4 sm:p-6", view === "sales" ? "block" : "hidden")}>
                <ContactLeanSections contactId={id} />

              </div>
              <div className={cn("min-h-0 flex-1 overflow-y-auto p-4 sm:p-6", view === "drafts" ? "block" : "hidden")}>
                <SmsDrafts key={`${orgId}:${id}`} contactId={id} cacheKey={`contact-record-drafts:${id}`} onUseDraft={body => {
                  setReviewed({ org: orgId, contact: id, body, nonce: Date.now() });
                  setView("messages");
                }} />
              </div>
              <div className={cn("min-h-0 flex-1 overflow-y-auto p-4 sm:p-6", view === "properties" ? "block" : "hidden")}>
                <PropertySection contactId={id} />
              </div>
            </>}
          </section>
        </div>
      </div>

      {bookingOpen && contact && (
        <QuickBookSlideOver
          contactId={id}
          contactName={nameOf(contact)}
          onClose={bookingDiscard.requestClose}
          onSuccess={() => {
            setBookingOpen(false);
            void loadActivities();
          }}
        />
      )}
      <ConfirmDialog {...bookingDiscard.dialogProps} />
    </>
  );
}

export default function ContactDetailPage() {

  return (
    <Suspense
      fallback={
        <div className="flex flex-1 items-center justify-center">
          <div className="h-full w-full animate-pulse bg-muted" />
        </div>
      }
    >
      <ConversationIdentityBoundary>
        <ContactDetailInner />
      </ConversationIdentityBoundary>
    </Suspense>
  );
}
