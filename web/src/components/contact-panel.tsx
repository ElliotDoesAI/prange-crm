"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  X,
  Plus,
  Search,
  Trash2,
  ExternalLink,
  Check,
  StickyNote,
  Globe,
  MapPin,
  CalendarDays,
  ChevronRight,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { ApiError } from "@/lib/api";
import { ConversationIdentityBoundary, useConversationTransport } from "@/lib/conversations-state";
import { gbpUrl } from "@/lib/gbp-url";
import { moduleAllows, type Me } from "@/lib/use-me";
import { Switch } from "@/components/ui/switch";
import { Button } from "@/components/ui/button";
import { ContentState } from "@/components/ui/content-state";
import { ContactAiActivity } from "@/components/contact-ai-activity";
import { createContactsExtraApi, type TaskItem } from "@/lib/contacts-extra";
import { dueYmd } from "@/lib/contacts-workflow";
import { usePageData } from "@/lib/use-page-data";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import { toast } from "@/components/ui/sonner";
import type { StaffMember } from "@/lib/inbox-views";
import type { Activity, ActivityListResponse } from "@/lib/types";

const UNASSIGNED_OWNER = "__unassigned__";

interface Contact {
  id: string;
  first_name: string | null;
  last_name: string | null;
  full_name: string | null;
  phone: string | null;
  email: string | null;
  company: string | null;
  owner?: string | null;
  assigned_to?: string | null;
  tags: string[];
  custom: Record<string, unknown>;
  dnc: boolean;

  website?: string | null;
  google_url?: string | null;
  place_id?: string | null;
}

function contactGbpFields(c: Contact): { website: string | null; googleUrl: string | null; placeId: string | null } {
  const custom = c.custom ?? {};
  const pick = (top: string | null | undefined, key: string): string | null => {
    if (top) return top;
    const v = custom[key];
    return typeof v === "string" && v.trim() ? v : null;
  };
  return {
    website: pick(c.website, "website"),
    googleUrl: pick(c.google_url, "google_url"),
    placeId: pick(c.place_id, "place_id"),
  };
}

function ContactLinksSection({ contact }: { contact: Contact }) {
  const { website, googleUrl, placeId } = contactGbpFields(contact);
  const gbpHref = googleUrl || placeId ? gbpUrl({ company: contact.company, name: nameOf(contact), place_id: placeId, google_url: googleUrl }) : null;
  if (!website && !gbpHref) return null;

  return (
    <div data-testid="contact-links-section" className="flex flex-wrap items-center gap-1.5">
      {website && (
        <a
          data-testid="contact-link-website"
          href={website.startsWith("http") ? website : `https://${website}`}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-xs font-medium text-foreground hover:border-primary hover:text-primary"
        >
          <Globe className="size-3" /> Website <ExternalLink className="size-3" />
        </a>
      )}
      {gbpHref && (
        <a
          data-testid="contact-link-gbp"
          href={gbpHref}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-xs font-medium text-foreground hover:border-primary hover:text-primary"
        >
          <MapPin className="size-3" /> Google Business <ExternalLink className="size-3" />
        </a>
      )}
    </div>
  );
}

const ATTRIBUTION_FIELDS: { key: string; label: string }[] = [
  { key: "utm_source", label: "Source" },
  { key: "utm_medium", label: "Medium" },
  { key: "utm_campaign", label: "Campaign" },
  { key: "keyword", label: "Keyword" },
  { key: "ad", label: "Ad / Creative" },
  { key: "adgroupid", label: "Ad group" },
  { key: "matchtype", label: "Match type" },
  { key: "device", label: "Device" },
  { key: "network", label: "Network" },
  { key: "placement", label: "Placement" },
  { key: "gclid", label: "gclid" },
  { key: "gbraid", label: "gbraid" },
  { key: "wbraid", label: "wbraid" },
  { key: "fbclid", label: "fbclid" },
  { key: "landing_page", label: "Landing page" },
  { key: "referrer", label: "Referrer" },
];

function attributionSource(custom: Record<string, unknown>): {
  label: string;
  tone: string;
} | null {
  const src = String(custom.utm_source ?? "").toLowerCase();
  if (custom.gclid || custom.gbraid || custom.wbraid || src === "google")
    return { label: "Google Ads", tone: "bg-blue-100 text-blue-700" };
  if (custom.fbclid || ["facebook", "instagram", "meta", "ig"].includes(src))
    return { label: "Meta", tone: "bg-indigo-100 text-indigo-700" };
  if (custom.utm_source)
    return { label: String(custom.utm_source), tone: "bg-secondary text-secondary-foreground" };
  return null;
}

function AttributionSection({ custom }: { custom: Record<string, unknown> | null }) {
  const c = custom ?? {};
  const rows = ATTRIBUTION_FIELDS.filter((f) => {
    const v = c[f.key];
    return v !== null && v !== undefined && String(v) !== "";
  });
  const source = attributionSource(c);

  if (rows.length === 0 && !source) return null;

  return (
    <div>
      <p className="mb-1.5 flex items-center gap-2 text-xs font-medium text-foreground">
        Attribution / Source
        {source && (
          <span
            className={cn(
              "inline-flex items-center rounded-md px-1.5 py-0.5 text-xs font-semibold",
              source.tone
            )}
          >
            {source.label}
          </span>
        )}
      </p>
      <div className="space-y-1.5 rounded-md border border-border p-2.5">
        {rows.map((f) => {
          const val = String(c[f.key]);
          const isUrl = f.key === "landing_page" || f.key === "referrer";
          return (
            <div key={f.key} className="grid grid-cols-[5.5rem_1fr] gap-2 text-xs">
              <span className="text-muted-foreground">{f.label}</span>
              {isUrl ? (
                <a
                  href={val}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={val}
                  className="truncate text-primary hover:underline"
                >
                  {val}
                </a>
              ) : (
                <span className="truncate text-foreground" title={val}>
                  {val}
                </span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

const QUAL_STATUS_TONE: Record<string, string> = {
  confirmed: "bg-emerald-100 text-emerald-700",
  answered: "bg-emerald-100 text-emerald-700",
  disqualified: "bg-destructive/10 text-destructive",
};

function QualificationSection({ custom }: { custom: Record<string, unknown> | null }) {
  const raw = (custom ?? {})["qualification"];
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const rows = Object.entries(raw as Record<string, unknown>).map(([question, v]) => {
    const e = (v && typeof v === "object" && !Array.isArray(v) ? v : {}) as {
      status?: unknown;
      evidence?: unknown;
      answer?: unknown;
    };
    return {
      question,
      status: typeof e.status === "string" && e.status ? e.status : "undetermined",
      evidence: typeof e.evidence === "string" ? e.evidence : "",
      answer: typeof e.answer === "string" ? e.answer : "",
    };
  });
  if (rows.length === 0) return null;

  return (
    <div data-testid="contact-qualification-section">
      <p className="mb-1.5 text-xs font-medium text-foreground">Qualification</p>
      <div className="space-y-2.5 rounded-md border border-border p-2.5">
        {rows.map((r) => (
          <div key={r.question} className="space-y-0.5" data-testid="qualification-row" data-status={r.status}>
            <div className="flex items-start justify-between gap-2">
              <span className="min-w-0 text-xs text-muted-foreground">{r.question}</span>
              <span
                className={cn(
                  "inline-flex shrink-0 items-center rounded-md px-1.5 py-0.5 text-xs font-semibold",
                  QUAL_STATUS_TONE[r.status] ?? "bg-muted text-muted-foreground"
                )}
              >
                {r.status}
              </span>
            </div>
            {r.answer && <p className="break-words text-xs font-medium text-foreground">{r.answer}</p>}
            {r.evidence && (
              <p className="break-words text-xs italic text-muted-foreground">&ldquo;{r.evidence}&rdquo;</p>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

interface CustomFieldDef {
  key: string;
  label: string;
  type?: string;
  field_type?: string;
  options?: string[] | null;
  folder_id?: string | null;
  position?: number;
}

interface CustomFieldFolder {
  id: string;
  name: string;
  position: number;
}

const OPTION_TYPES = new Set(["SINGLE_OPTIONS", "MULTIPLE_OPTIONS", "RADIO"]);

function nameOf(c: Contact): string {
  return (
    c.full_name?.trim() ||
    [c.first_name, c.last_name].filter(Boolean).join(" ").trim() ||
    c.phone ||
    c.email ||
    "Unnamed contact"
  );
}

function initialsOf(c: Contact): string {
  const n = nameOf(c);
  const parts = n.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return n.slice(0, 2).toUpperCase();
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

function noteTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function noteAuthor(actor: string | null | undefined): string | null {
  if (!actor) return null;
  if (actor.startsWith("agent")) return "AI agent";
  if (actor.startsWith("user:")) return null;
  return actor;
}

type PanelTab = "fields" | "notes" | "dnd" | "actions" | "appointments";

export function ContactPanel(props: { contactId: string; onDeleted?: () => void; showHeader?: boolean; showTasks?: boolean; showAppointments?: boolean }) {
  return <ConversationIdentityBoundary><ContactPanelInner key={props.contactId} {...props}/></ConversationIdentityBoundary>;
}

function StaffConsentEntry({contact}: {contact: Contact}) {
  const { request, lifetime } = useConversationTransport(contact.id);
  const [channel, setChannel] = React.useState<"sms" | "email">("sms");
  const [decision, setDecision] = React.useState("");
  const [method, setMethod] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const destination = channel === "sms" ? contact.phone : contact.email;
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!destination || !decision || !method.trim() || !lifetime.lock("record-consent")) return;
    setBusy(true);
    try {
      await request("/api/v1/suppression/consent", {
        method: "POST",
        body: JSON.stringify({contact_id: contact.id, channel, status: decision, destination, source: method.trim()}),
      });
      setDecision("");
      setMethod("");
      toast.success("Consent entry recorded");
    } catch {
      toast.error("Could not record consent. Check the contact details and try again.");
    } finally {
      setBusy(false);
      lifetime.unlock("record-consent");
    }
  }
  return <form onSubmit={save} className="space-y-2 rounded-md border p-3 text-sm">
    <fieldset disabled={busy} className="grid gap-2">
      <legend className="font-medium">Record a consent decision</legend>
      <label>Channel <select value={channel} onChange={e => {setChannel(e.target.value === "email" ? "email" : "sms"); setDecision(""); setMethod("");}}>
        <option value="sms">Text messages</option><option value="email">Email</option></select></label>
      <p>{destination || "No destination on file."}</p>
      <label>Decision <select required value={decision} onChange={e => setDecision(e.target.value)}>
        <option value="">Select a decision</option><option value="granted">Granted</option>
        <option value="denied">Denied</option><option value="revoked">Revoked</option></select></label>
      <label>How the contact gave this decision
        <input className="block w-full rounded border p-1" required maxLength={300} value={method} onChange={e => setMethod(e.target.value)}/>
      </label>
      <Button type="submit" disabled={!destination || !decision || !method.trim() || busy}>Record decision</Button>
    </fieldset>
  </form>;
}

function RailSection({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="border-b border-border pb-4">
      <div className="mb-2 flex min-h-[44px] items-center justify-between gap-2">
        <h3 className="text-[15px] font-semibold text-foreground">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}

function RailTasks({ contactId, canEdit, creating, onCreatingChange }: { contactId: string; canEdit: boolean; creating: boolean; onCreatingChange: (v: boolean) => void }) {
  const { request } = useConversationTransport(contactId);
  const api = React.useMemo(() => createContactsExtraApi(request), [request]);
  const [items, setItems] = React.useState<TaskItem[]>([]);
  const [status, setStatus] = React.useState<"loading" | "ready" | "error">("loading");
  const [title, setTitle] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [toggling, setToggling] = React.useState<string | null>(null);
  const load = React.useCallback(async () => {
    setStatus("loading");
    try {

      const res = await api.listTasks({ bucket: "open", contactId, limit: 50, offset: 0 });
      setItems((res.items ?? []).slice(0, 5));
      setStatus("ready");
    } catch {
      setStatus("error");
    }
  }, [api, contactId]);
  React.useEffect(() => { void load(); }, [load]);
  const toggle = async (t: TaskItem) => {
    if (toggling) return;
    setToggling(t.id);
    try {
      await api.setTaskDone(t.id, !t.done);
      await load();
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      setToggling(null);
    }
  };
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = title.trim();
    if (!cleaned || busy) return;
    setBusy(true);
    try {
      await api.createTask(contactId, cleaned, null);
      setTitle("");
      onCreatingChange(false);
      await load();
      toast.success("Task created");
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div>
      {status === "loading" ? (
        <p className="py-2 text-xs text-muted-foreground">Loading tasks…</p>
      ) : status === "error" ? (
        <p role="alert" className="py-2 text-xs text-destructive">Tasks unavailable. <button type="button" onClick={() => void load()} className="underline hover:text-foreground">Retry tasks</button></p>
      ) : items.length === 0 && !creating ? (
        <p className="py-2 text-[13px] text-muted-foreground">No open tasks.</p>
      ) : items.length > 0 ? (
        <ul className="divide-y divide-border">
          {items.map((t) => {
            const day = dueYmd(t.due);
            const due = day ?? t.due;
            return (
              <li key={t.id} className="flex min-h-[44px] items-center gap-2.5 py-2">
                <input type="checkbox" checked={t.done} disabled={toggling === t.id} onChange={() => void toggle(t)} aria-label={`Complete task: ${t.title}`} className="size-5 shrink-0 accent-[var(--primary)]" />
                <span className="min-w-0 flex-1 truncate text-sm text-foreground" title={t.title}>{t.title}</span>
                {due && <span className="shrink-0 text-xs text-muted-foreground">{due}</span>}
              </li>
            );
          })}
        </ul>
      ) : null}
      {creating && (
        <form onSubmit={create} className="mt-2 flex items-center gap-1.5">
          <input autoFocus value={title} onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") { onCreatingChange(false); setTitle(""); } }} placeholder="Task title" aria-label="Task title" disabled={!canEdit || busy} className="h-11 min-w-0 flex-1 rounded-md border border-border bg-transparent px-2 text-[13px] outline-none focus-visible:border-ring" />
          <button type="submit" disabled={!canEdit || busy || !title.trim()} aria-label="Add task" className="flex size-11 shrink-0 items-center justify-center rounded-md border border-border text-muted-foreground hover:bg-muted disabled:opacity-50">
            <Check className="size-3.5" />
          </button>
        </form>
      )}
      <a href={`/dashboard/contacts/${contactId}`} className="inline-flex min-h-9 items-center rounded-md px-1 text-[13px] text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">View all tasks</a>
    </div>
  );
}

function ContactPanelInner({
  contactId,
  onDeleted,
  showHeader = true,
  showTasks = false,
  showAppointments = false,
}: {
  contactId: string;
  onDeleted?: () => void;
  showHeader?: boolean;
  showTasks?: boolean;
  showAppointments?: boolean;
}) {
  const { request, lifetime } = useConversationTransport(contactId);
  const [me, setMe] = React.useState<Me | null>(null);
  React.useEffect(() => { void request<Me>("/api/v1/me").then(setMe).catch(() => {}); }, [request]);
  const canEdit = !!me && moduleAllows(me, "contacts", "edit");
  const apiFetch = async <T,>(path: string, options?: RequestInit): Promise<T> => {
    const write = !!options?.method && options.method !== "GET";
    if (write && (!canEdit || !lifetime.lock("contact-write"))) throw new Error("Contact update unavailable");
    try { return await request<T>(path, options); }
    finally { if (write) lifetime.unlock("contact-write"); }
  };
  const [optionsStatus, setOptionsStatus] = React.useState("loading");
  const [optionsRetry, setOptionsRetry] = React.useState(0);
  const [loadError, setLoadError] = React.useState(false);
  const [staffError, setStaffError] = React.useState(false);
  const [notesError, setNotesError] = React.useState(false);
  const router = useRouter();
  const [contact, setContact] = React.useState<Contact | null>(null);
  const [defs, setDefs] = React.useState<CustomFieldDef[]>([]);
  const [folders, setFolders] = React.useState<CustomFieldFolder[]>([]);
  const [tab, setTab] = React.useState<PanelTab>("fields");
  const [taskCreating, setTaskCreating] = React.useState(false);

  const appointmentHistory = usePageData<{ items: Activity[] }>({
    cacheKey: `contact-panel-appointments:${contactId}`,
    deps: [contactId],
    fetcher: signal => showAppointments
      ? request(`/api/v1/contacts/${contactId}/activities?limit=200`, { signal })
      : new Promise<{ items: Activity[] }>(() => {}),
    isEmpty: data => !data.items.some(activity => activity.kind === "appointment"),
  });

  const [newTag, setNewTag] = React.useState("");
  const [addingTag, setAddingTag] = React.useState(false);
  const [tagBusy, setTagBusy] = React.useState(false);
  const [dncBusy, setDncBusy] = React.useState(false);
  const [botBusy, setBotBusy] = React.useState(false);

  const [staff, setStaff] = React.useState<StaffMember[]>([]);
  const [ownerBusy, setOwnerBusy] = React.useState(false);
  const [fieldQuery, setFieldQuery] = React.useState("");
  const [values, setValues] = React.useState<Record<string, string>>({});
  const fieldRevisions = React.useRef<Record<string, number>>({});
  const dirtyFields = React.useRef(new Set<string>());
  const editField = (key: string, value: string) => {
    fieldRevisions.current[key] = (fieldRevisions.current[key] ?? 0) + 1;
    dirtyFields.current.add(key);
    setValues(prev => ({ ...prev, [key]: value }));
  };

  type CoreEditKey = "first_name" | "last_name" | "email" | "phone" | "company";
  const [editingCore, setEditingCore] = React.useState<CoreEditKey | null>(null);
  const [coreDraft, setCoreDraft] = React.useState("");
  const [coreBusy, setCoreBusy] = React.useState(false);

  const [notes, setNotes] = React.useState<Activity[]>([]);
  const [notesLoaded, setNotesLoaded] = React.useState(false);
  const [notesLoading, setNotesLoading] = React.useState(false);
  const [noteDraft, setNoteDraft] = React.useState("");
  const [noteBusy, setNoteBusy] = React.useState(false);

  const load = React.useCallback(async () => {
    try {
      const c = await apiFetch<Contact>(`/api/v1/contacts/${contactId}`);
      setContact(c);
      setLoadError(false);
    } catch (err) {
      if (lifetime.current()) { setLoadError(true); toast.error(apiMessage(err)); }
    }
  }, [contactId, request, lifetime]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const loadNotes = React.useCallback(async () => {
    setNotesLoading(true);
    try {
      const res = await apiFetch<ActivityListResponse>(
        `/api/v1/contacts/${contactId}/activities?limit=200`
      );
      setNotes((res.items ?? []).filter((a) => a.kind === "note"));
      setNotesLoaded(true);
      setNotesError(false);
    } catch (err) {
      if (lifetime.current()) { setNotesError(true); toast.error(apiMessage(err)); }
    } finally {
      if (lifetime.current()) setNotesLoading(false);
    }
  }, [contactId, request, lifetime]);

  React.useEffect(() => {
    setNotes([]);
    setNotesLoaded(false);
    setNoteDraft("");
  }, [contactId]);

  React.useEffect(() => {
    if (tab === "notes" && !notesLoaded && !notesLoading && !notesError) void loadNotes();
  }, [tab, notesLoaded, notesLoading, notesError, loadNotes]);

  const addNote = async () => {
    const body = noteDraft.trim();
    if (!body || noteBusy || !notesLoaded || notesError) return;
    setNoteBusy(true);
    try {
      const created = await apiFetch<Activity>(
        `/api/v1/contacts/${contactId}/notes`,
        { method: "POST", body: JSON.stringify({ body }) }
      );
      setNotes((prev) => [created, ...prev]);
      setNoteDraft("");
      toast.success("Note added");
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      setNoteBusy(false);
    }
  };

  React.useEffect(() => {
    let live = true;
    setOptionsStatus("loading");
    void Promise.all([
      request<CustomFieldDef[]>("/api/v1/custom-fields?entity=contact"),
      request<CustomFieldFolder[]>("/api/v1/custom-field-folders?entity=contact"),
      request<StaffMember[]>("/api/v1/staff"),
    ]).then(([d, f, s]) => {
      if (!live) return;
      setDefs(d); setFolders(f); setStaff(s); setStaffError(false); setOptionsStatus("ready");
    }).catch(() => { if (live) { setOptionsStatus("error"); setStaffError(true); } });
    return () => { live = false; };
  }, [request, optionsRetry]);

  React.useEffect(() => {
    if (!contact) return;
    const next: Record<string, string> = {};
    for (const d of defs) {
      const v = contact.custom?.[d.key];
      next[d.key] = v === null || v === undefined ? "" : String(v);
    }
    setValues(prev => ({ ...next, ...Object.fromEntries([...dirtyFields.current].map(key => [key, prev[key] ?? ""])) }));
  }, [contact, defs]);

  const addTag = async (e: React.FormEvent): Promise<boolean> => {
    e.preventDefault();
    const name = newTag.trim();
    if (!name) return false;
    setTagBusy(true);
    try {
      const updated = await apiFetch<Contact>(`/api/v1/contacts/${contactId}/tags`, {
        method: "POST",
        body: JSON.stringify({ name }),
      });
      setContact(updated);
      setNewTag("");
      return true;
    } catch (err) {
      toast.error(apiMessage(err));
      return false;
    } finally {
      setTagBusy(false);
    }
  };

  const removeTag = async (name: string) => {
    setTagBusy(true);
    try {
      const updated = await apiFetch<Contact>(
        `/api/v1/contacts/${contactId}/tags/${encodeURIComponent(name)}`,
        { method: "DELETE" }
      );
      if (updated) setContact(updated);
      else await load();
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      setTagBusy(false);
    }
  };

  const saveField = async (key: string, value = values[key] ?? "") => {
    if (optionsStatus !== "ready" || !dirtyFields.current.has(key)) return;
    const revision = fieldRevisions.current[key];
    try {
      const updated = await apiFetch<Contact>(
        `/api/v1/contacts/${contactId}/custom/${encodeURIComponent(key)}`,
        { method: "PUT", body: JSON.stringify({ value }) }
      );
      if (fieldRevisions.current[key] === revision) dirtyFields.current.delete(key);
      if (updated) setContact(updated);
      toast.success("Field saved");
    } catch (err) {
      toast.error(apiMessage(err));
    }
  };

  const startEditCore = (key: CoreEditKey) => {
    if (!contact) return;
    setEditingCore(key);
    setCoreDraft(contact[key] ?? "");
  };

  const saveCore = async () => {
    if (!contact || !editingCore) return;
    const key = editingCore;
    const next = coreDraft.trim();

    if ((contact[key] ?? "") === next) {
      setEditingCore(null);
      return;
    }
    setCoreBusy(true);
    try {
      const updated = await apiFetch<Contact>(`/api/v1/contacts/${contactId}`, {
        method: "PATCH",
        body: JSON.stringify({ [key]: next || null }),
      });
      setContact(updated);
      setEditingCore(null);
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      setCoreBusy(false);
    }
  };

  const saveOwner = async (value: string) => {
    if (!contact || ownerBusy || optionsStatus !== "ready") return;
    const userId = value === UNASSIGNED_OWNER ? null : value;
    if ((contact.assigned_to ?? null) === userId) return;
    setOwnerBusy(true);
    try {
      const updated = await apiFetch<Contact>(`/api/v1/contacts/${contactId}`, {
        method: "PATCH",
        body: JSON.stringify({ assigned_to: userId }),
      });
      setContact(updated);
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      setOwnerBusy(false);
    }
  };

  const toggleDnc = async () => {
    if (!contact) return;
    setDncBusy(true);
    try {
      const updated = await apiFetch<Contact>(`/api/v1/contacts/${contactId}`, {
        method: "PATCH",
        body: JSON.stringify({ dnc: !contact.dnc }),
      });
      setContact(updated);
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      setDncBusy(false);
    }
  };

  const KILL_TAG = "stop-bot";
  const botActive = !(contact?.tags ?? []).some(
    (t) => t.toLowerCase() === KILL_TAG
  );
  const toggleBot = async () => {
    if (!contact) return;
    setBotBusy(true);
    try {
      if (botActive) {

        const updated = await apiFetch<Contact>(
          `/api/v1/contacts/${contactId}/tags`,
          { method: "POST", body: JSON.stringify({ name: KILL_TAG }) }
        );
        setContact(updated);
      } else {

        const present = (contact.tags ?? []).find(
          (t) => t.toLowerCase() === KILL_TAG
        );
        const updated = await apiFetch<Contact>(
          `/api/v1/contacts/${contactId}/tags/${encodeURIComponent(present ?? KILL_TAG)}`,
          { method: "DELETE" }
        );
        if (updated) setContact(updated);
        else await load();
      }
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      setBotBusy(false);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm("Delete this contact? This cannot be undone.")) return;
    try {
      await apiFetch<void>(`/api/v1/contacts/${contactId}`, { method: "DELETE" });
      if (onDeleted) onDeleted();
      else router.push("/dashboard/contacts");
    } catch (err) {
      toast.error(apiMessage(err));
    }
  };

  if (!contact && loadError) return <div role="alert" className="p-4 text-sm text-destructive">Contact unavailable. <button type="button" onClick={() => void load()} className="underline hover:text-foreground">Retry contact</button></div>;
  if (!contact) {
    return (
      <div className="space-y-3 p-4" aria-label="Loading contact">
        <div className="flex items-center gap-2.5">
          <div className="size-8 animate-pulse rounded-full bg-muted" />
          <div className="flex-1 space-y-1.5"><div className="h-3.5 w-32 animate-pulse rounded bg-muted" /><div className="h-3 w-24 animate-pulse rounded bg-muted" /></div>
        </div>
        <div className="h-9 animate-pulse rounded-md bg-muted" />
        <div className="h-16 animate-pulse rounded-md bg-muted" />
        <div className="h-24 animate-pulse rounded-md bg-muted" />
      </div>
    );
  }

  const coreFields: {
    label: string;
    value: string | null;
    editKey?: CoreEditKey;
  }[] = [
    { label: "First name", value: contact.first_name, editKey: "first_name" },
    { label: "Last name", value: contact.last_name, editKey: "last_name" },
    { label: "Company", value: contact.company, editKey: "company" },
    { label: "Email", value: contact.email, editKey: "email" },
    { label: "Phone", value: contact.phone, editKey: "phone" },
  ];

  const q = fieldQuery.trim().toLowerCase();
  const filteredDefs = q ? defs.filter((d) => d.label.toLowerCase().includes(q)) : defs;

  const folderName = (id: string | null | undefined): string => {
    if (!id) return "Other fields";
    return folders.find((f) => f.id === id)?.name ?? "Other fields";
  };
  const sortedDefs = [...filteredDefs].sort(
    (a, b) => (a.position ?? 0) - (b.position ?? 0) || a.label.localeCompare(b.label)
  );
  const defGroups = new Map<string, CustomFieldDef[]>();
  for (const d of sortedDefs) {
    const name = folderName(d.folder_id);
    if (!defGroups.has(name)) defGroups.set(name, []);
    defGroups.get(name)!.push(d);
  }

  const orderedGroupNames = [
    ...[...folders]
      .sort((a, b) => a.position - b.position)
      .map((f) => f.name)
      .filter((n) => defGroups.has(n)),
    ...(defGroups.has("Other fields") ? ["Other fields"] : []),
  ];

  const fieldDirty = (key: string) => {
    const saved = contact?.custom?.[key];
    const savedStr = saved === null || saved === undefined ? "" : String(saved);
    return (values[key] ?? "") !== savedStr;
  };

  const renderFieldInput = (d: CustomFieldDef) => {
    const type = d.field_type ?? d.type ?? "TEXT";
    const dirty = fieldDirty(d.key);
    const saveBtn = dirty ? (
      <button
        type="button"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => void saveField(d.key)}
        className="mt-1 inline-flex h-6 items-center rounded-md bg-primary px-2 text-xs font-medium text-primary-foreground hover:bg-primary/90"
      >
        Save
      </button>
    ) : null;
    if (OPTION_TYPES.has(type) && d.options && d.options.length > 0) {
      return (
        <>
          <Select value={values[d.key] || "__empty__"} disabled={!canEdit} onValueChange={(selected) => {
            const value = selected === "__empty__" ? "" : selected;
            editField(d.key, value);
            void saveField(d.key, value);
          }}>
            <SelectTrigger aria-label={d.label} className="mt-1 h-11 border-border text-[13px]"><SelectValue placeholder="Not set" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="__empty__">Not set</SelectItem>
              {d.options.map(o => <SelectItem key={o} value={o}>{o}</SelectItem>)}
            </SelectContent>
          </Select>
          {saveBtn}
        </>
      );
    }
    return (
      <>
        <input
          type={
            type === "DATE"
              ? "date"
              : type === "MONETARY" || type === "NUMERICAL" || type === "NUMBER"
                ? "number"
                : "text"
          }
          value={values[d.key] ?? ""}
          onChange={(e) =>
            editField(d.key, e.target.value)
          }
          onBlur={() => saveField(d.key)}
          aria-label={d.label}
          disabled={!canEdit}
          className="mt-1 h-11 w-full rounded-md border border-border bg-transparent px-2.5 text-[13px] text-foreground outline-none focus-visible:border-ring disabled:cursor-not-allowed disabled:opacity-60"
        />
        {saveBtn}
      </>
    );
  };

  return (
    <div data-testid="contact-panel" className="flex min-w-0 flex-col">
      {showHeader && (() => {
        const secondary = contact.company?.trim() || contact.email || contact.phone;
        const onRecordPage = typeof window !== "undefined" && window.location.pathname === `/dashboard/contacts/${contactId}`;
        return (
          <div className="border-b border-border px-[14px] pb-4 pt-4">
            <span aria-hidden="true" className="flex size-9 items-center justify-center rounded-full bg-muted text-[13px] font-semibold text-foreground">
              {initialsOf(contact)}
            </span>
            <p className="mt-2 truncate text-[18px] font-bold leading-snug text-foreground">{nameOf(contact)}</p>
            {secondary && (
              <p className="mt-0.5 truncate text-xs text-muted-foreground">{secondary}</p>
            )}
            {!onRecordPage && (
              <Button variant="secondary" className="mt-3 w-auto" onClick={() => router.push(`/dashboard/contacts/${contactId}`)}>Open contact</Button>
            )}
          </div>
        );
      })()}

      <div className="space-y-4 px-3.5 py-4">
        {me && !canEdit && <p className="text-xs text-muted-foreground">View only</p>}
        {loadError && <p role="alert" className="text-xs text-destructive">Contact details may be outdated. <button type="button" className="underline hover:text-foreground" onClick={() => void load()}>Retry contact</button></p>}
        {contact.dnc && <p className="text-xs font-medium text-destructive">Do not contact</p>}
        <RailSection title="Contact details">
          <div className="space-y-2.5">
          {coreFields.map((f) => {

            if (!f.editKey) return null;
            const key = f.editKey;
            const isEditing = editingCore === key;
            return (
              <div key={f.label} className="flex min-h-[28px] items-center justify-between gap-2 text-[13px]">
                <span className="shrink-0 text-xs text-muted-foreground">{f.label}</span>
                {isEditing ? (
                  <div className="flex min-w-0 flex-1 items-center justify-end gap-1">
                    <input
                      autoFocus
                      value={coreDraft}
                      onChange={(e) => setCoreDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void saveCore();
                        if (e.key === "Escape") setEditingCore(null);
                      }}
                      disabled={coreBusy}
                      aria-label={f.label}
                      className="h-9 min-w-0 w-40 rounded-md border border-border bg-transparent px-2 text-foreground outline-none focus-visible:border-ring disabled:opacity-50"
                    />
                    <button
                      type="button"
                      onClick={() => void saveCore()}
                      disabled={coreBusy}
                      aria-label="Save"
                      className="flex size-9 shrink-0 items-center justify-center rounded-md border border-border text-accent-text hover:bg-muted disabled:opacity-50"
                    >
                      <Check className="size-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingCore(null)}
                      disabled={coreBusy}
                      aria-label="Cancel"
                      className="flex size-9 shrink-0 items-center justify-center rounded-md border border-border text-muted-foreground hover:bg-muted disabled:opacity-50"
                    >
                      <X className="size-3.5" />
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => startEditCore(key)}
                    aria-label={`Edit ${f.label.toLowerCase()}`}
                    disabled={!canEdit}
                    title={f.value ?? undefined}
                    className="group/field min-w-0 max-w-[68%] rounded px-1 py-1 text-right text-foreground hover:bg-muted disabled:cursor-default"
                  >
                    <span className={cn("block truncate", !f.value && "text-muted-foreground")}>
                      {f.value || "Add…"}
                    </span>
                  </button>
                )}
              </div>
            );
          })}
          </div>

        <div className="grid min-h-[28px] grid-cols-[auto_minmax(0,1fr)] items-center gap-2 text-[13px]">
          <span className="text-xs text-muted-foreground">
            Owner
          </span>
          <Select
            value={contact.assigned_to ?? UNASSIGNED_OWNER}
            onValueChange={saveOwner}
          >
            <SelectTrigger aria-label="Contact owner" className="h-auto min-h-[28px] w-fit max-w-full justify-self-end gap-1 border-0 bg-transparent px-1 py-1 text-[13px] font-normal text-foreground hover:bg-muted" disabled={!canEdit || ownerBusy || optionsStatus !== "ready"}>
              <SelectValue placeholder="Unassigned" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={UNASSIGNED_OWNER}>Unassigned</SelectItem>
              {staff.map((s) => (
                <SelectItem key={s.user_id} value={s.user_id}>
                  {s.email ?? s.user_id}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {optionsStatus !== "ready" && <p role="status" className="text-xs text-muted-foreground">{staffError ? "Contact fields, folders or staff unavailable." : "Loading contact options…"} {optionsStatus === "error" && <button type="button" onClick={() => setOptionsRetry(n => n + 1)} className="underline hover:text-foreground">Retry contact options</button>}</p>}
        {(() => {
          const customSource = contact.custom?.source;
          const topSource = (contact as unknown as { source?: unknown }).source;
          const sourceValue = typeof customSource === "string" && customSource.trim() ? customSource.trim() : typeof topSource === "string" && topSource.trim() ? topSource.trim() : null;
          return sourceValue ? (
            <div className="flex min-h-[28px] items-center justify-between gap-2 text-[13px]">
              <span className="shrink-0 text-xs text-muted-foreground">Source</span>
              <span className="min-w-0 max-w-[68%] truncate text-right text-foreground" title={sourceValue}>{sourceValue}</span>
            </div>
          ) : null;
        })()}
        {typeof contact.custom?.timezone === "string" && contact.custom.timezone && <div className="flex min-h-[28px] items-center justify-between gap-2 text-[13px]">
          <span className="shrink-0 text-xs text-muted-foreground">Time zone</span>
          <span className="min-w-0 max-w-[68%] truncate text-right text-foreground" title="Stored contact time zone; may be estimated from the phone number">{contact.custom.timezone.replaceAll("_", " ")}</span>
        </div>}
        {typeof contact.custom?.lead_score === "number" && Number.isFinite(contact.custom.lead_score) && contact.custom.lead_score >= 0 && contact.custom.lead_score <= 100 && <div className="flex min-h-[28px] items-center justify-between gap-2 text-[13px]">
          <span className="shrink-0 text-xs text-muted-foreground">Lead score</span>
          <span className="min-w-0 max-w-[68%] truncate text-right text-foreground" title={typeof contact.custom.lead_score_reason === "string" ? contact.custom.lead_score_reason : undefined}>{contact.custom.lead_score}{typeof contact.custom.lead_score_band === "string" && contact.custom.lead_score_band ? ` · ${contact.custom.lead_score_band}` : ""}</span>
        </div>}

        <div>
          <p className="mb-1.5 text-xs text-muted-foreground">
            Tags ({(contact.tags ?? []).length})
          </p>
          <div className="flex flex-wrap items-center gap-1.5">
            {(contact.tags ?? []).length === 0 && !addingTag && (
              <span className="text-xs text-muted-foreground">No tags</span>
            )}
            {(contact.tags ?? []).map((t) => (
              <span
                key={t}
                className="inline-flex max-w-full items-center gap-1 rounded border border-border bg-muted px-1.5 py-0.5 text-xs text-foreground [overflow-wrap:anywhere]"
              >
                {t}
                <button
                  type="button"
                  aria-label={`Remove ${t}`}
                  onClick={() => removeTag(t)}
                  disabled={!canEdit || tagBusy}
                  className="rounded-sm hover:bg-foreground/10 disabled:opacity-50"
                >
                  <X className="size-3" />
                </button>
              </span>
            ))}
            {!addingTag && (
              <button
                type="button"
                onClick={() => setAddingTag(true)}
                disabled={!canEdit}
                className="inline-flex min-h-9 items-center rounded-md border border-dashed border-border px-2 text-xs text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50"
              >
                + Add tag
              </button>
            )}
          </div>
          {addingTag && (
          <form onSubmit={(e) => { void addTag(e).then((ok) => { if (ok) setAddingTag(false); }); }} className="mt-2 flex items-center gap-1.5">
            <input
              autoFocus
              value={newTag}
              onChange={(e) => setNewTag(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Escape") { setAddingTag(false); setNewTag(""); } }}
              placeholder="Add tag…"
              aria-label="New tag"
              disabled={!canEdit}
              className="h-11 min-w-0 flex-1 rounded-md border border-border bg-transparent px-2 text-[13px] outline-none focus-visible:border-ring"
            />
            <button
              type="submit"
              disabled={!canEdit || tagBusy || !newTag.trim()}
              className="flex size-11 shrink-0 items-center justify-center rounded-md border border-border text-muted-foreground hover:bg-muted disabled:opacity-50"
              aria-label="Add tag"
            >
              <Plus className="size-3.5" />
            </button>
          </form>
          )}
        </div>
        </RailSection>
        {showTasks && (
          <RailSection title="Follow-up tasks" action={<button type="button" aria-label="Add follow-up task" title="Add follow-up task" onClick={() => setTaskCreating((v) => !v)} className="flex size-11 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"><Plus className="size-4" /></button>}>
            <RailTasks contactId={contactId} canEdit={canEdit} creating={taskCreating} onCreatingChange={setTaskCreating} />
          </RailSection>
        )}
        {showAppointments && (
          <RailSection title="Next appointment">
            <ContentState state={appointmentHistory} variant="plain" skeletonRows={1} empty={{ title: "No upcoming appointments", description: "No appointments appear in this recent activity history." }}>
              {data => {
                const first = data.items.find(activity => activity.kind === "appointment");
                if (!first) return null;
                const recorded = new Date(first.created_at);
                const validDate = !Number.isNaN(recorded.getTime());
                const warning = first.meta && typeof (first.meta as Record<string, unknown>).warning === "string" ? (first.meta as Record<string, unknown>).warning as string : null;
                return (
                  <button type="button" onClick={() => setTab("appointments")} className="flex w-full items-center gap-2.5 rounded-[10px] border border-rule-strong px-3 py-2.5 text-left transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                    <CalendarDays className="size-4 shrink-0 text-muted-foreground" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold text-foreground">{first.body || "Appointment"}</span>
                      {validDate && <span className="block truncate text-xs text-muted-foreground">Recorded <time dateTime={first.created_at}>{recorded.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" })}</time></span>}
                      {warning && <span className="block truncate text-xs text-warning-text">{warning}</span>}
                    </span>
                    <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
                  </button>
                );
              }}
            </ContentState>
          </RailSection>
        )}
        <div className="border-b border-border pb-4">
          <ContactAiActivity contactId={contactId} />
        </div>

        <ContactLinksSection contact={contact} />

        <AttributionSection custom={contact.custom} />

        <QualificationSection custom={contact.custom} />

        <div aria-label="Contact sections" className="flex flex-wrap gap-1 border-b border-border pb-3">
          {(
            [
              ["fields", "All fields"],
              ["notes", "Notes"],
              ["dnd", "Consent / AI"],
              ["actions", "Actions"],
              ...(showAppointments ? [["appointments", "Appointments"]] as [PanelTab, string][] : []),
            ] as [PanelTab, string][]
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              aria-pressed={tab === key}
              className={cn(
                "flex min-h-9 shrink-0 items-center rounded-lg border px-2.5 py-1.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                tab === key
                  ? "border-border bg-muted text-foreground"
                  : "border-transparent text-muted-foreground hover:bg-muted hover:text-foreground"
              )}
            >
              {label}
            </button>
          ))}
        </div>

        {tab === "fields" && (
          <div className="space-y-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <input
                value={fieldQuery}
                onChange={(e) => setFieldQuery(e.target.value)}
                placeholder="Search fields and folders"
                aria-label="Search fields and folders"
                className="h-11 w-full rounded-lg border border-border bg-transparent pl-9 pr-2 text-[13px] outline-none focus-visible:border-ring"
              />
            </div>

            <div className="space-y-4">

              {optionsStatus === "ready" && orderedGroupNames.map((groupName) => (
                <div key={groupName} className="space-y-4 border-t border-border pt-4">
                  <p className="text-sm font-semibold text-foreground">
                    {groupName}
                  </p>
                  {(defGroups.get(groupName) ?? []).map((d) => (
                    <div key={d.key} className="text-xs">
                      <label className="text-muted-foreground">{d.label}</label>
                      {renderFieldInput(d)}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === "dnd" && (
          <div className="space-y-2">
            {me && !me.is_client && moduleAllows(me, "conversations", "edit") && <StaffConsentEntry key={contact.id} contact={contact} />}
            <div className="flex items-center justify-between gap-3 rounded-md border border-border px-3 py-2.5 text-sm">
              <p className="font-medium text-foreground">Do Not Contact</p>
              <Switch checked={contact.dnc} onCheckedChange={toggleDnc} disabled={!canEdit || dncBusy} aria-label="Do not contact this person" />
            </div>
            <div className="flex items-center justify-between rounded-md border border-border px-3 py-2.5 text-sm">
              <div>
                <p className="font-medium text-foreground">Allow AI replies</p>
                <p className="text-xs text-muted-foreground">
                  {botActive
                    ? "Allowed by this contact preference."
                    : "Stopped manually for this contact (stop-bot)."}
                </p>
              </div>
              <Switch
                checked={botActive}
                onCheckedChange={toggleBot}
                disabled={!canEdit || botBusy}
                aria-label="AI agent for this contact"
              />
            </div>
          </div>
        )}

        {tab === "actions" && (
          <div className="space-y-2">
            <button
              type="button"
              onClick={() => router.push(`/dashboard/contacts/${contactId}`)}
              className="flex min-h-11 w-full items-center gap-2 rounded-md border border-border px-3 py-2 text-sm text-foreground hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <ExternalLink className="size-4 shrink-0 text-muted-foreground" />
              View contact
            </button>
            <button
              type="button"
              onClick={handleDelete}
              disabled={!canEdit}
              className="flex min-h-11 w-full items-center gap-2 rounded-md border border-border px-3 py-2 text-sm text-destructive hover:bg-destructive/10 disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Trash2 className="size-4 shrink-0" />
              Delete
            </button>
          </div>
        )}

        {tab === "appointments" && showAppointments && (
          <div className="space-y-4">
            <div className="space-y-2.5">
              <h3 className="text-[15px] font-semibold text-foreground">Appointment history</h3>
              <p className="text-[13px] leading-relaxed text-muted-foreground">Updates from this contact&apos;s latest 200 activities. Open Calendars for the current schedule.</p>
              <a className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-border px-3 text-sm font-medium hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" href="/dashboard/calendars"><CalendarDays className="size-4" />Open Calendars</a>
            </div>
            <ContentState state={appointmentHistory} variant="plain" skeletonRows={3} empty={{ title: "No appointment updates", description: "No appointments appear in this recent activity history.", icon: <CalendarDays className="size-5" /> }}>
              {data => <ol className="space-y-3">
                {data.items.filter(activity => activity.kind === "appointment").map(activity => {
                  const recorded = new Date(activity.created_at);
                  const validDate = !Number.isNaN(recorded.getTime());
                  return (
                    <li key={activity.id} className="rounded-xl border border-border p-3.5">
                      <div className="mb-2 flex items-center gap-2 text-xs text-muted-foreground"><CalendarDays className="size-4 shrink-0" />Appointment update</div>
                      <p className="whitespace-pre-wrap break-words text-sm leading-relaxed [overflow-wrap:anywhere]">{activity.body ?? "Appointment"}</p>
                      {validDate && <p className="mt-3 border-t border-border pt-2 text-xs text-muted-foreground">Recorded <time dateTime={activity.created_at}>{recorded.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" })}</time></p>}
                    </li>
                  );
                })}
              </ol>}
            </ContentState>
            <a className="inline-flex min-h-11 items-center gap-2 border-t border-border pt-4 text-sm font-medium text-accent-text hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" href={`/dashboard/contacts/${contactId}`}><ExternalLink className="size-4 shrink-0" />Open full contact history</a>
          </div>
        )}

        {tab === "notes" && (
          <div className="space-y-3">
            {notesError && <p role="alert" className="text-xs text-destructive">Notes unavailable. <button type="button" onClick={() => void loadNotes()} className="underline hover:text-foreground">Retry notes</button></p>}
            <div className="space-y-2">
              <label htmlFor="contact-note-draft" className="text-xs font-medium text-foreground">Add a note</label>
              <textarea
                id="contact-note-draft"
                value={noteDraft}
                onChange={(e) => setNoteDraft(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                    e.preventDefault();
                    void addNote();
                  }
                }}
                placeholder="Write a note…"
                rows={3}
                disabled={!canEdit}
                className="w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-2 text-[13px] text-foreground outline-none focus-visible:border-ring disabled:cursor-not-allowed disabled:opacity-60"
              />
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs text-muted-foreground">⌘/Ctrl + Enter</span>
                <button
                  type="button"
                  onClick={() => void addNote()}
                  disabled={!canEdit || !notesLoaded || notesError || noteBusy || !noteDraft.trim()}
                  className="min-h-11 rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {noteBusy ? "Adding…" : "Add note"}
                </button>
              </div>
            </div>

            {notesLoading && notes.length === 0 ? (
              <div className="space-y-2" aria-label="Loading notes">
                {[0, 1].map((i) => (
                  <div key={i} className="h-14 animate-pulse rounded-lg border border-border bg-muted/50" />
                ))}
              </div>
            ) : notes.length === 0 && !notesError ? (
              <div className="rounded-lg border border-dashed border-border px-3 py-6 text-center">
                <StickyNote className="mx-auto mb-2 size-4 text-muted-foreground" />
                <p className="text-xs text-muted-foreground">No notes yet.</p>
              </div>
            ) : (
              <div className="space-y-2">
                {notes.map((n) => {
                  const author = noteAuthor(n.actor);
                  return (
                    <div
                      key={n.id}
                      className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2"
                    >
                      <p className="whitespace-pre-wrap break-words text-xs text-amber-900">
                        {n.body}
                      </p>
                      <div className="mt-1 flex items-center gap-1.5 text-xs text-amber-700/80">
                        <StickyNote className="size-3 shrink-0" />
                        {author && <span>{author} ·</span>}
                        <span>{noteTime(n.created_at)}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
