"use client";

import * as React from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { ContentState } from "@/components/ui/content-state";
import { toast } from "@/components/ui/sonner";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { usePageData } from "@/lib/use-page-data";
import { formsApi, type FormDetail } from "@/lib/forms";
import { FormBuilder } from "@/components/forms/form-builder";
import { LogicEditor } from "@/components/forms/logic-editor";
import { FormSettings } from "@/components/forms/form-settings";
import { SharePanel } from "@/components/forms/share-panel";
import { SubmissionsTable } from "@/components/forms/submissions-table";
import { FormAnalytics } from "@/components/forms/form-analytics";

type Tab = "build" | "logic" | "settings" | "share" | "submissions" | "analytics";

export default function FormDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const formId = params.id;
  const initialTab = (searchParams.get("tab") as Tab) || "build";

  const [tab, setTab] = React.useState<Tab>(initialTab);
  const [reloadKey, setReloadKey] = React.useState(0);
  const [draft, setDraft] = React.useState<FormDetail | null>(null);
  const [dirty, setDirty] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [publishing, setPublishing] = React.useState(false);

  const guard = useDiscardGuard({
    isDirty: dirty,
    onClose: () => router.push("/dashboard/forms"),
    description: "Your form edits will be lost.",
  });

  const state = usePageData<FormDetail>({
    cacheKey: "app/dashboard/forms/[id]/page.tsx#detail",
    fetcher: () => formsApi.get(formId),
    deps: [formId, reloadKey],
  });

  React.useEffect(() => {
    if (state.status === "success") {
      setDraft(state.data);
      setDirty(false);
    }
  }, [state.status === "success" ? state.data : null]);

  const submissionsState = usePageData({
    cacheKey: "app/dashboard/forms/[id]/page.tsx#submissions",
    fetcher: () => formsApi.submissions(formId, { limit: 200 }),
    deps: [formId, reloadKey],
  });
  const analyticsState = usePageData({
    cacheKey: "app/dashboard/forms/[id]/page.tsx#analytics",
    fetcher: () => formsApi.analytics(formId),
    deps: [formId, reloadKey],
  });

  async function save() {
    if (!draft) return;
    setSaving(true);
    try {
      const echoed = await formsApi.update(formId, {
        name: draft.name,
        schema: draft.schema,
        settings: draft.settings,
      });
      setDraft(echoed);
      setDirty(false);
      toast.success("Form saved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Couldn't save form");
    } finally {
      setSaving(false);
    }
  }

  async function publish() {
    setPublishing(true);
    try {
      await save();
      const echoed = await formsApi.publish(formId);
      setDraft(echoed);
      toast.success("Form published");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Couldn't publish - check your fields");
    } finally {
      setPublishing(false);
    }
  }

  async function unpublish() {
    setPublishing(true);
    try {
      const echoed = await formsApi.unpublish(formId);
      setDraft(echoed);
      toast.success("Form unpublished");
    } finally {
      setPublishing(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-card px-4 py-3 sm:px-6">
        <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
          <Button variant="ghost" size="icon" onClick={guard.requestClose} aria-label="Back to forms">
            <ArrowLeft className="size-4" />
          </Button>
          {draft ? (
            <Input
              value={draft.name}
              onChange={(e) => {
                setDraft({ ...draft, name: e.target.value });
                setDirty(true);
              }}
              aria-label="Form name"
              className="max-w-xs border-transparent bg-transparent text-base font-semibold shadow-none hover:border-border focus-visible:border-ring"
            />
          ) : (
            <span className="text-base font-semibold">Form</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SegmentedControl
            value={tab}
            onValueChange={(v) => setTab(v as Tab)}
            aria-label="Form section"
            options={[
              { value: "build", label: "Build" },
              { value: "logic", label: "Logic" },
              { value: "settings", label: "Settings" },
              { value: "share", label: "Share" },
              { value: "submissions", label: "Submissions" },
              { value: "analytics", label: "Analytics" },
            ]}
          />
          <span className="text-xs text-muted-foreground" aria-live="polite">
            {saving ? "Saving…" : dirty ? "Unsaved changes" : "Saved"}
          </span>
          <Button variant="outline" onClick={() => setReloadKey((k) => k + 1)} disabled={saving || !dirty} title="Discard unsaved changes">
            Discard
          </Button>
          <Button variant="outline" onClick={save} disabled={saving || !dirty} data-testid="form-save" title={dirty ? "Save changes" : "No unsaved changes"}>
            {saving && <Loader2 className="size-4 animate-spin" />} {dirty ? "Save changes" : "Saved"}
          </Button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="w-full">
        <ContentState state={state} variant="card">
          {() =>
            draft && (
              <>
                {tab === "build" && (
                  <FormBuilder
                    schema={draft.schema}
                    onChange={(schema) => {
                      setDraft({ ...draft, schema });
                      setDirty(true);
                    }}
                  />
                )}
                {tab === "logic" && (
                  <LogicEditor
                    schema={draft.schema}
                    onChange={(schema) => {
                      setDraft({ ...draft, schema });
                      setDirty(true);
                    }}
                  />
                )}
                {tab === "settings" && (
                  <FormSettings
                    settings={draft.settings}
                    onChange={(settings) => {
                      setDraft({ ...draft, settings });
                      setDirty(true);
                    }}
                  />
                )}
                {tab === "share" && (
                  <SharePanel form={draft} onPublish={publish} onUnpublish={unpublish} publishing={publishing} />
                )}
                {tab === "submissions" && (
                  <ContentState
                    state={submissionsState}
                    variant="table"
                    empty={{ title: "No submissions yet" }}
                  >
                    {(rows) => <SubmissionsTable rows={rows} />}
                  </ContentState>
                )}
                {tab === "analytics" && (
                  <ContentState state={analyticsState} variant="card" empty={{ title: "No data yet" }}>
                    {(a) => <FormAnalytics analytics={a} />}
                  </ContentState>
                )}
              </>
            )
          }
        </ContentState>
        </div>
      </div>
      <ConfirmDialog {...guard.dialogProps} />
    </div>
  );
}
