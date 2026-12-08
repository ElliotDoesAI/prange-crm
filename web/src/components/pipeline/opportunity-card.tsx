"use client";

import * as React from "react";
import { Phone, UserPlus } from "lucide-react";

import { cn } from "@/lib/utils";
import { ApiError } from "@/lib/api";

export interface OpportunityCardContact {
  id: string;
  full_name: string | null;
  phone: string | null;
  email: string | null;
  company: string | null;
  source: string | null;
  tags: string[];
  dnc: boolean;
}

export interface OpportunityCardOpp {
  id: string;
  title: string;
  value: number | null;
  status: string;
  contact: OpportunityCardContact | null;
}

export function opportunityDisplayName(
  contact: { full_name: string | null; company: string | null; phone: string | null } | null,
  title: string | null | undefined
): string {
  const company = contact?.company?.trim();
  if (company) return company;

  const phone = contact?.phone?.trim() || null;
  const name = contact?.full_name?.trim() || null;
  if (name && name !== phone) return name;

  const dealTitle = title?.trim() || null;
  if (dealTitle && dealTitle !== phone) return dealTitle;

  return name || dealTitle || "Opportunity";
}

function formatCurrency(value: number | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  return value.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
    minimumFractionDigits: 2,
  });
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return `Error ${err.status}`;
  if (err instanceof Error) return err.message;
  return "Something went wrong";
}

interface OpportunityCardProps {
  opp: OpportunityCardOpp;

  onOpenPanel: () => void;

  onOpenContact: (contactId: string) => void;

  onCall: (target: {
    phone: string;
    contactId?: string;
    name?: string;
  }) => void;
  className?: string;

  draggable?: boolean;
  onDragStart?: (e: React.DragEvent) => void;
}

function OpportunityCardInner({
  opp,
  onOpenPanel,
  onOpenContact,
  onCall,
  className,
  draggable,
  onDragStart,
}: OpportunityCardProps) {
  const contact = opp.contact;
  const contactId = contact?.id ?? null;
  const displayName = opportunityDisplayName(contact, opp.title);
  const phone = contact?.phone ?? null;
  const source = contact?.source ?? null;
  const dnc = contact?.dnc ?? false;
  const value = formatCurrency(opp.value);

  const company = contact?.company?.trim() || null;
  const person = contact?.full_name?.trim() || null;
  const personIsPhone = !!person && !!phone && person === phone;
  const dealTitle = opp.title?.trim() || null;
  const subtitle =
    company && person && !personIsPhone && person !== company
      ? person
      : !company && person && !personIsPhone && dealTitle && dealTitle !== person && dealTitle !== phone
        ? dealTitle
        : null;
  const tags = contact?.tags ?? [];

  const doCall = React.useCallback(() => {
    if (!phone) return;
    if (dnc) {
      const ok = window.confirm(
        `${displayName} is marked DO-NOT-CONTACT. Call anyway?`
      );
      if (!ok) return;
    }
    onCall({ phone, contactId: contactId ?? undefined, name: displayName });
  }, [phone, dnc, displayName, onCall, contactId]);

  return (
    <div
      draggable={draggable}
      onDragStart={onDragStart}
      onClick={onOpenPanel}
      data-slot="opportunity-card"
      className={cn(
        "group relative cursor-pointer rounded-xl border border-border bg-card p-3.5 transition-colors",
        className
      )}
    >

      <div className="flex items-start gap-2">
        <button
          type="button"
          aria-label={`Open ${displayName} - contact & conversations`}
          title="Open contact & conversations"
          onClick={(e) => {
            e.stopPropagation();
            if (contactId) onOpenContact(contactId);
          }}
          disabled={!contactId}
          className={cn(
            "min-w-0 flex-1 text-left leading-tight",
            contactId
              ? "hover:text-primary focus-visible:outline-none focus-visible:underline [&:hover>span:first-child]:underline"
              : "cursor-default"
          )}
        >
          <span className="block truncate text-sm font-semibold text-foreground">{displayName}</span>
          {subtitle && (
            <span className="mt-0.5 block truncate text-xs text-muted-foreground">{subtitle}</span>
          )}
        </button>

        <div className="flex shrink-0 items-center gap-1.5">
          {dnc && (
            <span
              aria-label="Do not contact"
              title="Do not contact"
              className="size-2 rounded-full bg-destructive"
            />
          )}
          {phone && (
            <button
              type="button"
              aria-label={`Call ${displayName}`}
              title={dnc ? `Call ${phone} (Do not contact)` : `Call ${phone}`}
              onClick={(e) => {
                e.stopPropagation();
                doCall();
              }}
              className="flex size-8 items-center justify-center rounded-full border border-border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <Phone className="size-3.5" fill="currentColor" strokeWidth={0} />
            </button>
          )}
          <button
            type="button"
            aria-label="Assign owner"
            title="Assign owner"
            onClick={(e) => {
              e.stopPropagation();

              onOpenPanel();
            }}
            className="flex size-8 items-center justify-center rounded-full border border-border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <UserPlus className="size-3.5" />
          </button>
        </div>
      </div>

      <div className="mt-2.5 space-y-1.5">
        <p className="truncate text-xs text-muted-foreground">
          <span className="text-muted-foreground/80">Source:</span>{" "}
          {source || <span className="text-muted-foreground/50"> - </span>}
        </p>
        <p className="truncate text-xs text-muted-foreground">
          <span className="text-muted-foreground/80">Value:</span>{" "}
          {value ? (
            <span className="font-semibold text-foreground">{value}</span>
          ) : (
            <span className="text-muted-foreground/50"> - </span>
          )}
        </p>
        {tags.length > 0 && (
          <div className="flex flex-wrap gap-1 pt-0.5">
            {tags.slice(0, 3).map((tag) => (
              <span
                key={tag}
                className="rounded-md border border-border bg-secondary px-2 py-0.5 text-xs text-muted-foreground"
              >
                {tag}
              </span>
            ))}
            {tags.length > 3 && (
              <span className="px-1 py-0.5 text-xs text-muted-foreground">+{tags.length - 3}</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function oppCardEqual(prev: OpportunityCardProps, next: OpportunityCardProps): boolean {
  if (prev.draggable !== next.draggable || prev.className !== next.className) return false;
  const a = prev.opp;
  const b = next.opp;
  if (
    a.id !== b.id ||
    a.title !== b.title ||
    a.value !== b.value ||
    a.status !== b.status
  ) {
    return false;
  }
  const ca = a.contact;
  const cb = b.contact;
  if (ca === cb) return true;
  if (!ca || !cb) return false;
  return (
    ca.id === cb.id &&
    ca.full_name === cb.full_name &&
    ca.company === cb.company &&
    ca.phone === cb.phone &&
    ca.source === cb.source &&
    ca.dnc === cb.dnc &&
    ca.tags.length === cb.tags.length &&
    ca.tags.join("") === cb.tags.join("")
  );
}

export const OpportunityCard = React.memo(OpportunityCardInner, oppCardEqual);
