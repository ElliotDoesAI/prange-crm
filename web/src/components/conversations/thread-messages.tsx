"use client";

import * as React from "react";
import {
  Bot,
  Calendar,
  ChevronDown,
  ChevronRight,
  GitBranch,
  Globe,
  Info,
  Mail,
  Paperclip,
  Phone,
  Reply,
  Send,
  Tag,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

export interface ThreadMessage {
  id: string;
  direction?: string | null;
  body: string;
  status?: string;
  created_at: string;
  kind: string;
  meta?: Record<string, unknown> | null;
  actor?: string | null;

  actor_label?: string | null;
  is_suggestion?: boolean;
  agent_run_id?: string | null;
}

function authorChip(
  actor?: string | null
): { label: string; cls: string } | null {
  if (!actor) return null;
  if (actor.startsWith("agent:"))
    return { label: "Automation", cls: "bg-amber-100 text-amber-700" };
  if (actor === "system")
    return { label: "System", cls: "bg-slate-100 text-slate-600" };
  if (actor === "user" || actor.startsWith("user:"))
    return { label: "Team", cls: "bg-emerald-100 text-emerald-700" };
  return null;
}

function AuthorChip({ actor }: { actor?: string | null }) {
  const chip = authorChip(actor);
  if (!chip) return null;
  return (
    <span className={cn("rounded px-1.5 py-px text-xs font-medium", chip.cls)}>
      {chip.label}
    </span>
  );
}

const IMAGE_EXT = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"];
const VIDEO_EXT = [".mp4", ".3gp", ".3gpp", ".mov", ".webm"];

function extOf(url: string): string {
  const path = url.split("?")[0].toLowerCase();
  const dot = path.lastIndexOf(".");
  return dot >= 0 ? path.slice(dot) : "";
}
const isImageUrl = (url: string, type?: string | null) =>
  (type?.startsWith("image/") ?? false) || IMAGE_EXT.includes(extOf(url));
const isVideoUrl = (url: string, type?: string | null) =>
  (type?.startsWith("video/") ?? false) || VIDEO_EXT.includes(extOf(url));

interface Attachment {
  filename?: string;
  url: string;
  type?: string | null;
  size?: number | null;
}

function metaAttachments(meta?: Record<string, unknown> | null): Attachment[] {
  const raw = (meta ?? {})["attachments"];
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((a): a is Record<string, unknown> => !!a && typeof a === "object")
    .map((a) => ({
      filename: typeof a.filename === "string" ? a.filename : undefined,
      url: typeof a.url === "string" ? a.url : "",
      type: typeof a.type === "string" ? a.type : null,
      size: typeof a.size === "number" ? a.size : null,
    }))
    .filter((a) => !!a.url);
}

function prettySize(bytes?: number | null): string | null {
  if (!bytes || bytes <= 0) return null;
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function FileChip({ att }: { att: Attachment }) {
  const name = att.filename || att.url.split("/").pop()?.split("?")[0] || "attachment";
  const size = prettySize(att.size);
  return (
    <a
      href={att.url}
      target="_blank"
      rel="noopener noreferrer"
      download={att.filename || undefined}
      className="mt-1.5 flex max-w-[min(100%,20rem)] min-h-11 w-fit items-center gap-2 rounded-lg border border-border bg-card px-2.5 py-2 text-left transition-colors hover:border-ring hover:bg-muted"
    >
      <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600">
        <Paperclip className="size-4" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[13px] font-medium text-foreground">
          {name}
        </span>
        {size && <span className="block text-xs text-muted-foreground">{size}</span>}
      </span>
    </a>
  );
}

function MediaAttachment({ url }: { url: string }) {
  const isVideo = isVideoUrl(url);
  if (isVideo) {
    return (
      <video
        controls
        src={url}
        className="mt-1.5 max-h-72 w-full max-w-[min(100%,20rem)] rounded-lg"
      />
    );
  }
  return (

    <a href={url} target="_blank" rel="noopener noreferrer" className="block w-80 max-w-full">
      <img
        src={url}
        alt="attachment"
        className="mt-1.5 max-h-72 w-auto max-w-[min(100%,20rem)] rounded-lg border border-border object-cover"
      />
    </a>
  );
}

function Attachments({ meta }: { meta?: Record<string, unknown> | null }) {
  const structured = metaAttachments(meta);
  const mediaUrls = Array.isArray((meta ?? {})["media_urls"])
    ? ((meta!["media_urls"] as unknown[]).filter((u) => typeof u === "string") as string[])
    : [];
  const seen = new Set(structured.map((a) => a.url));

  const nodes: React.ReactNode[] = [];
  for (const att of structured) {
    if (isImageUrl(att.url, att.type) || isVideoUrl(att.url, att.type)) {
      nodes.push(<MediaAttachment key={att.url} url={att.url} />);
    } else {
      nodes.push(<FileChip key={att.url} att={att} />);
    }
  }

  for (const url of mediaUrls) {
    if (seen.has(url)) continue;
    if (isImageUrl(url) || isVideoUrl(url)) {
      nodes.push(<MediaAttachment key={url} url={url} />);
    } else {
      nodes.push(<FileChip key={url} att={{ url }} />);
    }
  }
  if (nodes.length === 0) return null;
  return <>{nodes}</>;
}

function splitQuotedHistory(body: string): { latest: string; quoted: string | null } {
  if (!body) return { latest: "", quoted: null };

  const m = body.match(/\n[ \t>]*On .*wrote:\s*\n?/);
  if (!m || m.index === undefined) return { latest: body, quoted: null };
  const latest = body.slice(0, m.index).trimEnd();
  const quoted = body.slice(m.index).trimStart();
  if (!quoted) return { latest: body, quoted: null };
  return { latest: latest || body, quoted };
}

function displayName(raw: string): string {
  if (!raw) return raw;
  const m = raw.match(/^\s*"?([^"<]+?)"?\s*<[^>]+>\s*$/);
  if (m && m[1].trim()) return m[1].trim();
  return raw.trim();
}

function messageTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

export function dateChip(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate();
  if (sameDay(d, today)) return "Today";
  if (sameDay(d, yesterday)) return "Yesterday";
  return d.toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
}

const SYSTEM_ICON: Record<string, React.ComponentType<{ className?: string }>> = {
  stage_changed: GitBranch,
  opportunity_created: GitBranch,
  call: Phone,
  appointment: Calendar,
  tag_added: Tag,
  tag_removed: Tag,
  agent_action: Bot,
  lead_created: Info,
};

function systemText(m: ThreadMessage): string {
  const meta = m.meta ?? {};
  switch (m.kind) {
    case "stage_changed":
      return `Opportunity moved to ${String(meta.new_stage ?? meta.to ?? "a new stage")}`;
    case "opportunity_created":
      return `Opportunity created${m.body ? `: ${m.body}` : ""}`;
    case "call": {
      const dir = m.direction === "inbound" ? "Inbound" : "Outbound";
      const dur =
        typeof meta.duration_sec === "number"
          ? ` · ${meta.duration_sec}s`
          : typeof meta.duration === "number"
            ? ` · ${meta.duration}s`
            : "";
      return `${dir} call${dur}`;
    }
    case "appointment":
      return m.body || "Appointment";
    case "tag_added":
      return `Tag "${String(meta.tag ?? m.body ?? "")}" added`;
    case "tag_removed":
      return `Tag "${String(meta.tag ?? m.body ?? "")}" removed`;
    case "agent_action":
      return m.body || `${m.actor ?? "Agent"} took an action`;
    case "lead_created":
      return `Lead created${m.body ? ` from ${m.body}` : ""}`;
    default:
      return m.body || m.kind;
  }
}

export function SystemEvent({ m }: { m: ThreadMessage }) {
  const Icon = SYSTEM_ICON[m.kind] ?? Info;
  return (
    <div className="flex items-center justify-center gap-2 px-2 py-2">
      <span className="flex max-w-full items-center gap-1.5 rounded-full border border-border bg-muted px-3 py-1 text-center text-xs text-muted-foreground">
        <Icon className="size-3.5 shrink-0" />
        {systemText(m)}
        <span className="shrink-0 text-muted-foreground">· {messageTime(m.created_at)}</span>
      </span>
    </div>
  );
}

export function CallCard({ m }: { m: ThreadMessage }) {
  const meta = m.meta ?? {};
  const dir = m.direction === "inbound" ? "Inbound" : "Outbound";
  const durSec =
    typeof meta.duration_sec === "number"
      ? meta.duration_sec
      : typeof meta.duration === "number"
        ? meta.duration
        : null;
  const dur =
    durSec != null ? (durSec >= 60 ? `${Math.round(durSec / 60)}m` : `${durSec}s`) : null;
  const dispo =
    (typeof meta.disposition === "string" && meta.disposition) || null;
  const summary =
    typeof meta.ai_summary === "string" && meta.ai_summary.trim()
      ? meta.ai_summary.trim()
      : null;
  const transcript =
    typeof meta.transcript === "string" && meta.transcript.trim()
      ? meta.transcript.trim()
      : null;

  const placedBy = (meta.placed_by ?? {}) as Record<string, unknown>;
  const who =
    (typeof m.actor_label === "string" && m.actor_label.trim()) ||
    (typeof placedBy.name === "string" && placedBy.name.trim()) ||
    null;
  const dispoLabel = dispo ? String(dispo).toLowerCase().replace(/_/g, " ") : null;
  const [showTranscript, setShowTranscript] = React.useState(false);

  return (
    <div className="flex justify-center px-1 py-1.5">
      <div className="w-full max-w-[min(100%,36rem)] min-w-0 rounded-xl border border-border bg-card px-3 py-2.5 text-xs">
        <div className="flex items-center gap-1.5 font-medium text-foreground">
          <Phone className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1 break-words">
            {who ? <span className="font-semibold">{who}</span> : null}
            {who ? " · " : ""}
            {dir} call{dur ? ` · ${dur}` : ""}
            {dispoLabel ? ` · ${dispoLabel}` : ""}
          </span>
          <span className="shrink-0 font-normal text-muted-foreground">{messageTime(m.created_at)}</span>
        </div>
        {summary && (
          <div className="mt-2 border-t border-border/60 pt-2">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">AI Call Summary</p>
            <p className="mt-1 whitespace-pre-wrap break-words leading-relaxed text-foreground">
              {summary}
            </p>
          </div>
        )}
        {transcript && (
          <div className="mt-1.5">
            <button
              type="button"
              onClick={() => setShowTranscript((v) => !v)}
              className="inline-flex min-h-11 items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              aria-expanded={showTranscript}
            >
              {showTranscript ? (
                <ChevronDown className="size-3" />
              ) : (
                <ChevronRight className="size-3" />
              )}
              {showTranscript ? "Hide transcript" : "View transcript"}
            </button>
            {showTranscript && (
              <div className="mt-1.5 whitespace-pre-wrap break-words border-l-2 border-border pl-2.5 text-xs leading-relaxed text-muted-foreground">
                {transcript}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function SmsBubble({ m }: { m: ThreadMessage }) {
  const outbound = m.direction === "outbound";
  const meta = (m.meta ?? {}) as Record<string, unknown>;
  return (
    <div className={cn("flex", outbound ? "justify-end" : "justify-start")}>
      <div className="min-w-0 max-w-[min(88%,100%)] sm:max-w-[72%]">

        <div
          className={cn(
            "rounded-xl border px-3 py-2.5 text-sm leading-relaxed",
            outbound
              ? "border-[#cbd5e1] bg-[#e2e8f0] text-[#1b1e22]"
              : "border-[#94a3b8] bg-muted text-foreground"
          )}
        >
          {m.body && <p className="whitespace-pre-wrap break-words">{m.body}</p>}
          <Attachments meta={meta} />
        </div>
        <div
          className={cn(
            "mt-1 flex items-center gap-1.5 text-xs text-muted-foreground",
            outbound ? "justify-end" : "justify-start"
          )}
        >
          {outbound && <AuthorChip actor={m.actor} />}
          <span>{messageTime(m.created_at)}</span>
          {outbound && m.status && m.status !== "sent" && (
            <span className={cn(m.status === "failed" && "text-destructive")}>· {m.status}</span>
          )}
        </div>
      </div>
    </div>
  );
}

export function WebChatBubble({ m }: { m: ThreadMessage }) {
  const outbound = m.direction === "outbound";
  return (
    <div className={cn("flex", outbound ? "justify-end" : "justify-start")}>
      <div className="min-w-0 max-w-[min(88%,100%)] sm:max-w-[72%]">

        <div
          className={cn(
            "mb-1 flex items-center gap-1 text-xs font-medium text-muted-foreground",
            outbound ? "justify-end" : "justify-start"
          )}
        >
          <Globe className="size-3 shrink-0" />
          Web chat
        </div>

        <div
          className={cn(
            "rounded-xl border px-3 py-2.5 text-sm",
            outbound ? "border-[#cbd5e1] bg-[#e2e8f0] text-[#1b1e22]" : "border-[#94a3b8] bg-muted text-foreground"
          )}
        >
          {m.body && <p className="whitespace-pre-wrap break-words">{m.body}</p>}
        </div>
        <div
          className={cn(
            "mt-1 flex items-center gap-1.5 text-xs text-muted-foreground",
            outbound ? "justify-end" : "justify-start"
          )}
        >
          {outbound && <AuthorChip actor={m.actor} />}
          <span>{messageTime(m.created_at)}</span>
          {outbound && m.status && m.status !== "sent" && (
            <span className={cn(m.status === "failed" && "text-destructive")}>
              · {m.status}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

function EmailCard({
  m,
  onReply,
}: {
  m: ThreadMessage;
  onReply?: (subject?: string) => void;
}) {
  const outbound = m.direction === "outbound";
  const meta = (m.meta ?? {}) as Record<string, unknown>;
  const subject = (meta.subject as string | undefined)?.trim() || "(no subject)";

  const rawTo = meta.to_email ?? meta.to;
  const rawFrom =
    (meta.from_email as string | undefined) ||
    (meta.from as string | undefined) ||
    (outbound ? "You" : "");

  const fromEmail = displayName(rawFrom);
  const toEmail = displayName(
    Array.isArray(rawTo) ? rawTo.join(", ") : ((rawTo as string | undefined) || "")
  );
  const { latest, quoted } = splitQuotedHistory(m.body);
  const [showQuote, setShowQuote] = React.useState(false);

  return (
    <div className={cn("flex", outbound ? "justify-end" : "justify-start")}>

      <div
        className={cn(
          "w-full min-w-0 max-w-[min(94%,100%)] rounded-xl border text-sm sm:max-w-[88%]",
          outbound
            ? "border-[#cbd5e1] bg-[#e2e8f0] text-[#1b1e22]"
            : "border-border bg-card"
        )}
      >

        <div className="flex items-start gap-2 border-b border-border/60 px-3.5 py-2">
          <Mail className="mt-0.5 size-3.5 shrink-0 text-blue-500" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-[13px]">
              <span className="font-semibold text-foreground">{fromEmail}</span>
              {toEmail && (
                <span className="text-muted-foreground">
                  {" "}
                  <span className="text-muted-foreground">→</span> {toEmail}
                </span>
              )}
            </p>
            <p className="mt-0.5 truncate text-xs font-medium text-muted-foreground">
              {subject}
            </p>
          </div>
        </div>

        <div className="px-3.5 py-2.5">
          <p className="whitespace-pre-wrap break-words text-foreground">{latest}</p>
          <Attachments meta={meta} />
          {quoted && (
            <div className="mt-2">
              <button
                type="button"
                onClick={() => setShowQuote((v) => !v)}
                className="inline-flex min-h-11 items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                aria-expanded={showQuote}
              >
                {showQuote ? (
                  <ChevronDown className="size-3" />
                ) : (
                  <ChevronRight className="size-3" />
                )}
                {showQuote ? "Hide quoted history" : "Show quoted history"}
              </button>
              {showQuote && (
                <p className="mt-1.5 whitespace-pre-wrap break-words border-l-2 border-border pl-2.5 text-[13px] text-muted-foreground">
                  {quoted}
                </p>
              )}
            </div>
          )}
        </div>

        <div
          className={cn(
            "flex items-center gap-1.5 px-3 pb-2 text-xs text-muted-foreground",
            outbound ? "justify-end" : "justify-start"
          )}
        >
          {outbound && <AuthorChip actor={m.actor} />}
          <span>{messageTime(m.created_at)}</span>
          {outbound && m.status && m.status !== "sent" && (
            <span className={cn(m.status === "failed" && "text-destructive")}>
              · {m.status}
            </span>
          )}
        </div>

        {onReply && (
          <div className="border-t border-border/60 px-3.5 py-2">
            <button
              type="button"
              onClick={() =>
                onReply((meta.subject as string | undefined)?.trim() || "")
              }
              className="inline-flex min-h-11 items-center gap-1.5 rounded-lg border border-input bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-muted"
            >
              <Reply className="size-3.5" />
              Reply
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export function Bubble({ m, onReply }: { m: ThreadMessage; onReply?: (subject?: string) => void }) {
  return m.kind === "email" ? <EmailCard m={m} onReply={onReply} /> : <SmsBubble m={m} />;
}

