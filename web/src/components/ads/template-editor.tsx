"use client";
import * as React from "react";
import { ChevronDown, ChevronRight, Code2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Switch } from "@/components/ui/switch";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { toast } from "@/components/ui/sonner";
import {
  AD_PROVIDERS,
  adsApi,
  adsApiMessage,
  PROVIDER_LABEL,
  type AdProvider,
  type AdTemplate,
} from "@/lib/ads";
export function TemplateEditor({
  open,
  template,
  onClose,
  onSaved,
}: {
  open: boolean;
  template: AdTemplate | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = React.useState("");
  const [vertical, setVertical] = React.useState("");
  const [provider, setProvider] = React.useState<AdProvider>("meta");
  const [description, setDescription] = React.useState("");
  const [active, setActive] = React.useState(true);
  const [headline, setHeadline] = React.useState("");
  const [primaryText, setPrimaryText] = React.useState("");
  const [creativeDesc, setCreativeDesc] = React.useState("");
  const [showJson, setShowJson] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const baseStructure = React.useRef<Record<string, unknown>>({});
  const [initial, setInitial] = React.useState({
    name: "",
    vertical: "",
    provider: "meta" as AdProvider,
    description: "",
    active: true,
    headline: "",
    primaryText: "",
    creativeDesc: "",
  });
  React.useEffect(() => {
    if (!open) return;
    if (template) {
      baseStructure.current = template.structure ?? {};
      const creative =
        (template.structure?.creative as Record<string, unknown>) ?? {};
      const seeded = {
        name: template.name,
        vertical: template.vertical ?? "",
        provider: template.provider,
        description: template.description ?? "",
        active: template.active,
        headline: (creative.headline as string) ?? "",
        primaryText: (creative.primary_text as string) ?? "",
        creativeDesc: (creative.description as string) ?? "",
      };
      setName(seeded.name);
      setVertical(seeded.vertical);
      setProvider(seeded.provider);
      setDescription(seeded.description);
      setActive(seeded.active);
      setHeadline(seeded.headline);
      setPrimaryText(seeded.primaryText);
      setCreativeDesc(seeded.creativeDesc);
      setInitial(seeded);
    } else {
      baseStructure.current = {};
      setName("");
      setVertical("");
      setProvider("meta");
      setDescription("");
      setActive(true);
      setHeadline("");
      setPrimaryText("");
      setCreativeDesc("");
      setInitial({
        name: "",
        vertical: "",
        provider: "meta",
        description: "",
        active: true,
        headline: "",
        primaryText: "",
        creativeDesc: "",
      });
    }
    setShowJson(false);
  }, [open, template]);
  const isDirty =
    JSON.stringify({
      name,
      vertical,
      provider,
      description,
      active,
      headline,
      primaryText,
      creativeDesc,
    }) !== JSON.stringify(initial);
  const guard = useDiscardGuard({
    isDirty,
    onClose,
    description: "Your template edits will be lost.",
  });
  const isSeed = template?.is_seed ?? false;
  const buildStructure = (): Record<string, unknown> => {
    const next = { ...baseStructure.current };
    const creative = {
      ...((next.creative as Record<string, unknown>) ?? {}),
      headline: headline || undefined,
      primary_text: primaryText || undefined,
      description: creativeDesc || undefined,
    };
    if (provider === "meta" || next.creative) {
      next.creative = creative;
    }
    return next;
  };
  const previewStructure = React.useMemo(
    () => JSON.stringify(buildStructure(), null, 2),
    [headline, primaryText, creativeDesc, provider, open, template],
  );
  const save = async () => {
    if (!name.trim()) {
      toast.error("Name is required");
      return;
    }
    setBusy(true);
    try {
      const structure = buildStructure();
      if (template) {
        await adsApi.updateTemplate(template.id, {
          name: name.trim(),
          vertical: vertical.trim() || null,
          provider,
          description: description.trim() || null,
          structure,
          active,
        });
        toast.success("Template saved");
      } else {
        await adsApi.createTemplate(
          {
            name: name.trim(),
            vertical: vertical.trim() || null,
            provider,
            description: description.trim() || null,
            structure,
            active,
          },
          true,
        );
        toast.success("Template created");
      }
      onSaved();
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
      title={template ? "Edit template" : "New template"}
      subtitle={
        template ? (
          <span className="flex items-center gap-2">
            <PillBadge tone="outline" size="sm">
              {PROVIDER_LABEL[template.provider]}
            </PillBadge>
            {template.shared && (
              <PillBadge tone="violet" size="sm">
                Shared library
              </PillBadge>
            )}
            {isSeed && (
              <PillBadge tone="primary" size="sm">
                Seed
              </PillBadge>
            )}
          </span>
        ) : (
          "Add a shared campaign template"
        )
      }
      footer={
        <>
          <Button
            variant="outline"
            size="sm"
            onClick={guard.requestClose}
            disabled={busy}
          >
            Cancel
          </Button>
          <Button size="sm" onClick={save} disabled={busy}>
            {busy ? "Saving…" : template ? "Save changes" : "Create template"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <section
          aria-label="Basics"
          className="space-y-3 rounded-xl border border-border bg-card p-4"
        >
          <h3 className="text-sm font-semibold text-foreground">Basics</h3>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="t-name">Name</Label>
              <Input
                id="t-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Landscaping - Lead-Gen (Meta)"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="t-vertical">Vertical</Label>
              <Input
                id="t-vertical"
                value={vertical}
                onChange={(e) => setVertical(e.target.value)}
                placeholder="landscaping"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label>Provider</Label>
            <SegmentedControl
              options={AD_PROVIDERS.map((p) => ({
                value: p,
                label: PROVIDER_LABEL[p],
              }))}
              value={provider}
              onValueChange={(v) => setProvider(v as AdProvider)}
              size="sm"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="t-desc">Description</Label>
            <textarea
              id="t-desc"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={2}
              placeholder="What this template is for + which hook it uses."
              className="w-full rounded-lg border border-input bg-transparent px-2.5 py-1.5 text-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            />
          </div>
        </section>

        <section
          aria-label="Creative copy"
          className="space-y-3 rounded-xl border border-border bg-card p-4"
        >
          <h3 className="text-sm font-semibold text-foreground">
            Creative copy
          </h3>
          <p className="text-xs text-muted-foreground">
            Use <code className="rounded bg-muted px-1">{"{{city}}"}</code>,{" "}
            <code className="rounded bg-muted px-1">{"{{company}}"}</code>,{" "}
            <code className="rounded bg-muted px-1">{"{{service}}"}</code>,{" "}
            <code className="rounded bg-muted px-1">{"{{offer}}"}</code> - they
            resolve from the launch wizard answers.
          </p>
          <div className="space-y-1.5">
            <Label htmlFor="t-headline">Headline</Label>
            <Input
              id="t-headline"
              value={headline}
              onChange={(e) => setHeadline(e.target.value)}
              placeholder="Ad headline"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="t-primary">Primary text</Label>
            <textarea
              id="t-primary"
              value={primaryText}
              onChange={(e) => setPrimaryText(e.target.value)}
              rows={6}
              placeholder="Describe {{service}} in {{city}}."
              className="w-full rounded-lg border border-input bg-transparent px-2.5 py-2 text-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="t-cdesc">Link description</Label>
            <Input
              id="t-cdesc"
              value={creativeDesc}
              onChange={(e) => setCreativeDesc(e.target.value)}
              placeholder="Learn about {{service}} from {{company}}."
            />
          </div>
        </section>

        <section
          aria-label="Visibility and save"
          className="space-y-3 rounded-xl border border-border bg-card p-4"
        >
          <h3 className="text-sm font-semibold text-foreground">Visibility</h3>
          <div className="flex items-center justify-between">
            <div>
              <Label>Active</Label>
              <p className="text-xs text-muted-foreground">
                Inactive templates are hidden from the launch wizard.
              </p>
            </div>
            <Switch
              checked={active}
              onCheckedChange={setActive}
              aria-label="Active"
            />
          </div>
        </section>

        <section
          aria-label="Advanced"
          className="rounded-xl border border-border bg-card p-4"
        >
          <button
            type="button"
            onClick={() => setShowJson((s) => !s)}
            className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground hover:text-foreground"
          >
            {showJson ? (
              <ChevronDown className="size-3.5" />
            ) : (
              <ChevronRight className="size-3.5" />
            )}
            <Code2 className="size-3.5" /> Advanced - stored structure
          </button>
          {showJson && (
            <pre className="mt-2 max-h-72 overflow-auto rounded-lg border border-border bg-muted/40 p-3 text-xs leading-relaxed text-foreground">
              {previewStructure}
            </pre>
          )}
        </section>
      </div>
      <ConfirmDialog {...guard.dialogProps} />
    </SlideOverPanel>
  );
}
