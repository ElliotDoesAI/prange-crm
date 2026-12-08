"use client";

import * as React from "react";
import { MessageSquareText } from "lucide-react";

import type { Snippet } from "@/lib/snippets";

export interface MediaUploadResult {
  url: string;
  content_type: string;
  size: number;
  is_video: boolean;
  warning?: string | null;
}

export interface StagedAttachment extends MediaUploadResult {
  name: string;
}

export const MMS_ACCEPT = "image/png,image/jpeg,image/gif,video/mp4,video/3gpp";

export const TOOLBAR_BTN =
  "rounded p-1.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40";
export const EMOJIS = [
  "😀", "😁", "😂", "🙂", "😉", "😊", "😍", "👍", "🙏", "🎉",
  "🔥", "✅", "💯", "📞", "📅", "💪", "👋", "🤝", "✨", "❤️",
];

export const MERGE_FIELDS: { label: string; placeholder: string }[] = [
  { label: "First name", placeholder: "{{contact.first_name}}" },
  { label: "Last name", placeholder: "{{contact.last_name}}" },
  { label: "Full name", placeholder: "{{contact.name}}" },
  { label: "Email", placeholder: "{{contact.email}}" },
  { label: "Phone", placeholder: "{{contact.phone}}" },
  { label: "Company", placeholder: "{{contact.company}}" },
];

export function SnippetMenuButton({
  snippets,
  onInsert,
  disabled,
  iconOnly,
}: {
  snippets: Snippet[];
  onInsert: (body: string) => void;
  disabled?: boolean;
  iconOnly?: boolean;
}) {
  const [open, setOpen] = React.useState(false);
  if (snippets.length === 0) return null;
  return (
    <div className="relative">
      <button
        type="button"
        title="Insert saved reply"
        aria-label="Insert saved reply"
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        className={
          iconOnly
            ? TOOLBAR_BTN
            : "flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:cursor-not-allowed disabled:opacity-50"
        }
      >
        <MessageSquareText className="size-4" />
      </button>
      {open && (
        <>

          <button
            type="button"
            aria-hidden
            tabIndex={-1}
            className="fixed inset-0 z-10 cursor-default"
            onClick={() => setOpen(false)}
          />
          <div className="absolute bottom-full left-0 z-20 mb-1.5 max-h-72 w-64 max-w-[calc(100vw-3rem)] overflow-y-auto rounded-xl border border-border bg-card p-1.5 shadow-lg">
            <p className="px-2 pb-1 pt-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Saved replies
            </p>
            {snippets.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => {
                  onInsert(s.body);
                  setOpen(false);
                }}
                className="flex w-full min-h-[44px] flex-col justify-center gap-0.5 rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-muted sm:min-h-0 sm:py-1.5"
              >
                <span className="truncate text-[0.8rem] font-medium text-foreground">
                  {s.title}
                </span>
                <span className="line-clamp-2 text-xs font-normal text-muted-foreground">
                  {s.body}
                </span>
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
