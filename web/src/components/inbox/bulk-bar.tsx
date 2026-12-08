"use client";

import {
  MailOpen,
  Mail,
  UserPlus,
  Archive,
  X,
} from "lucide-react";

export function InboxBulkBar({
  count,
  busy,
  onMarkRead,
  onMarkUnread,
  onAssign,
  onArchive,
  onClear,
  selectChecked,
  onSelectVisible,
  selectCount,
}: {
  count: number;
  busy: boolean;
  onMarkRead: () => void;
  onMarkUnread: () => void;
  onAssign: () => void;
  onArchive: () => void;
  onClear: () => void;
  selectChecked?: boolean;
  onSelectVisible?: (checked: boolean) => void;
  selectCount?: number;
}) {
  if (count === 0) return null;
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-x-1 gap-y-1 border-b border-border bg-primary/5 px-3 py-2">
      {onSelectVisible !== undefined && (
        <label className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-md px-1 text-xs text-muted-foreground">
          <input aria-label="Select visible" type="checkbox" className="size-4 accent-[var(--primary)]" checked={!!selectChecked} onChange={e => onSelectVisible(e.target.checked)} />
          Select visible{typeof selectCount === "number" && <span>({selectCount})</span>}
        </label>
      )}
      <button
        type="button"
        onClick={onClear}
        aria-label="Clear selection"
        title="Clear selection"
        className="flex size-9 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
      >
        <X className="size-4" />
      </button>
      <span className="mr-1 text-xs font-semibold text-foreground">
        {count} selected{busy ? " · working…" : ""}
      </span>
      <div className="ml-auto flex flex-wrap items-center gap-0.5">
        <BulkButton
          icon={<MailOpen className="size-3.5" />}
          label="Read"
          onClick={onMarkRead}
          disabled={busy}
        />
        <BulkButton
          icon={<Mail className="size-3.5" />}
          label="Unread"
          onClick={onMarkUnread}
          disabled={busy}
        />
        <BulkButton
          icon={<UserPlus className="size-3.5" />}
          label="Assign"
          onClick={onAssign}
          disabled={busy}
        />
        <BulkButton
          icon={<Archive className="size-3.5" />}
          label="Archive"
          onClick={onArchive}
          disabled={busy}
        />
      </div>
    </div>
  );
}

function BulkButton({
  icon,
  label,
  onClick,
  disabled,
}: {
  icon: React.ReactNode;
  label: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={label}
      aria-label={label}
      className="flex min-h-9 items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-50"
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}
