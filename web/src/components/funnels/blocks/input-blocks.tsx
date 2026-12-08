"use client";

import * as React from "react";
import {
  CircleDot,
  ListChecks,
  ChevronDownSquare,
  Type,
  AlignLeft,
  Mail,
  Phone,
  Plus,
  X,
} from "lucide-react";
import {
  type BlockDef,
  type BlockRenderProps,
  type InspectorProps,
  type RenderEntry,
  InspectorRow,
  TextField,
} from "./shared";

function str(v: unknown): string {
  return typeof v === "string" ? v : "";
}
interface Opt {
  value: string;
  label: string;
}
function opts(v: unknown): Opt[] {
  return Array.isArray(v) ? (v as Opt[]) : [];
}

const ChoiceRender: React.FC<BlockRenderProps> = ({
  props,
  mode,
  value,
  onChange,
}) => {
  const list = opts(props.options);
  const current = typeof value === "string" ? value : "";
  return (
    <div className="flex flex-col gap-2.5">
      {list.length === 0 && (
        <span className="text-sm opacity-50">Add options in the inspector</span>
      )}
      {list.map((o) => {
        const active = current === o.value;
        return (
          <button
            key={o.value}
            type="button"
            onClick={() => mode === "live" && onChange?.(o.value)}
            style={{
              borderColor: active ? "var(--funnel-primary)" : undefined,
              boxShadow: active ? "inset 0 0 0 1px var(--funnel-primary)" : undefined,
            }}
            className="flex w-full items-center gap-3 rounded-[var(--funnel-radius)] border border-current/15 px-4 py-3.5 text-left text-base font-medium transition hover:border-current/40"
          >
            <span
              className="grid size-5 shrink-0 place-items-center rounded-full border border-current/30"
              style={{
                background: active ? "var(--funnel-primary)" : "transparent",
              }}
            >
              {active && (
                <span
                  className="size-2 rounded-full"
                  style={{ background: "var(--funnel-button-text)" }}
                />
              )}
            </span>
            {o.label || o.value}
          </button>
        );
      })}
    </div>
  );
};

const MultiChoiceRender: React.FC<BlockRenderProps> = ({
  props,
  mode,
  value,
  onChange,
}) => {
  const list = opts(props.options);
  const current = Array.isArray(value) ? value : [];
  const toggle = (v: string) => {
    if (mode !== "live") return;
    const next = current.includes(v)
      ? current.filter((x) => x !== v)
      : [...current, v];
    onChange?.(next);
  };
  return (
    <div className="flex flex-col gap-2.5">
      {list.map((o) => {
        const active = current.includes(o.value);
        return (
          <button
            key={o.value}
            type="button"
            onClick={() => toggle(o.value)}
            style={{
              borderColor: active ? "var(--funnel-primary)" : undefined,
              boxShadow: active ? "inset 0 0 0 1px var(--funnel-primary)" : undefined,
            }}
            className="flex w-full items-center gap-3 rounded-[var(--funnel-radius)] border border-current/15 px-4 py-3.5 text-left text-base font-medium transition hover:border-current/40"
          >
            <span
              className="grid size-5 shrink-0 place-items-center rounded-[6px] border border-current/30"
              style={{ background: active ? "var(--funnel-primary)" : "transparent" }}
            >
              {active && (
                <svg viewBox="0 0 12 12" className="size-3" style={{ color: "var(--funnel-button-text)" }}>
                  <path d="M2 6l3 3 5-6" fill="none" stroke="currentColor" strokeWidth="2" />
                </svg>
              )}
            </span>
            {o.label || o.value}
          </button>
        );
      })}
    </div>
  );
};

const DropdownRender: React.FC<BlockRenderProps> = ({
  props,
  mode,
  value,
  onChange,
}) => {
  const list = opts(props.options);
  return (
    <select
      value={typeof value === "string" ? value : ""}
      disabled={mode === "edit"}
      onChange={(e) => onChange?.(e.target.value)}
      className="w-full rounded-[var(--funnel-radius)] border border-current/20 bg-transparent px-4 py-3.5 text-base outline-none"
    >
      <option value="">{str(props.placeholder) || "Select..."}</option>
      {list.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label || o.value}
        </option>
      ))}
    </select>
  );
};

function makeInput(
  kind: "text" | "email" | "tel" | "textarea",
  defaultPlaceholder: string
): React.FC<BlockRenderProps> {
  const Comp: React.FC<BlockRenderProps> = ({ props, mode, value, onChange }) => {
    const ph = str(props.placeholder) || str(props.label) || defaultPlaceholder;
    const common = {
      value: typeof value === "string" ? value : "",
      placeholder: ph,
      disabled: mode === "edit",
      onChange: (
        e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>
      ) => onChange?.(e.target.value),
      className:
        "w-full rounded-[var(--funnel-radius)] border border-current/20 bg-transparent px-4 py-3.5 text-base outline-none placeholder:opacity-50 focus:border-[var(--funnel-primary)]",
    };
    return (
      <div className="space-y-1.5">
        {str(props.label) && (
          <label className="text-sm font-medium opacity-80">
            {str(props.label)}
          </label>
        )}
        {kind === "textarea" ? (
          <textarea {...common} rows={4} />
        ) : (
          <input type={kind} {...common} />
        )}
      </div>
    );
  };
  return Comp;
}

function OptionsInspector({ props, onChange }: InspectorProps) {
  const list = opts(props.options);
  const setList = (next: Opt[]) => onChange("options", next);
  const setKey = (v: string) => onChange("key", v);
  return (
    <>
      <InspectorRow label="Answer key">
        <TextField
          value={str(props.key)}
          onChange={setKey}
          placeholder="e.g. property_type"
        />
      </InspectorRow>
      <div className="space-y-1.5">
        <span className="text-xs font-medium text-muted-foreground">Options</span>
        {list.map((o, i) => (
          <div key={i} className="flex items-center gap-1.5">
            <input
              value={o.label}
              placeholder="Label"
              onChange={(e) => {
                const next = [...list];
                next[i] = {
                  label: e.target.value,
                  value: o.value || slug(e.target.value),
                };
                setList(next);
              }}
              className="w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
            />
            <button
              type="button"
              onClick={() => setList(list.filter((_, j) => j !== i))}
              className="grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-muted"
              aria-label="Remove option"
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
        <button
          type="button"
          onClick={() =>
            setList([...list, { label: `Option ${list.length + 1}`, value: `opt_${list.length + 1}` }])
          }
          className="flex items-center gap-1.5 rounded-md px-2 py-1 text-sm font-medium text-primary hover:bg-primary/10"
        >
          <Plus className="size-4" /> Add option
        </button>
      </div>
    </>
  );
}

function slug(s: string): string {
  return s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "")
    .slice(0, 40);
}

function LabelKeyInspector({ props, onChange }: InspectorProps) {
  return (
    <>
      <InspectorRow label="Label">
        <TextField
          value={str(props.label)}
          onChange={(v) => onChange("label", v)}
          placeholder="Your answer"
        />
      </InspectorRow>
      <InspectorRow label="Answer key">
        <TextField
          value={str(props.key)}
          onChange={(v) => onChange("key", v)}
          placeholder="e.g. notes"
        />
      </InspectorRow>
      <InspectorRow label="Placeholder">
        <TextField
          value={str(props.placeholder)}
          onChange={(v) => onChange("placeholder", v)}
        />
      </InspectorRow>
    </>
  );
}

function CaptureFieldInspector({ props, onChange }: InspectorProps) {
  return (
    <>
      <InspectorRow label="Label">
        <TextField
          value={str(props.label)}
          onChange={(v) => onChange("label", v)}
        />
      </InspectorRow>
      <InspectorRow label="Contact field">
        <select
          value={str(props.contact_field) || "first_name"}
          onChange={(e) => onChange("contact_field", e.target.value)}
          className="w-full rounded-md border border-input bg-background px-2.5 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
        >
          <option value="first_name">First name</option>
          <option value="last_name">Last name</option>
          <option value="email">Email</option>
          <option value="phone">Phone</option>
          <option value="company">Company</option>
        </select>
      </InspectorRow>
      <InspectorRow label="Placeholder">
        <TextField
          value={str(props.placeholder)}
          onChange={(v) => onChange("placeholder", v)}
        />
      </InspectorRow>
    </>
  );
}

const TextInputRender = makeInput("text", "Type your answer");
const LongTextRender = makeInput("textarea", "Type your answer");
const EmailRender = makeInput("email", "you@example.com");
const PhoneRender = makeInput("tel", "Phone number");

export const INPUT_RENDERERS: Record<string, RenderEntry> = {
  choice: { Render: ChoiceRender, category: "input", isAnswerBlock: true },
  multi_choice: { Render: MultiChoiceRender, category: "input", isAnswerBlock: true },
  dropdown: { Render: DropdownRender, category: "input", isAnswerBlock: true },
  text_input: { Render: TextInputRender, category: "input", isAnswerBlock: true },
  long_text: { Render: LongTextRender, category: "input", isAnswerBlock: true },
  email_input: { Render: EmailRender, category: "input" },
  phone_input: { Render: PhoneRender, category: "input" },
};

export const INPUT_BLOCKS: BlockDef[] = [
  {
    type: "choice",
    label: "Single choice",
    icon: CircleDot,
    category: "input",
    isAnswerBlock: true,
    defaultProps: {
      key: "choice",
      options: [
        { value: "opt_1", label: "Option 1" },
        { value: "opt_2", label: "Option 2" },
      ],
    },
    Render: ChoiceRender,
    Inspector: OptionsInspector,
  },
  {
    type: "multi_choice",
    label: "Multi select",
    icon: ListChecks,
    category: "input",
    isAnswerBlock: true,
    defaultProps: {
      key: "multi_choice",
      options: [
        { value: "opt_1", label: "Option 1" },
        { value: "opt_2", label: "Option 2" },
      ],
    },
    Render: MultiChoiceRender,
    Inspector: OptionsInspector,
  },
  {
    type: "dropdown",
    label: "Dropdown",
    icon: ChevronDownSquare,
    category: "input",
    isAnswerBlock: true,
    defaultProps: {
      key: "dropdown",
      placeholder: "Select...",
      options: [
        { value: "opt_1", label: "Option 1" },
        { value: "opt_2", label: "Option 2" },
      ],
    },
    Render: DropdownRender,
    Inspector: OptionsInspector,
  },
  {
    type: "text_input",
    label: "Short text",
    icon: Type,
    category: "input",
    isAnswerBlock: true,
    defaultProps: { key: "text", label: "", placeholder: "Type your answer" },
    Render: TextInputRender,
    Inspector: LabelKeyInspector,
  },
  {
    type: "long_text",
    label: "Long text",
    icon: AlignLeft,
    category: "input",
    isAnswerBlock: true,
    defaultProps: { key: "long_text", label: "", placeholder: "Type your answer" },
    Render: LongTextRender,
    Inspector: LabelKeyInspector,
  },
  {
    type: "email_input",
    label: "Email",
    icon: Mail,
    category: "input",
    defaultProps: { contact_field: "email", label: "Email", placeholder: "you@example.com" },
    Render: EmailRender,
    Inspector: CaptureFieldInspector,
  },
  {
    type: "phone_input",
    label: "Phone",
    icon: Phone,
    category: "input",
    defaultProps: { contact_field: "phone", label: "Phone", placeholder: "Phone number" },
    Render: PhoneRender,
    Inspector: CaptureFieldInspector,
  },
];
