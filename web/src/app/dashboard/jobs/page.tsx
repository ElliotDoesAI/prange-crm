"use client";

import { useCallback, useState } from "react";
import { useRouter } from "next/navigation";
import { Briefcase, ChevronRight, Plus, Search, Trash2 } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { SALES_TABS } from "@/lib/section-tabs";
import { apiFetch } from "@/lib/api";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { DataTableToolbar } from "@/components/ui/data-table-toolbar";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { usePageData } from "@/lib/use-page-data";
import { useRef } from "react";
import {
  createSubmitGuard,
  salesCanEdit,
  salesCanView,
  SalesIdentityBoundary,
  useSalesCacheScope,
  useSalesMe,
  useSalesTransport,
} from "@/lib/sales-state";
import { ContentState } from "@/components/ui/content-state";
import { toast } from "@/components/ui/sonner";
import { ContactPicker } from "@/components/lean/contact-picker";
import { DispatchBoard } from "@/components/lean/dispatch-board";
import {
  humanizeStatus,
  JOB_STATUSES,
  JOB_TONE,
  leanApi,
  leanApiMessage,
  RECUR_FREQS,
  type ContactLite,
  type Job,
  type RecurFreq,
} from "@/lib/lean-fsm";

type TopTab = "jobs" | "dispatch";

export default function JobsPage() {
  return (
    <SalesIdentityBoundary>
      <JobsView />
    </SalesIdentityBoundary>
  );
}

function JobsView() {
  const router = useRouter();
  const [tab, setTab] = useState<TopTab>("jobs");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [toDelete, setToDelete] = useState<Job | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [contact, setContact] = useState<ContactLite | null>(null);
  const [title, setTitle] = useState("");
  const [address, setAddress] = useState("");
  const [notes, setNotes] = useState("");
  const [recurring, setRecurring] = useState(false);
  const [freq, setFreq] = useState<RecurFreq>("weekly");
  const [count, setCount] = useState("");
  const [saving, setSaving] = useState(false);
  const salesScope = useSalesCacheScope();

  const { me: salesMe, loading: salesMeLoading, error: salesMeError, retry: salesMeRetry } = useSalesMe("jobs");

  const canEdit = salesCanEdit(salesMe);
  const canView = salesCanView(salesMe);

  const transport = useSalesTransport("jobs");
  const { lifetime } = transport;
  const generation = lifetime.current();
  const createGuard = useRef(createSubmitGuard());
  const deleteGuard = useRef(createSubmitGuard());

  const createOpenRef = useRef(0);
  const createFields = JSON.stringify({ t: title, a: address, n: notes, r: recurring, f: freq, c: count, cid: contact?.id });
  const createFieldsRef = useRef(createFields);
  createFieldsRef.current = createFields;

  const isCreateDirty =
    contact !== null ||
    title.trim() !== "" ||
    address.trim() !== "" ||
    notes.trim() !== "" ||
    recurring ||
    count.trim() !== "";
  const createDiscard = useDiscardGuard({
    isDirty: isCreateDirty,
    onClose: () => {
      createOpenRef.current += 1;
      setCreateOpen(false);
    },
    description: "Your new-job details will be lost.",
  });

  const state = usePageData<Job[]>({ cacheKey: "app/dashboard/jobs/page.tsx#1",
    deps: [statusFilter, reloadKey, salesScope],
    isEmpty: (d) => d.length === 0,

    fetcher: async (signal) =>
      (
        await transport.read<{ items: Job[] }>(
          statusFilter === "all" ? `/api/v1/jobs` : `/api/v1/jobs?status=${encodeURIComponent(statusFilter)}`,
          { signal },
        )
      ).items,
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  if (salesMeError) {
    return (
      <>
        <PageHeader title="Jobs" tabs={SALES_TABS} activeTab="Jobs" />
        <div className="flex-1 overflow-y-auto p-6">
          <ContentState state={{ status: "error", error: salesMeError, retry: salesMeRetry }}>{() => null}</ContentState>
        </div>
      </>
    );
  }
  if (salesMeLoading || !salesMe) {
    return (
      <>
        <PageHeader title="Jobs" tabs={SALES_TABS} activeTab="Jobs" />
        <div className="flex-1 overflow-y-auto p-6">
          <div className="h-24 animate-pulse rounded-xl bg-muted" />
        </div>
      </>
    );
  }
  if (!canView) {
    return (
      <>
        <PageHeader title="Jobs" tabs={SALES_TABS} activeTab="Jobs" />
        <div className="flex-1 overflow-y-auto p-6">
          <p className="text-sm text-muted-foreground">
            Jobs are not shared with your role. Ask an admin for access.
          </p>
        </div>
      </>
    );
  }

  const openCreate = () => {
    createOpenRef.current += 1;
    createGuard.current = createSubmitGuard();
    setSaving(false);
    setCreateOpen(true);
  };
  const closeCreate = () => {
    createOpenRef.current += 1;
    setCreateOpen(false);
  };

  const resetForm = () => {
    setContact(null);
    setTitle("");
    setAddress("");
    setNotes("");
    setRecurring(false);
    setFreq("weekly");
    setCount("");
  };

  const create = async () => {
    if (!canEdit) return;
    const g = createGuard.current;
    if (!g.tryBegin()) return;
    if (!lifetime.isCurrent(generation)) {
      g.end();
      return;
    }
    if (!contact) {
      if (!lifetime.isCurrent(generation)) { g.end(); return; }
      toast.error("Pick a contact first");
      g.end();
      return;
    }
    if (!title.trim()) {
      if (!lifetime.isCurrent(generation)) { g.end(); return; }
      toast.error("Title is required");
      g.end();
      return;
    }
    const myGen = generation;
    const myOpen = createOpenRef.current;

    const bodyContactId = contact.id;
    const bodyTitle = title.trim();
    const bodyAddress = address.trim() || null;
    const bodyNotes = notes.trim() || null;
    const bodyRecurrence = recurring
      ? { freq, ...(count ? { count: parseInt(count, 10) } : {}) }
      : null;
    const snap = createFieldsRef.current;
    setSaving(true);
    try {
      const job = await transport.request<Job>(`/api/v1/jobs`, {
        method: "POST",
        body: JSON.stringify({
          contact_id: bodyContactId,
          title: bodyTitle,
          address: bodyAddress,
          notes: bodyNotes,
          recurrence: bodyRecurrence,
        }),
      });
      if (!lifetime.isCurrent(myGen) || createOpenRef.current !== myOpen) return;
      const untouched = createFieldsRef.current === snap;
      toast.success("Job created");

      if (!untouched) return;
      closeCreate();
      resetForm();
      reload();
      router.push(`/dashboard/jobs/${job.id}`);
    } catch (err) {
      if (!lifetime.isCurrent(myGen) || createOpenRef.current !== myOpen) return;
      toast.error(leanApiMessage(err));
    } finally {
      g.end();
      if (lifetime.isCurrent(myGen) && createOpenRef.current === myOpen) setSaving(false);
    }
  };

  return (
    <>
      <PageHeader title="Jobs" tabs={SALES_TABS} activeTab="Jobs" />

      <div className="shrink-0 px-3 pt-3 sm:px-5">
        <div className="flex gap-1 border-b border-border pb-2" role="group" aria-label="Jobs view">
          {(["jobs", "dispatch"] as TopTab[]).map((v) => (
            <button
              key={v}
              type="button"
              aria-current={tab === v ? "page" : undefined}
              onClick={() => setTab(v)}
              className={tab === v ? "min-h-[44px] shrink-0 rounded-[8px] border border-rule-strong bg-panel-3 px-3 py-2 text-sm font-medium text-foreground" : "min-h-[44px] shrink-0 rounded-[8px] border border-transparent px-3 py-2 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"}
            >
              {v === "jobs" ? "Jobs" : "Dispatch"}
            </button>
          ))}
        </div>
      </div>
      <div className="flex-1 overflow-y-auto p-3 sm:p-5">
        {tab === "dispatch" ? (
          <DispatchBoard canEdit={canEdit} />
        ) : (
          <div className="w-full space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <h2 className="text-lg font-semibold tracking-tight text-foreground">Jobs</h2>
                <p className="text-sm text-muted-foreground">
                  Field work scheduled from quotes or created directly. Dispatch shows the same jobs on a board.
                </p>
              </div>
              <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:items-center">
                <div className="relative w-full sm:w-[300px]">
                  <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    aria-label="Search jobs"
                    placeholder="Search jobs…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    className="h-11 bg-card pl-9"
                  />
                </div>
                {canEdit && (
                  <Button onClick={openCreate} className="w-full sm:w-auto">
                    <Plus className="size-4" /> New job
                  </Button>
                )}
              </div>
            </div>
            <DataTableToolbar
              leading={
                <div className="w-full overflow-x-auto pb-1 sm:w-auto" role="group" aria-label="Filter jobs by status">
                <SegmentedControl
                  options={[
                    { value: "all", label: "All" },
                    ...JOB_STATUSES.map((s) => ({ value: s, label: humanizeStatus(s) })),
                  ]}
                  value={statusFilter}
                  onValueChange={setStatusFilter}
                  size="sm"
                />
                </div>
              }
            />

            <Card className="overflow-hidden">
              <CardContent className="p-0">
                <ContentState
                  state={state}
                  variant="table"
                  empty={{
                    icon: <Briefcase className="size-5" />,
                    title:
                      statusFilter === "all" ? "No jobs yet" : "No jobs in this status",
                    description:
                      statusFilter === "all"
                        ? "Create a job or convert an approved quote."
                        : undefined,
                    action:
                      statusFilter === "all" && canEdit ? (
                        <Button size="sm" onClick={openCreate}>
                          <Plus className="size-4" /> New job
                        </Button>
                      ) : undefined,
                  }}
                >
                  {(rows) => {
                    const t = query.trim().toLowerCase();
                    const visible = t
                      ? rows.filter(
                          (j) =>
                            j.title.toLowerCase().includes(t) ||
                            (j.address ?? "").toLowerCase().includes(t) ||
                            j.status.toLowerCase().includes(t),
                        )
                      : rows;
                    return (
                    <>
                    <ul className="divide-y divide-border md:hidden">
                      {visible.map((j) => (
                        <li key={j.id}>
                          <div className="flex w-full flex-col gap-2 p-4">
                            <div className="flex w-full items-start justify-between gap-2">
                              <button
                                type="button"
                                onClick={() => router.push(`/dashboard/jobs/${j.id}`)}
                                aria-label={`Open job ${j.title}`}
                                className="min-w-0 flex-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                              >
                                <span className="block truncate text-sm font-semibold text-foreground">
                                  {j.title}
                                </span>
                                <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                                  <span className="truncate">{j.address || "No address"}</span>
                                  {j.recurrence?.freq ? (
                                    <PillBadge tone="neutral" size="sm">
                                      {humanizeStatus(j.recurrence.freq)}
                                    </PillBadge>
                                  ) : (
                                    <span>One-off</span>
                                  )}
                                </span>
                              </button>
                              <PillBadge tone={JOB_TONE[j.status]} size="sm">
                                {humanizeStatus(j.status)}
                              </PillBadge>
                              <ChevronRight className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                            </div>
                            <div className="flex items-center gap-1">
                              <button
                                type="button"
                                onClick={() =>
                                  router.push(`/dashboard/contacts/${j.contact_id}`)
                                }
                                className="rounded px-1 py-1 text-xs text-muted-foreground hover:text-foreground hover:underline"
                              >
                                View contact
                              </button>
                              {canEdit && (
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  aria-label={`Delete ${j.title}`}
                                  onClick={() => setToDelete(j)}
                                >
                                  <Trash2 className="size-4 text-muted-foreground" />
                                </Button>
                              )}
                            </div>
                          </div>
                        </li>
                      ))}
                    </ul>
                    <div className="hidden md:block">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Job</TableHead>
                          <TableHead>Status</TableHead>
                          <TableHead>Address</TableHead>
                          <TableHead>Recurring</TableHead>
                          <TableHead>Contact</TableHead>
                          <TableHead className="text-right"></TableHead>
                          <TableHead className="w-10"><span className="sr-only">Open</span></TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {visible.map((j) => (
                          <TableRow
                            key={j.id}
                            className="group h-16 cursor-pointer"
                            onClick={() => router.push(`/dashboard/jobs/${j.id}`)}
                          >
                            <TableCell>
                              <span className="flex items-center gap-3">
                                <span aria-hidden="true" className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-muted-foreground">
                                  <Briefcase className="size-4" />
                                </span>
                                <span className="min-w-0">
                                  <span className="block truncate text-sm font-semibold text-foreground">
                                    {j.title}
                                  </span>
                                  <span className="block truncate text-xs text-muted-foreground">
                                    {j.recurrence?.freq ? `${humanizeStatus(j.recurrence.freq)} · recurring` : "One-off"}
                                  </span>
                                </span>
                              </span>
                            </TableCell>
                            <TableCell>
                              <PillBadge tone={JOB_TONE[j.status]} size="sm">
                                {humanizeStatus(j.status)}
                              </PillBadge>
                            </TableCell>
                            <TableCell className="max-w-xs truncate text-muted-foreground">
                              {j.address || " - "}
                            </TableCell>
                            <TableCell>
                              {j.recurrence?.freq ? (
                                <PillBadge tone="neutral" size="sm">
                                  {humanizeStatus(j.recurrence.freq)}
                                </PillBadge>
                              ) : (
                                <span className="text-xs text-muted-foreground">One-off</span>
                              )}
                            </TableCell>
                            <TableCell onClick={(e) => e.stopPropagation()}>
                              <button
                                type="button"
                                onClick={() =>
                                  router.push(`/dashboard/contacts/${j.contact_id}`)
                                }
                                className="text-xs text-muted-foreground hover:text-foreground hover:underline"
                              >
                                View contact
                              </button>
                            </TableCell>
                            <TableCell
                              className="text-right"
                              onClick={(e) => e.stopPropagation()}
                            >
                              {canEdit && (
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 group-focus-within:opacity-100"
                                  aria-label={`Delete ${j.title}`}
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setToDelete(j);
                                  }}
                                >
                                  <Trash2 className="size-4 text-muted-foreground" />
                                </Button>
                              )}
                            </TableCell>
                            <TableCell className="w-10 pr-4" aria-hidden="true">
                              <ChevronRight className="ml-auto size-4 text-muted-foreground" />
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                    </div>
                    </>
                    );
                  }}
                </ContentState>
              </CardContent>
            </Card>
          </div>
        )}
      </div>

      <SlideOverPanel
        open={createOpen}
        onClose={createDiscard.requestClose}
        title="New job"
        subtitle="Schedule a unit of field work"
        footer={
          <>
            <Button variant="outline" size="sm" onClick={createDiscard.requestClose}>
              Cancel
            </Button>
            <Button size="sm" disabled={saving} onClick={create}>
              {saving ? "Creating…" : "Create job"}
            </Button>
          </>
        }
      >
        <div className="space-y-6">
          <section aria-label="Contact" className="space-y-2">
            <h3 className="text-[15px] font-semibold text-foreground">Contact</h3>
            <p className="text-xs text-muted-foreground">
              Who this job is for. Search by name, phone, or email.
            </p>
            <ContactPicker value={contact} onChange={setContact} read={transport.read} />
          </section>
          <section aria-label="Job details" className="space-y-3 border-t border-border pt-5">
            <div className="space-y-1">
              <h3 className="text-[15px] font-semibold text-foreground">Job details</h3>
              <p className="text-xs text-muted-foreground">
                Title, service address, and crew notes.
              </p>
            </div>
          <div className="space-y-1.5">
            <Label htmlFor="j-title">Title</Label>
            <Input
              id="j-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Weekly lawn maintenance"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="j-address">Address</Label>
            <Input
              id="j-address"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="Service address"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="j-notes">Notes</Label>
            <Input
              id="j-notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Gate code, crew notes…"
            />
          </div>
          </section>
          <section aria-label="Schedule" className="space-y-3 border-t border-border pt-5">
            <div className="space-y-1">
              <h3 className="text-[15px] font-semibold text-foreground">Schedule</h3>
              <p className="text-xs text-muted-foreground">
                One-off work, or a repeating series set up after creation.
              </p>
            </div>
          <div className="flex items-center justify-between gap-3 rounded-xl border border-border px-4 py-3">
            <div>
              <p className="text-sm font-medium text-foreground">Recurring</p>
              <p className="text-xs text-muted-foreground">
                Generate repeating visits (set up after creation).
              </p>
            </div>
            <input
              type="checkbox"
              checked={recurring}
              onChange={(e) => setRecurring(e.target.checked)}
              className="size-4 rounded border-input accent-[var(--primary)]"
              aria-label="Recurring job"
            />
          </div>
          {recurring && (
            <div className="grid grid-cols-1 gap-3 border-t border-border pt-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label>Frequency</Label>
                <div className="flex flex-wrap gap-1" role="group" aria-label="Frequency">
                  {RECUR_FREQS.map((f) => (
                    <button
                      key={f}
                      type="button"
                      onClick={() => setFreq(f)}
                      aria-pressed={freq === f}
                      className={freq === f ? "min-h-[44px] shrink-0 rounded-[8px] border border-rule-strong bg-panel-3 px-3 py-2 text-sm font-medium text-foreground" : "min-h-[44px] shrink-0 rounded-[8px] border border-transparent px-3 py-2 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"}
                    >
                      {humanizeStatus(f)}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="j-count"># occurrences</Label>
                <Input
                  id="j-count"
                  type="number"
                  min={1}
                  value={count}
                  onChange={(e) => setCount(e.target.value)}
                  placeholder="Leave blank = ongoing"
                />
              </div>
            </div>
          )}
          </section>
        </div>
        <ConfirmDialog {...createDiscard.dialogProps} />
      </SlideOverPanel>

      <ConfirmDialog
        open={!!toDelete}
        onOpenChange={(o) => !o && setToDelete(null)}
        title="Delete job"
        description={
          toDelete
            ? `Permanently delete "${toDelete.title}". This cannot be undone.`
            : ""
        }
        destructive
        onConfirm={async () => {
          if (!toDelete) return;
          if (!canEdit) return;
          const g = deleteGuard.current;
          if (!g.tryBegin()) return;
          if (!lifetime.isCurrent(generation)) {
            g.end();
            return;
          }
          const myGen = generation;
          const target = toDelete;
          try {
            await transport.request(`/api/v1/jobs/${target.id}`, { method: "DELETE" });
            if (!lifetime.isCurrent(myGen)) return;
            toast.success("Deleted");
            setToDelete(null);
            reload();
          } catch (err) {
            if (!lifetime.isCurrent(myGen)) return;
            toast.error(err instanceof Error ? err.message.slice(0, 160) : "Failed to delete");
            throw err;
          } finally {
            g.end();
          }
        }}
      />
    </>
  );
}
