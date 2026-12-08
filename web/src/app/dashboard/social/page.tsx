"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  List as ListIcon,
  Plus,
  Megaphone,
  Plug,
} from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { MARKETING_TABS } from "@/lib/section-tabs";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { DataTableToolbar } from "@/components/ui/data-table-toolbar";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { cn } from "@/lib/utils";
import { PostEditor } from "@/components/social/post-editor";
import { SocialAccountsPanel } from "@/components/social/accounts-panel";
import {
  adsApi,
  humanizeStatus,
  platformLabel,
  SOCIAL_TONE,
  type SocialAccount,
  type SocialPost,
} from "@/lib/ads";
type View = "calendar" | "list";
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];
export default function SocialPage() {
  const [view, setView] = useState<View>("calendar");
  const [reloadKey, setReloadKey] = useState(0);
  const [cursor, setCursor] = useState(() => {
    const now = new Date();
    return { y: now.getFullYear(), m: now.getMonth() };
  });
  const [editing, setEditing] = useState<SocialPost | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [presetDate, setPresetDate] = useState<string | null>(null);
  const [accountsOpen, setAccountsOpen] = useState(false);
  const [accounts, setAccounts] = useState<SocialAccount[]>([]);
  const state = usePageData<SocialPost[]>({
    cacheKey: "app/dashboard/social/page.tsx#1",
    deps: [reloadKey],
    isEmpty: (d) => d.length === 0,
    fetcher: async (signal) =>
      (await adsApi.listSocialPosts(undefined, signal)).posts,
  });
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  const loadAccounts = useCallback(async () => {
    try {
      const res = await adsApi.listSocialAccounts();
      setAccounts(res.accounts.filter((a) => a.active));
    } catch {
      setAccounts([]);
    }
  }, []);
  useEffect(() => {
    void loadAccounts();
  }, [loadAccounts]);
  const posts = state.status === "success" ? state.data : [];
  const byDay = useMemo(() => {
    const map = new Map<string, SocialPost[]>();
    for (const p of posts) {
      if (!p.scheduled_at) continue;
      const key = dayKey(new Date(p.scheduled_at));
      const arr = map.get(key) ?? [];
      arr.push(p);
      map.set(key, arr);
    }
    return map;
  }, [posts]);
  const openNew = (date?: string) => {
    setEditing(null);
    setPresetDate(date ?? null);
    setEditorOpen(true);
  };
  const openPost = (p: SocialPost) => {
    setEditing(p);
    setPresetDate(null);
    setEditorOpen(true);
  };
  const monthLabel = `${MONTHS[cursor.m]} ${cursor.y}`;
  const shiftMonth = (delta: number) =>
    setCursor((c) => {
      const d = new Date(c.y, c.m + delta, 1);
      return { y: d.getFullYear(), m: d.getMonth() };
    });
  const goToday = () => {
    const now = new Date();
    setCursor({ y: now.getFullYear(), m: now.getMonth() });
  };
  return (
    <>
      <PageHeader title="Social" tabs={MARKETING_TABS} activeTab="Social" />
      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="w-full space-y-6">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div className="space-y-1">
              <h2 className="text-lg font-bold text-foreground">
                Plan the month, then post
              </h2>
              <p className="text-sm text-muted-foreground">
                Draft once, schedule everywhere. Unscheduled drafts wait below
                the calendar until they get a date.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" onClick={() => setAccountsOpen(true)}>
                <Plug className="size-4" /> Connect socials
              </Button>
              <Button onClick={() => openNew()}>
                <Plus className="size-4" /> New post
              </Button>

            </div>
          </div>
          <DataTableToolbar
            leading={
              view === "calendar" ? (
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    size="icon"
                    onClick={() => shiftMonth(-1)}
                    aria-label="Previous month"
                  >
                    <ChevronLeft className="size-4" />
                  </Button>
                  <span className="min-w-[140px] text-center text-sm font-semibold text-foreground">
                    {monthLabel}
                  </span>
                  <Button
                    variant="outline"
                    size="icon"
                    onClick={() => shiftMonth(1)}
                    aria-label="Next month"
                  >
                    <ChevronRight className="size-4" />
                  </Button>
                  <Button variant="outline" size="sm" onClick={goToday}>
                    Today
                  </Button>
                </div>
              ) : (
                <span className="text-sm text-muted-foreground">
                  {posts.length} post{posts.length === 1 ? "" : "s"}
                </span>
              )
            }
            trailing={
              <SegmentedControl
                options={[
                  {
                    value: "calendar",
                    label: "Calendar",
                    icon: <CalendarDays className="size-3.5" />,
                  },
                  {
                    value: "list",
                    label: "List",
                    icon: <ListIcon className="size-3.5" />,
                  },
                ]}
                value={view}
                onValueChange={(v) => setView(v as View)}
              />
            }
          />

          <Card>
            <CardContent className={view === "calendar" ? "p-3" : "p-0"}>
              <ContentState
                state={state}
                variant={view === "calendar" ? "plain" : "table"}
                empty={{
                  icon: <Megaphone className="size-5" />,
                  title: "No posts planned",
                  description: "Plan your first post across your channels.",
                  action: (
                    <Button size="sm" onClick={() => openNew()}>
                      <Plus className="size-4" /> New post
                    </Button>
                  ),
                }}
              >
                {(rows) =>
                  view === "calendar" ? (
                    <MonthGrid
                      year={cursor.y}
                      month={cursor.m}
                      byDay={byDay}
                      onDay={(date) => openNew(date)}
                      onPost={openPost}
                    />
                  ) : (
                    <PostList rows={rows} onPost={openPost} />
                  )
                }
              </ContentState>
            </CardContent>
          </Card>

          {view === "calendar" && posts.some((p) => !p.scheduled_at) && (
            <section
              aria-label="Unscheduled drafts"
              className="space-y-2 rounded-xl border border-border bg-card p-4"
            >
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Unscheduled drafts
              </p>
              <div className="flex flex-wrap gap-2">
                {posts
                  .filter((p) => !p.scheduled_at)
                  .map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => openPost(p)}
                      className="flex items-center gap-2 rounded-lg border border-border px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-muted"
                    >
                      <PillBadge tone={SOCIAL_TONE[p.status]} size="sm" dot>
                        {humanizeStatus(p.status)}
                      </PillBadge>
                      <span className="max-w-[160px] truncate text-foreground">
                        {p.title || p.body || "Untitled"}
                      </span>
                    </button>
                  ))}
              </div>
            </section>
          )}
        </div>
      </div>

      <PostEditor
        open={editorOpen}
        post={editing}
        presetDate={presetDate}
        accounts={accounts}
        onClose={() => setEditorOpen(false)}
        onSaved={reload}
        onDeleted={reload}
        onConnect={() => setAccountsOpen(true)}
      />

      <SocialAccountsPanel
        open={accountsOpen}
        onClose={() => setAccountsOpen(false)}
        onChanged={loadAccounts}
      />
    </>
  );
}
function MonthGrid({
  year,
  month,
  byDay,
  onDay,
  onPost,
}: {
  year: number;
  month: number;
  byDay: Map<string, SocialPost[]>;
  onDay: (date: string) => void;
  onPost: (p: SocialPost) => void;
}) {
  const first = new Date(year, month, 1);
  const startWeekday = first.getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const todayKey = dayKey(new Date());
  const cells: ({
    day: number;
    key: string;
  } | null)[] = [];
  for (let i = 0; i < startWeekday; i++) cells.push(null);
  for (let d = 1; d <= daysInMonth; d++) {
    cells.push({ day: d, key: dayKeyFromParts(year, month, d) });
  }
  while (cells.length % 7 !== 0) cells.push(null);
  return (
    <div>
      <div className="grid grid-cols-7 border-b border-border">
        {WEEKDAYS.map((w) => (
          <div
            key={w}
            className="px-2 py-1.5 text-center text-xs font-semibold uppercase tracking-wide text-muted-foreground"
          >
            {w}
          </div>
        ))}
      </div>
      <div className="grid grid-cols-7">
        {cells.map((cell, i) => {
          if (!cell) {
            return (
              <div
                key={`b-${i}`}
                className="min-h-[64px] border-b border-r border-border bg-muted/20 md:min-h-[92px]"
              />
            );
          }
          const dayPosts = byDay.get(cell.key) ?? [];
          const isToday = cell.key === todayKey;
          return (
            <div
              key={cell.key}
              className={cn(
                "group min-h-[64px] border-b border-r border-border p-1.5 transition-colors hover:bg-muted/30 md:min-h-[92px]",
                i % 7 === 0 && "border-l",
              )}
            >
              <div className="mb-1 flex items-center justify-between">
                <span
                  className={cn(
                    "flex size-5 items-center justify-center text-xs",
                    isToday
                      ? "rounded-full bg-primary font-semibold text-white"
                      : "text-muted-foreground",
                  )}
                >
                  {cell.day}
                </span>
                <button
                  type="button"
                  onClick={() => onDay(cell.key)}
                  className="opacity-0 transition-opacity group-hover:opacity-100"
                  aria-label="Add post"
                >
                  <Plus className="size-3.5 text-muted-foreground hover:text-primary" />
                </button>
              </div>
              <div className="space-y-1">
                {dayPosts.slice(0, 3).map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => onPost(p)}
                    className={cn(
                      "block w-full truncate rounded-lg px-1.5 py-0.5 text-left text-xs font-semibold",
                      tintFor(p.status),
                    )}
                    title={p.title || p.body}
                  >
                    {fmtTime(p.scheduled_at)} {p.title || p.body || "Untitled"}
                  </button>
                ))}
                {dayPosts.length > 3 && (
                  <span className="block px-1.5 text-xs text-muted-foreground">
                    +{dayPosts.length - 3} more
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
function PostList({
  rows,
  onPost,
}: {
  rows: SocialPost[];
  onPost: (p: SocialPost) => void;
}) {
  const sorted = [...rows].sort((a, b) => {
    if (!a.scheduled_at) return 1;
    if (!b.scheduled_at) return -1;
    return a.scheduled_at.localeCompare(b.scheduled_at);
  });
  return (
    <>
      <ul className="divide-y divide-border md:hidden">
        {sorted.map((p) => (
          <li key={p.id}>
            <button
              type="button"
              onClick={() => onPost(p)}
              className="flex w-full flex-col gap-1.5 p-4 text-left"
            >
              <span className="flex items-start justify-between gap-2">
                <span className="min-w-0 truncate text-sm font-semibold text-foreground">
                  {p.title || p.body || "Untitled"}
                </span>
                <PillBadge tone={SOCIAL_TONE[p.status]} size="sm" dot>
                  {humanizeStatus(p.status)}
                </PillBadge>
              </span>
              <span className="text-xs text-muted-foreground">
                {p.scheduled_at
                  ? fmtDateTime(p.scheduled_at)
                  : "Unscheduled draft"}
              </span>
              {(p.channels ?? []).length > 0 && (
                <span className="flex flex-wrap gap-1">
                  {(p.channels ?? []).slice(0, 3).map((c) => (
                    <PillBadge key={c.platform} tone="outline" size="sm">
                      {platformLabel(c.platform)}
                    </PillBadge>
                  ))}
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
      <div className="hidden md:block">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Post</TableHead>
              <TableHead>Channels</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Scheduled</TableHead>
              <TableHead className="w-10" aria-label="Open" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {sorted.map((p) => (
              <TableRow
                key={p.id}
                className="cursor-pointer"
                onClick={() => onPost(p)}
              >
                <TableCell className="max-w-[280px]">
                  <div className="flex items-center gap-3">
                    <span
                      aria-hidden
                      className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-panel-2 text-xs font-semibold text-muted-foreground"
                    >
                      {(
                        (p.title || p.body || "U").trim().slice(0, 1) || "U"
                      ).toUpperCase()}
                    </span>
                    <span className="block min-w-0 truncate font-medium text-foreground">
                      {p.title || p.body || "Untitled"}
                    </span>
                  </div>
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap gap-1">
                    {(p.channels ?? []).slice(0, 3).map((c) => (
                      <PillBadge key={c.platform} tone="outline" size="sm">
                        {platformLabel(c.platform)}
                      </PillBadge>
                    ))}
                    {(p.channels?.length ?? 0) > 3 && (
                      <span className="text-xs text-muted-foreground">
                        +{(p.channels?.length ?? 0) - 3}
                      </span>
                    )}
                  </div>
                </TableCell>
                <TableCell>
                  <PillBadge tone={SOCIAL_TONE[p.status]} size="sm" dot>
                    {humanizeStatus(p.status)}
                  </PillBadge>
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  {p.scheduled_at ? fmtDateTime(p.scheduled_at) : " - "}
                </TableCell>
                <TableCell className="w-10">
                  <ChevronRight className="ml-auto size-4 text-muted-foreground" />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </>
  );
}
function dayKey(d: Date): string {
  return dayKeyFromParts(d.getFullYear(), d.getMonth(), d.getDate());
}
function dayKeyFromParts(y: number, m: number, d: number): string {
  return `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}
function fmtTime(iso: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });
}
function fmtDateTime(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
function tintFor(status: SocialPost["status"]): string {
  switch (status) {
    case "scheduled":
      return "bg-primary/10 text-primary hover:bg-primary/20";
    case "posted":
      return "bg-success-bg text-success hover:bg-success-bg";
    case "failed":
      return "bg-destructive/10 text-destructive hover:bg-destructive/20";
    default:
      return "bg-muted text-muted-foreground hover:bg-muted/80";
  }
}
