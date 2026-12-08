"use client";
import * as React from "react";
import { useRouter } from "next/navigation";
import { Bell, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { useVisibleInterval } from "@/lib/use-visible-interval";
import { notificationsApi, type NotificationItem } from "@/lib/notifications";
const POLL_MS = 30000;
function timeAgo(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime();
  const sec = Math.max(0, Math.floor(ms / 1000));
  if (sec < 60) return "just now";
  const min = Math.floor(sec / 60);
  if (min < 60) return `${min}m ago`;
  const hr = Math.floor(min / 60);
  if (hr < 24) return `${hr}h ago`;
  const day = Math.floor(hr / 24);
  return `${day}d ago`;
}
export function NotificationBell() {
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const [unread, setUnread] = React.useState(0);
  const [items, setItems] = React.useState<NotificationItem[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [marking, setMarking] = React.useState(false);
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const refreshUnread = React.useCallback(() => {
    notificationsApi
      .unreadCount()
      .then((res) => setUnread(res.unread))
      .catch(() => {});
  }, []);
  React.useEffect(() => {
    refreshUnread();
  }, [refreshUnread]);
  useVisibleInterval(refreshUnread, POLL_MS);
  React.useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    notificationsApi
      .list({ limit: 20 })
      .then((res) => {
        if (!cancelled) setItems(res.notifications);
      })
      .catch(() => {
        if (!cancelled) setItems([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open]);
  React.useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (containerRef.current?.contains(e.target as Node)) return;
      setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  const handleMarkAllRead = async () => {
    setMarking(true);
    try {
      await notificationsApi.markRead();
      setUnread(0);
      setItems((prev) => prev.map((n) => ({ ...n, read: true })));
    } catch {
    } finally {
      setMarking(false);
    }
  };
  const handleItemClick = (n: NotificationItem) => {
    setOpen(false);
    if (/^\/dashboard(?:\/|$)/.test(n.href) && !n.href.includes("\\"))
      router.push(n.href);
  };
  return (
    <div
      ref={containerRef}
      className="relative"
      data-testid="notification-bell"
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="Notifications"
        aria-expanded={open}
        data-testid="notification-bell-trigger"
        className="relative flex size-10 items-center justify-center rounded-[10px] text-foreground transition-colors hover:bg-muted"
      >
        <Bell className="size-[18px]" />
        {unread > 0 && (
          <span
            data-testid="notification-bell-badge"
            className="absolute -right-0.5 -top-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-primary px-1 text-xs font-semibold leading-none text-primary-foreground ring-2 ring-card"
          >
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div
          data-testid="notification-bell-dropdown"
          className="absolute right-0 top-full z-50 mt-1 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-[10px] border border-rule-strong bg-popover text-popover-foreground shadow-md animate-in fade-in zoom-in-95"
        >
          <div className="flex items-center justify-between border-b border-border px-3 py-2">
            <span className="text-sm font-semibold text-foreground">
              Notifications
            </span>
            <button
              type="button"
              onClick={handleMarkAllRead}
              disabled={marking || unread === 0}
              data-testid="notification-mark-all-read"
              className="text-xs font-medium text-primary hover:underline disabled:cursor-default disabled:text-muted-foreground disabled:no-underline"
            >
              Mark all read
            </button>
          </div>

          <div className="max-h-96 overflow-y-auto">
            {loading ? (
              <div className="flex items-center justify-center gap-2 px-3 py-8 text-sm text-muted-foreground">
                <Loader2 className="size-4 animate-spin" />
                Loading…
              </div>
            ) : items.length === 0 ? (
              <div className="px-3 py-8 text-center text-sm text-muted-foreground">
                You&apos;re all caught up.
              </div>
            ) : (
              items.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => handleItemClick(n)}
                  data-testid="notification-item"
                  className={cn(
                    "flex min-h-[44px] w-full items-start gap-2 border-b border-border px-3 py-2.5 text-left text-sm transition-colors last:border-b-0 hover:bg-muted",
                    !n.read && "bg-primary/5",
                  )}
                >
                  <span
                    className={cn(
                      "mt-1.5 size-1.5 shrink-0 rounded-full",
                      n.read ? "bg-transparent" : "bg-primary",
                    )}
                  />
                  <span className="min-w-0 flex-1">
                    <span
                      className={cn(
                        "block truncate text-foreground",
                        !n.read && "font-semibold",
                      )}
                    >
                      {n.title}
                    </span>
                    {n.body && (
                      <span className="block truncate text-xs text-muted-foreground">
                        {n.body}
                      </span>
                    )}
                    <span className="block text-xs text-muted-foreground/80">
                      {timeAgo(n.created_at)}
                    </span>
                  </span>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
