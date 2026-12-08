"use client";

import { Suspense, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowRight,
  Ban,
  ListFilter,
  Mail,
  MessageSquare,
  MoreHorizontal,
  Phone,
  Plus,
  Save,
  Search,
  Tag,
  Trash2,
  Upload,
  Users,
} from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { PillBadge } from "@/components/ui/pill-badge";
import { DataTableToolbar } from "@/components/ui/data-table-toolbar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { FilterPanel } from "@/components/ui/filter-panel";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { apiFetch, ApiError, getActiveOrgId } from "@/lib/api";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useFeatureFlags } from "@/lib/use-feature-flags";
import { openPhone as openWith } from "@/lib/contact-phone";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { toast } from "@/components/ui/sonner";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ImportWizard } from "@/components/contacts/import-wizard";
import { TasksTab } from "@/components/contacts/tasks-tab";
import { CompaniesTab } from "@/components/contacts/companies-tab";
import { BulkTagDialog } from "@/components/contacts/bulk-action-dialogs";
import { contactsExtraApi, type SavedContactView } from "@/lib/contacts-extra";
import {
  EMPTY_QUERY,
  applyClientSide,
  countConditions,
  deleteView,
  loadSavedViews,
  persistSavedViews,
  serializeContactsQuery,
  type FilterFieldRegistry,
  type FilterQuery,
} from "@/lib/smart-list";
import {
  dropSyncedUnsyncedIds,
  loadSavedViewsMeta,
  parseContactsTab,
  parseTaskBucket,
  persistSavedViewsMeta,
  reconcileSavedViews,
  rehydrateQuery,
  renameSavedView,
  snapshotVisibleIds,
  type ActionSnapshot,
  type ContactsTab,
} from "@/lib/contacts-workflow";

interface ContactOwner {
  id: string;
  name: string | null;
}

interface ContactListItem {
  id: string;
  first_name: string | null;
  last_name: string | null;
  full_name: string | null;
  phone: string | null;
  email: string | null;
  company: string | null;
  tags: string[];
  dnc: boolean;
  owner: ContactOwner | null;
  created_at: string;
}

interface ContactListResponse {
  contacts: ContactListItem[];
  total: number;
  limit: number;
  offset: number;
}

interface NewContactForm {
  first_name: string;
  last_name: string;
  phone: string;
  email: string;
  company: string;
}

const EMPTY_FORM: NewContactForm = {
  first_name: "",
  last_name: "",
  phone: "",
  email: "",
  company: "",
};

const PAGE_SIZE = 50;

function extractApiMessage(err: unknown): string {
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

function displayName(c: ContactListItem): string {
  if (c.full_name && c.full_name.trim()) return c.full_name;
  const joined = [c.first_name, c.last_name].filter(Boolean).join(" ").trim();
  return joined || c.phone || c.email || "Unnamed contact";
}

function initialsFromName(name: string): string {
  const parts = name.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return name.slice(0, 2).toUpperCase();
}

function companyOrName(c: ContactListItem): string {
  const company = c.company?.trim();
  return company || displayName(c);
}

function ownerLabel(c: ContactListItem): string {
  if (!c.owner) return "Unassigned";
  return c.owner.name?.trim() || "Assigned";
}

function parseFq(raw: string | null): FilterQuery {
  if (!raw) return EMPTY_QUERY;
  try {
    return rehydrateQuery(JSON.parse(raw) as FilterQuery);
  } catch {
    return EMPTY_QUERY;
  }
}

function ContactsInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { flagOn } = useFeatureFlags();
  const serverFilters = flagOn("contacts.server_filters");
  const orgId = getActiveOrgId() ?? "none";

  const activeTab = parseContactsTab(searchParams.get("tab"));
  const urlQuery = searchParams.get("q")?.trim() ?? "";
  const urlCompany = searchParams.get("company")?.trim() ?? "";
  const urlView = searchParams.get("view")?.trim() ?? "";
  const rawFq = searchParams.get("fq");
  const filterQuery = useMemo(() => parseFq(rawFq), [rawFq]);
  const page = Math.max(1, Number(searchParams.get("page") || "1") || 1);
  const offset = (page - 1) * PAGE_SIZE;
  const taskBucket = parseTaskBucket(searchParams.get("taskFilter"));
  const taskPage = Math.max(0, (Number(searchParams.get("taskPage") || "1") || 1) - 1);
  const companyPage = Math.max(0, (Number(searchParams.get("cpage") || "1") || 1) - 1);

  const [searchInput, setSearchInput] = useState(urlQuery);
  const [reloadKey, setReloadKey] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [selectedScope, setSelectedScope] = useState("");

  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState<NewContactForm>(EMPTY_FORM);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const createGuard = useDiscardGuard({
    isDirty: JSON.stringify(form) !== JSON.stringify(EMPTY_FORM),
    onClose: () => { setCreateOpen(false); setCreateError(null); },
    description: "Your new-contact details will be lost.",
  });
  const [bulkBusy, setBulkBusy] = useState(false);
  const [filterOpen, setFilterOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [tagOpen, setTagOpen] = useState(false);
  const [smsOpen, setSmsOpen] = useState(false);
  const [actionSnap, setActionSnap] = useState<ActionSnapshot | null>(null);
  const [localViews, setLocalViews] = useState<SavedContactView[]>([]);
  const [unsyncedViewIds, setUnsyncedViewIds] = useState<Set<string>>(() => new Set());
  const unsyncedViewIdsRef = useRef(unsyncedViewIds);
  unsyncedViewIdsRef.current = unsyncedViewIds;
  const viewsMountId = useId();
  const scrollerRef = useRef<HTMLDivElement | null>(null);

  const scopeKey = `${orgId}|${activeTab}|${urlQuery}|${urlCompany}|${urlView}|${searchParams.get("fq") ?? ""}|${offset}`;
  const selectedForRender = selectedScope === scopeKey ? selected : new Set<string>();
  if (selectedScope !== scopeKey) {
    setSelectedScope(scopeKey);
    setSelected(new Set());
  }

  const setParams = useCallback(
    (patch: Record<string, string | null>, mode: "replace" | "push" = "replace") => {
      const next = new URLSearchParams(searchParams.toString());
      for (const [key, value] of Object.entries(patch)) {
        if (value == null || value === "") next.delete(key);
        else next.set(key, value);
      }
      const href = `/dashboard/contacts${next.toString() ? `?${next.toString()}` : ""}`;
      if (mode === "push") router.push(href);
      else router.replace(href);
    },
    [router, searchParams]
  );

  useEffect(() => {
    setSearchInput(urlQuery);
  }, [urlQuery]);

  useEffect(() => {
    const t = setTimeout(() => {
      if (searchInput.trim() === urlQuery) return;
      setParams({ q: searchInput.trim() || null, page: "1" });
    }, 400);
    return () => clearTimeout(t);
  }, [searchInput, urlQuery, setParams]);

  const persistUnsynced = useCallback(
    (next: Set<string>) => {
      setUnsyncedViewIds(next);
      persistSavedViewsMeta(orgId, { unsyncedIds: [...next] });
    },
    [orgId]
  );

  useEffect(() => {
    const loaded = loadSavedViews("contacts") as SavedContactView[];
    setLocalViews(loaded);
    const meta = loadSavedViewsMeta(orgId);
    persistUnsynced(
      meta ? new Set(meta.unsyncedIds) : new Set(loaded.map((view) => view.id))
    );
  }, [orgId, persistUnsynced]);

  useEffect(() => {
    setTagOpen(false);
    setSmsOpen(false);
    setActionSnap(null);
  }, [scopeKey]);

  const viewsState = usePageData<import("@/lib/contacts-extra").SavedViewsResponse>({
    cacheKey: "app/dashboard/contacts/page.tsx#views",
    deps: [orgId, viewsMountId],
    isEmpty: () => false,
    fetcher: () => contactsExtraApi.listViews(),
  });
  const [serverViewsOverride, setServerViewsOverride] = useState<{
    orgId: string;
    views: SavedContactView[];
    revision: string;
  } | null>(null);
  const serverViews =
    serverViewsOverride && serverViewsOverride.orgId === orgId
      ? serverViewsOverride.views
      : viewsState.status === "success"
        ? viewsState.data.views ?? []
        : [];
  const viewsRevision =
    serverViewsOverride && serverViewsOverride.orgId === orgId
      ? serverViewsOverride.revision
      : viewsState.status === "success"
        ? viewsState.data.revision ?? ""
        : "";
  const viewsLoaded =
    (viewsState.status === "success" || viewsState.status === "empty") && !!viewsRevision;
  const viewsError =
    viewsState.status === "error"
      ? "Could not load saved views. Local lists are kept; server save is paused."
      : null;
  const allViews = useMemo(() => {
    if (serverViewsOverride?.orgId === orgId || viewsState.status === "success") {
      return reconcileSavedViews(localViews, serverViews, unsyncedViewIds);
    }
    return localViews;
  }, [
    localViews,
    serverViews,
    unsyncedViewIds,
    serverViewsOverride,
    orgId,
    viewsState.status,
  ]);

  useEffect(() => {
    if (viewsState.status !== "success") return;
    const server = viewsState.data.views ?? [];
    setLocalViews((prev) => {
      const merged = reconcileSavedViews(prev, server, unsyncedViewIdsRef.current);
      persistSavedViews("contacts", merged);
      return merged;
    });
  }, [viewsState, orgId]);

  const serialized = useMemo(() => serializeContactsQuery(filterQuery), [filterQuery]);
  const filterCount = countConditions(filterQuery);
  const filterKey = serverFilters
    ? JSON.stringify(filterQuery)
    : JSON.stringify(serialized.params);

  const orgPin: Record<string, string> =
    orgId && orgId !== "none" ? { "X-Org-Id": orgId } : {};
  const state = usePageData<ContactListResponse>({
    cacheKey: "app/dashboard/contacts/page.tsx#1",
    deps: [urlQuery, urlCompany, offset, filterKey, reloadKey, serverFilters, orgId],
    isEmpty: (d) => d.total === 0,
    fetcher: async (signal) => {
      if (serverFilters) {
        return apiFetch<ContactListResponse>(`/api/v1/contacts/search`, {
          method: "POST",
          body: JSON.stringify({
            query: filterQuery,
            q: urlQuery || null,
            company: urlCompany || null,
            limit: PAGE_SIZE,
            offset,
          }),
          signal,
          headers: orgPin,
        });
      }
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
      });
      if (urlQuery) params.set("q", urlQuery);
      if (urlCompany) params.set("company", urlCompany);
      for (const [k, v] of Object.entries(serialized.params)) params.set(k, v);
      return apiFetch<ContactListResponse>(`/api/v1/contacts?${params.toString()}`, {
        signal,
        headers: orgPin,
      });
    },
  });
  const scopeReady = state.status === "success" || state.status === "empty";

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  const total = state.status === "success" ? state.data.total : 0;
  const rawContacts = state.status === "success" ? state.data.contacts : [];
  const contacts = useMemo(
    () => (serverFilters ? rawContacts : applyClientSide(rawContacts, serialized.clientSide)),
    [serverFilters, rawContacts, serialized.clientSide]
  );

  const allTags = useMemo(
    () => Array.from(new Set(rawContacts.flatMap((c) => c.tags ?? []))).sort(),
    [rawContacts]
  );

  const registry: FilterFieldRegistry = useMemo(
    () => [
      { key: "name", label: "Name", type: "string", serverPushable: true },
      { key: "email", label: "Email", type: "string", serverPushable: serverFilters },
      { key: "phone", label: "Phone", type: "string", serverPushable: serverFilters },
      { key: "company", label: "Company", type: "string", serverPushable: serverFilters },
      {
        key: "tags",
        label: "Tags",
        type: "tags",
        serverPushable: true,
        options: allTags.map((t) => ({
          value: t,
          label: t,
          count: rawContacts.filter((c) => (c.tags ?? []).includes(t)).length,
        })),
      },
      { key: "dnc", label: "Do-not-contact", type: "boolean", serverPushable: serverFilters },
      { key: "created_at", label: "Created", type: "date", serverPushable: serverFilters },
    ],
    [allTags, rawContacts, serverFilters]
  );

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setCreateError(null);
    try {
      await apiFetch<ContactListItem>("/api/v1/contacts", {
        method: "POST",
        body: JSON.stringify({
          first_name: form.first_name || null,
          last_name: form.last_name || null,
          phone: form.phone || null,
          email: form.email || null,
          company: form.company || null,
        }),
        headers: orgId && orgId !== "none" ? { "X-Org-Id": orgId } : {},
      });
      setForm(EMPTY_FORM);
      setCreateOpen(false);
      toast.success("Contact created");
      setParams({ page: "1" });
      reload();
    } catch (err) {
      setCreateError(extractApiMessage(err));
    } finally {
      setCreating(false);
    }
  };

  const updateField =
    (key: keyof NewContactForm) => (e: React.ChangeEvent<HTMLInputElement>) =>
      setForm((prev) => ({ ...prev, [key]: e.target.value }));

  const toggleSelect = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const allSelected = contacts.length > 0 && contacts.every((c) => selectedForRender.has(c.id));
  const toggleSelectAll = () =>
    setSelected(() => (allSelected ? new Set() : new Set(contacts.map((c) => c.id))));

  const snapshotOrWarn = (): string[] | null => {
    const snap = snapshotVisibleIds(
      contacts.map((c) => c.id),
      selectedForRender
    );
    if (snap.hidden > 0 || snap.ids.length === 0) {
      toast.error("Select visible contacts on this page before acting.");
      return null;
    }
    return snap.ids;
  };

  const handleBulkDelete = async () => {
    const ids = snapshotOrWarn();
    if (!ids) return;
    if (!window.confirm(`Delete ${ids.length} contact${ids.length === 1 ? "" : "s"}?`)) return;
    setBulkBusy(true);
    let ok = 0;
    for (const id of ids) {
      try {
        await apiFetch(`/api/v1/contacts/${id}`, {
          method: "DELETE",
          headers: orgId && orgId !== "none" ? { "X-Org-Id": orgId } : {},
        });
        ok += 1;
      } catch {

      }
    }
    setBulkBusy(false);
    setSelected(new Set());
    toast.success(`Deleted ${ok} of ${ids.length} contacts`);
    reload();
  };

  const returnHref = `/dashboard/contacts${searchParams.toString() ? `?${searchParams.toString()}` : ""}`;
  const scrollKey = `contacts-scroll:${orgId}:${returnHref}`;

  const openContact = (id: string) => {
    try {
      sessionStorage.setItem(scrollKey, String(scrollerRef.current?.scrollTop ?? 0));
    } catch {

    }
    router.push(`/dashboard/contacts/${id}?from=${encodeURIComponent(returnHref)}`);
  };

  useEffect(() => {
    if (!scopeReady) return;
    try {
      const raw = sessionStorage.getItem(scrollKey);
      if (raw && scrollerRef.current) {
        scrollerRef.current.scrollTop = Number(raw) || 0;
        sessionStorage.removeItem(scrollKey);
      }
    } catch {

    }
  }, [scopeReady, scrollKey]);

  const saveCurrentView = async () => {
    const name = window.prompt("Name this view");
    if (!name?.trim()) return;
    const view: SavedContactView = {
      id: `v_${Date.now().toString(36)}`,
      name: name.trim(),
      query: filterQuery,
      ...(urlQuery ? { q: urlQuery } : {}),
      ...(urlCompany ? { company: urlCompany } : {}),
    };
    const nextLocal = [...localViews.filter((v) => v.id !== view.id), view];
    persistSavedViews("contacts", nextLocal);
    setLocalViews(nextLocal);
    const nextUnsynced = new Set(unsyncedViewIdsRef.current);
    nextUnsynced.add(view.id);
    persistUnsynced(nextUnsynced);
    if (!viewsLoaded || !viewsRevision) {
      toast.error("Saved locally. Server list did not load, so it was not overwritten.");
      return;
    }
    try {
      const next = [
        ...reconcileSavedViews(nextLocal, serverViews, nextUnsynced).filter((v) => v.id !== view.id),
        view,
      ];
      const saved = await contactsExtraApi.replaceViews(next, viewsRevision);
      const savedViews = saved.views ?? next;
      setServerViewsOverride({
        orgId,
        views: savedViews,
        revision: saved.revision ?? viewsRevision,
      });
      persistSavedViews("contacts", savedViews);
      setLocalViews(savedViews);
      persistUnsynced(dropSyncedUnsyncedIds(nextUnsynced, savedViews));
      toast.success("View saved");
    } catch (err) {
      toast.error(extractApiMessage(err) || "Could not save the view. Reload and try again.");
    }
  };

  const loadView = (id: string) => {
    const view = allViews.find((v) => v.id === id);
    if (!view) return;
    const query = rehydrateQuery(view.query);
    setParams({
      tab: "all",
      view: id,
      q: view.q ?? null,
      company: view.company ?? null,
      fq: countConditions(query) > 0 ? JSON.stringify(query) : null,
      page: "1",
    });
  };

  const renameCurrentView = async (id: string) => {
    const name = window.prompt("Rename this view");
    if (!name?.trim()) return;
    const nextLocal = renameSavedView(localViews, id, name);
    if (!nextLocal) return;
    persistSavedViews("contacts", nextLocal);
    setLocalViews(nextLocal);
    const nextUnsynced = new Set(unsyncedViewIdsRef.current);
    nextUnsynced.add(id);
    persistUnsynced(nextUnsynced);
    if (!viewsLoaded || !viewsRevision) {
      toast.error("Renamed locally. Server list did not load, so it was not overwritten.");
      return;
    }
    try {
      const next = renameSavedView(
        reconcileSavedViews(nextLocal, serverViews, nextUnsynced),
        id,
        name
      );
      if (!next) return;
      const saved = await contactsExtraApi.replaceViews(next, viewsRevision);
      const savedViews = saved.views ?? next;
      setServerViewsOverride({
        orgId,
        views: savedViews,
        revision: saved.revision ?? viewsRevision,
      });
      persistSavedViews("contacts", savedViews);
      setLocalViews(savedViews);
      persistUnsynced(dropSyncedUnsyncedIds(nextUnsynced, savedViews));
      toast.success("View renamed");
    } catch (err) {
      toast.error(extractApiMessage(err) || "Could not rename the view. Reload and try again.");
    }
  };

  const removeView = async (id: string) => {
    const nextLocal = deleteView("contacts", id) as SavedContactView[];
    persistSavedViews("contacts", nextLocal);
    setLocalViews(nextLocal);
    const nextUnsynced = new Set(unsyncedViewIdsRef.current);
    nextUnsynced.delete(id);
    persistUnsynced(nextUnsynced);
    if (!viewsLoaded || !viewsRevision) return;
    try {
      const next = reconcileSavedViews(nextLocal, serverViews, nextUnsynced).filter(
        (v) => v.id !== id
      );
      const saved = await contactsExtraApi.replaceViews(next, viewsRevision);
      const savedViews = saved.views ?? next;
      setServerViewsOverride({
        orgId,
        views: savedViews,
        revision: saved.revision ?? viewsRevision,
      });
      persistSavedViews("contacts", savedViews);
      setLocalViews(savedViews);
      persistUnsynced(dropSyncedUnsyncedIds(nextUnsynced, savedViews));
    } catch (err) {
      toast.error(extractApiMessage(err) || "Could not delete the server view.");
    }
  };

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <>
      <PageHeader title="Contacts" />
      <div ref={scrollerRef} className="min-h-0 flex-1 overflow-y-auto p-3 sm:p-5">
        <nav aria-label="Contacts sections" className="mb-4 flex gap-1 overflow-x-auto border-b border-border pb-2">
          {([{ value: "all", label: "All Contacts" }, { value: "tasks", label: "Tasks" }, { value: "companies", label: "Companies" }] as const).map(tab => (
            <button key={tab.value} type="button" aria-current={activeTab === tab.value ? "page" : undefined} onClick={() => setParams({ tab: tab.value }, "push")} className={cn("min-h-11 shrink-0 rounded-lg border px-3 py-2 text-sm transition-colors", activeTab === tab.value ? "border-rule-strong bg-panel-3 font-medium text-foreground" : "border-transparent text-muted-foreground hover:bg-muted hover:text-foreground")}>{tab.label}{tab.value === "all" && scopeReady ? <span aria-hidden="true" className="ml-1.5 inline-flex min-h-[22px] min-w-[22px] items-center justify-center rounded-full border border-rule-strong bg-card px-1.5 text-xs font-semibold text-muted-foreground">{total}</span> : null}</button>
          ))}
        </nav>
        {activeTab === "tasks" && (
          <TasksTab
            bucket={taskBucket}
            page={taskPage}
            onBucketChange={(next) => setParams({ tab: "tasks", taskFilter: next, taskPage: "1" }, "push")}
            onPageChange={(next) => setParams({ tab: "tasks", taskPage: String(next + 1) }, "push")}
            onOpenContact={openContact}
          />
        )}
        {activeTab === "companies" && (
          <CompaniesTab
            page={companyPage}
            onPageChange={(next) => setParams({ tab: "companies", cpage: String(next + 1) }, "push")}
            onSelectCompany={(company) =>
              setParams({ tab: "all", company, q: null, page: "1", view: null }, "push")
            }
          />
        )}
        <div className={`space-y-4 ${activeTab === "all" ? "" : "hidden"}`}>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div><h2 className="text-lg font-semibold tracking-tight">All contacts</h2><p className="mt-1 text-sm text-muted-foreground">People, details, and the next step.</p></div>
            <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
              <div className="relative w-full sm:w-[360px]">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input aria-label="Search contacts" placeholder="Search by name, phone, email…" value={searchInput} onChange={e => setSearchInput(e.target.value)} className="h-11 bg-card pl-9" />
              </div>
              <Dialog open={createOpen} onOpenChange={(v) => { if (!v) createGuard.requestClose(); else { setCreateOpen(true); setCreateError(null); } }}>
                <DialogTrigger asChild>
                  <Button>
                    <Plus className="size-4" /> Add Contact
                  </Button>
                </DialogTrigger>
                <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
                  <DialogHeader className="pr-8">
                    <DialogTitle>New contact</DialogTitle>
                  </DialogHeader>
                  <form onSubmit={handleCreate} className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <Label htmlFor="first_name">First name</Label>
                        <Input id="first_name" value={form.first_name} onChange={updateField("first_name")} placeholder="Jane" />
                      </div>
                      <div className="space-y-1.5">
                        <Label htmlFor="last_name">Last name</Label>
                        <Input id="last_name" value={form.last_name} onChange={updateField("last_name")} placeholder="Doe" />
                      </div>
                      <div className="space-y-1.5">
                        <Label htmlFor="phone">Phone</Label>
                        <Input id="phone" value={form.phone} onChange={updateField("phone")} placeholder="Phone number" />
                      </div>
                      <div className="space-y-1.5">
                        <Label htmlFor="email">Email</Label>
                        <Input id="email" type="email" value={form.email} onChange={updateField("email")} placeholder="jane@example.com" />
                      </div>
                      <div className="space-y-1.5 sm:col-span-2">
                        <Label htmlFor="company">Company</Label>
                        <Input id="company" value={form.company} onChange={updateField("company")} placeholder="Acme Inc." />
                      </div>
                    </div>
                    {createError && <p className="text-sm text-destructive">{createError}</p>}
                    <DialogFooter>
                      <Button type="button" variant="outline" onClick={createGuard.requestClose}>
                        Cancel
                      </Button>
                      <Button type="submit" disabled={creating}>
                        {creating ? "Creating…" : "Create contact"}
                      </Button>
                    </DialogFooter>
                  </form>
                </DialogContent>
                <ConfirmDialog {...createGuard.dialogProps} />
              </Dialog>
            </div>
          </div>
          {viewsError && <p className="text-sm text-destructive">{viewsError}</p>}
          {urlCompany && (
            <div className="flex items-center gap-2 text-sm">
              <PillBadge tone="primary">Company: {urlCompany}</PillBadge>
              <Button size="sm" variant="ghost" onClick={() => setParams({ company: null, page: "1" })}>
                Clear company
              </Button>
            </div>
          )}

          <DataTableToolbar
            selectedCount={selectedForRender.size}
            onClearSelection={() => setSelected(new Set())}
            bulkActions={
              <>

                <Button
                  variant="outline"
                  size="sm"
                  disabled={bulkBusy || !scopeReady}
                  onClick={() => {
                    const ids = snapshotOrWarn();
                    if (!ids) return;
                    setActionSnap({ ids, orgId, scopeKey });
                    setTagOpen(true);
                  }}
                >
                  <Tag className="size-3.5" /> Tag
                </Button>
                <Button variant="destructive" size="sm" disabled={bulkBusy || !scopeReady} onClick={() => void handleBulkDelete()}>
                  <Trash2 className="size-3.5" /> Delete
                </Button>
              </>
            }
            trailing={
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="outline" type="button" className="h-9 min-h-[36px] px-3 text-[13px]">
                    <MoreHorizontal className="size-4" /> More
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onClick={() => void saveCurrentView()}>
                    <Save className="size-4" /> Save current view
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => setImportOpen(true)}>
                    <Upload className="size-4" /> Import
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            }
            leading={
              <div className="flex flex-wrap items-center gap-2">
                {allViews.length > 0 && (
                  <Select value={urlView || "__all__"} onValueChange={(v) => { if (v === "__all__") setParams({ view: null }); else loadView(v); }}>
                    <SelectTrigger aria-label="Saved views" className="h-9 min-h-[36px] w-full text-[13px] sm:w-[200px]">
                      <SelectValue placeholder="Saved views" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__all__">Saved views</SelectItem>
                      {allViews.map((v) => (
                        <SelectItem key={v.id} value={v.id}>
                          {v.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
                {urlView && (
                  <>
                    <Button size="sm" variant="ghost" onClick={() => void renameCurrentView(urlView)}>
                      Rename view
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => void removeView(urlView)}>
                      Delete view
                    </Button>
                  </>
                )}
                <Popover open={filterOpen} onOpenChange={setFilterOpen}>
                  <PopoverTrigger>
                    <Button variant="outline" type="button" className="h-9 min-h-[36px] px-3 text-[13px]">
                      <ListFilter className="size-4" />
                      Filters
                      {filterCount > 0 && (
                        <PillBadge tone="primary" size="sm" className="ml-0.5">
                          {filterCount}
                        </PillBadge>
                      )}
                    </Button>
                  </PopoverTrigger>
                  <PopoverContent align="start" className="w-[34rem] max-w-[calc(100vw-2rem)] p-3">
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-sm font-semibold text-foreground">Filters</span>
                      {filterCount > 0 && (
                        <button
                          type="button"
                          onClick={() => setParams({ fq: null, view: null, page: "1" })}
                          className="text-xs text-muted-foreground hover:text-destructive"
                        >
                          Clear all
                        </button>
                      )}
                    </div>
                    <div className="space-y-2">
                      {!serverFilters && (
                        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">

                          <span>Advanced conditions filter the loaded page until enabled</span>
                        </div>
                      )}
                      <FilterPanel
                        registry={registry}
                        query={filterQuery}
                        onChange={(next) =>
                          setParams({
                            fq: countConditions(next) > 0 ? JSON.stringify(next) : null,
                            view: null,
                            page: "1",
                          })
                        }
                      />
                    </div>
                  </PopoverContent>
                </Popover>
              </div>
            }
          />

          <ImportWizard
            open={importOpen}
            onOpenChange={setImportOpen}
            hideTrigger
            onImported={() => {
              setParams({ page: "1" });
              reload();
            }}
          />

          <Card className="overflow-hidden rounded-xl border border-border py-0 shadow-none ring-0">
            <CardContent className="p-0">
              <ContentState
                state={state}
                variant="table"
                empty={{
                  icon: <Users className="size-5" />,
                  title: urlQuery || urlCompany || filterCount > 0 ? "No matching contacts" : "No contacts yet",
                }}
              >
                {() => (
                  <>
                  <ul className="divide-y divide-border md:hidden">
                    {contacts.map((c) => (
                      <li key={c.id}>
                        <div className="flex items-start gap-3 p-4">
                          <input
                            type="checkbox"
                            checked={selectedForRender.has(c.id)}
                            onChange={() => toggleSelect(c.id)}
                            aria-label={`Select ${displayName(c)}`}
                            className="mt-2 size-4 shrink-0 rounded border-input accent-[var(--primary)]"
                          />
                          <button
                            type="button"
                            onClick={() => openContact(c.id)}
                            className="flex min-w-0 flex-1 items-start gap-3 text-left active:bg-muted/50"
                          >
                            <Avatar className="size-10 shrink-0">
                              <AvatarFallback className="border border-border bg-secondary text-xs font-semibold text-foreground">
                                {initialsFromName(companyOrName(c))}
                              </AvatarFallback>
                            </Avatar>
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="break-words text-sm font-semibold text-foreground">
                                  {companyOrName(c)}
                                </span>
                                {c.dnc && (
                                  <PillBadge tone="danger" size="sm">
                                    <Ban className="size-2.5" /> Do not contact
                                  </PillBadge>
                                )}
                              </div>
                              <div className="mt-1 space-y-0.5 text-xs text-muted-foreground">
                                {c.company ? <p className="truncate">{displayName(c)}</p> : null}
                                {c.email ? <p className="truncate [overflow-wrap:anywhere]">{c.email}</p> : null}
                                {c.phone ? <p className="truncate">{c.phone}</p> : null}
                                <p className="truncate">Owner: {ownerLabel(c)}</p>
                                {!c.company && !c.email && !c.phone ? <p> - </p> : null}
                                <p>{formatDate(c.created_at)}</p>
                              </div>
                              {(c.tags ?? []).length > 0 && <div className="mt-2 flex flex-wrap gap-1">{c.tags.slice(0,3).map(tag => <span key={tag} className="rounded-md border border-border bg-secondary px-2 py-1 text-xs">{tag}</span>)}{c.tags.length > 3 && <span className="px-1 py-1 text-xs text-muted-foreground">+{c.tags.length - 3}</span>}</div>}
                            </div>
                          </button>
                          <button
                            type="button"
                            onClick={() => openContact(c.id)}
                            aria-label={`Open ${displayName(c)}`}
                            className="flex size-11 shrink-0 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted"
                          >
                            <ArrowRight className="size-4" />
                          </button>
                          {c.phone && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void openWith({
                                  phone: c.phone as string,
                                  contactId: c.id,
                                  name: displayName(c),
                                });
                              }}
                              aria-label={`Call ${displayName(c)} via the phone system`}
                              title="Call through the phone system"
                              className="flex size-10 shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground"
                            >
                              <Phone className="size-4" />
                            </button>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>

                  <div className="hidden md:block">
                  <Table>
                    <TableHeader className="bg-secondary [&_th]:font-semibold [&_th]:uppercase [&_th]:tracking-wide">
                      <TableRow className="hover:bg-transparent">
                        <TableHead className="w-10">
                          <input
                            type="checkbox"
                            checked={allSelected}
                            onChange={toggleSelectAll}
                            aria-label="Select all"
                            className="size-4 rounded border-input accent-[var(--primary)]"
                          />
                        </TableHead>
                        <TableHead>Contact</TableHead>
                        <TableHead>Phone</TableHead>
                        <TableHead>Email</TableHead>
                        <TableHead>Owner</TableHead>
                        <TableHead>Tags</TableHead>
                        <TableHead>Created</TableHead>
                        <TableHead className="w-24 text-right">Actions</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {contacts.map((c) => (
                        <TableRow
                          key={c.id}
                          className="group h-[72px] cursor-pointer border-border"
                          onClick={() => openContact(c.id)}
                        >
                          <TableCell onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              checked={selectedForRender.has(c.id)}
                              onChange={() => toggleSelect(c.id)}
                              aria-label={`Select ${displayName(c)}`}
                              className="size-4 rounded border-input accent-[var(--primary)]"
                            />
                          </TableCell>
                          <TableCell>
                            <div className="flex items-center gap-2.5">
                              <Avatar className="size-9">
                                <AvatarFallback className="border border-border bg-secondary text-xs font-semibold text-foreground">
                                  {initialsFromName(companyOrName(c))}
                                </AvatarFallback>
                              </Avatar>
                              <span className="flex flex-col font-semibold text-foreground group-hover:text-accent-text">
                                <span className="flex items-center gap-1.5">
                                  {companyOrName(c)}
                                  {c.dnc && (
                                    <PillBadge tone="danger" size="sm">
                                      <Ban className="size-2.5" /> Do not contact
                                    </PillBadge>
                                  )}
                                </span>
                                {c.company?.trim() && (
                                  <span className="mt-1 text-xs font-normal text-muted-foreground">
                                    {displayName(c)}
                                  </span>
                                )}
                              </span>
                            </div>
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {c.phone ?? " - "}
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {c.email ?? " - "}
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {ownerLabel(c)}
                          </TableCell>
                          <TableCell>
                            <div className="flex flex-wrap gap-1">
                              {(c.tags ?? []).slice(0, 3).map((tag) => (
                                <span key={tag} className="rounded-md border border-border bg-secondary px-2.5 py-1 text-xs text-muted-foreground">{tag}</span>
                              ))}
                              {(c.tags ?? []).length > 3 && (
                                <PillBadge tone="outline">+{(c.tags ?? []).length - 3}</PillBadge>
                              )}
                            </div>
                          </TableCell>
                          <TableCell className="text-xs text-muted-foreground">
                            {formatDate(c.created_at)}
                          </TableCell>
                          <TableCell onClick={(e) => e.stopPropagation()} className="text-right">
                            <div className="flex items-center justify-end gap-1">
                              {c.phone && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    void openWith({
                                      phone: c.phone as string,
                                      contactId: c.id,
                                      name: displayName(c),
                                    })
                                  }
                                  className="rounded p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                                  aria-label="Call through the phone system"
                                  title="Call through the phone system"
                                >
                                  <Phone className="size-3.5" />
                                </button>
                              )}
                              {c.email && (
                                <a
                                  href={`mailto:${c.email}`}
                                  className="rounded p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                                  aria-label="Email"
                                >
                                  <Mail className="size-3.5" />
                                </a>
                              )}
                              <button
                                type="button"
                                onClick={() => openContact(c.id)}
                                className="rounded p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                                aria-label="Open record"
                              >
                                <ArrowRight className="size-4" />
                              </button>
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  </div>
                  </>
                )}
              </ContentState>
            </CardContent>
          </Card>

          <p className="text-xs text-muted-foreground">{state.status === "loading" ? "Loading contacts…" : state.status === "error" ? "Contacts unavailable" : filterCount > 0 ? `${contacts.length.toLocaleString()} of ${total.toLocaleString()} match` : `${total.toLocaleString()} contact${total === 1 ? "" : "s"}`}</p>
          {state.status === "success" && total > PAGE_SIZE && (
            <div className="flex items-center justify-between text-sm text-muted-foreground">
              <span>
                Page {page} of {pageCount}
              </span>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setParams({ page: String(page - 1) }, "push")}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={offset + PAGE_SIZE >= total}
                  onClick={() => setParams({ page: String(page + 1) }, "push")}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>

      <BulkTagDialog
        open={tagOpen}
        onOpenChange={setTagOpen}
        snapshot={actionSnap}
        currentOrgId={orgId}
        currentScopeKey={scopeKey}
        onDone={() => {
          setSelected(new Set());
          setActionSnap(null);
          reload();
        }}
      />

    </>
  );
}

export default function ContactsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex flex-1 items-center justify-center">
          <div className="h-full w-full animate-pulse bg-muted" />
        </div>
      }
    >
      <ContactsInner />
    </Suspense>
  );
}
