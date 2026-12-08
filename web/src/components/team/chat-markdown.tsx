import type { ReactNode } from "react";
export function shortName(author_name: string | null, author: string): string {
  if (author_name)
    return author_name.includes("@") ? author_name.split("@")[0] : author_name;
  if (author.startsWith("user:")) return author.slice(5, 13);
  return author;
}
export function initials(name: string): string {
  const n = name.replace(/[^a-zA-Z0-9 ]/g, " ").trim();
  const parts = n.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return (n.slice(0, 2) || "?").toUpperCase();
}
export function timeLabel(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
function mentionize(children: ReactNode): ReactNode {
  if (typeof children === "string") {
    const parts = children.split(/(@[a-zA-Z0-9_.\-]+)/g);
    if (parts.length === 1) return children;
    return parts.map((p, i) =>
      p.startsWith("@") ? (
        <span
          key={i}
          className="rounded bg-primary/15 px-1 font-medium text-primary"
        >
          {p}
        </span>
      ) : (
        p
      ),
    );
  }
  if (Array.isArray(children)) {
    return children.map((c, i) => <span key={i}>{mentionize(c)}</span>);
  }
  return children;
}
export function ChatMarkdown({ body }: { body: string }) {
  return (
    <p className="whitespace-pre-wrap break-words">
      {body.split(/(\*\*[^*]+\*\*|https?:\/\/[^\s<>]+)/g).map((part, i) =>
        part.startsWith("**") ? (
          <strong key={i}>{mentionize(part.slice(2, -2))}</strong>
        ) : /^https?:\/\//.test(part) ? (
          <a key={i} href={part} rel="noopener noreferrer" target="_blank">
            {part}
          </a>
        ) : (
          mentionize(part)
        ),
      )}
    </p>
  );
}
