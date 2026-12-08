"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  Eye,
  SlidersHorizontal,
  GitBranch,
  Palette,
  Share2,
  MessageSquare,
  Loader2,
  Check,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { PageToolbar } from "@/components/ui/page-toolbar";
import { MARKETING_TABS } from "@/lib/section-tabs";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { funnelsApi, isThemeV2, type FunnelDetail, type ThemeV2 } from "@/lib/funnels";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { useFunnelEditor } from "./use-funnel-editor";
import { PagesRail } from "./pages-rail";
import { PhoneFrame } from "./phone-frame";
import { BlockInspector } from "./block-inspector";
import { LogicPanel } from "./logic-panel";
import { ThemePanel } from "./theme-panel";
import { SharePanel } from "./share-panel";
import { MetricsTab } from "./metrics-tab";
import { ContactsTab } from "./contacts-tab";
import type { BlockTheme } from "@/components/funnels/blocks/registry";

type TopTab = "funnel" | "metrics" | "contacts";
type RightTab = "design" | "logic" | "theme" | "share";

const DEFAULT_THEME: ThemeV2 = {
  v: 2,
  colors: { primary: "#334155", bg: "#fafafa", text: "#0b1220", button_text: "#fafafa" },
  font: "inter",
  logo_url: null,
  radius: "lg",
};

const RIGHT_TABS: { value: RightTab; label: string; icon: React.ElementType }[] = [
  { value: "design", label: "Design", icon: SlidersHorizontal },
  { value: "logic", label: "Logic", icon: GitBranch },
  { value: "theme", label: "Theme", icon: Palette },
  { value: "share", label: "Share", icon: Share2 },
];

export function BuilderShell({
  initial,
  readOnly = false,
}: {
  initial: FunnelDetail;
  readOnly?: boolean;
}) {
  const router = useRouter();
  const editor = useFunnelEditor(initial);
  const [topTab, setTopTab] = React.useState<TopTab>("funnel");
  const [rightTab, setRightTab] = React.useState<RightTab>("design");
  const [nameDraft, setNameDraft] = React.useState(initial.name);
  const [previewBusy, setPreviewBusy] = React.useState(false);

  const guard = useDiscardGuard({
    isDirty: editor.dirty && !editor.saving,
    onClose: () => router.push("/dashboard/funnels"),
    description: "Your funnel edits will be lost.",
  });

  const funnel = editor.state.funnel;
  const openPreview = async () => {
    if (previewBusy) return;
    setPreviewBusy(true);
    try {
      const minted = await funnelsApi.createPreviewToken(funnel.id);
      window.open(minted.preview_path, "_blank", "noreferrer");
    } catch {

    } finally {
      setPreviewBusy(false);
    }
  };

  const published = funnel.status === "published";
  const theme: BlockTheme = (
    isThemeV2(funnel.theme)
      ? (funnel.theme as ThemeV2)
      : { ...DEFAULT_THEME, ...(funnel.theme as Partial<ThemeV2>) }
  ) as unknown as BlockTheme;

  return (
    <div className="flex h-full min-h-0 flex-col bg-background">

      <PageHeader title="Marketing" tabs={MARKETING_TABS} activeTab="Funnels" />

      <PageToolbar
        className="shrink-0 border-b border-border bg-card px-4 py-2.5"
        left={
          <>
            <Button
              variant="ghost"
              size="icon"
              onClick={guard.requestClose}
              aria-label="Back to funnels"
            >
              <ArrowLeft className="size-4" />
            </Button>

            <input
              value={nameDraft}
              disabled={readOnly}
              onChange={(e) => setNameDraft(e.target.value)}
              onBlur={() => {
                if (nameDraft.trim() && nameDraft !== funnel.name)
                  editor.editFunnel({ name: nameDraft.trim() });
              }}
              data-testid="funnel-name"
              className="min-w-0 rounded-[10px] border border-transparent bg-transparent px-2 py-1 text-lg font-semibold outline-none hover:border-input focus:border-input"
            />

            <PillBadge tone={published ? "success" : "neutral"} data-testid="funnel-status">
              {published ? "Published" : "Draft"}
            </PillBadge>

            <SaveIndicator saving={editor.saving} dirty={editor.dirty} />
          </>
        }
        right={
          <>
            <SegmentedControl<TopTab>
              value={topTab}
              onValueChange={setTopTab}
              options={[
                { value: "funnel", label: "Funnel" },
                { value: "metrics", label: "Metrics" },
                { value: "contacts", label: "Contacts" },
              ]}
            />

            <Button
              variant="outline"
              size="sm"
              data-testid="preview-btn"
              disabled={previewBusy}
              onClick={() => void openPreview()}
            >
              <Eye className="mr-1.5 size-4" /> Preview
            </Button>

            {!readOnly &&
              (published ? (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void editor.unpublish()}
                  data-testid="unpublish-btn"
                >
                  Unpublish
                </Button>
              ) : (
                <Button size="sm" onClick={() => void editor.publish()} data-testid="publish-btn">
                  Publish
                </Button>
              ))}
          </>
        }
      />

      <div className="min-h-0 flex-1">
        {topTab === "metrics" ? (
          <MetricsTab funnelId={funnel.id} steps={editor.state.steps} />
        ) : topTab === "contacts" ? (
          <ContactsTab funnelId={funnel.id} />
        ) : (
          <div className="flex h-full min-h-0 flex-col lg:flex-row">

            <aside className="max-h-48 shrink-0 overflow-y-auto border-b border-border bg-card lg:max-h-none lg:w-[260px] lg:border-b-0 lg:border-r">
              <PagesRail editor={editor} />
            </aside>

            <main className="min-h-[480px] min-w-0 flex-1 bg-muted/30 lg:min-h-0">
              <PhoneFrame editor={editor} theme={theme} />
            </main>

            <aside className="flex max-h-[60vh] w-full shrink-0 flex-col border-t border-border bg-card lg:max-h-none lg:w-[320px] lg:border-l lg:border-t-0">
              <div className="flex items-center gap-0.5 border-b border-border px-2 py-1.5">
                {RIGHT_TABS.map((t) => {
                  const Icon = t.icon;
                  return (
                    <button
                      key={t.value}
                      type="button"
                      onClick={() => setRightTab(t.value)}
                      data-testid={`right-tab-${t.value}`}
                      title={t.label}
                      className={cn(
                        "flex min-h-[44px] flex-1 flex-col items-center justify-center gap-0.5 rounded-lg border px-1 py-1.5 text-xs font-medium transition",
                        rightTab === t.value
                          ? "border-rule-strong bg-panel-3 text-foreground"
                          : "border-transparent text-muted-foreground hover:bg-muted"
                      )}
                    >
                      <Icon className="size-4" />
                      {t.label}
                    </button>
                  );
                })}
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">
                {rightTab === "design" && <BlockInspector editor={editor} />}
                {rightTab === "logic" && <LogicPanel editor={editor} />}
                {rightTab === "theme" && <ThemePanel editor={editor} />}
                {rightTab === "share" && <SharePanel editor={editor} />}
              </div>
            </aside>
          </div>
        )}
      </div>
      <ConfirmDialog {...guard.dialogProps} />
    </div>
  );
}

function SaveIndicator({ saving, dirty }: { saving: boolean; dirty: boolean }) {
  return (
    <span className="flex items-center gap-1 text-xs text-muted-foreground" data-testid="save-indicator">
      {saving ? (
        <>
          <Loader2 className="size-3.5 animate-spin" /> Saving
        </>
      ) : dirty ? (
        <>Unsaved</>
      ) : (
        <>
          <Check className="size-3.5" /> Saved
        </>
      )}
    </span>
  );
}
