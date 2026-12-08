"use client";
import { useEffect, useState } from "react";
import { Paperclip } from "lucide-react";
import { cn } from "@/lib/utils";
import { fetchAttachmentBlob, type TeamAttachment } from "@/lib/team";
export function AttachmentCard({ a }: { a: TeamAttachment }) {
  return (
    <div
      className="mt-1.5 rounded-xl border border-border bg-card p-3.5"
      style={a.color ? { borderLeft: `3px solid ${a.color}` } : undefined}
    >
      {a.title && <div className="text-sm font-semibold">{a.title}</div>}
      {a.text && (
        <div className="mt-0.5 text-sm text-muted-foreground whitespace-pre-wrap break-words">
          {a.text}
        </div>
      )}
      {a.fields && a.fields.length > 0 && (
        <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1">
          {a.fields.map((f, i) => (
            <div
              key={i}
              className={cn("text-xs", f.short === false && "col-span-2")}
            >
              {f.title && (
                <span className="font-medium text-foreground">{f.title}: </span>
              )}
              <span className="text-muted-foreground">{f.value}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
export function FileAttachment({ a }: { a: TeamAttachment }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    let objectUrl: string | null = null;
    setSrc(null);
    setFailed(false);
    fetchAttachmentBlob(a)
      .then((blob) => {
        if (!alive) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => {
        if (alive) setFailed(true);
      });
    return () => {
      alive = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [a]);
  if (failed) {
    return (
      <div className="mt-1.5 flex w-fit items-center gap-2 rounded-lg border border-border bg-muted px-3 py-2 text-xs text-muted-foreground">
        <Paperclip className="h-4 w-4 shrink-0" />
        <span>Attachment unavailable</span>
      </div>
    );
  }
  if (a.type === "image") {
    return (
      <span className="mt-1 block w-fit max-w-[min(100%,24rem)]">
        {src ? (
          <a href={src} target="_blank" rel="noreferrer">
            <img
              src={src}
              alt={a.filename || "image"}
              className="max-h-72 max-w-full rounded-lg border border-border object-contain"
            />
          </a>
        ) : (
          <span className="flex h-40 w-60 max-w-full items-center justify-center rounded-lg border border-border bg-muted text-xs text-muted-foreground">
            Loading image…
          </span>
        )}
      </span>
    );
  }
  return (
    <a
      href={src ?? undefined}
      download={a.filename || "file"}
      aria-disabled={!src}
      className={cn(
        "mt-1.5 flex min-h-11 w-fit max-w-[min(100%,20rem)] items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 hover:bg-muted",
        !src && "pointer-events-none opacity-50",
      )}
    >
      <Paperclip className="h-4 w-4 shrink-0 text-muted-foreground" />
      <span className="truncate text-sm font-medium">
        {a.filename || "Download file"}
      </span>
    </a>
  );
}
