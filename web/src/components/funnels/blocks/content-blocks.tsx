"use client";

import * as React from "react";
import {
  Heading1,
  Pilcrow,
  Image as ImageIcon,
  Video,
  MousePointerClick,
  StretchVertical,
  Minus,
} from "lucide-react";
import { substituteTokens } from "@/lib/funnels-public";
import {
  type BlockDef,
  type BlockRenderProps,
  type InspectorProps,
  type RenderEntry,
  EditableText,
  InspectorRow,
  TextField,
  buttonRadius,
  resolveText,
} from "./shared";

function str(v: unknown): string {
  return typeof v === "string" ? v : "";
}

const HeadlineRender: React.FC<BlockRenderProps> = ({
  props,
  mode,
  tokens,
  onEditProp,
}) => (
  <EditableText
    as="h1"
    mode={mode}
    value={resolveText(props.text, mode, tokens, substituteTokens)}
    onCommit={(v) => onEditProp?.("text", v)}
    placeholder="Your headline"
    className="text-2xl font-bold leading-tight tracking-tight sm:text-3xl"
  />
);

const ParagraphRender: React.FC<BlockRenderProps> = ({
  props,
  mode,
  tokens,
  onEditProp,
}) => (
  <EditableText
    as="p"
    mode={mode}
    value={resolveText(props.text, mode, tokens, substituteTokens)}
    onCommit={(v) => onEditProp?.("text", v)}
    placeholder="Add a supporting sentence"
    className="text-base leading-relaxed opacity-80"
  />
);

function TextInspector({ props, onChange }: InspectorProps) {
  return (
    <InspectorRow label="Text">
      <textarea
        value={str(props.text)}
        onChange={(e) => onChange("text", e.target.value)}
        rows={3}
        className="w-full rounded-md border border-input bg-background px-2.5 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
      />
    </InspectorRow>
  );
}

const ImageRender: React.FC<BlockRenderProps> = ({ props }) => {
  const url = str(props.url);
  if (!url)
    return (
      <div className="flex aspect-video w-full items-center justify-center rounded-[var(--funnel-radius)] border border-dashed border-current/20 text-sm opacity-50">
        Image
      </div>
    );

  return (
    <img
      src={url}
      alt={str(props.alt) || ""}
      className="w-full rounded-[var(--funnel-radius)] object-cover"
    />
  );
};

function UrlInspector({ props, onChange }: InspectorProps) {
  return (
    <InspectorRow label="URL">
      <TextField
        value={str(props.url)}
        onChange={(v) => onChange("url", v)}
        placeholder="https://..."
      />
    </InspectorRow>
  );
}

const VideoRender: React.FC<BlockRenderProps> = ({ props }) => {
  const url = str(props.url);
  if (!url)
    return (
      <div className="flex aspect-video w-full items-center justify-center rounded-[var(--funnel-radius)] border border-dashed border-current/20 text-sm opacity-50">
        Video
      </div>
    );
  const embed = toEmbed(url);
  if (embed)
    return (
      <div className="aspect-video w-full overflow-hidden rounded-[var(--funnel-radius)]">
        <iframe
          src={embed}
          className="h-full w-full"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
          allowFullScreen
          title="Video"
        />
      </div>
    );
  return (
    <video
      src={url}
      controls
      className="w-full rounded-[var(--funnel-radius)]"
    />
  );
};

function toEmbed(url: string): string | null {
  const yt = url.match(
    /(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([\w-]{11})/
  );
  if (yt) return `https://www.youtube.com/embed/${yt[1]}`;
  const vim = url.match(/vimeo\.com\/(?:video\/)?(\d+)/);
  if (vim) return `https://player.vimeo.com/video/${vim[1]}`;
  return null;
}

const ButtonRender: React.FC<BlockRenderProps> = ({
  props,
  mode,
  theme,
  onAction,
  tokens,
}) => {
  const label = resolveText(props.label, mode, tokens, substituteTokens);
  const action = str(props.action) || "next";
  return (
    <button
      type="button"
      onClick={() => {
        if (mode === "live") onAction?.(action);
      }}
      style={{
        background: "var(--funnel-primary)",
        color: "var(--funnel-button-text)",
        borderRadius: buttonRadius(theme),
      }}
      className="w-full px-6 py-3.5 text-center text-base font-semibold transition active:scale-[0.99]"
    >
      {label || "Continue"}
    </button>
  );
};

function ButtonInspector({ props, onChange }: InspectorProps) {
  return (
    <>
      <InspectorRow label="Label">
        <TextField
          value={str(props.label)}
          onChange={(v) => onChange("label", v)}
          placeholder="Continue"
        />
      </InspectorRow>
      <InspectorRow label="Action">
        <select
          value={str(props.action) || "next"}
          onChange={(e) => onChange("action", e.target.value)}
          className="w-full rounded-md border border-input bg-background px-2.5 py-1.5 text-sm outline-none focus:ring-2 focus:ring-ring"
        >
          <option value="next">Go to next step</option>
          <option value="submit">Submit / capture</option>
        </select>
      </InspectorRow>
    </>
  );
}

const SpacerRender: React.FC<BlockRenderProps> = () => (
  <div className="h-6 w-full" aria-hidden />
);
const DividerRender: React.FC<BlockRenderProps> = () => (
  <hr className="w-full border-current/15" />
);
const NoInspector: React.FC<InspectorProps> = () => (
  <p className="text-xs text-muted-foreground">No settings.</p>
);

export const CONTENT_RENDERERS: Record<string, RenderEntry> = {
  headline: { Render: HeadlineRender, category: "content" },
  paragraph: { Render: ParagraphRender, category: "content" },
  image: { Render: ImageRender, category: "media" },
  video: { Render: VideoRender, category: "media" },
  button: { Render: ButtonRender, category: "content" },
  spacer: { Render: SpacerRender, category: "content" },
  divider: { Render: DividerRender, category: "content" },
};

export const CONTENT_BLOCKS: BlockDef[] = [
  {
    type: "headline",
    label: "Headline",
    icon: Heading1,
    category: "content",
    defaultProps: { text: "Your headline goes here" },
    Render: HeadlineRender,
    Inspector: TextInspector,
  },
  {
    type: "paragraph",
    label: "Paragraph",
    icon: Pilcrow,
    category: "content",
    defaultProps: { text: "A short supporting sentence." },
    Render: ParagraphRender,
    Inspector: TextInspector,
  },
  {
    type: "image",
    label: "Image",
    icon: ImageIcon,
    category: "media",
    defaultProps: { url: "" },
    Render: ImageRender,
    Inspector: UrlInspector,
  },
  {
    type: "video",
    label: "Video",
    icon: Video,
    category: "media",
    defaultProps: { url: "" },
    Render: VideoRender,
    Inspector: UrlInspector,
  },
  {
    type: "button",
    label: "Button",
    icon: MousePointerClick,
    category: "content",
    defaultProps: { label: "Continue", action: "next" },
    Render: ButtonRender,
    Inspector: ButtonInspector,
  },
  {
    type: "spacer",
    label: "Spacer",
    icon: StretchVertical,
    category: "content",
    defaultProps: {},
    Render: SpacerRender,
    Inspector: NoInspector,
  },
  {
    type: "divider",
    label: "Divider",
    icon: Minus,
    category: "content",
    defaultProps: {},
    Render: DividerRender,
    Inspector: NoInspector,
  },
];
