"use client";

import * as React from "react";
import {
  AlarmClock,
  Check,
  ChevronDown,
  Clock,
  Filter,
  Inbox,
  Mail,
  MessageSquare,
  Plus,
  Settings2,
  SlidersHorizontal,
  Star,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { useConversationTransport } from "@/lib/conversations-state";
import {
  Popover,
  PopoverTrigger,
  PopoverContent,
} from "@/components/ui/popover";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import {
  EMPTY_INBOX_FILTER,
  inboxFilterActiveCount,
  type InboxFilter,
  type InboxSort,
  type InboxScope,
  type StaffMember,
} from "@/lib/inbox-views";

import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import type { InboxView, ViewCounts } from "@/lib/inbox-views";

const ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  mail: Mail,
  clock: Clock,
  star: Star,
  inbox: Inbox,
  filter: Filter,
};

function ViewIcon({ name }: { name?: string | null }) {
  const Icon = (name && ICONS[name]) || Filter;
  return <Icon className="size-3.5 shrink-0" />;
}

const SYS_ALL = "sys_all";
const SYS_RECENTS = "sys_recents";

interface InboxViewsMenuProps {
  views: InboxView[];
  counts: ViewCounts;
  activeId: string | null;
  onSelect: (id: string) => void;

  canManage: boolean;
  onNewView: () => void;
  onManage: () => void;

  scope: InboxScope;
  onScopeChange: (scope: InboxScope) => void;

  slaEnabled?: boolean;
  overdueActive?: boolean;
  overdueCount?: number;
  onToggleOverdue?: () => void;

  snippetsEnabled?: boolean;
  onOpenSnippets?: () => void;
}

export function InboxViewsMenu({
  views,
  counts,
  activeId,
  onSelect,
  canManage,
  onNewView,
  onManage,
  scope,
  onScopeChange,
  slaEnabled,
  overdueActive,
  overdueCount,
  onToggleOverdue,
  snippetsEnabled,
  onOpenSnippets,
}: InboxViewsMenuProps) {
  const customViews = views.filter((v) => !v.system);
  const recentsView = views.find((v) => v.id === SYS_RECENTS);

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label="Views"
          className="flex min-h-9 max-w-full shrink-0 items-center gap-1 rounded-lg border border-transparent px-2 py-1.5 text-[13px] font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="max-w-[9rem] truncate">Views</span>
          <ChevronDown className="size-3 shrink-0" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-60">
        <DropdownMenuLabel>Scope</DropdownMenuLabel>
        <DropdownMenuItem onClick={() => onScopeChange("mine")} aria-pressed={scope === "mine"}>
          <span className="flex-1">Mine</span>
          {scope === "mine" && <Check className="size-4 text-primary" />}
        </DropdownMenuItem>
        <DropdownMenuItem onClick={() => onScopeChange("unassigned")} aria-pressed={scope === "unassigned"}>
          <span className="flex-1">Unassigned</span>
          {scope === "unassigned" && <Check className="size-4 text-primary" />}
        </DropdownMenuItem>

        <DropdownMenuSeparator />
        <DropdownMenuLabel>Views</DropdownMenuLabel>

        <DropdownMenuItem onClick={() => onSelect(SYS_RECENTS)}>
          <ViewIcon name={recentsView?.icon ?? "clock"} />
          <span className="flex-1">Recents</span>
          {typeof counts[SYS_RECENTS] === "number" && (
            <span className="rounded-full bg-muted px-1 text-xs font-semibold text-muted-foreground">
              {counts[SYS_RECENTS]}
            </span>
          )}
        </DropdownMenuItem>

        {slaEnabled && (
          <DropdownMenuItem onClick={() => onToggleOverdue?.()}>
            <AlarmClock className="size-3.5 text-destructive" />
            <span className="flex-1">Overdue</span>
            {typeof overdueCount === "number" && overdueCount > 0 && (
              <span className="rounded-full bg-destructive/15 px-1 text-xs font-semibold text-destructive">
                {overdueCount}
              </span>
            )}
          </DropdownMenuItem>
        )}

        {customViews.length > 0 ? (
          <>
            <DropdownMenuSeparator />
            {customViews.map((v) => (
              <DropdownMenuItem key={v.id} onClick={() => onSelect(v.id)}>
                <ViewIcon name={v.icon} />
                <span className="flex-1 truncate">{v.name}</span>
                {typeof counts[v.id] === "number" && (
                  <span className="rounded-full bg-muted px-1 text-xs font-semibold text-muted-foreground">
                    {counts[v.id]}
                  </span>
                )}
              </DropdownMenuItem>
            ))}
          </>
        ) : null}

        {canManage && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => onNewView()}>
              <Plus className="size-3.5" />
              <span>Create view</span>
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => onManage()}>
              <Settings2 className="size-3.5" />
              <span>Manage views</span>
            </DropdownMenuItem>
          </>
        )}

        {snippetsEnabled && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => onOpenSnippets?.()}>
              <MessageSquare className="size-3.5" />
              <span>Snippets</span>
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const LIST_SORT_LABELS: Record<InboxSort, string> = {
  newest: "Newest activity",
  oldest: "Oldest activity",
  unread: "Unread first",
  name: "Name A-Z",
};
const LIST_SORT_ORDER: InboxSort[] = ["newest", "oldest", "unread", "name"];
const LIST_ANY = "__any__";

export function InboxListFilter({
  views,
  counts,
  activeId,
  onSelect,
  canManage,
  onNewView,
  onManage,
  scope,
  onScopeChange,
  slaEnabled,
  overdueActive,
  overdueCount,
  onToggleOverdue,
  sort,
  onSortChange,
  filter,
  onFilterChange,
  canSeeStaff,
  selectChecked,
  selectCount,
  onSelectVisible,
  snippetsEnabled,
  onOpenSnippets,
  triggerRef,
}: {
  views: InboxView[];
  counts: ViewCounts;
  activeId: string | null;
  onSelect: (id: string) => void;
  canManage: boolean;
  onNewView: () => void;
  onManage: () => void;
  scope: InboxScope;
  onScopeChange: (scope: InboxScope) => void;
  slaEnabled?: boolean;
  overdueActive?: boolean;
  overdueCount?: number;
  onToggleOverdue?: () => void;
  sort: InboxSort;
  onSortChange: (v: InboxSort) => void;
  filter: InboxFilter;
  onFilterChange: (v: InboxFilter) => void;
  canSeeStaff: boolean;
  selectChecked: boolean;
  selectCount: number;
  onSelectVisible: (checked: boolean) => void;
  snippetsEnabled?: boolean;
  onOpenSnippets?: () => void;

  triggerRef?: React.RefObject<HTMLButtonElement | null>;
}) {
  const { request, lifetime } = useConversationTransport();
  const [open, setOpen] = React.useState(false);
  const [staff, setStaff] = React.useState<StaffMember[]>([]);
  const [tags, setTags] = React.useState<string[]>([]);
  const [optionsReady, setOptionsReady] = React.useState(false);
  const [optionsError, setOptionsError] = React.useState(false);
  const [retry, setRetry] = React.useState(0);
  const loadedRef = React.useRef(false);
  const customViews = views.filter((v) => !v.system);
  const recentsView = views.find((v) => v.id === SYS_RECENTS);
  const activeCount =
    inboxFilterActiveCount(filter) +
    (sort !== "newest" ? 1 : 0) +
    (scope !== "team" ? 1 : 0) +
    (overdueActive ? 1 : 0) +
    (activeId && activeId !== SYS_ALL ? 1 : 0);

  React.useEffect(() => {
    if (!open || loadedRef.current) return;
    loadedRef.current = true;
    setOptionsError(false);
    setOptionsReady(false);
    let live = true;
    void (async () => {
      let failed = false;
      try {
        if (canSeeStaff) {
          const s = await request<StaffMember[]>("/api/v1/staff");
          if (live) setStaff(Array.isArray(s) ? s : []);
        }
      } catch {
        failed = true;
      }
      try {
        const t = await request<{ name: string }[]>("/api/v1/tags");
        if (live) setTags(Array.isArray(t) ? t.map((x) => x.name) : []);
      } catch {
        failed = true;
      }
      if (live && lifetime.current()) {
        setOptionsError(failed);
        setOptionsReady(!failed);
      }
    })();
    return () => {
      live = false;
      loadedRef.current = false;
    };
  }, [open, canSeeStaff, retry, request, lifetime]);

  const patch = (p: Partial<InboxFilter>) => onFilterChange({ ...filter, ...p });
  const clearAll = () => onFilterChange({ ...EMPTY_INBOX_FILTER });
  const close = () => setOpen(false);
  const pickView = (id: string) => { onSelect(id); close(); };
  const pickScope = (s: InboxScope) => { onScopeChange(s); close(); };
  const pickSort = (s: InboxSort) => { onSortChange(s); close(); };

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          ref={triggerRef}
          aria-label="Filter conversations"
          title="Filter conversations"
          className="absolute right-1 top-1/2 flex size-9 -translate-y-1/2 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="relative">
            <SlidersHorizontal className="size-4" />
            {activeCount > 0 && (
              <span aria-hidden="true" className="absolute -right-1 -top-1 size-2 rounded-full bg-primary" />
            )}
          </span>
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="max-h-[calc(100dvh-4rem)] w-72 overflow-y-auto p-3">
        <div role="group" aria-label="Views" className="mb-3">
          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Views</p>
          <div className="space-y-0.5">
            <FilterRow label="Recents" count={typeof counts[SYS_RECENTS] === "number" ? counts[SYS_RECENTS] : undefined} active={activeId === SYS_RECENTS} onClick={() => pickView(SYS_RECENTS)} icon={<ViewIcon name={recentsView?.icon ?? "clock"} />} />
            {slaEnabled && (
              <FilterRow label="Overdue" count={typeof overdueCount === "number" && overdueCount > 0 ? overdueCount : undefined} active={!!overdueActive} onClick={() => { onToggleOverdue?.(); close(); }} icon={<AlarmClock className="size-3.5 text-destructive" />} />
            )}
            {customViews.map((v) => (
              <FilterRow key={v.id} label={v.name} count={typeof counts[v.id] === "number" ? counts[v.id] : undefined} active={activeId === v.id} onClick={() => pickView(v.id)} icon={<ViewIcon name={v.icon} />} />
            ))}
            <FilterRow label="Mine" active={scope === "mine"} onClick={() => pickScope("mine")} />
            <FilterRow label="Unassigned" active={scope === "unassigned"} onClick={() => pickScope("unassigned")} />
            {canManage && (
              <>
                <FilterRow label="Create view" onClick={() => { onNewView(); close(); }} icon={<Plus className="size-3.5" />} />
                <FilterRow label="Manage views" onClick={() => { onManage(); close(); }} icon={<Settings2 className="size-3.5" />} />
              </>
            )}
          </div>
        </div>
        <div role="group" aria-label="Sort conversations" className="mb-3">
          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Sort</p>
          <div className="space-y-0.5">
            {LIST_SORT_ORDER.map((s) => (
              <FilterRow key={s} label={LIST_SORT_LABELS[s]} active={sort === s} onClick={() => pickSort(s)} />
            ))}
          </div>
        </div>
        <div className="mb-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Filters</span>
            {activeCount > 0 && (
              <button type="button" onClick={clearAll} className="flex min-h-9 items-center rounded px-1.5 py-0.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground">
                Clear all
              </button>
            )}
          </div>
          {optionsError && <p role="alert" className="mb-2 text-xs text-destructive">Staff or tags unavailable. <button type="button" onClick={() => { loadedRef.current = false; setRetry((n) => n + 1); }} className="underline hover:text-foreground">Retry filter options</button></p>}
          <div className="mb-3">
            <span className="mb-1 block text-xs font-medium uppercase tracking-wide text-muted-foreground">Channel</span>
            <div className="flex gap-1">
              <ChannelMini label="All" active={!filter.channel} onClick={() => patch({ channel: null })} />
              <ChannelMini label="SMS" active={filter.channel === "sms"} onClick={() => patch({ channel: "sms" })} />
              <ChannelMini label="Email" active={filter.channel === "email"} onClick={() => patch({ channel: "email" })} />
            </div>
          </div>
          <label className="mb-3 flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-foreground">Unread only</span>
            <Switch checked={!!filter.unreadOnly} onCheckedChange={(c) => patch({ unreadOnly: c })} />
          </label>
          {canSeeStaff && (
            <div className="mb-3">
              <span className="mb-1 block text-xs font-medium uppercase tracking-wide text-muted-foreground">Assigned to</span>
              <Select value={filter.assignedTo ?? LIST_ANY} onValueChange={(v) => patch({ assignedTo: v === LIST_ANY ? null : v })}>
                <SelectTrigger disabled={!optionsReady} className="h-11 text-xs">
                  <SelectValue placeholder="Anyone" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={LIST_ANY}>Anyone</SelectItem>
                  {staff.map((s) => (
                    <SelectItem key={s.user_id} value={s.user_id}>{s.email ?? s.user_id}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          <div>
            <span className="mb-1 block text-xs font-medium uppercase tracking-wide text-muted-foreground">Tag</span>
            <Select value={filter.tag ?? LIST_ANY} onValueChange={(v) => patch({ tag: v === LIST_ANY ? null : v })}>
              <SelectTrigger disabled={!optionsReady} className="h-11 text-xs">
                <SelectValue placeholder="Any tag" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={LIST_ANY}>Any tag</SelectItem>
                {tags.map((t) => (
                  <SelectItem key={t} value={t}>{t}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
        <label className="mb-3 flex min-h-9 cursor-pointer items-center gap-2 border-t border-border pt-3 text-xs text-muted-foreground">
          <input aria-label="Select visible" type="checkbox" className="size-4 accent-[var(--primary)]" checked={selectChecked} onChange={(e) => onSelectVisible(e.target.checked)} />
          Select visible{typeof selectCount === "number" && <span className="text-xs">({selectCount})</span>}
        </label>
        {snippetsEnabled && (
          <div className="border-t border-border pt-2">
            <FilterRow label="Snippets" onClick={() => { onOpenSnippets?.(); close(); }} icon={<MessageSquare className="size-3.5" />} />
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}

function FilterRow({ label, count, active, onClick, icon }: { label: string; count?: number; active?: boolean; onClick: () => void; icon?: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={!!active}
      className={cn(
        "flex min-h-9 w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        active ? "bg-muted font-semibold text-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground"
      )}
    >
      {icon}
      <span className="flex-1 truncate">{label}</span>
      {typeof count === "number" && count > 0 && (
        <span className="rounded-full bg-muted px-1.5 text-xs font-semibold text-muted-foreground">{count}</span>
      )}
      {active && <Check className="size-4 shrink-0 text-primary" />}
    </button>
  );
}

function ChannelMini({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "flex min-h-9 flex-1 items-center justify-center rounded-md border px-2 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        active ? "border-primary/40 bg-primary/10 text-primary" : "border-border text-muted-foreground hover:bg-muted hover:text-foreground"
      )}
    >
      {label}
    </button>
  );
}
