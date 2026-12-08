"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Plus,
  Calendar as CalendarIcon,
  Pencil,
  Trash2,
  Copy,
  ChevronLeft,
  Search,
  Share2,
  Settings2,
  MoreVertical,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from "@/components/ui/dropdown-menu";
import {
  schedulingApi,
  CALENDAR_TYPE_LABELS,
  type Calendar,
  type CalendarType,
  type EventType,
} from "@/lib/scheduling";
import { RowAction } from "@/components/calendars/booking-controls";
import { apiMessage } from "@/lib/scheduling-errors";
import { getActiveOrgId } from "@/lib/api";
import {
  parseCalendarFilter,
  parseSettingsTab,
  safeCalendarsReturn,
} from "@/lib/scheduling-view";
import { CalendarEditor } from "@/components/scheduling/calendar-editor";
import { SchedulingOrgBoundary } from "@/components/scheduling/org-boundary";
import { CalendarTypePicker } from "@/components/scheduling/calendar-type-picker";
import { CalendarConnectCard } from "@/components/scheduling/calendar-connect-card";
import { BookingMessagesCard } from "@/components/calendars/booking-messages-card";
import { BookingLinksTab } from "@/components/calendars/booking-links-tab";
import { CalendarDetail } from "@/components/calendars/calendar-detail";
import { useFeatureFlags } from "@/lib/use-feature-flags";

const PAGE_SIZE = 10;
const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

function formatUpdated(iso: string | null | undefined): { date: string; time: string } {
  if (!iso) return { date: " - ", time: "" };
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return { date: " - ", time: "" };
  const date = `${MONTHS[d.getMonth()]} ${String(d.getDate()).padStart(2, "0")} ${d.getFullYear()}`;
  let h = d.getHours();
  const ampm = h >= 12 ? "PM" : "AM";
  h = h % 12 || 12;
  const time = `${String(h).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")} ${ampm}`;
  return { date, time };
}

const SUB_TABS = [
  { key: "calendars", label: "Calendars" },
  { key: "links", label: "Booking links" },
  { key: "messages", label: "Messages" },
  { key: "connect", label: "Connect Calendar" },
] as const;
type SubTab = (typeof SUB_TABS)[number]["key"];

export default function CalendarsSettingsPage() {
  return <SchedulingOrgBoundary><CalendarsSettingsInner /></SchedulingOrgBoundary>;
}

function CalendarsSettingsInner() {
  const { flagOn } = useFeatureFlags();
  const resourcesEnabled = flagOn("calendars.resources");
  const router = useRouter();
  const searchParams = useSearchParams();
  const [calendars, setCalendars] = React.useState<Calendar[] | null>(null);

  const [calendarsFailed, setCalendarsFailed] = React.useState(false);

  const [durations, setDurations] = React.useState<Record<string, number | null>>({});
  const subTab = parseSettingsTab(searchParams.get("tab"));
  const detailId = parseCalendarFilter(searchParams.get("calendar")) || null;
  const fromCalendars = safeCalendarsReturn(searchParams.get("from"));

  const setSubTab = (tab: SubTab) => {
    const next = new URLSearchParams(searchParams.toString());
    if (tab === "calendars") next.delete("tab");
    else next.set("tab", tab);
    if (tab !== "calendars") next.delete("calendar");
    const qs = next.toString();
    router.replace(`/dashboard/settings/calendars${qs ? `?${qs}` : ""}`);
  };
  const setDetailId = (id: string | null) => {
    const next = new URLSearchParams(searchParams.toString());
    if (id) next.set("calendar", id);
    else next.delete("calendar");
    const qs = next.toString();
    router.replace(`/dashboard/settings/calendars${qs ? `?${qs}` : ""}`);
  };
  const [status, setStatus] = React.useState("all");
  const [typeFilter, setTypeFilter] = React.useState("all");
  const [search, setSearch] = React.useState("");
  const [page, setPage] = React.useState(0);

  const [calEditorOpen, setCalEditorOpen] = React.useState(false);
  const [editingCal, setEditingCal] = React.useState<Calendar | null>(null);
  const [typePickerOpen, setTypePickerOpen] = React.useState(false);
  const [createType, setCreateType] = React.useState<CalendarType | null>(null);

  const loadCalendars = React.useCallback(async () => {
    setCalendarsFailed(false);
    try {
      const items = await schedulingApi.listCalendars();
      setCalendarsFailed(false);
      setCalendars(items);

      void Promise.all(
        items.map(async (c) => {
          try {
            const ets = await schedulingApi.listEventTypes(c.id);
            const primary = ets.find((e) => e.is_active) ?? ets[0];
            return [c.id, primary?.duration_min ?? null] as const;
          } catch {
            return [c.id, null] as const;
          }
        })
      ).then((pairs) =>
        setDurations(Object.fromEntries(pairs))
      );
    } catch (err) {
      toast.error(apiMessage(err, "Failed to load calendars"));

      setCalendars((prev) => prev);
      setCalendarsFailed(true);
    }
  }, []);

  React.useEffect(() => {
    void loadCalendars();
  }, [loadCalendars]);

  const detail = calendars?.find((c) => c.id === detailId) ?? null;

  const openCreate = () => {
    setEditingCal(null);
    setCreateType(null);
    setTypePickerOpen(true);
  };
  const onPickType = (t: CalendarType) => {
    setTypePickerOpen(false);
    setEditingCal(null);
    setCreateType(t);
    setCalEditorOpen(true);
  };
  const openEdit = (c: Calendar) => {
    setCreateType(null);
    setEditingCal(c);
    setCalEditorOpen(true);
  };

  const onCalSaved = (saved: Calendar) => {
    void loadCalendars();
    setEditingCal(saved);
  };

  const deleteCalendar = async (c: Calendar) => {
    if (
      !window.confirm(
        `Delete calendar "${c.name}"? This removes its event types and bookings.`
      )
    )
      return;
    try {
      await schedulingApi.deleteCalendar(c.id);
      toast.success("Calendar deleted");
      if (detailId === c.id) setDetailId(null);
      await loadCalendars();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to delete calendar"));
    }
  };

  const copyBookingLink = (c: Calendar) => {
    const url = `${window.location.origin}/book/${c.slug}`;
    void navigator.clipboard.writeText(url);
    toast.success("Booking link copied");
  };

  const copyId = (id: string) => {
    void navigator.clipboard.writeText(id);
    toast.success("Calendar ID copied");
  };

  const filtered = React.useMemo(() => {
    const all = calendars ?? [];
    return all.filter((c) => {
      if (status === "active" && !c.is_active) return false;
      if (status === "inactive" && c.is_active) return false;
      if (typeFilter !== "all" && c.calendar_type !== typeFilter) return false;
      if (search && !c.name.toLowerCase().includes(search.toLowerCase()))
        return false;
      return true;
    });
  }, [calendars, status, typeFilter, search]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const pageItems = filtered.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);

  React.useEffect(() => {
    if (page >= pageCount) setPage(0);
  }, [page, pageCount]);

  if (detail) {
    return (
      <>
        <CalendarDetail
          key={detail.id}
          calendar={detail}
          resourcesEnabled={resourcesEnabled}
          onBack={() => setDetailId(null)}
          onEdit={() => openEdit(detail)}
          onDelete={() => deleteCalendar(detail)}
          fromHref={fromCalendars}
        />
        <CalendarEditor
          open={calEditorOpen}
          onClose={() => setCalEditorOpen(false)}
          calendar={editingCal}
          initialType={createType}
          onSaved={onCalSaved}
        />
      </>
    );
  }

  return (
    <>
      {fromCalendars && (
        <Link
          href={fromCalendars}
          data-testid="calendar-back-from-settings"
          className="mb-2 inline-flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground"
        >
          <ChevronLeft className="size-4" /> Back to calendar
        </Link>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[240px_minmax(0,1fr)]">
      <nav aria-label="Calendar settings sections" className="flex flex-wrap gap-2 border-b border-border pb-5 lg:w-60 lg:flex-col lg:border-b-0 lg:border-r lg:pb-0 lg:pr-5">
        <h2 className="mb-2 w-full text-sm font-semibold">Calendar settings</h2>
        {SUB_TABS.map((t) => {
          const active = subTab === t.key;
          return (
            <button
              key={t.key}
              type="button"
              onClick={() => setSubTab(t.key)}
              aria-current={active ? "page" : undefined}
              className={`min-h-11 rounded-xl border px-4 py-3 text-left text-sm transition-colors ${
                active
                  ? "border-border bg-secondary font-semibold text-foreground"
                  : "border-transparent text-muted-foreground hover:bg-muted hover:text-foreground"
              }`}
            >
              {t.label}
            </button>
          );
        })}
        <p className="hidden w-full text-xs text-muted-foreground lg:block">
          Changes apply to this workspace.
        </p>
      </nav>
      <div className="min-w-0">
      <div className="mb-6 border-b border-border pb-4">
        <h2 className="text-lg font-bold tracking-tight text-foreground">{SUB_TABS.find(t => t.key === subTab)?.label}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{subTab === "calendars" ? "Manage your calendars and bookable event types." : subTab === "links" ? "Public booking pages for your calendars." : subTab === "messages" ? "Confirmation, reminders and no-show follow-ups." : "Connect your own account to check availability and sync bookings."}</p>
      </div>
      {subTab === "connect" ? (
        <div className="max-w-3xl space-y-4">
          <CalendarConnectCard />
          <p className="text-sm text-muted-foreground">
            Team connections are listed under each calendar&apos;s &quot;Calendar sync&quot; settings.
          </p>
        </div>
      ) : subTab === "messages" ? (
        <div className="max-w-4xl">
          <BookingMessagesCard />
        </div>
      ) : subTab === "links" ? (
        calendars === null && calendarsFailed ? (
          <div className="rounded-xl border border-border bg-card p-6 text-center">
            <p className="text-sm font-semibold text-foreground">
              Couldn&apos;t load booking links
            </p>
            <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">
              Calendars didn&apos;t load, so the link list would be a guess.
              Retry to load before sharing links.
            </p>
            <Button variant="outline" size="sm" className="mt-4" onClick={() => void loadCalendars()}>
              Retry
            </Button>
          </div>
        ) : (
          <BookingLinksTab
            calendars={calendars}
            onOpenCalendar={(id) => setDetailId(id)}
            onNewCalendar={openCreate}
          />
        )
      ) : (
        <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="w-[120px]">
                <Select value={status} onValueChange={setStatus}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Status: All</SelectItem>
                    <SelectItem value="active">Active</SelectItem>
                    <SelectItem value="inactive">Inactive</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="w-[150px]">
                <Select value={typeFilter} onValueChange={setTypeFilter}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Type: All</SelectItem>
                    {Object.entries(CALENDAR_TYPE_LABELS).map(([k, v]) => (
                      <SelectItem key={k} value={k}>
                        {v}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="relative ml-auto w-full sm:max-w-[300px]">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search calendars"
                  aria-label="Search calendars"
                  className="bg-card pl-8"
                />
              </div>
              <Button onClick={openCreate}>
                <Plus className="size-4" /> New calendar
              </Button>
            </div>

            {calendars === null ? (
              calendarsFailed ? (
                <div className="rounded-xl border border-border bg-card p-6 text-center">
                  <p className="text-sm font-semibold text-foreground">
                    Couldn&apos;t load calendars
                  </p>
                  <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">
                    The calendar list didn&apos;t load, so an empty table would
                    be a guess. Retry to load.
                  </p>
                  <Button variant="outline" size="sm" className="mt-4" onClick={() => void loadCalendars()}>
                    Retry
                  </Button>
                </div>
              ) : (
                <div className="space-y-2">
                  <Skeleton className="h-12 w-full" />
                  <Skeleton className="h-12 w-full" />
                  <Skeleton className="h-12 w-full" />
                </div>
              )
            ) : (calendars ?? []).length === 0 ? (
              <div className="rounded-xl border border-border bg-card">
                <EmptyState
                  icon={<CalendarIcon className="size-5" />}
                  title="No calendars yet"
                  description="Create a calendar to start taking bookings via the public page, agents, or reps."
                  action={
                    <Button size="sm" onClick={openCreate}>
                      <Plus className="size-4" /> New calendar
                    </Button>
                  }
                />
              </div>
            ) : (
              <div className="overflow-hidden rounded-xl border border-border bg-card">
                <Table>
                  <TableHeader className="bg-secondary">
                    <TableRow>
                      <TableHead className="pl-4 text-xs uppercase tracking-[0.06em]">
                        Calendar name
                      </TableHead>
                      <TableHead className="text-xs uppercase tracking-[0.06em]">
                        Duration
                      </TableHead>
                      <TableHead className="text-xs uppercase tracking-[0.06em]">
                        Type
                      </TableHead>
                      <TableHead className="text-xs uppercase tracking-[0.06em]">
                        Status
                      </TableHead>
                      <TableHead className="text-xs uppercase tracking-[0.06em]">
                        Date updated
                      </TableHead>
                      <TableHead className="pr-4 text-right text-xs uppercase tracking-[0.06em]">
                        Actions
                      </TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {pageItems.map((c) => {
                      const dur = durations[c.id];
                      const { date, time } = formatUpdated(c.updated_at);
                      return (
                        <TableRow key={c.id} className="group h-[80px]">
                          <TableCell className="pl-4">
                            <button
                              type="button"
                              onClick={() => setDetailId(c.id)}
                              className="flex min-w-[150px] items-center gap-3 text-left"
                            >
                              <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                                <CalendarIcon className="size-4" />
                              </span>
                              <span className="block">
                                <span className="block text-sm font-semibold text-foreground hover:text-primary">
                                  {c.name}
                                </span>
                                <span className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground">
                                  Id: {c.id.slice(0, 18)}
                                  <Copy
                                    className="size-3 cursor-pointer opacity-60 hover:opacity-100"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      copyId(c.id);
                                    }}
                                  />
                                </span>
                              </span>
                            </button>
                          </TableCell>
                          <TableCell className="whitespace-nowrap text-sm text-foreground">
                            {dur != null ? `${dur} min` : " - "}
                          </TableCell>
                          <TableCell className="whitespace-nowrap text-sm text-foreground">
                            {CALENDAR_TYPE_LABELS[c.calendar_type] ??
                              c.calendar_type}
                          </TableCell>
                          <TableCell>
                            {c.is_active ? (
                              <Badge variant="success">Active</Badge>
                            ) : (
                              <Badge variant="secondary">Inactive</Badge>
                            )}
                          </TableCell>
                          <TableCell className="whitespace-nowrap">
                            <div className="text-sm text-foreground">{date}</div>
                            {time && (
                              <div className="text-xs text-muted-foreground">
                                {time}
                              </div>
                            )}
                          </TableCell>
                          <TableCell className="pr-4">
                            <div className="flex items-center justify-end gap-0.5">
                              <RowAction
                                label="Edit"
                                onClick={() => openEdit(c)}
                              >
                                <Pencil className="size-4" />
                              </RowAction>
                              <RowAction
                                label="Copy booking link"
                                onClick={() => copyBookingLink(c)}
                              >
                                <Share2 className="size-4" />
                              </RowAction>
                              <RowAction
                                label="Configure"
                                onClick={() => setDetailId(c.id)}
                              >
                                <Settings2 className="size-4" />
                              </RowAction>
                              <DropdownMenu>
                                <DropdownMenuTrigger>
                                  <RowAction label="More">
                                    <MoreVertical className="size-4" />
                                  </RowAction>
                                </DropdownMenuTrigger>
                                <DropdownMenuContent>
                                  <DropdownMenuItem
                                    onClick={() => setDetailId(c.id)}
                                  >
                                    <Settings2 className="size-4" /> Configure
                                  </DropdownMenuItem>
                                  <DropdownMenuItem onClick={() => openEdit(c)}>
                                    <Pencil className="size-4" /> Edit
                                  </DropdownMenuItem>
                                  <DropdownMenuItem
                                    onClick={() => copyBookingLink(c)}
                                  >
                                    <Share2 className="size-4" /> Copy link
                                  </DropdownMenuItem>
                                  <DropdownMenuItem
                                    className="text-destructive hover:bg-destructive/10"
                                    onClick={() => deleteCalendar(c)}
                                  >
                                    <Trash2 className="size-4" /> Delete
                                  </DropdownMenuItem>
                                </DropdownMenuContent>
                              </DropdownMenu>
                            </div>
                          </TableCell>
                        </TableRow>
                      );
                    })}
                    {pageItems.length === 0 && (
                      <TableRow>
                        <TableCell
                          colSpan={6}
                          className="py-10 text-center text-sm text-muted-foreground"
                        >
                          No calendars match these filters.
                        </TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>

                <div className="flex items-center justify-end gap-1 border-t border-border px-4 py-3">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={page === 0}
                    onClick={() => setPage((p) => Math.max(0, p - 1))}
                  >
                    Previous
                  </Button>
                  <span className="inline-flex h-8 min-w-8 items-center justify-center rounded-md border border-primary px-2 text-sm font-medium text-primary">
                    {page + 1}
                  </span>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={page + 1 >= pageCount}
                    onClick={() =>
                      setPage((p) => Math.min(pageCount - 1, p + 1))
                    }
                  >
                    Next
                  </Button>
                </div>
              </div>
            )}
          </div>
      )}
      </div>
      </div>

      <CalendarTypePicker
        open={typePickerOpen}
        onClose={() => setTypePickerOpen(false)}
        onPick={onPickType}
      />
      <CalendarEditor
        open={calEditorOpen}
        onClose={() => setCalEditorOpen(false)}
        calendar={editingCal}
        initialType={createType}
        onSaved={onCalSaved}
      />
    </>
  );
}
