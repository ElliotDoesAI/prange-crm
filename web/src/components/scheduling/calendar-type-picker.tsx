"use client";

import * as React from "react";
import {
  User,
  Repeat,
  GraduationCap,
  Users,
  CalendarDays,
  ListChecks,
  ChevronRight,
} from "lucide-react";

import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import type { CalendarType } from "@/lib/scheduling";

interface TypeCard {
  type: CalendarType;
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  desc: string;
  eg: string;
}

const PRIMARY: TypeCard[] = [
  {
    type: "personal",
    icon: User,
    title: "Personal booking",
    desc: "Schedules one-on-one meetings with a specific team member.",
    eg: "E.g.: Client meetings, private consultations.",
  },
  {
    type: "round_robin",
    icon: Repeat,
    title: "Round robin",
    desc: "Distributes appointments among team members in a rotating order.",
    eg: "E.g.: Sales calls, onboarding sessions.",
  },
  {
    type: "class",
    icon: GraduationCap,
    title: "Class booking",
    desc: "One host meets with multiple participants.",
    eg: "E.g.: Webinars, group training, online classes.",
  },
  {
    type: "collective",
    icon: Users,
    title: "Collective booking",
    desc: "Multiple hosts meet with one participant.",
    eg: "E.g.: Panel interviews, committee reviews.",
  },
];

const MORE: TypeCard[] = [
  {
    type: "event",
    icon: CalendarDays,
    title: "Event calendar",
    desc: "Single-host event slots shared via one public link.",
    eg: "E.g.: Open houses, demos, office hours.",
  },
  {
    type: "service_menu",
    icon: ListChecks,
    title: "Service menu",
    desc: "A menu of bookable services grouped under one calendar.",
    eg: "E.g.: Salon, clinic, field-service jobs.",
  },
];

function TypeCardButton({
  card,
  onPick,
}: {
  card: TypeCard;
  onPick: (t: CalendarType) => void;
}) {
  const Icon = card.icon;
  return (
    <button
      type="button"
      onClick={() => onPick(card.type)}
      className="group flex w-full gap-4 rounded-xl border border-border bg-card p-5 text-left transition-colors hover:border-primary/50 hover:bg-primary/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground group-hover:text-accent-text">
        <Icon className="size-5" />
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-foreground">
          {card.title}
        </span>
        <span className="mt-2 block text-sm leading-relaxed text-muted-foreground">
          {card.desc}
        </span>
        <span className="mt-1 block text-xs leading-relaxed text-muted-foreground">
          {card.eg}
        </span>
      </span>
    </button>
  );
}

export function CalendarTypePicker({
  open,
  onClose,
  onPick,
}: {
  open: boolean;
  onClose: () => void;
  onPick: (t: CalendarType) => void;
}) {
  const [showMore, setShowMore] = React.useState(false);

  React.useEffect(() => {
    if (open) setShowMore(false);
  }, [open]);

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] max-w-3xl overflow-y-auto p-5 sm:p-7">
        <DialogHeader>
          <DialogTitle className="text-xl">Choose calendar type</DialogTitle>
          <DialogDescription>Start with how your team takes appointments.</DialogDescription>
        </DialogHeader>

        <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
          {PRIMARY.map((c) => (
            <TypeCardButton key={c.type} card={c} onPick={onPick} />
          ))}
          {showMore &&
            MORE.map((c) => (
              <TypeCardButton key={c.type} card={c} onPick={onPick} />
            ))}
        </div>

        <button
          type="button"
          onClick={() => setShowMore((v) => !v)}
          aria-expanded={showMore}
          className="mt-1 inline-flex min-h-11 items-center gap-2 rounded-lg text-sm font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ChevronRight
            className={`size-4 transition-transform ${showMore ? "rotate-90" : ""}`}
          />
          {showMore ? "Show fewer types" : "Explore more types"}
        </button>
      </DialogContent>
    </Dialog>
  );
}
