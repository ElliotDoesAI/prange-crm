"use client";

import { X } from "lucide-react";

import { cn } from "@/lib/utils";

export type InboxPillTab = "all" | "unread" | "starred";

interface ViewsBarProps {
  tab: InboxPillTab;
  archived: boolean;
  unreadCount: number;

  viewPill: string | null;
  onSelectAll: () => void;
  onSelectUnread: () => void;
  onSelectStarred: () => void;
  onToggleArchived: () => void;
  onClearView: () => void;
}

export function ViewsBar({
  tab,
  archived,
  unreadCount,
  viewPill,
  onSelectAll,
  onSelectUnread,
  onSelectStarred,
  onToggleArchived,
  onClearView,
}: ViewsBarProps) {
  return (
    <div className="flex flex-wrap items-center gap-1" aria-label="Conversation filters">
      <Pill label="All" active={tab === "all" && !archived && !viewPill} onClick={onSelectAll} />
      <Pill
        label="Unread"
        count={unreadCount}
        active={tab === "unread" && !archived}
        onClick={onSelectUnread}
      />
      <Pill label="Starred" active={tab === "starred" && !archived} onClick={onSelectStarred} />
      <Pill label="Archived" active={archived} onClick={onToggleArchived} />
      {viewPill && (
        <button
          type="button"
          onClick={onClearView}
          aria-label={`Clear ${viewPill} filter`}
          title={`Clear ${viewPill} filter`}
          className={cn(
            "flex min-h-9 shrink-0 items-center gap-1.5 rounded-lg border px-2 py-1.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",

            "border-[#94a3b8] bg-[#e2e8f0] text-foreground hover:bg-muted"
          )}
        >
          <span className="max-w-[9rem] truncate">{viewPill}</span>
          <X className="size-3.5 shrink-0" />
        </button>
      )}
    </div>
  );
}

function Pill({
  label,
  count,
  active,
  onClick,
}: {
  label: string;
  count?: number;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "flex min-h-9 shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        active
          ?
            "border-[#94a3b8] bg-[#e2e8f0] text-foreground"
          : "border-transparent text-muted-foreground hover:bg-muted hover:text-foreground"
      )}
    >
      <span>{label}</span>
      {typeof count === "number" && count > 0 && (
        <span
          className={cn(
            "min-w-4 rounded-full border border-border bg-secondary px-1 text-center text-xs leading-4",
            active ? "text-foreground" : "text-muted-foreground"
          )}
        >
          {count}
        </span>
      )}
    </button>
  );
}
