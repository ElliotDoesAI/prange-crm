"use client";

import * as React from "react";
import {
  MessageSquare,
  Mail,
  Phone,
  StickyNote,
  Tag,
  GitBranch,
  Calendar,
  Bot,
  UserPlus,
  CheckSquare,
  Pencil,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import type { Activity, ActivityKind } from "@/lib/types";

function timeLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

const KIND_ICON: Record<ActivityKind, LucideIcon> = {
  sms: MessageSquare,
  email: Mail,
  call: Phone,
  note: StickyNote,
  task: CheckSquare,
  tag_added: Tag,
  tag_removed: Tag,
  field_changed: Pencil,
  stage_changed: GitBranch,
  opportunity_created: GitBranch,
  appointment: Calendar,
  agent_action: Bot,
  lead_created: UserPlus,
};

function SystemRow({ activity }: { activity: Activity }) {
  const Icon = KIND_ICON[activity.kind] ?? Pencil;
  const meta = activity.meta ?? {};

  let text: React.ReactNode = activity.body;
  if (activity.kind === "tag_added") {
    text = (
      <>
        Tag <span className="font-medium text-foreground">{String(meta.tag ?? activity.body ?? "")}</span> added
      </>
    );
  } else if (activity.kind === "tag_removed") {
    text = (
      <>
        Tag <span className="font-medium text-foreground">{String(meta.tag ?? activity.body ?? "")}</span> removed
      </>
    );
  } else if (activity.kind === "stage_changed") {
    text = (
      <>
        Stage changed
        {meta.new_stage ?? meta.to ? (
          <>
            {" "}to <span className="font-medium text-foreground">{String(meta.new_stage ?? meta.to)}</span>
          </>
        ) : null}
      </>
    );
  } else if (activity.kind === "field_changed") {
    text = (
      <>
        Updated <span className="font-medium text-foreground">{String(meta.field_key ?? meta.field ?? activity.body ?? "field")}</span>
      </>
    );
  } else if (activity.kind === "opportunity_created") {
    text = <>Opportunity created{activity.body ? `: ${activity.body}` : ""}</>;
  } else if (activity.kind === "lead_created") {
    text = <>Lead created{activity.body ? ` from ${activity.body}` : ""}</>;
  }

  return (
    <div className="flex items-center gap-2 py-1.5 text-xs text-muted-foreground">
      <Icon className="size-3.5 shrink-0" />
      <span className="min-w-0 flex-1">{text}</span>
      <span className="shrink-0">{timeLabel(activity.created_at)}</span>
    </div>
  );
}

function MessageRow({ activity }: { activity: Activity }) {
  const isOutbound = activity.direction === "outbound";
  const Icon = activity.kind === "email" ? Mail : MessageSquare;
  return (
    <div className="py-2">
      <div className="mb-1 flex items-center gap-1.5 text-xs text-muted-foreground">
        <Icon className="size-3.5" />
        <span>{activity.kind === "email" ? "Email" : "SMS"}</span>
        <span>·</span>
        <span>{isOutbound ? "Outbound" : "Inbound"}</span>
        <span className="ml-auto">{timeLabel(activity.created_at)}</span>
      </div>
      <div className={cn("flex", isOutbound ? "justify-end" : "justify-start")}>
        <div
          className={cn(
            "max-w-[80%] rounded-2xl px-3 py-2 text-sm",
            isOutbound ? "bg-primary text-primary-foreground" : "bg-muted text-foreground"
          )}
        >
          <p className="whitespace-pre-wrap break-words">{activity.body}</p>
        </div>
      </div>
    </div>
  );
}

function NoteRow({ activity }: { activity: Activity }) {
  return (
    <div className="py-2">
      <div className="mb-1 flex items-center gap-1.5 text-xs text-muted-foreground">
        <StickyNote className="size-3.5" />
        <span>Note</span>
        {activity.actor && <span>· {activity.actor}</span>}
        <span className="ml-auto">{timeLabel(activity.created_at)}</span>
      </div>
      <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
        <p className="whitespace-pre-wrap break-words">{activity.body}</p>
      </div>
    </div>
  );
}

function CallRow({ activity }: { activity: Activity }) {
  const meta = activity.meta ?? {};
  const duration =
    typeof meta.duration_sec === "number"
      ? meta.duration_sec
      : typeof meta.duration === "number"
        ? meta.duration
        : undefined;
  const dir = activity.direction ?? (meta.direction as string | undefined);
  return (
    <div className="flex items-center gap-2 py-2 text-sm">
      <Phone className="size-4 shrink-0 text-muted-foreground" />
      <span className="text-foreground">
        {dir === "inbound" ? "Inbound call" : "Outbound call"}
        {duration !== undefined ? ` · ${duration}s` : ""}
      </span>
      {activity.body && <span className="truncate text-muted-foreground">{activity.body}</span>}
      <span className="ml-auto shrink-0 text-xs text-muted-foreground">
        {timeLabel(activity.created_at)}
      </span>
    </div>
  );
}

function AgentRow({ activity }: { activity: Activity }) {
  return (
    <div className="flex items-start gap-2 py-2 text-sm">
      <Bot className="mt-0.5 size-4 shrink-0 text-primary" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <Badge variant="secondary" className="gap-1">
            <Bot className="size-3" />
            {activity.actor ?? "Agent"}
          </Badge>
          <span className="text-xs text-muted-foreground">{timeLabel(activity.created_at)}</span>
        </div>
        {activity.body && (
          <p className="mt-1 whitespace-pre-wrap break-words text-foreground">{activity.body}</p>
        )}
      </div>
    </div>
  );
}

function ActivityRow({ activity }: { activity: Activity }) {
  switch (activity.kind) {
    case "sms":
    case "email":
      return <MessageRow activity={activity} />;
    case "note":
      return <NoteRow activity={activity} />;
    case "call":
      return <CallRow activity={activity} />;
    case "agent_action":
      return <AgentRow activity={activity} />;
    case "appointment":
      return (
        <div className="flex items-center gap-2 py-2 text-sm">
          <Calendar className="size-4 shrink-0 text-muted-foreground" />
          <span className="text-foreground">{activity.body ?? "Appointment"}</span>
          <span className="ml-auto shrink-0 text-xs text-muted-foreground">
            {timeLabel(activity.created_at)}
          </span>
        </div>
      );
    default:
      return <SystemRow activity={activity} />;
  }
}

export function ActivityTimeline({
  activities,
  loading,
  onLoadMore,
  hasMore,
  loadingMore,
}: {
  activities: Activity[];
  loading: boolean;
  onLoadMore?: () => void;
  hasMore?: boolean;
  loadingMore?: boolean;
}) {
  if (loading) {
    return (
      <div className="space-y-3">
        {[...Array(5)].map((_, i) => (
          <div key={i} className="h-12 animate-pulse rounded-lg bg-muted" />
        ))}
      </div>
    );
  }

  if (activities.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 py-12 text-center text-muted-foreground">
        <MessageSquare className="size-8" />
        <p className="text-sm">No activity yet.</p>
      </div>
    );
  }

  return (
    <div className="divide-y divide-border/50">
      {activities.map((a) => (
        <ActivityRow key={a.id} activity={a} />
      ))}
      {hasMore && onLoadMore && (
        <div className="pt-3 text-center">
          <button
            type="button"
            onClick={onLoadMore}
            disabled={loadingMore}
            className="text-sm font-medium text-primary hover:underline disabled:opacity-50"
          >
            {loadingMore ? "Loading…" : "Load more"}
          </button>
        </div>
      )}
    </div>
  );
}
