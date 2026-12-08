"use client";
import { useEffect, useRef, useState } from "react";
import {
  Bold,
  Bot,
  Code,
  Heading,
  Info,
  Italic,
  Link2,
  List,
  ListOrdered,
  Loader2,
  Paperclip,
  Quote,
  Send,
  Smile,
  Strikethrough,
  Type,
  X,
} from "lucide-react";
import { toast } from "@/components/ui/sonner";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { DirectoryEntry, TeamAttachment } from "@/lib/team";
import { initials } from "@/components/team/chat-markdown";
import { clearDraftIfSent } from "@/lib/team-state";
const EMOJIS = [
  "👍",
  "🙏",
  "🔥",
  "🎉",
  "✅",
  "❌",
  "👀",
  "😄",
  "😅",
  "😂",
  "🙌",
  "💯",
  "🚀",
  "⚠️",
  "📌",
  "💡",
  "❤️",
  "👏",
  "🤔",
  "😎",
  "🥳",
  "🤝",
  "📈",
  "💪",
];
function TBtn({
  icon: Icon,
  title,
  onClick,
  testid,
}: {
  icon: typeof Bold;
  title: string;
  onClick: () => void;
  testid?: string;
}) {
  return (
    <button
      type="button"
      title={title}
      data-testid={testid}
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
      className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
    >
      <Icon className="h-4 w-4" />
    </button>
  );
}
function mentionHandle(m: DirectoryEntry): string {
  const base =
    (m.name || "").trim().split(/\s+/)[0] ||
    (m.email || "").split("@")[0] ||
    "";
  return base.toLowerCase().replace(/[^a-z0-9]/g, "");
}
export function Composer({
  placeholder,
  onSend,
  channelId,
  uploadFile,
  members = [],
  onNeedDirectory,
  draftKey,
  onDraftChange,
}: {
  placeholder: string;
  onSend: (text: string, attachments: TeamAttachment[]) => Promise<void>;
  channelId?: string | null;
  uploadFile?: (file: File) => Promise<{
    attachment: TeamAttachment;
  }>;
  members?: DirectoryEntry[];
  onNeedDirectory?: () => void;
  draftKey?: string;
  onDraftChange?: (key: string, text: string) => void;
}) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);
  const [showFormat, setShowFormat] = useState(true);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [attachments, setAttachments] = useState<TeamAttachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [mentionQuery, setMentionQuery] = useState<string | null>(null);
  const [mentionIndex, setMentionIndex] = useState(0);
  const ref = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const mentionCandidates =
    mentionQuery === null
      ? []
      : members
          .filter((m) => !m.is_self)
          .filter((m) => {
            const q = mentionQuery.toLowerCase();
            return (
              !q ||
              m.name.toLowerCase().includes(q) ||
              mentionHandle(m).includes(q) ||
              (m.email || "").toLowerCase().includes(q)
            );
          })
          .slice(0, 6);
  const checkMention = (value: string, caret: number) => {
    const before = value.slice(0, caret);
    const m = before.match(/(?:^|\s)@([a-zA-Z0-9_.\-]*)$/);
    if (m) {
      setMentionQuery(m[1]);
      setMentionIndex(0);
      onNeedDirectory?.();
    } else {
      setMentionQuery(null);
    }
  };
  const insertMention = (member: DirectoryEntry) => {
    const ta = ref.current;
    if (!ta) return;
    const caret = ta.selectionStart;
    const before = text.slice(0, caret);
    const at = before.lastIndexOf("@");
    if (at < 0) return;
    const handle = mentionHandle(member) || "user";
    const nv = text.slice(0, at) + "@" + handle + " " + text.slice(caret);
    update(nv);
    setMentionQuery(null);
    const pos = at + handle.length + 2;
    requestAnimationFrame(() => {
      ta.focus();
      ta.setSelectionRange(pos, pos);
    });
  };
  useEffect(() => {
    if (!draftKey) return;
    try {
      setText(localStorage.getItem(draftKey) || "");
    } catch {
      setText("");
    }
  }, [draftKey]);
  const update = (v: string) => {
    setText(v);
    if (draftKey) {
      try {
        if (v.trim()) localStorage.setItem(draftKey, v);
        else localStorage.removeItem(draftKey);
      } catch {}
      onDraftChange?.(draftKey, v.trim());
    }
  };
  const restoreSel = (start: number, end: number) => {
    requestAnimationFrame(() => {
      const ta = ref.current;
      if (ta) {
        ta.focus();
        ta.setSelectionRange(start, end);
      }
    });
  };
  const wrap = (marker: string, placeholderText = "text") => {
    const ta = ref.current;
    if (!ta) return;
    const s = ta.selectionStart;
    const e = ta.selectionEnd;
    const sel = text.slice(s, e) || placeholderText;
    const nv = text.slice(0, s) + marker + sel + marker + text.slice(e);
    update(nv);
    restoreSel(s + marker.length, s + marker.length + sel.length);
  };
  const linePrefix = (prefix: (i: number) => string) => {
    const ta = ref.current;
    if (!ta) return;
    const s = ta.selectionStart;
    const e = ta.selectionEnd;
    const lineStart = text.lastIndexOf("\n", s - 1) + 1;
    const nlAfter = text.indexOf("\n", e);
    const lineEnd = nlAfter === -1 ? text.length : nlAfter;
    const block = text.slice(lineStart, lineEnd);
    const newBlock = block
      .split("\n")
      .map((ln, i) => prefix(i) + ln)
      .join("\n");
    const nv = text.slice(0, lineStart) + newBlock + text.slice(lineEnd);
    update(nv);
    restoreSel(lineStart, lineStart + newBlock.length);
  };
  const insertLink = () => {
    const ta = ref.current;
    if (!ta) return;
    const s = ta.selectionStart;
    const e = ta.selectionEnd;
    const sel = text.slice(s, e) || "text";
    const inserted = `[${sel}](url)`;
    const nv = text.slice(0, s) + inserted + text.slice(e);
    update(nv);
    const urlStart = s + inserted.indexOf("(") + 1;
    restoreSel(urlStart, urlStart + 3);
  };
  const insertAtCaret = (str: string) => {
    const ta = ref.current;
    if (!ta) {
      update(text + str);
      return;
    }
    const s = ta.selectionStart;
    const e = ta.selectionEnd;
    const nv = text.slice(0, s) + str + text.slice(e);
    update(nv);
    restoreSel(s + str.length, s + str.length);
  };
  const uploadFiles = async (files: File[]) => {
    if (files.length === 0 || !channelId || !uploadFile || sending) return;
    const snapshot = channelId;
    setUploading(true);
    try {
      for (const f of files) {
        try {
          const { attachment } = await uploadFile(f);
          if (!aliveRef.current || snapshot !== channelId) return;
          setAttachments((prev) => [...prev, attachment]);
        } catch (err) {
          if (!aliveRef.current || snapshot !== channelId) return;
          toast.error(
            err instanceof Error ? err.message : `Upload failed: ${f.name}`,
          );
        }
      }
    } finally {
      if (aliveRef.current && snapshot === channelId) {
        setUploading(false);
        if (fileRef.current) fileRef.current.value = "";
      }
    }
  };
  const onPickFiles = (files: FileList | null) => {
    if (!files) return;
    void uploadFiles(Array.from(files));
  };
  const onPasteImages = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    if (!channelId) return;
    const items = e.clipboardData?.items;
    if (!items) return;
    const images: File[] = [];
    for (const it of Array.from(items)) {
      if (it.kind === "file" && it.type.startsWith("image/")) {
        const f = it.getAsFile();
        if (!f) continue;
        const ext = (f.type.split("/")[1] || "png").split("+")[0];
        const named =
          f.name && f.name !== "image.png"
            ? f
            : new File([f], `pasted-${Date.now()}-${images.length}.${ext}`, {
                type: f.type,
              });
        images.push(named);
      }
    }
    if (images.length === 0) return;
    e.preventDefault();
    void uploadFiles(images);
  };
  const send = async () => {
    const t = text.trim();
    if ((!t && attachments.length === 0) || sending || uploading) return;
    const sentText = t;
    const sentAttachments = attachments;
    const sentDraftKey = draftKey;
    setSending(true);
    setSendError(null);
    try {
      await onSend(sentText, sentAttachments);
      const clearOriginalDraft = () => {
        if (!sentDraftKey) return;
        try {
          if (clearDraftIfSent(localStorage, sentDraftKey, sentText)) {
            onDraftChange?.(sentDraftKey, "");
          }
        } catch {}
      };
      if (!aliveRef.current) {
        clearOriginalDraft();
        return;
      }
      setText((current) => {
        if (current.trim() !== sentText) return current;
        clearOriginalDraft();
        if (sentDraftKey) onDraftChange?.(sentDraftKey, "");
        return "";
      });
      setAttachments((prev) => {
        if (prev.length !== sentAttachments.length) return prev;
        if (prev.some((a, i) => a !== sentAttachments[i])) return prev;
        return [];
      });
      setEmojiOpen(false);
      ref.current?.focus();
    } catch (err) {
      if (!aliveRef.current) return;
      setSendError(err instanceof Error ? err.message : "Send failed");
    } finally {
      if (aliveRef.current) setSending(false);
    }
  };
  return (
    <div className="border-t border-border bg-card px-3 py-3 sm:px-4 sm:py-4">
      <div className="rounded-xl border border-input bg-card focus-within:border-ring focus-within:ring-1 focus-within:ring-primary">
        {showFormat && (
          <div
            className="flex flex-wrap items-center gap-0.5 border-b border-border px-2 py-1.5"
            data-testid="team-composer-toolbar"
          >
            <TBtn
              icon={Bold}
              title="Bold (**text**)"
              testid="fmt-bold"
              onClick={() => wrap("**")}
            />
            <TBtn
              icon={Italic}
              title="Italic (*text*)"
              testid="fmt-italic"
              onClick={() => wrap("*")}
            />
            <TBtn
              icon={Strikethrough}
              title="Strikethrough (~~text~~)"
              testid="fmt-strike"
              onClick={() => wrap("~~")}
            />
            <TBtn
              icon={Heading}
              title="Heading"
              testid="fmt-heading"
              onClick={() => linePrefix(() => "### ")}
            />
            <span className="mx-1 h-4 w-px bg-border" />
            <TBtn
              icon={Link2}
              title="Link ([text](url))"
              testid="fmt-link"
              onClick={insertLink}
            />
            <TBtn
              icon={Code}
              title="Inline code (`code`)"
              testid="fmt-code"
              onClick={() => wrap("`", "code")}
            />
            <TBtn
              icon={Quote}
              title="Quote (> )"
              testid="fmt-quote"
              onClick={() => linePrefix(() => "> ")}
            />
            <TBtn
              icon={List}
              title="Bulleted list"
              testid="fmt-ul"
              onClick={() => linePrefix(() => "- ")}
            />
            <TBtn
              icon={ListOrdered}
              title="Numbered list"
              testid="fmt-ol"
              onClick={() => linePrefix((i) => `${i + 1}. `)}
            />
            <div className="relative">
              <TBtn
                icon={Info}
                title="Formatting help"
                testid="fmt-help"
                onClick={() => setHelpOpen((v) => !v)}
              />
              {helpOpen && (
                <div className="absolute bottom-8 left-0 z-50 w-60 rounded-md border bg-popover p-3 text-xs shadow-lg">
                  <div className="mb-1 font-semibold">Markdown formatting</div>
                  <ul className="space-y-0.5 text-muted-foreground">
                    <li>
                      <code>**bold**</code> · <code>*italic*</code> ·{" "}
                      <code>~~strike~~</code>
                    </li>
                    <li>
                      <code>`code`</code> · <code>```block```</code>
                    </li>
                    <li>
                      <code># Heading</code> · <code>&gt; quote</code>
                    </li>
                    <li>
                      <code>- bullet</code> · <code>1. numbered</code>
                    </li>
                    <li>
                      <code>[text](url)</code> · <code>@name</code>
                    </li>
                  </ul>
                </div>
              )}
            </div>
          </div>
        )}

        {(attachments.length > 0 || uploading) && (
          <div
            className="flex flex-wrap gap-2 border-b border-border px-3 py-2"
            data-testid="team-composer-attachments"
          >
            {attachments.map((a, i) => (
              <div
                key={i}
                className="flex items-center gap-1.5 rounded border bg-muted/40 px-2 py-1 text-xs"
              >
                <Paperclip className="h-3 w-3 text-muted-foreground" />
                <span className="max-w-[10rem] truncate">
                  {a.filename || a.type}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    setAttachments((prev) => prev.filter((_, j) => j !== i))
                  }
                  className="text-muted-foreground hover:text-destructive"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            ))}
            {uploading && (
              <span className="flex items-center gap-1 text-xs text-muted-foreground">
                <Loader2 className="h-3 w-3 animate-spin" /> Uploading…
              </span>
            )}
          </div>
        )}

        <div className="relative flex items-end gap-2 px-3 py-2">
          {mentionQuery !== null && mentionCandidates.length > 0 && (
            <div
              className="absolute bottom-full left-2 z-50 mb-1 w-64 overflow-hidden rounded-md border bg-popover shadow-lg"
              data-testid="team-mention-autocomplete"
            >
              {mentionCandidates.map((mem, idx) => (
                <button
                  key={mem.principal}
                  type="button"
                  data-testid="team-mention-option"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    insertMention(mem);
                  }}
                  className={cn(
                    "flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm",
                    idx === mentionIndex ? "bg-muted" : "hover:bg-muted/60",
                  )}
                >
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-500 text-xs font-semibold text-white">
                    {mem.is_bot ? (
                      <Bot className="h-3 w-3" />
                    ) : (
                      initials(mem.name)
                    )}
                  </span>
                  <span className="flex-1 truncate">{mem.name}</span>
                  <span className="truncate text-xs text-muted-foreground">
                    @{mentionHandle(mem)}
                  </span>
                </button>
              ))}
            </div>
          )}
          <textarea
            ref={ref}
            value={text}
            onChange={(e) => {
              update(e.target.value);
              checkMention(
                e.target.value,
                e.target.selectionStart ?? e.target.value.length,
              );
            }}
            onPaste={onPasteImages}
            onKeyDown={(e) => {
              if (mentionQuery !== null && mentionCandidates.length > 0) {
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setMentionIndex((i) => (i + 1) % mentionCandidates.length);
                  return;
                }
                if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setMentionIndex(
                    (i) =>
                      (i - 1 + mentionCandidates.length) %
                      mentionCandidates.length,
                  );
                  return;
                }
                if (e.key === "Enter" || e.key === "Tab") {
                  e.preventDefault();
                  insertMention(mentionCandidates[mentionIndex]);
                  return;
                }
                if (e.key === "Escape") {
                  e.preventDefault();
                  setMentionQuery(null);
                  return;
                }
              }
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void send();
              }
            }}
            rows={3}
            placeholder={placeholder}
            data-testid="team-composer-input"
            disabled={sending}
            className="max-h-56 min-h-[96px] flex-1 resize-y bg-transparent text-sm text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-60"
          />
          <button
            type="button"
            title={showFormat ? "Hide formatting" : "Show formatting"}
            data-testid="team-composer-format-toggle"
            onClick={() => setShowFormat((v) => !v)}
            className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <Type className="h-4 w-4" />
          </button>
          {channelId && (
            <>
              <input
                ref={fileRef}
                type="file"
                multiple
                className="hidden"
                data-testid="team-composer-file"
                onChange={(e) => void onPickFiles(e.target.files)}
              />
              <button
                type="button"
                title="Attach a file"
                data-testid="team-composer-attach"
                onClick={() => fileRef.current?.click()}
                className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <Paperclip className="h-4 w-4" />
              </button>
            </>
          )}
          <div className="relative">
            <button
              type="button"
              title="Emoji"
              data-testid="team-composer-emoji"
              onClick={() => setEmojiOpen((v) => !v)}
              className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <Smile className="h-4 w-4" />
            </button>
            {emojiOpen && (
              <div
                className="absolute bottom-9 right-0 z-50 grid w-56 grid-cols-8 gap-1 rounded-md border bg-popover p-2 shadow-lg"
                data-testid="team-emoji-picker"
              >
                {EMOJIS.map((em) => (
                  <button
                    key={em}
                    type="button"
                    onClick={() => {
                      insertAtCaret(em);
                      setEmojiOpen(false);
                    }}
                    className="rounded p-1 text-lg hover:bg-muted"
                  >
                    {em}
                  </button>
                ))}
              </div>
            )}
          </div>
          <Button
            size="sm"
            onClick={() => void send()}
            disabled={
              (!text.trim() && attachments.length === 0) || sending || uploading
            }
            data-testid="team-composer-send"
          >
            <Send className="h-4 w-4" />
          </Button>
        </div>
      </div>
      {sendError && (
        <div
          className="px-1 pt-1 text-xs text-destructive"
          data-testid="team-composer-error"
        >
          {sendError}
        </div>
      )}
      <div className="mt-1 flex flex-wrap items-center gap-1.5 px-1 text-xs text-muted-foreground">
        <span>
          Enter to send · Shift+Enter for a new line · **bold** *italic*
        </span>

      </div>
    </div>
  );
}
