"use client";

import * as React from "react";
import {
  Send,
  Mail,
  MessageSquare,
  Paperclip,
  X,
  Smile,
  Link2,
  Image as ImageIcon,
  Braces,
  Trash2,
  Tag,
  MessageSquareText,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { useConversationTransport } from "@/lib/conversations-state";
import type { Snippet } from "@/lib/snippets";
import { Button } from "@/components/ui/button";
import { SegmentedControl } from "@/components/ui/segmented-control";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import {
  Bubble,
  CallCard,

  SystemEvent,
  WebChatBubble,
  dateChip,
  type ThreadMessage,
} from "@/components/conversations/thread-messages";
import {
  EMOJIS,
  MERGE_FIELDS,
  MMS_ACCEPT,
  SnippetMenuButton,
  TOOLBAR_BTN,
  type MediaUploadResult,
  type StagedAttachment,
} from "@/components/conversations/thread-composer";

export type { ThreadMessage };

export type ComposerChannel = "sms" | "email";
export interface SendOptions {
  channel: ComposerChannel;
  subject?: string;

  mediaUrls?: string[];

  cc?: string[];
  bcc?: string[];

  fromAccount?: string;
}

export function ConversationThread({
  messages: messagesProp,
  loading,
  emptyLabel = "No messages yet",
  sending,
  onSend,
  composerDisabled,
  composerPlaceholder,
  channel,
  onChannelChange,
  subject,
  onSubjectChange,
  recipientName,
  recipientEmail,
  onSendSuggestion,
  onDismissSuggestion,
  snippets,
  reviewedDraft,
  onReviewedDraftConsumed,
}: {
  messages: ThreadMessage[] | null | undefined;
  loading: boolean;
  emptyLabel?: string;
  sending: boolean;
  onSend: (body: string, opts?: SendOptions) => void | Promise<void>;
  composerDisabled?: boolean;
  composerPlaceholder?: string;

  channel?: ComposerChannel;
  onChannelChange?: (c: ComposerChannel) => void;
  subject?: string;
  onSubjectChange?: (s: string) => void;

  recipientName?: string;
  recipientEmail?: string;

  onSendSuggestion?: (activityId: string, body?: string) => void;
  onDismissSuggestion?: (activityId: string) => void;

  snippets?: Snippet[];

  reviewedDraft?: { body: string; nonce: number } | null;
  onReviewedDraftConsumed?: () => void;
}) {
  const { request: apiFetch, upload: apiUpload, lifetime } = useConversationTransport();
  const messages = messagesProp ?? [];
  const bottomRef = React.useRef<HTMLDivElement | null>(null);
  const historyRef = React.useRef<HTMLDivElement | null>(null);
  const historySnapshot = React.useRef<{first?: string; last?: string; anchor?: string; offset: number}>({offset:0});
  const captureHistoryAnchor = () => {
    const el = historyRef.current;
    if (!el) return;
    const top = el.getBoundingClientRect().top;
    const row = [...el.querySelectorAll<HTMLElement>("[data-history-row]")].find(node => !node.dataset.historyRow?.startsWith("chip-") && node.getBoundingClientRect().bottom > top);
    historySnapshot.current.anchor = row?.dataset.historyRow;
    historySnapshot.current.offset = row ? row.getBoundingClientRect().top - top : 0;
  };
  const fileInputRef = React.useRef<HTMLInputElement | null>(null);
  const emailFileRef = React.useRef<HTMLInputElement | null>(null);
  const composerRef = React.useRef<HTMLTextAreaElement | null>(null);
  const [value, setValue] = React.useState("");
  const [attachment, setAttachment] = React.useState<StagedAttachment | null>(null);
  const [uploading, setUploading] = React.useState(false);
  const lastDraftNonce = React.useRef(0);

  React.useEffect(() => {
    if (!reviewedDraft?.nonce || reviewedDraft.nonce === lastDraftNonce.current) return;
    if (uploading || sending) return;
    lastDraftNonce.current = reviewedDraft.nonce;
    const dirty = value.trim() !== "" || attachment !== null;
    const switchChannel = channel !== undefined && channel !== "sms";
    if (dirty || switchChannel) {
      const ok = window.confirm(
        "Replace the message you started with this saved draft? Nothing will be sent."
      );
      if (!ok) {
        onReviewedDraftConsumed?.();
        return;
      }
    }
    if (switchChannel) onChannelChange?.("sms");
    setValue(reviewedDraft.body);
    setAttachment(null);
    onReviewedDraftConsumed?.();

  }, [reviewedDraft?.nonce, uploading, sending]);
  const MAX = 1600;

  const [cc, setCc] = React.useState("");
  const [bcc, setBcc] = React.useState("");
  const [showCc, setShowCc] = React.useState(false);
  const [showBcc, setShowBcc] = React.useState(false);
  const [emojiOpen, setEmojiOpen] = React.useState(false);
  const [mergeOpen, setMergeOpen] = React.useState(false);

  const [accounts, setAccounts] = React.useState<{ id: string; email: string; from_name?: string }[]>([]);
  const [fromAccount, setFromAccount] = React.useState<string>("");

  const fromName = accounts.find(a => a.email === fromAccount)?.from_name;
  const [accountsError, setAccountsError] = React.useState(false);
  const [accountsRetry, setAccountsRetry] = React.useState(0);

  const emailCapable = channel !== undefined && onChannelChange !== undefined;
  React.useEffect(() => {
    if (!emailCapable) return;
    let cancelled = false;
    (async () => {
      try {
        const rows = await apiFetch<{ id: string; email: string; from_name?: string }[]>(
          "/api/v1/email/accounts"
        );
        if (cancelled || !Array.isArray(rows)) return;
        setAccounts(rows);
        setFromAccount((cur) => cur || rows[0]?.email || "");

        setAccountsError(false);
      } catch {
        if (!cancelled) setAccountsError(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [emailCapable, accountsRetry, apiFetch]);

  const parseAddrs = (s: string) =>
    s.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);

  const recipientInitials = React.useMemo(() => {
    const base = (recipientName || recipientEmail || "").trim();
    if (!base) return "?";
    const parts = base.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return base.slice(0, 2).toUpperCase();
  }, [recipientName, recipientEmail]);

  const insertAtCursor = React.useCallback(
    (text: string) => {
      const el = composerRef.current;
      if (!el) {
        setValue((v) => v + text);
        return;
      }
      const start = el.selectionStart ?? value.length;
      const end = el.selectionEnd ?? value.length;
      const next = value.slice(0, start) + text + value.slice(end);
      setValue(next);
      requestAnimationFrame(() => {
        el.focus();
        const pos = Math.min(start + text.length, next.length);
        el.setSelectionRange(pos, pos);
      });
    },
    [value]
  );

  const insertLink = () => {
    const url = window.prompt("Link URL (https://…)");
    if (url && url.trim()) insertAtCursor(url.trim());
  };

  const onPickEmailImage = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (emailFileRef.current) emailFileRef.current.value = "";
    if (!file || !lifetime.lock("upload")) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await apiUpload<MediaUploadResult>(
        "/api/v1/conversations/media",
        form
      );
      setValue(v => `${v}\n${res.url}\n`);
    } catch {

      if (lifetime.current()) window.alert("Couldn't upload that image. Check the file type/size and retry.");
    } finally {
      lifetime.unlock("upload");
      if (lifetime.current()) setUploading(false);
    }
  };

  const discardDraft = () => {
    setValue("");
    setCc("");
    setBcc("");
    setShowCc(false);
    setShowBcc(false);
    setEmojiOpen(false);
    setMergeOpen(false);
    onSubjectChange?.("");
  };

  const hasSnippets = !!snippets && snippets.length > 0;

  const changeChannel = (c: ComposerChannel) => {
    if (c === channel || sending || uploading || composerDisabled) return;
    const dirty =
      value.trim() !== "" ||
      attachment !== null ||
      (channel === "email" && ((subject ?? "").trim() !== "" || cc.trim() !== "" || bcc.trim() !== ""));
    if (dirty) {
      const ok = window.confirm("Switch channel and discard the message you started?");
      if (!ok) return;
      discardDraft();
      setAttachment(null);
    }
    onChannelChange?.(c);
  };
  const channelSelector = (
    <SegmentedControl<ComposerChannel>
      size="sm"
      aria-label="Message channel"
      value={channel}
      onValueChange={changeChannel}
      options={[
        {
          value: "sms",
          label: "SMS",
          icon: <MessageSquare className="size-3.5" />,
        },
        {
          value: "email",
          label: "Email",
          icon: <Mail className="size-3.5" />,
        },
      ]}
    />
  );

  const showChannelSelector = channel !== undefined && onChannelChange !== undefined;
  const isEmail = channel === "email";

  const canAttach = !isEmail;

  React.useLayoutEffect(() => {
    const el = historyRef.current;
    if (!el) return;
    const prev = { ...historySnapshot.current };
    const first = messages[0]?.id, last = messages.at(-1)?.id;
    const prepended = prev.first && first !== prev.first && messages.some(m => m.id === prev.first);
    if (prepended && prev.anchor) {
      const anchor = [...el.querySelectorAll<HTMLElement>("[data-history-row]")].find(node => node.dataset.historyRow === prev.anchor);
      if (anchor) {
        el.scrollTop += anchor.getBoundingClientRect().top - el.getBoundingClientRect().top - prev.offset;
      }
    } else if (last !== prev.last) el.scrollTop = el.scrollHeight;
    historySnapshot.current.first = first; historySnapshot.current.last = last;
    captureHistoryAnchor();
  }, [messages, loading]);

  const autoGrowComposer = React.useCallback(() => {
    const el = composerRef.current;
    if (!el) return;
    el.style.height = "auto";
    const cap = isEmail ? 240 : 128;
    el.style.height = `${Math.min(el.scrollHeight, cap)}px`;
  }, [isEmail]);
  React.useEffect(() => {
    autoGrowComposer();
  }, [value, isEmail, autoGrowComposer]);

  React.useEffect(() => {
    if (isEmail && attachment) setAttachment(null);
  }, [isEmail, attachment]);

  const handleReplyEmail = React.useCallback(
    (subj?: string) => {
      if (sending || uploading || composerDisabled) return;
      if (channel !== "email" && (value.trim() || attachment)) {
        if (!window.confirm("Switch channel and discard the message you started?")) return;
        setValue(""); setAttachment(null);
      }
      onChannelChange?.("email");
      const base = (subj || "").trim();
      if (base) onSubjectChange?.(/^re:/i.test(base) ? base : `Re: ${base}`);

      setTimeout(() => composerRef.current?.focus(), 60);
    },
    [onChannelChange, onSubjectChange, sending, uploading, composerDisabled, channel, value, attachment]
  );
  const canReplyEmail = onChannelChange !== undefined;

  const onPickFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];

    if (fileInputRef.current) fileInputRef.current.value = "";
    if (!file || !lifetime.lock("upload")) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await apiUpload<MediaUploadResult>(
        "/api/v1/conversations/media",
        form
      );
      setAttachment({ ...res, name: file.name });
    } catch {

      if (lifetime.current()) window.alert("Couldn't upload that attachment. Existing attachment kept. Check the file type/size and retry.");
    } finally {
      lifetime.unlock("upload");
      if (lifetime.current()) setUploading(false);
    }
  };

  const submit = async () => {
    const trimmed = value.trim();

    if ((!trimmed && !attachment) || trimmed.length > MAX || (isEmail && accountsError) || sending || composerDisabled || uploading || !lifetime.lock("send")) return;
    const mediaUrls = attachment ? [attachment.url] : undefined;
    try {
      await onSend(
        trimmed,
        showChannelSelector
          ? {
              channel: channel as ComposerChannel,
              subject: isEmail ? subject : undefined,
              mediaUrls: isEmail ? undefined : mediaUrls,
              cc: isEmail ? parseAddrs(cc) : undefined,
              bcc: isEmail ? parseAddrs(bcc) : undefined,
              fromAccount: isEmail ? fromAccount || undefined : undefined,

            }
          : { channel: "sms", mediaUrls }
      );
    } catch {

      return;
    } finally {
      lifetime.unlock("send");
    }
    if (!lifetime.current()) return;
    setValue("");
    setAttachment(null);
    setCc("");
    setBcc("");
    setShowCc(false);
    setShowBcc(false);
    setEmojiOpen(false);
    setMergeOpen(false);
  };

  const rows: React.ReactNode[] = [];
  let lastChip = "";
  for (const m of messages) {
    const chip = dateChip(m.created_at);
    if (chip && chip !== lastChip) {
      rows.push(
        <div key={`chip-${m.id}`} className="flex justify-center px-2 py-2">
          <span className="rounded-full border border-border bg-muted px-3 py-0.5 text-xs font-medium text-muted-foreground">
            {chip}
          </span>
        </div>
      );
      lastChip = chip;
    }
    if (m.is_suggestion) return null; else if (m.kind === "sms" || m.kind === "email") {
      rows.push(
        <Bubble
          key={m.id}
          m={m}
          onReply={canReplyEmail ? handleReplyEmail : undefined}
        />
      );
    } else if (m.kind === "webchat") {
      rows.push(<WebChatBubble key={m.id} m={m} />);
    } else if (m.kind === "call") {
      rows.push(<CallCard key={m.id} m={m} />);
    } else {
      rows.push(<SystemEvent key={m.id} m={m} />);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div ref={historyRef} onScroll={captureHistoryAnchor} className="min-h-0 flex-1 space-y-3 overflow-y-auto bg-card px-3 py-4 sm:px-4" style={{overflowAnchor:"none"}} data-testid="conversation-history">
        {loading ? (
          <div className="space-y-4" role="status" aria-label="Loading conversation history">
            <span className="sr-only">Loading conversation history…</span>
            {[...Array(5)].map((_, i) => (
              <div key={i} className={cn("flex", i % 2 ? "justify-end" : "justify-start")}>
                <div className="h-12 w-48 animate-pulse rounded-2xl bg-muted" />
              </div>
            ))}
          </div>
        ) : messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 px-6 py-10 text-center text-muted-foreground">
            <span className="flex size-10 items-center justify-center rounded-full bg-muted">
              <MessageSquareText className="size-5" aria-hidden />
            </span>
            <p className="text-sm font-medium text-foreground">{emptyLabel}</p>
            <p className="max-w-xs text-xs leading-relaxed">New texts, emails, calls and notes with this contact will appear here.</p>
          </div>
        ) : (
          <>
            {rows.map((row, index) => <div key={(row as React.ReactElement).key ?? index} data-history-row={String((row as React.ReactElement).key ?? index)}>{row}</div>)}
            <div ref={bottomRef} />
          </>
        )}
      </div>

      <div className="shrink-0 space-y-2 border-t border-border bg-card px-3 py-3 sm:px-4">
        {value.length > MAX && <p role="alert" className="text-xs text-destructive">Message is {value.length} characters. Shorten to {MAX} before sending. No text was truncated.</p>}

        {isEmail ? (

          <div className="rounded-xl border border-input bg-card focus-within:border-ring">
            {showChannelSelector && (
              <div className="flex w-full min-w-0 items-center border-b border-border/60 px-3 py-2">
                {channelSelector}
              </div>
            )}
            {accountsError && <p role="alert" className="flex flex-wrap items-center gap-2 p-2.5 text-xs text-destructive">Sender identities unavailable. Email send disabled. <button type="button" className="font-medium underline underline-offset-2 hover:no-underline" onClick={() => setAccountsRetry(n => n + 1)}>Retry mailboxes</button></p>}

            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-3 py-2 text-sm">
              <span className="shrink-0 text-muted-foreground">From</span>
              {accounts.length > 1 ? (
                <Select value={fromAccount} onValueChange={setFromAccount} disabled={composerDisabled || sending}>
                  <SelectTrigger aria-label="From mailbox" className="h-11 w-auto max-w-[240px] px-1.5 py-0.5 text-[0.8rem]">
                    <SelectValue placeholder="Choose a mailbox" />
                  </SelectTrigger>
                  <SelectContent>
                    {accounts.map((a) => (
                      <SelectItem key={a.id} value={a.email}>
                        {a.email}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              ) : (
                <span className="truncate text-foreground">
                  {fromAccount || accounts[0]?.email || "default mailbox"}
                </span>
              )}
              <span className="ml-auto shrink-0 text-muted-foreground">From Name:</span>
              <span className="text-xs text-muted-foreground">{fromName || "Organization mailbox identity"}</span>
            </div>

            <div className="flex items-center gap-2 border-b border-border/60 px-3 py-2 text-sm">
              <span className="shrink-0 text-muted-foreground">To</span>
              {recipientEmail ? (
                <span className="inline-flex min-w-0 items-center gap-1.5 rounded-md border border-border bg-muted/40 px-2 py-0.5">
                  <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-amber-200 text-[0.55rem] font-semibold text-amber-800">
                    {recipientInitials}
                  </span>
                  <span className="truncate text-foreground">
                    {recipientEmail}
                  </span>
                </span>
              ) : recipientName ? (
                <span className="min-w-0 truncate text-xs text-amber-700" data-testid="composer-no-email">
                  No email address on file for {recipientName}
                </span>
              ) : (
                <span className="text-muted-foreground">Recipient</span>
              )}
              <div className="ml-auto flex min-h-11 shrink-0 items-center gap-2.5 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setShowCc((v) => !v)}
                  className={cn(
                    "transition-colors hover:text-foreground",
                    showCc ? "text-foreground" : "text-muted-foreground"
                  )}
                >
                  CC
                </button>
                <button
                  type="button"
                  onClick={() => setShowBcc((v) => !v)}
                  className={cn(
                    "transition-colors hover:text-foreground",
                    showBcc ? "text-foreground" : "text-muted-foreground"
                  )}
                >
                  BCC
                </button>

              </div>
            </div>

            {showCc && (
              <div className="flex items-center gap-2 border-b border-border/60 px-3 py-1.5 text-sm">
                <label htmlFor="composer-cc" className="w-7 shrink-0 text-muted-foreground">Cc</label>
                <input
                  id="composer-cc"
                  value={cc}
                  onChange={(e) => setCc(e.target.value)}
                  placeholder="cc@example.com, …"
                  disabled={composerDisabled || sending}
                  className="min-w-0 flex-1 bg-transparent text-foreground outline-none placeholder:text-muted-foreground"
                />
              </div>
            )}
            {showBcc && (
              <div className="flex items-center gap-2 border-b border-border/60 px-3 py-1.5 text-sm">
                <label htmlFor="composer-bcc" className="w-7 shrink-0 text-muted-foreground">Bcc</label>
                <input
                  id="composer-bcc"
                  value={bcc}
                  onChange={(e) => setBcc(e.target.value)}
                  placeholder="bcc@example.com, …"
                  disabled={composerDisabled || sending}
                  className="min-w-0 flex-1 bg-transparent text-foreground outline-none placeholder:text-muted-foreground"
                />
              </div>
            )}

            <div className="flex items-center gap-2 border-b border-border/60 px-3 py-2 text-sm">
              <label htmlFor="composer-subject" className="shrink-0 text-muted-foreground">Subject:</label>
              <input
                id="composer-subject"
                value={subject ?? ""}
                onChange={(e) => onSubjectChange?.(e.target.value)}
                placeholder="Subject"
                disabled={composerDisabled || sending}
                className="min-w-0 flex-1 bg-transparent font-medium text-foreground outline-none placeholder:font-normal placeholder:text-muted-foreground"
              />
            </div>

            <textarea
              ref={composerRef}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder={composerPlaceholder ?? "Type a message"}
              disabled={composerDisabled || sending}
              rows={4}
              aria-label="Message"
              className="block max-h-60 min-h-[96px] w-full resize-none bg-transparent px-3 py-2.5 text-sm text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-50"
            />

            <div className="flex flex-wrap items-center gap-x-0.5 gap-y-1.5 border-t border-border/60 px-2 py-1.5">

              <div className="relative">
                <button
                  type="button"
                  title="Insert emoji"
                  aria-label="Insert emoji"
                  onClick={() => {
                    setEmojiOpen((v) => !v);
                    setMergeOpen(false);
                  }}
                  className={TOOLBAR_BTN}
                >
                  <Smile className="size-4" />
                </button>
                {emojiOpen && (
                  <div className="absolute bottom-full left-0 z-20 mb-1 grid w-56 max-w-[calc(100vw-3rem)] grid-cols-8 gap-0.5 rounded-xl border border-border bg-card p-2 shadow-lg">
                    {EMOJIS.map((e) => (
                      <button
                        key={e}
                        type="button"
                        onClick={() => {
                          insertAtCursor(e);
                          setEmojiOpen(false);
                        }}
                        className="rounded p-1 text-lg hover:bg-muted"
                      >
                        {e}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <button
                type="button"
                title="Insert link"
                aria-label="Insert link"
                onClick={insertLink}
                className={TOOLBAR_BTN}
              >
                <Link2 className="size-4" />
              </button>

              <button
                type="button"
                title="Insert image"
                aria-label="Insert image"
                onClick={() => emailFileRef.current?.click()}
                disabled={composerDisabled || sending || uploading}
                className={TOOLBAR_BTN}
              >
                <ImageIcon className="size-4" />
              </button>

              <div className="relative">
                <button
                  type="button"
                  title="Insert merge field"
                  aria-label="Insert merge field"
                  onClick={() => {
                    setMergeOpen((v) => !v);
                    setEmojiOpen(false);
                  }}
                  className={TOOLBAR_BTN}
                >
                  <Braces className="size-4" />
                </button>
                {mergeOpen && (
                  <div className="absolute bottom-full left-0 z-20 mb-1 w-44 max-w-[calc(100vw-3rem)] rounded-xl border border-border bg-card p-1 shadow-lg">
                    {MERGE_FIELDS.map((f) => (
                      <button
                        key={f.placeholder}
                        type="button"
                        onClick={() => {
                          insertAtCursor(f.placeholder);
                          setMergeOpen(false);
                        }}
                        className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
                      >
                        <Tag className="size-3 shrink-0 text-muted-foreground" />
                        {f.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {hasSnippets && (
                <SnippetMenuButton
                  snippets={snippets!}
                  onInsert={insertAtCursor}
                  disabled={composerDisabled || sending}
                  iconOnly
                />
              )}

              <div className="ml-auto flex items-center gap-1.5">
                <button
                  type="button"
                  title="Discard draft"
                  aria-label="Discard draft"
                  onClick={discardDraft}
                  disabled={sending}
                  className={TOOLBAR_BTN}
                >
                  <Trash2 className="size-4" />
                </button>
                <button
                  type="button"
                  onClick={submit}
                  disabled={
                    composerDisabled ||
                    sending ||
                    uploading ||
                    accountsError || value.length > MAX || value.trim().length === 0
                  }
                  className="inline-flex min-h-11 items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Send className="size-3.5" />
                  {sending ? "Sending" : uploading ? "Uploading" : "Send"}

                </button>
              </div>
            </div>

            <input
              ref={emailFileRef}
              type="file"
              accept="image/png,image/jpeg,image/gif"
              onChange={onPickEmailImage}
              className="hidden"
            />
          </div>
        ) : (
          <>

            {canAttach && attachment && (
              <div className="flex max-w-full items-start gap-2 rounded-xl border border-border bg-muted/40 p-2.5">
                {attachment.is_video ? (
                  <video
                    src={attachment.url}
                    className="size-12 shrink-0 rounded object-cover"
                  />
                ) : (

                  <img
                    src={attachment.url}
                    alt={attachment.name}
                    className="size-12 shrink-0 rounded object-cover"
                  />
                )}
                <div className="min-w-0 flex-1 text-xs">
                  <p className="truncate font-medium text-foreground">{attachment.name}</p>
                  <p className="text-muted-foreground">
                    {(attachment.size / 1024).toFixed(0)} KB
                  </p>
                  {attachment.warning && (
                    <p className="mt-0.5 text-xs text-amber-600">
                      {attachment.warning}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => setAttachment(null)}
                  disabled={sending}
                  aria-label="Remove attachment"
                  className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-50"
                >
                  <X className="size-4" />
                </button>
              </div>
            )}

            {canAttach && (
              <input
                ref={fileInputRef}
                type="file"
                accept={MMS_ACCEPT}
                onChange={onPickFile}
                className="hidden"
              />
            )}
            <div className="rounded-xl border border-input bg-card p-3 focus-within:border-ring sm:p-3.5">
              {showChannelSelector ? (
                <div className="flex w-full min-w-0 items-center justify-between gap-2 px-1 pb-1">
                  {channelSelector}
                  {(recipientName || recipientEmail) && (
                    <span className="min-w-0 truncate text-xs text-muted-foreground">
                      To <span className="font-medium text-foreground">{recipientName || recipientEmail}</span>
                    </span>
                  )}
                </div>
              ) : (recipientName || recipientEmail) ? (
                <div className="flex w-full min-w-0 items-center gap-2 px-1 pb-1 text-xs">
                  <span className="inline-flex shrink-0 items-center gap-1.5 font-semibold text-foreground">
                    <MessageSquare className="size-3.5 text-muted-foreground" aria-hidden />
                    SMS
                  </span>
                  {recipientName && (
                    <span className="ml-auto min-w-0 truncate text-muted-foreground">
                      To <span className="font-medium text-foreground">{recipientName}</span>
                    </span>
                  )}
                </div>
              ) : null}
              <textarea
                ref={composerRef}
                value={value}
                onChange={(e) => setValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    submit();
                  }
                }}
                placeholder={composerPlaceholder ?? "Type a message…"}
                disabled={composerDisabled || sending}
                rows={4}
                aria-label="Message"
                className="max-h-32 min-h-[88px] w-full basis-full resize-none bg-transparent py-1 text-sm leading-relaxed outline-none placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50"
              />
              <div className="flex w-full basis-full items-center gap-1.5 pt-1">
              {canAttach && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label="Attach image or video"
                  title="Attach image or video"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={composerDisabled || sending || uploading}
                >
                  <Paperclip className="size-4" />
                </Button>
              )}
              {hasSnippets && (
                <SnippetMenuButton
                  snippets={snippets!}
                  onInsert={insertAtCursor}
                  disabled={composerDisabled || sending}
                />
              )}
              {value.length > 0 && (
                <span className="ml-1 text-xs tabular-nums text-muted-foreground" aria-live="polite">
                  {value.length}/{MAX}
                </span>
              )}
              <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">Sends immediately as SMS.</span>
              <Button
                type="button"
                className="ml-auto min-h-11 rounded-xl"
                onClick={submit}
                disabled={
                  composerDisabled ||
                  sending ||
                  uploading ||
                  value.length > MAX || (value.trim().length === 0 && !attachment)
                }
              >
                <Send className="size-4" />
                {sending ? "Sending" : uploading ? "Uploading" : "Send"}
              </Button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
