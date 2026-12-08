"use client";
import * as React from "react";
import { Trash2, Plus, X, AlertTriangle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { toast } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import {
  adsApi,
  adsApiMessage,
  humanizeStatus,
  platformLabel,
  SOCIAL_PLATFORMS,
  SOCIAL_TONE,
  type SocialAccount,
  type SocialChannel,
  type SocialPost,
} from "@/lib/ads";
export function PostEditor({
  open,
  post,
  presetDate,
  accounts = [],
  onClose,
  onSaved,
  onDeleted,
  onConnect,
}: {
  open: boolean;
  post: SocialPost | null;
  presetDate?: string | null;
  accounts?: SocialAccount[];
  onClose: () => void;
  onSaved: () => void;
  onDeleted: () => void;
  onConnect?: () => void;
}) {
  const [title, setTitle] = React.useState("");
  const [body, setBody] = React.useState("");
  const [selected, setSelected] = React.useState<string[]>([]);
  const [mediaUrls, setMediaUrls] = React.useState<string[]>([]);
  const [scheduledAt, setScheduledAt] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [initial, setInitial] = React.useState({
    title: "",
    body: "",
    selected: [] as string[],
    mediaUrls: [] as string[],
    scheduledAt: "",
  });
  React.useEffect(() => {
    if (!open) return;
    if (post) {
      const nextTitle = post.title ?? "";
      const nextBody = post.body ?? "";
      const byPlatform = new Map<string, string>();
      for (const a of accounts)
        if (!byPlatform.has(a.platform))
          byPlatform.set(a.platform, a.integration_id);
      const nextSelected = (post.channels ?? [])
        .map((c) => c.integration_id ?? byPlatform.get(c.platform))
        .filter((x): x is string => !!x);
      const nextMedia = post.media_urls ?? [];
      const nextScheduled = post.scheduled_at
        ? toLocalInput(post.scheduled_at)
        : "";
      setTitle(nextTitle);
      setBody(nextBody);
      setSelected(nextSelected);
      setMediaUrls(nextMedia);
      setScheduledAt(nextScheduled);
      setInitial({
        title: nextTitle,
        body: nextBody,
        selected: nextSelected,
        mediaUrls: nextMedia,
        scheduledAt: nextScheduled,
      });
    } else {
      const nextScheduled = presetDate ? `${presetDate}T09:00` : "";
      setTitle("");
      setBody("");
      setSelected([]);
      setMediaUrls([]);
      setScheduledAt(nextScheduled);
      setInitial({
        title: "",
        body: "",
        selected: [],
        mediaUrls: [],
        scheduledAt: nextScheduled,
      });
    }
  }, [open, post, presetDate]);
  const editable =
    !post || post.status === "draft" || post.status === "scheduled";
  const isDirty =
    editable &&
    JSON.stringify({ title, body, selected, mediaUrls, scheduledAt }) !==
      JSON.stringify(initial);
  const guard = useDiscardGuard({
    isDirty,
    onClose,
    description: "Your post edits will be lost.",
  });
  const minLimit = React.useMemo(() => {
    const platforms = accounts
      .filter((a) => selected.includes(a.integration_id))
      .map((a) => a.platform);
    const limits = platforms
      .map((p) => SOCIAL_PLATFORMS.find((x) => x.value === p)?.limit)
      .filter((n): n is number => typeof n === "number");
    return limits.length ? Math.min(...limits) : null;
  }, [selected, accounts]);
  const overLimit = minLimit !== null && body.length > minLimit;
  const toggleAccount = (integrationId: string) =>
    setSelected((cs) =>
      cs.includes(integrationId)
        ? cs.filter((x) => x !== integrationId)
        : [...cs, integrationId],
    );
  const save = async (publishMode: "draft" | "scheduled") => {
    if (selected.length === 0) {
      toast.error("Pick at least one channel");
      return;
    }
    if (publishMode === "scheduled" && !scheduledAt) {
      toast.error("Set a schedule date/time first");
      return;
    }
    const channelObjs: SocialChannel[] = accounts
      .filter((a) => selected.includes(a.integration_id))
      .map((a) => ({ platform: a.platform, integration_id: a.integration_id }));
    const scheduledIso = scheduledAt
      ? new Date(scheduledAt).toISOString()
      : null;
    setBusy(true);
    try {
      if (post) {
        await adsApi.updateSocialPost(post.id, {
          title: title.trim() || null,
          body,
          channels: channelObjs,
          media_urls: mediaUrls.length ? mediaUrls : null,
          scheduled_at: scheduledIso,
          status: publishMode,
        });
        toast.success(
          publishMode === "scheduled" ? "Post scheduled" : "Draft saved",
        );
      } else {
        await adsApi.createSocialPost({
          title: title.trim() || null,
          body,
          channels: channelObjs,
          media_urls: mediaUrls.length ? mediaUrls : null,
          scheduled_at: scheduledIso,
          status: publishMode,
        });
        toast.success(
          publishMode === "scheduled" ? "Post scheduled" : "Draft created",
        );
      }
      onSaved();
      onClose();
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!post) return;
    setBusy(true);
    try {
      await adsApi.deleteSocialPost(post.id);
      toast.success("Post deleted");
      onDeleted();
      onClose();
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <SlideOverPanel
      open={open}
      onClose={guard.requestClose}
      width="lg"
      title={post ? "Edit post" : "New post"}
      subtitle={
        post ? (
          <PillBadge tone={SOCIAL_TONE[post.status]} size="sm" dot>
            {humanizeStatus(post.status)}
          </PillBadge>
        ) : undefined
      }
      headerActions={
        post ? (
          <button
            type="button"
            onClick={remove}
            disabled={busy}
            className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive disabled:opacity-50"
            aria-label="Delete post"
          >
            <Trash2 className="size-4" />
          </button>
        ) : undefined
      }
      footer={
        editable ? (
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={() => save("draft")}
              disabled={busy}
            >
              Save draft
            </Button>
            <Button size="sm" onClick={() => save("scheduled")} disabled={busy}>
              {busy ? "Saving…" : "Schedule"}
            </Button>
          </>
        ) : (
          <Button variant="outline" size="sm" onClick={guard.requestClose}>
            Close
          </Button>
        )
      }
    >
      <div className="space-y-4">
        {post?.status === "failed" && (
          <div className="space-y-1 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-xs text-destructive">
            <p className="font-semibold">Publish failed</p>
            {post.error && <p>{post.error}</p>}
            {post.error?.toLowerCase().includes("postiz") && (
              <p className="text-muted-foreground">
                Postiz isn&apos;t configured for this org yet - connect it to
                publish.
              </p>
            )}
          </div>
        )}

        <section
          aria-label="Channels"
          className="space-y-1.5 rounded-xl border border-border bg-card p-4"
        >
          <h3 className="text-sm font-semibold text-foreground">
            Where does it go?
          </h3>
          <div className="space-y-1.5">
            <Label>Channels</Label>
            {accounts.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-3 text-xs text-muted-foreground">
                No connected channels yet.{" "}
                {onConnect && (
                  <button
                    type="button"
                    onClick={onConnect}
                    className="font-medium text-primary hover:underline"
                  >
                    Connect socials
                  </button>
                )}{" "}
                to post.
              </div>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {accounts.map((a) => {
                  const on = selected.includes(a.integration_id);
                  return (
                    <button
                      key={a.integration_id}
                      type="button"
                      disabled={!editable}
                      onClick={() => toggleAccount(a.integration_id)}
                      className={cn(
                        "flex min-h-[36px] items-center gap-1.5 rounded-lg border px-3 text-[13px] font-medium transition-colors disabled:opacity-50",
                        on
                          ? "border-rule-strong bg-panel-3 text-foreground"
                          : "border-border text-muted-foreground hover:bg-muted",
                      )}
                      title={`${a.name ?? platformLabel(a.platform)} · ${platformLabel(a.platform)}`}
                    >
                      {a.avatar_url ? (
                        <img
                          src={a.avatar_url}
                          alt=""
                          className="size-4 rounded-full object-cover"
                        />
                      ) : null}
                      <span className="max-w-[120px] truncate">
                        {a.name ?? platformLabel(a.platform)}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </section>

        <section
          aria-label="Content"
          className="space-y-3 rounded-xl border border-border bg-card p-4"
        >
          <h3 className="text-sm font-semibold text-foreground">
            What does it say?
          </h3>
          <div className="space-y-1.5">
            <Label htmlFor="post-title">Title (internal)</Label>
            <Input
              id="post-title"
              value={title}
              disabled={!editable}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Optional label for this post"
            />
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <Label htmlFor="post-body">Content</Label>
              <span
                className={cn(
                  "text-xs tabular-nums",
                  overLimit
                    ? "font-semibold text-destructive"
                    : "text-muted-foreground",
                )}
              >
                {body.length}
                {minLimit !== null && ` / ${minLimit.toLocaleString()}`}
              </span>
            </div>
            <textarea
              id="post-body"
              value={body}
              disabled={!editable}
              onChange={(e) => setBody(e.target.value)}
              rows={6}
              placeholder="What's going out across your channels?"
              className="w-full rounded-lg border border-input bg-transparent px-2.5 py-2 text-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50"
            />
            {overLimit && (
              <p className="flex items-center gap-1 text-xs text-destructive">
                <AlertTriangle className="size-3" /> Over the{" "}
                {platformLabel(
                  accounts
                    .filter((a) => selected.includes(a.integration_id))
                    .map((a) => a.platform)
                    .find(
                      (p) =>
                        SOCIAL_PLATFORMS.find((x) => x.value === p)?.limit ===
                        minLimit,
                    ) ?? "",
                )}{" "}
                limit ({minLimit?.toLocaleString()} chars).
              </p>
            )}
          </div>

          <MediaUrls
            value={mediaUrls}
            onChange={setMediaUrls}
            disabled={!editable}
          />
        </section>

        <section
          aria-label="Schedule"
          className="space-y-1.5 rounded-xl border border-border bg-card p-4"
        >
          <h3 className="text-sm font-semibold text-foreground">
            When does it go out?
          </h3>
          <div className="space-y-1.5">
            <Label htmlFor="post-schedule">Schedule for</Label>
            <Input
              id="post-schedule"
              type="datetime-local"
              value={scheduledAt}
              disabled={!editable}
              onChange={(e) => setScheduledAt(e.target.value)}
            />
          </div>
        </section>
      </div>
      <ConfirmDialog {...guard.dialogProps} />
    </SlideOverPanel>
  );
}
function MediaUrls({
  value,
  onChange,
  disabled,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  disabled?: boolean;
}) {
  const [draft, setDraft] = React.useState("");
  const add = () => {
    const u = draft.trim();
    if (!u) return;
    onChange([...value, u]);
    setDraft("");
  };
  return (
    <div className="space-y-1.5">
      <Label>Media URLs</Label>
      {value.length > 0 && (
        <ul className="space-y-1">
          {value.map((u, i) => (
            <li
              key={`${u}-${i}`}
              className="flex items-center justify-between gap-2 rounded-md border border-border bg-muted/30 px-2.5 py-1.5 text-xs"
            >
              <span className="truncate text-foreground">{u}</span>
              {!disabled && (
                <button
                  type="button"
                  onClick={() => onChange(value.filter((_, j) => j !== i))}
                  className="shrink-0 text-muted-foreground hover:text-destructive"
                  aria-label="Remove media"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {!disabled && (
        <div className="flex gap-2">
          <Input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                add();
              }
            }}
            placeholder="https://…/image.jpg"
          />
          <Button variant="outline" size="sm" onClick={add} type="button">
            <Plus className="size-4" />
          </Button>
        </div>
      )}
    </div>
  );
}
function toLocalInput(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
