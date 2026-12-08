"use client";
import { Bot, CornerDownRight } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import type { TeamMessage } from "@/lib/team";
import {
  ChatMarkdown,
  initials,
  shortName,
  timeLabel,
} from "@/components/team/chat-markdown";
import { AttachmentCard, FileAttachment } from "@/components/team/attachments";
export function MessageRow({
  m,
  grouped,
  onOpenThread,
  replyCount,
}: {
  m: TeamMessage;
  grouped?: boolean;
  onOpenThread?: () => void;
  replyCount?: number;
}) {
  const name = m.is_bot
    ? m.author_name || "Assistant"
    : shortName(m.author_name, m.author);
  return (
    <div className={cn("flex gap-3 px-4 py-1 sm:px-5", !grouped && "pt-2.5")}>
      {grouped ? (
        <div className="w-8 shrink-0 text-right text-xs leading-5 text-muted-foreground opacity-0 group-hover:opacity-100">
          {timeLabel(m.created_at).split(",").pop()?.trim()}
        </div>
      ) : (
        <div
          className={cn(
            "mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-md text-xs font-semibold text-white",
            m.is_bot ? "bg-violet-600" : "bg-slate-500",
          )}
        >
          {m.is_bot ? <Bot className="h-4 w-4" /> : initials(name)}
        </div>
      )}
      <div className="min-w-0 flex-1">
        {!grouped && (
          <div className="flex items-baseline gap-2">
            <span className="text-sm font-semibold">{name}</span>
            {m.is_bot && (
              <span className="rounded border border-rule-strong bg-panel-3 px-1 text-xs font-semibold uppercase text-muted-foreground">
                bot
              </span>
            )}
            {m.edited_at && (
              <span className="text-xs text-muted-foreground">(edited)</span>
            )}
          </div>
        )}
        {m.deleted_at ? (
          <div
            className="text-sm italic text-muted-foreground"
            data-testid="team-deleted-message"
          >
            Message deleted
          </div>
        ) : (
          <>
            <div className="mt-1 w-fit max-w-[72%] rounded-xl border border-rule-strong bg-panel-2 px-3 py-2.5 text-sm text-foreground">
              {m.body && <ChatMarkdown body={m.body} />}
              {m.attachments?.map((a, i) =>
                a.url && (a.type === "image" || a.type === "file") ? (
                  <FileAttachment key={i} a={a} />
                ) : (
                  <AttachmentCard key={i} a={a} />
                ),
              )}
            </div>
            <div className="mt-1 text-xs text-muted-foreground">
              {timeLabel(m.created_at)}
            </div>
          </>
        )}
        {onOpenThread && !m.deleted_at && (replyCount ?? 0) > 0 && (
          <button
            data-testid="team-open-thread"
            onClick={onOpenThread}
            className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
          >
            <CornerDownRight className="h-3 w-3" />
            {replyCount} {replyCount === 1 ? "reply" : "replies"}
          </button>
        )}
        {onOpenThread && !m.deleted_at && (replyCount ?? 0) === 0 && (
          <button
            onClick={onOpenThread}
            className="mt-1 text-xs text-muted-foreground opacity-0 transition hover:underline group-hover:opacity-100"
          >
            Reply in thread
          </button>
        )}
      </div>
    </div>
  );
}
