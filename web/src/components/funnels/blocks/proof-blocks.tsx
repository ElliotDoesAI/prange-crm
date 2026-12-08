"use client";

import * as React from "react";
import {
  Quote,
  BarChart3,
  HelpCircle,
  CalendarDays,
  PartyPopper,
  ExternalLink,
  Plus,
  X,
} from "lucide-react";
import { substituteTokens } from "@/lib/funnels-public";
import {
  type BlockDef,
  type BlockRenderProps,
  type InspectorProps,
  type RenderEntry,
  InspectorRow,
  TextField,
  resolveText,
} from "./shared";

function str(v: unknown): string {
  return typeof v === "string" ? v : "";
}
function rows(v: unknown): Array<Record<string, string>> {
  return Array.isArray(v) ? (v as Array<Record<string, string>>) : [];
}

const TestimonialRender: React.FC<BlockRenderProps> = ({ props, mode, tokens }) => (
  <figure className="rounded-[var(--funnel-radius)] border border-current/10 bg-current/[0.03] p-5">
    <Quote className="mb-2 size-5 opacity-40" />
    <blockquote className="text-base italic leading-relaxed">
      {resolveText(props.quote, mode, tokens, substituteTokens)}
    </blockquote>
    {str(props.author) && (
      <figcaption className="mt-3 text-sm font-medium opacity-70">
        - {str(props.author)}
      </figcaption>
    )}
  </figure>
);
function TestimonialInspector({ props, onChange }: InspectorProps) {
  return (
    <>
      <InspectorRow label="Quote">
        <textarea
          value={str(props.quote)}
          onChange={(e) => onChange("quote", e.target.value)}
          rows={3}
          className="w-full rounded-md border border-input bg-background px-2.5 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
        />
      </InspectorRow>
      <InspectorRow label="Author">
        <TextField value={str(props.author)} onChange={(v) => onChange("author", v)} />
      </InspectorRow>
    </>
  );
}

const StatsRender: React.FC<BlockRenderProps> = ({ props }) => {
  const items = rows(props.items);
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {items.map((it, i) => (
        <div key={i} className="rounded-[var(--funnel-radius)] border border-current/10 p-3 text-center">
          <div className="text-2xl font-bold" style={{ color: "var(--funnel-primary)" }}>
            {it.value}
          </div>
          <div className="mt-0.5 text-xs opacity-70">{it.label}</div>
        </div>
      ))}
    </div>
  );
};

const FaqRender: React.FC<BlockRenderProps> = ({ props }) => {
  const items = rows(props.items);
  return (
    <div className="divide-y divide-current/10 rounded-[var(--funnel-radius)] border border-current/10">
      {items.map((it, i) => (
        <details key={i} className="group px-4 py-3">
          <summary className="cursor-pointer list-none text-sm font-medium">
            {it.question}
          </summary>
          <p className="mt-2 text-sm opacity-75">{it.answer}</p>
        </details>
      ))}
    </div>
  );
};

function RowsInspector(
  keyA: string,
  keyB: string,
  labelA: string,
  labelB: string
): React.FC<InspectorProps> {
  const Comp: React.FC<InspectorProps> = ({ props, onChange }) => {
    const items = rows(props.items);
    const setItems = (next: Array<Record<string, string>>) =>
      onChange("items", next);
    return (
      <div className="space-y-2">
        {items.map((it, i) => (
          <div key={i} className="space-y-1 rounded-md border border-input p-2">
            <input
              value={it[keyA] ?? ""}
              placeholder={labelA}
              onChange={(e) => {
                const next = [...items];
                next[i] = { ...it, [keyA]: e.target.value };
                setItems(next);
              }}
              className="w-full rounded border border-input bg-background px-2 py-1 text-sm outline-none focus:ring-2 focus:ring-ring"
            />
            <div className="flex items-center gap-1.5">
              <input
                value={it[keyB] ?? ""}
                placeholder={labelB}
                onChange={(e) => {
                  const next = [...items];
                  next[i] = { ...it, [keyB]: e.target.value };
                  setItems(next);
                }}
                className="w-full rounded border border-input bg-background px-2 py-1 text-sm outline-none focus:ring-2 focus:ring-ring"
              />
              <button
                type="button"
                onClick={() => setItems(items.filter((_, j) => j !== i))}
                className="grid size-6 shrink-0 place-items-center rounded text-muted-foreground hover:bg-muted"
                aria-label="Remove"
              >
                <X className="size-3.5" />
              </button>
            </div>
          </div>
        ))}
        <button
          type="button"
          onClick={() => setItems([...items, { [keyA]: "", [keyB]: "" }])}
          className="flex items-center gap-1.5 rounded-md px-2 py-1 text-sm font-medium text-primary hover:bg-primary/10"
        >
          <Plus className="size-4" /> Add row
        </button>
      </div>
    );
  };
  return Comp;
}

const CalendarRender: React.FC<BlockRenderProps> = ({ props }) => (
  <div className="rounded-[var(--funnel-radius)] border border-dashed border-current/25 p-5 text-center">
    <CalendarDays className="mx-auto mb-2 size-6 opacity-50" />
    <p className="text-sm font-medium">Booking calendar</p>
    <p className="mt-0.5 text-xs opacity-60">
      {str(props.calendar_slug)
        ? `Calendar: ${str(props.calendar_slug)}`
        : "Set a calendar slug in the inspector"}
    </p>
  </div>
);
function CalendarInspector({ props, onChange }: InspectorProps) {
  return (
    <InspectorRow label="Calendar slug">
      <TextField
        value={str(props.calendar_slug)}
        onChange={(v) => onChange("calendar_slug", v)}
        placeholder="e.g. discovery-call"
      />
    </InspectorRow>
  );
}

const ThankYouRender: React.FC<BlockRenderProps> = ({ props, mode, tokens }) => (
  <div className="py-6 text-center">
    <PartyPopper className="mx-auto mb-3 size-9" style={{ color: "var(--funnel-primary)" }} />
    <h2 className="text-2xl font-bold">
      {resolveText(props.headline, mode, tokens, substituteTokens) || "Thank you!"}
    </h2>
    {(str(props.body) || mode === "edit") && (
      <p className="mx-auto mt-2 max-w-sm text-base opacity-75">
        {resolveText(props.body, mode, tokens, substituteTokens) ||
          "We'll be in touch shortly."}
      </p>
    )}
  </div>
);
function ThankYouInspector({ props, onChange }: InspectorProps) {
  return (
    <>
      <InspectorRow label="Headline">
        <TextField value={str(props.headline)} onChange={(v) => onChange("headline", v)} />
      </InspectorRow>
      <InspectorRow label="Body">
        <textarea
          value={str(props.body)}
          onChange={(e) => onChange("body", e.target.value)}
          rows={2}
          className="w-full rounded-md border border-input bg-background px-2.5 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
        />
      </InspectorRow>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={!!props.confetti}
          onChange={(e) => onChange("confetti", e.target.checked)}
        />
        Confetti burst
      </label>
    </>
  );
}

const RedirectRender: React.FC<BlockRenderProps> = ({ props }) => (
  <div className="rounded-[var(--funnel-radius)] border border-dashed border-current/25 p-4 text-center text-sm">
    <ExternalLink className="mx-auto mb-1 size-5 opacity-50" />
    Redirects to{" "}
    <span className="font-medium">{str(props.url) || "a URL"}</span> on finish
  </div>
);
function RedirectInspector({ props, onChange }: InspectorProps) {
  return (
    <InspectorRow label="Redirect URL">
      <TextField
        value={str(props.url)}
        onChange={(v) => onChange("url", v)}
        placeholder="https://..."
      />
    </InspectorRow>
  );
}

export const PROOF_RENDERERS: Record<string, RenderEntry> = {
  testimonial: { Render: TestimonialRender, category: "social_proof" },
  stats: { Render: StatsRender, category: "social_proof" },
  faq: { Render: FaqRender, category: "social_proof" },
  calendar: { Render: CalendarRender, category: "ending" },
  thank_you: { Render: ThankYouRender, category: "ending" },
  redirect: { Render: RedirectRender, category: "ending" },
};

export const PROOF_BLOCKS: BlockDef[] = [
  {
    type: "testimonial",
    label: "Testimonial",
    icon: Quote,
    category: "social_proof",
    defaultProps: { quote: "", author: "" },
    Render: TestimonialRender,
    Inspector: TestimonialInspector,
  },
  {
    type: "stats",
    label: "Stats",
    icon: BarChart3,
    category: "social_proof",
    defaultProps: {
      items: [

      ],
    },
    Render: StatsRender,
    Inspector: RowsInspector("label", "value", "Label", "Value"),
  },
  {
    type: "faq",
    label: "FAQ",
    icon: HelpCircle,
    category: "social_proof",
    defaultProps: {
      items: [{ question: "How does it work?", answer: "It's simple." }],
    },
    Render: FaqRender,
    Inspector: RowsInspector("question", "answer", "Question", "Answer"),
  },
  {
    type: "calendar",
    label: "Calendar",
    icon: CalendarDays,
    category: "ending",
    defaultProps: { calendar_slug: "" },
    Render: CalendarRender,
    Inspector: CalendarInspector,
  },
  {
    type: "thank_you",
    label: "Thank you",
    icon: PartyPopper,
    category: "ending",
    defaultProps: {
      headline: "Thank you!",
      body: "We'll be in touch shortly.",
      confetti: true,
    },
    Render: ThankYouRender,
    Inspector: ThankYouInspector,
  },
  {
    type: "redirect",
    label: "Redirect",
    icon: ExternalLink,
    category: "ending",
    defaultProps: { url: "" },
    Render: RedirectRender,
    Inspector: RedirectInspector,
  },
];
