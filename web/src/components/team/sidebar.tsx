"use client";
import { useState, type ReactNode } from "react";
import {
  Bot,
  ChevronDown,
  ChevronRight,
  Hash,
  Lock,
  Trash2,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { DirectoryEntry, TeamChannel, TeamDm } from "@/lib/team";
import { initials } from "@/components/team/chat-markdown";
export function SidebarGroup({
  title,
  collapsed,
  onToggle,
  action,
  count,
  testid,
  onDrop,
  children,
}: {
  title: string;
  collapsed: boolean;
  onToggle: () => void;
  action?: ReactNode;
  count?: number;
  testid?: string;
  onDrop?: () => void;
  children: ReactNode;
}) {
  return (
    <div
      className="mt-2 px-1.5"
      data-testid={testid}
      onDragOver={onDrop ? (e) => e.preventDefault() : undefined}
      onDrop={
        onDrop
          ? (e) => {
              e.preventDefault();
              onDrop();
            }
          : undefined
      }
    >
      <div className="group/header flex items-center gap-1 px-1.5 pb-1.5">
        <button
          onClick={onToggle}
          className="flex min-h-11 flex-1 items-center gap-1.5 rounded-md text-xs font-semibold uppercase tracking-wider text-muted-foreground hover:text-foreground"
          data-testid={testid ? `${testid}-toggle` : undefined}
        >
          {collapsed ? (
            <ChevronRight className="h-3 w-3" />
          ) : (
            <ChevronDown className="h-3 w-3" />
          )}
          <span>{title}</span>
          {typeof count === "number" && count > 0 && (
            <span className="text-muted-foreground/70">{count}</span>
          )}
        </button>
        {action}
      </div>
      {!collapsed && <div>{children}</div>}
    </div>
  );
}
export function ChannelRow({
  ch,
  active,
  onClick,
  onDragStart,
  onDropBefore,
  onDragEnd,
  dragging,
  onDelete,
}: {
  ch: TeamChannel;
  active: boolean;
  onClick: () => void;
  onDragStart?: () => void;
  onDropBefore?: () => void;
  onDragEnd?: () => void;
  dragging?: boolean;
  onDelete?: () => void;
}) {
  const Icon = ch.is_private || ch.kind === "dm" ? Lock : Hash;
  const unread = ch.unread ?? 0;
  const [over, setOver] = useState(false);
  return (
    <div className="group/row relative flex items-center">
      <button
        draggable={!!onDragStart}
        onDragStart={(e) => {
          e.dataTransfer.effectAllowed = "move";
          onDragStart?.();
        }}
        onDragOver={(e) => {
          if (onDropBefore) {
            e.preventDefault();
            e.stopPropagation();
            setOver(true);
          }
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          e.stopPropagation();
          setOver(false);
          onDropBefore?.();
        }}
        onDragEnd={() => {
          setOver(false);
          onDragEnd?.();
        }}
        onClick={onClick}
        data-testid={`team-channel-${ch.name}`}
        className={cn(
          "relative flex min-h-11 w-full items-center gap-2 rounded-lg px-2.5 py-2 pr-8 text-sm text-foreground hover:bg-muted",
          active && "bg-panel-2 font-medium ring-1 ring-inset ring-rule-strong",
          unread > 0 && !active && "font-semibold",
          over && "border-t-2 border-primary",
          dragging && "opacity-40",
        )}
      >
        {active && (
          <span
            aria-hidden
            className="absolute bottom-1.5 left-0 top-1.5 w-0.5 rounded bg-primary"
          />
        )}
        <Icon className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
        <span className="flex-1 truncate text-left">
          {ch.display_name || ch.name}
        </span>
        {unread > 0 && (
          <span className="rounded-full bg-primary px-1.5 text-xs font-semibold text-primary-foreground">
            {unread}
          </span>
        )}
      </button>
      {onDelete && (
        <button
          type="button"
          aria-label={`Delete ${ch.display_name || ch.name}`}
          data-testid={`team-channel-delete-${ch.name}`}
          onClick={(e) => {
            e.stopPropagation();
            onDelete();
          }}
          className="absolute right-1.5 top-1/2 flex size-11 -translate-y-1/2 items-center justify-center rounded-lg text-muted-foreground opacity-0 hover:text-destructive group-hover/row:opacity-100 group-focus-within/row:opacity-100 focus-visible:opacity-100"
        >
          <Trash2 className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
  );
}
export function DmRow({
  dm,
  active,
  onClick,
}: {
  dm: TeamDm;
  active: boolean;
  onClick: () => void;
}) {
  const name = dm.display_name || "Direct message";
  const unread = dm.unread ?? 0;
  return (
    <button
      onClick={onClick}
      data-testid={`team-dm-${dm.id}`}
      className={cn(
        "relative flex min-h-11 w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-foreground hover:bg-muted",
        active && "bg-panel-2 font-medium ring-1 ring-inset ring-rule-strong",
        unread > 0 && !active && "font-semibold",
      )}
    >
      {active && (
        <span
          aria-hidden
          className="absolute bottom-1.5 left-0 top-1.5 w-0.5 rounded bg-primary"
        />
      )}
      <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-500 text-xs font-semibold text-white">
        {initials(name)}
      </span>
      <span className="flex-1 truncate text-left">{name}</span>
      {unread > 0 && (
        <span className="rounded-full bg-primary px-1.5 text-xs font-semibold text-primary-foreground">
          {unread}
        </span>
      )}
    </button>
  );
}
export function DirectoryPicker({
  mode,
  members,
  onPick,
  onClose,
}: {
  mode: "dm" | "invite";
  members: DirectoryEntry[];
  onPick: (m: DirectoryEntry) => void;
  onClose: () => void;
}) {
  const [q, setQ] = useState("");
  const list = members
    .filter((m) => !m.is_self)
    .filter((m) => (mode === "dm" ? !m.is_bot : true))
    .filter((m) => m.name.toLowerCase().includes(q.toLowerCase()));
  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 p-4 pt-[10dvh]"
      onClick={onClose}
      data-testid="team-overlay-backdrop"
    >
      <div
        className="max-h-[calc(100dvh-10dvh-2rem)] w-full max-w-md overflow-y-auto rounded-xl border border-border bg-card shadow-lg"
        onClick={(e) => e.stopPropagation()}
        data-testid="team-directory-picker"
        role="dialog"
        aria-modal="true"
      >
        <div className="flex items-center justify-between gap-2 px-5 py-4">
          <div className="min-w-0">
            <h3 className="truncate text-base font-semibold text-foreground">
              {mode === "dm" ? "Start a direct message" : "Members"}
            </h3>
            <p className="mt-0.5 text-sm text-muted-foreground">
              {mode === "dm"
                ? "Choose a teammate to open a direct conversation."
                : "People and bots in your team."}
            </p>
          </div>
          <button
            onClick={onClose}
            data-testid="team-overlay-close"
            aria-label="Close"
            className="flex size-9 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="border-y border-border px-5 py-3">
          <input
            autoFocus
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search people…"
            aria-label="Search people"
            className="h-11 w-full rounded-xl border border-border bg-card px-3 text-sm text-foreground outline-none placeholder:text-muted-foreground focus-visible:border-ring"
          />
        </div>
        <div className="max-h-72 overflow-y-auto py-2">
          {list.length === 0 && (
            <div className="px-5 py-6 text-center text-sm text-muted-foreground">
              No people found.
            </div>
          )}
          {list.map((m) => (
            <button
              key={m.principal}
              onClick={() => onPick(m)}
              data-testid={`team-directory-person`}
              className="flex min-h-11 w-full items-center gap-2.5 px-5 py-2 text-left text-sm text-foreground hover:bg-muted"
            >
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-slate-500 text-xs font-semibold text-white">
                {m.is_bot ? <Bot className="h-3 w-3" /> : initials(m.name)}
              </span>
              <span className="flex-1 truncate text-left">{m.name}</span>
              {m.is_bot && (
                <span className="rounded border border-rule-strong bg-panel-3 px-1 text-xs font-semibold uppercase text-muted-foreground">
                  bot
                </span>
              )}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
