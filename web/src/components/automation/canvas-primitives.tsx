"use client";

import * as React from "react";
import {
  AlarmClock,
  Ban,
  Bell,
  GitBranch,
  Globe,
  Mail,
  MessageSquare,
  MoveRight,
  Plus,
  Split,
  Tag,
  Timer,
  Webhook,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";

export const CANVAS_ACTION_ICONS: Record<string, LucideIcon> = {
  add_tag: Tag,
  send_sms: MessageSquare,
  send_email: Mail,
  move_stage: MoveRight,
  notify: Bell,
  webhook: Webhook,
  http_request: Globe,
  schedule: AlarmClock,
  cancel_scheduled: Ban,
  if_else: Split,
  wait: Timer,
  goto: GitBranch,
};

export const CANVAS_ACTION_TINT = "bg-panel-3 text-muted-foreground";

export function InsertPlus({
  onClick,
  label = "Add step",
  className,
  style,
}: {
  onClick?: () => void;
  label?: string;
  className?: string;
  style?: React.CSSProperties;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      style={style}
      className={cn(
        "flex size-6 items-center justify-center rounded-full border border-border bg-card text-muted-foreground transition-colors",
        className
      )}
    >
      <Plus className="size-3.5" />
    </button>
  );
}

export function PaletteButton({
  icon: Icon,
  label,
  onClick,
  className,
}: {
  icon: LucideIcon;
  label: React.ReactNode;
  onClick?: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex items-center gap-2.5 rounded-lg border border-border bg-card px-3 py-2.5 text-left text-sm font-medium text-foreground transition-colors hover:border-primary hover:bg-muted/40",
        className
      )}
    >
      <span className="flex size-8 items-center justify-center rounded-md bg-muted text-muted-foreground">
        <Icon className="size-4" />
      </span>
      {label}
    </button>
  );
}
