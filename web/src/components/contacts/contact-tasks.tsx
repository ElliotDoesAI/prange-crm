"use client";

import { useMemo, useRef, useState } from "react";
import { CheckCircle2, Circle, ClipboardList, Clock, Pencil, Plus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ContentState } from "@/components/ui/content-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { ContactPicker } from "@/components/lean/contact-picker";
import type { ContactLite } from "@/lib/lean-fsm";
import { contactsExtraApi, createContactsExtraApi, type ContactsScopedRequest, type TaskItem, type TaskListResponse } from "@/lib/contacts-extra";
import { dueYmd, taskEditPatch, todayYmd, type TaskBucket } from "@/lib/contacts-workflow";
import { usePageData } from "@/lib/use-page-data";
import { toast } from "@/components/ui/sonner";
import { ApiError, getActiveOrgId } from "@/lib/api";

const PAGE = 50;

const BUCKETS: { value: TaskBucket; label: string }[] = [
  { value: "open", label: "Open" },
  { value: "overdue", label: "Overdue" },
  { value: "today", label: "Today" },
  { value: "upcoming", label: "Upcoming" },
  { value: "no_date", label: "No date" },
  { value: "completed", label: "Completed" },
  { value: "all", label: "All" },
];

function apiMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        const detail = (parsed as { detail: unknown }).detail;
        if (typeof detail === "string") return detail;
        if (detail && typeof detail === "object" && "message" in detail) {
          return String((detail as { message: unknown }).message);
        }
      }
    } catch {

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}

export function TaskComposer({
  contactId,
  onCreated,
  compact,
  api = contactsExtraApi,
}: {
  contactId: string | null;
  onCreated: () => void;
  compact?: boolean;
  api?: typeof contactsExtraApi;
}) {
  const pending = useRef(false);
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    const cleaned = title.trim();
    if (!cleaned || !contactId || pending.current) return;
    pending.current = true;
    setBusy(true);
    setError(null);
    try {
      await api.createTask(contactId, cleaned, due || null);
      toast.success("Task created");
      setTitle("");
      setDue("");
      onCreated();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  return (
    <div className={compact ? "space-y-2" : "space-y-4"}>
      <Input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        placeholder="Task title (required)"
        aria-label="Task title"
      />
      <div className="flex flex-wrap items-end gap-2">
        <div className="space-y-1">
          <Label htmlFor="task-due">Due (optional)</Label>
          <Input
            id="task-due"
            type="date"
            value={due}
            onChange={(e) => setDue(e.target.value)}
          />
        </div>
        <Button onClick={() => void save()} disabled={busy || !title.trim() || !contactId}>
          <Plus className="size-3.5" /> {busy ? "Saving…" : "Add task"}
        </Button>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}

function TaskRow({
  task,
  showContact,
  onOpenContact,
  onChanged,
  api = contactsExtraApi,
}: {
  task: TaskItem;
  showContact: boolean;
  onOpenContact?: (id: string) => void;
  onChanged: () => void;
  api?: typeof contactsExtraApi;
}) {
  const pending = useRef(false);
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(task.title);
  const [due, setDue] = useState(dueYmd(task.due) ?? "");
  const [dueTouched, setDueTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const day = dueYmd(task.due);
  const overdue = !task.done && !!day && day < todayYmd();

  const saveEdit = async () => {
    const cleaned = title.trim();
    if (!cleaned || pending.current) return;
    pending.current = true;
    setBusy(true);
    try {
      await api.updateTask(task.id, taskEditPatch({ title: cleaned, dueInput: due, dueTouched }));
      toast.success("Task updated");
      setEditing(false);
      onChanged();
    } catch (err) {
      toast.error(apiMessage(err));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  const toggle = async () => {
    if (pending.current) return;
    pending.current = true;
    try {
      await api.setTaskDone(task.id, !task.done);
      toast.success(task.done ? "Task reopened" : "Task completed");
      onChanged();
    } catch (err) {
      toast.error(apiMessage(err));
    } finally { pending.current = false; }
  };

  return (
    <li className="flex items-start gap-3 px-4 py-4 hover:bg-muted/40">
      <button
        type="button"
        onClick={() => void toggle()}
        aria-label={task.done ? "Reopen task" : "Complete task"}
        className="flex size-9 shrink-0 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-emerald-600"
      >
        {task.done ? (
          <CheckCircle2 className="size-5 text-emerald-600" />
        ) : (
          <Circle className="size-5" />
        )}
      </button>
      <div className="min-w-0 flex-1">
        {editing ? (
          <div className="space-y-2">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Edit title" />
            <div className="flex flex-wrap items-center gap-2">
              <Input
                type="date"
                value={due}
                onChange={(e) => {
                  setDue(e.target.value);
                  setDueTouched(true);
                }}
                aria-label="Edit due"
              />
              <Button size="sm" onClick={() => void saveEdit()} disabled={busy || !title.trim()}>
                Save
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setDue("");
                  setDueTouched(true);
                }}
              >
                Clear due
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <>
            <p
              className={`break-words text-sm font-semibold leading-relaxed ${
                task.done ? "text-muted-foreground line-through" : "text-foreground"
              }`}
            >
              {task.title}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              {showContact && task.contact_name && (
                <button
                  type="button"
                  onClick={() => task.contact_id && onOpenContact?.(task.contact_id)}
                  className="truncate hover:text-primary hover:underline"
                >
                  {task.contact_name}
                </button>
              )}
              {day ? (
                <PillBadge tone={overdue ? "danger" : "neutral"} size="sm">
                  <Clock className="size-2.5" /> {day}
                </PillBadge>
              ) : task.due ? (
                <span>Due {task.due}</span>
              ) : null}
            </div>
          </>
        )}
      </div>
      {!editing && (
        <button
          type="button"
          onClick={() => {
            setTitle(task.title);
            setDue(dueYmd(task.due) ?? "");
            setDueTouched(false);
            setEditing(true);
          }}
          aria-label="Edit task"
          className="flex size-9 shrink-0 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <Pencil className="size-3.5" />
        </button>
      )}
    </li>
  );
}

export function ContactTasks({
  mode,
  contactId,
  bucket,
  page,
  onBucketChange,
  onPageChange,
  onOpenContact,
  cacheKey,
  request,
}: {
  mode: "org" | "contact";
  contactId?: string | null;
  bucket: TaskBucket;
  page: number;
  onBucketChange: (next: TaskBucket) => void;
  onPageChange: (next: number) => void;
  onOpenContact?: (id: string) => void;
  cacheKey: string;
  request?: ContactsScopedRequest;
}) {
  const api = useMemo(() => request ? createContactsExtraApi(request) : contactsExtraApi, [request]);
  const orgId = getActiveOrgId() ?? "none";
  const [reloadKey, setReloadKey] = useState(0);
  const [picker, setPicker] = useState<ContactLite | null>(null);
  const reload = () => setReloadKey((k) => k + 1);
  const offset = Math.max(0, page) * PAGE;
  const missingContact = mode === "contact" && !contactId;
  const scopedId = mode === "contact" ? contactId || undefined : undefined;

  const state = usePageData<TaskListResponse>({
    cacheKey,
    deps: [bucket, offset, reloadKey, scopedId ?? (mode === "org" ? "org" : "missing"), orgId],
    isEmpty: (d) => d.total === 0,
    fetcher: () => {
      if (missingContact) {
        return Promise.resolve({ items: [], total: 0 });
      }
      return api.listTasks({
        bucket,
        contactId: scopedId,
        limit: PAGE,
        offset,
      });
    },
  });

  const total = state.status === "success" ? state.data.total : 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE));
  const composerContact = mode === "contact" ? contactId || null : picker?.id ?? null;
  const showPager = state.status === "success" && (total > PAGE || page > 0);

  const emptyTitle = useMemo(() => {
    if (bucket === "completed") return "No completed tasks";
    return "No tasks";
  }, [bucket]);

  if (missingContact) {
    return <p className="p-3 text-sm text-muted-foreground">No contact selected.</p>;
  }

  return (
    <div className="space-y-4 overflow-x-hidden">
      <SegmentedControl<TaskBucket>
        value={bucket}
        onValueChange={onBucketChange}
        options={BUCKETS}
        aria-label="Task filter"
        className="flex w-full max-w-full flex-wrap overflow-x-auto"
      />

      <div className={mode === "org" ? "grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]" : "space-y-4"}>
      {mode === "contact" && (
        <TaskComposer
          api={api}
          key={`${orgId}:${contactId}`}
          contactId={composerContact}
          onCreated={reload}
          compact
        />
      )}

      <Card className="min-w-0 overflow-hidden rounded-xl border border-border py-0 shadow-none ring-0">
        <CardContent className="p-0">
          <ContentState
            state={state}
            variant="card"
            empty={{
              icon: <ClipboardList className="size-5" />,
              title: emptyTitle,
              description:
                bucket === "completed"
                  ? undefined
                  : "Add a task with a title. Due date is optional.",
            }}
          >
            {(data) => (
              <ul className="divide-y divide-border">
                {data.items.map((t) => (
                  <TaskRow
                    api={api}
                    key={t.id}
                    task={t}
                    showContact={mode === "org"}
                    onOpenContact={onOpenContact}
                    onChanged={reload}
                  />
                ))}
              </ul>
            )}
          </ContentState>
        </CardContent>
      </Card>
      {mode === "org" && (
        <aside className="space-y-4 rounded-xl border border-border bg-card p-5">
          <div><h3 className="font-semibold">New task</h3><p className="mt-1 text-sm text-muted-foreground">Choose a contact and their next step.</p></div>
          <ContactPicker key={orgId} value={picker} onChange={setPicker} />
          <TaskComposer
            api={api}
            key={`${orgId}:${composerContact ?? "none"}`}
            contactId={composerContact}
            onCreated={reload}
          />
        </aside>
      )}
      </div>

      {showPager && (
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <span>
            Page {page + 1} of {pageCount}
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={page === 0}
              onClick={() => onPageChange(Math.max(0, page - 1))}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={offset + PAGE >= total}
              onClick={() => onPageChange(page + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
