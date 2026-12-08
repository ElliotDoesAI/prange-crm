"use client";
import * as React from "react";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Plug,
  Rocket,
  ShieldAlert,
  Loader2,
  CheckCircle2,
  XCircle,
  Plus,
  Sparkles,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PillBadge } from "@/components/ui/pill-badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import {
  AD_PROVIDERS,
  adsApi,
  adsApiMessage,
  centsToDollars,
  dollarsToCents,
  extractMergeFields,
  formatCents,
  isLaunchPending,
  LAUNCH_TONE,
  mergeFieldLabel,
  MERGE_FIELD_META,
  PROVIDER_LABEL,
  resolveTokens,
  templateBudgetCents,
  templateCopy,
  humanizeLaunchStatus,
  type AdConnection,
  type AdLaunch,
  type AdProvider,
  type AdTemplate,
} from "@/lib/ads";
type Step = 0 | 1 | 2 | 3;
const STEP_LABELS = ["Account", "Template", "Details", "Review"];
export function LaunchWizard({
  open,
  connections,
  templates,
  onClose,
  onLaunched,
  onConnectionsChanged,
}: {
  open: boolean;
  connections: AdConnection[];
  templates: AdTemplate[];
  onClose: () => void;
  onLaunched: () => void;
  onConnectionsChanged: () => void;
}) {
  const [step, setStep] = React.useState<Step>(0);
  const [connectionId, setConnectionId] = React.useState<string | null>(null);
  const [templateId, setTemplateId] = React.useState<string | null>(null);
  const [name, setName] = React.useState("");
  const [answers, setAnswers] = React.useState<Record<string, string>>({});
  const [budgetCents, setBudgetCents] = React.useState(0);
  const [submitting, setSubmitting] = React.useState(false);
  const [launch, setLaunch] = React.useState<AdLaunch | null>(null);
  React.useEffect(() => {
    if (!open) return;
    setStep(0);
    setConnectionId(connections[0]?.id ?? null);
    setTemplateId(null);
    setName("");
    setAnswers({});
    setBudgetCents(5000);
    setSubmitting(false);
    setLaunch(null);
  }, [open, connections]);
  const connection = connections.find((c) => c.id === connectionId) ?? null;
  const provider: AdProvider = connection?.provider ?? "meta";
  const template = templates.find((t) => t.id === templateId) ?? null;
  const providerTemplates = templates.filter((t) => t.provider === provider);
  const shownTemplates = providerTemplates.length
    ? providerTemplates
    : templates;
  const mergeFields = React.useMemo(
    () =>
      template
        ? extractMergeFields(template.structure).filter(
            (key) => !key.startsWith("utm_"),
          )
        : [],
    [template],
  );
  React.useEffect(() => {
    if (!template) return;
    const b = templateBudgetCents(template.structure);
    if (b) setBudgetCents(b);
  }, [template]);
  const canNext =
    step === 0
      ? !!connectionId
      : step === 1
        ? !!templateId
        : step === 2
          ? budgetCents > 0 &&
            mergeFields.every((f) => (answers[f] ?? "").trim().length > 0)
          : true;
  const submit = async () => {
    if (!connectionId || !template) return;
    setSubmitting(true);
    try {
      const created = await adsApi.createLaunch({
        connection_id: connectionId,
        template_id: template.id,
        provider,
        name: name.trim() || `${template.name} - ${answers.city ?? "launch"}`,
        budget_cents: budgetCents,
        answers,
      });
      setLaunch(created);
      setStep(3);
      onLaunched();
      toast.success("Launch submitted - building PAUSED objects");
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setSubmitting(false);
    }
  };
  React.useEffect(() => {
    if (!launch || !isLaunchPending(launch.status)) return;
    let cancelled = false;
    const t = setInterval(async () => {
      try {
        const fresh = await adsApi.getLaunch(launch.id);
        if (cancelled) return;
        setLaunch(fresh);
        if (!isLaunchPending(fresh.status)) {
          clearInterval(t);
          onLaunched();
        }
      } catch {}
    }, 2500);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, [launch, onLaunched]);
  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title="Launch a campaign"
      subtitle={
        <span className="flex items-center gap-1.5">
          <ShieldAlert className="size-3.5 text-violet-600" />
          Launches PAUSED - you activate in Ads Manager
        </span>
      }
      footer={
        launch ? (
          <Button size="sm" onClick={onClose}>
            Done
          </Button>
        ) : (
          <WizardFooter
            step={step}
            canNext={canNext}
            submitting={submitting}
            onBack={() => setStep((s) => Math.max(0, s - 1) as Step)}
            onNext={() => setStep((s) => Math.min(3, s + 1) as Step)}
            onSubmit={submit}
          />
        )
      }
    >
      {!launch && <StepRail step={step} />}

      <div className="mt-4 space-y-5">
        {launch ? (
          <LaunchResult launch={launch} />
        ) : step === 0 ? (
          <ConnectionStep
            connections={connections}
            value={connectionId}
            onChange={setConnectionId}
            onConnected={(c) => {
              setConnectionId(c.id);
              onConnectionsChanged();
            }}
          />
        ) : step === 1 ? (
          <TemplateStep
            templates={shownTemplates}
            value={templateId}
            onChange={setTemplateId}
          />
        ) : step === 2 ? (
          <AnswersStep
            template={template}
            mergeFields={mergeFields}
            answers={answers}
            onAnswer={(k, v) => setAnswers((a) => ({ ...a, [k]: v }))}
            budgetCents={budgetCents}
            onBudget={setBudgetCents}
            name={name}
            onName={setName}
            provider={provider}
          />
        ) : (
          <ReviewStep
            connection={connection}
            template={template}
            answers={answers}
            budgetCents={budgetCents}
            name={name}
          />
        )}
      </div>
    </SlideOverPanel>
  );
}
function StepRail({ step }: { step: Step }) {
  return (
    <ol className="flex items-center gap-1.5 text-xs">
      {STEP_LABELS.map((label, i) => {
        const done = i < step;
        const current = i === step;
        return (
          <React.Fragment key={label}>
            <li className="flex items-center gap-1.5">
              <span
                className={cn(
                  "flex size-5 items-center justify-center rounded-full text-xs font-bold",
                  done
                    ? "bg-success-bg text-success"
                    : current
                      ? "bg-primary text-white"
                      : "bg-muted text-muted-foreground",
                )}
              >
                {done ? <Check className="size-3" /> : i + 1}
              </span>
              <span
                className={cn(
                  "font-medium",
                  current ? "text-foreground" : "text-muted-foreground",
                )}
              >
                {label}
              </span>
            </li>
            {i < STEP_LABELS.length - 1 && (
              <li className="h-px w-4 bg-border" aria-hidden />
            )}
          </React.Fragment>
        );
      })}
    </ol>
  );
}
function WizardFooter({
  step,
  canNext,
  submitting,
  onBack,
  onNext,
  onSubmit,
}: {
  step: Step;
  canNext: boolean;
  submitting: boolean;
  onBack: () => void;
  onNext: () => void;
  onSubmit: () => void;
}) {
  return (
    <>
      {step > 0 && (
        <Button
          variant="outline"
          size="sm"
          onClick={onBack}
          disabled={submitting}
        >
          <ChevronLeft className="size-4" /> Back
        </Button>
      )}
      {step < 3 ? (
        <Button size="sm" onClick={onNext} disabled={!canNext}>
          Next <ChevronRight className="size-4" />
        </Button>
      ) : (
        <>
          <Button size="sm" onClick={onSubmit} disabled={submitting}>
            {submitting ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <Rocket className="size-4" />
            )}
            Launch PAUSED
          </Button>

        </>
      )}
    </>
  );
}
function ConnectionStep({
  connections,
  value,
  onChange,
  onConnected,
}: {
  connections: AdConnection[];
  value: string | null;
  onChange: (id: string) => void;
  onConnected: (c: AdConnection) => void;
}) {
  const [connecting, setConnecting] = React.useState(connections.length === 0);
  if (connecting) {
    return (
      <ConnectCard
        onCancel={connections.length ? () => setConnecting(false) : undefined}
        onConnected={(c) => {
          setConnecting(false);
          onConnected(c);
        }}
      />
    );
  }
  return (
    <div className="space-y-3">
      <section
        aria-label="Ad account"
        className="space-y-2 rounded-xl border border-border bg-card p-4"
      >
        <h3 className="text-sm font-semibold text-foreground">
          Which ad account launches this?
        </h3>
        <div className="space-y-2">
          {connections.map((c) => {
            const active = c.id === value;
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => onChange(c.id)}
                className={cn(
                  "flex w-full items-center justify-between gap-3 rounded-lg border p-3 text-left transition-colors",
                  active
                    ? "border-primary bg-primary/5 ring-1 ring-primary"
                    : "border-border hover:bg-muted/50",
                )}
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-foreground">
                    {c.name || `${PROVIDER_LABEL[c.provider]} account`}
                  </p>
                  <p className="truncate text-xs text-muted-foreground">
                    {c.provider === "meta"
                      ? c.ad_account_id || "No ad account id"
                      : c.customer_id || "No customer id"}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <PillBadge tone="outline" size="sm">
                    {PROVIDER_LABEL[c.provider]}
                  </PillBadge>
                  {!c.has_token && (
                    <PillBadge tone="warning" size="sm">
                      No token
                    </PillBadge>
                  )}
                  {active && <Check className="size-4 text-primary" />}
                </div>
              </button>
            );
          })}
        </div>
      </section>
      <Button variant="outline" size="sm" onClick={() => setConnecting(true)}>
        <Plus className="size-4" /> Connect another account
      </Button>
    </div>
  );
}
export function ConnectCard({
  onConnected,
  onCancel,
}: {
  onConnected: (c: AdConnection) => void;
  onCancel?: () => void;
}) {
  const [provider, setProvider] = React.useState<AdProvider>("meta");
  const [name, setName] = React.useState("");
  const [adAccountId, setAdAccountId] = React.useState("");
  const [pageId, setPageId] = React.useState("");
  const [pixelId, setPixelId] = React.useState("");
  const [customerId, setCustomerId] = React.useState("");
  const [token, setToken] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [manual, setManual] = React.useState(false);
  const [connectingMeta, setConnectingMeta] = React.useState(false);
  const [connectingGoogle, setConnectingGoogle] = React.useState(false);
  const connectMeta = async () => {
    setConnectingMeta(true);
    try {
      const { url } = await adsApi.getMetaOauthUrl();
      window.location.href = url;
    } catch (err) {
      toast.error(adsApiMessage(err));
      setConnectingMeta(false);
    }
  };
  const connectGoogle = async () => {
    setConnectingGoogle(true);
    try {
      const { url } = await adsApi.getGoogleOauthUrl();
      window.location.href = url;
    } catch (err) {
      toast.error(adsApiMessage(err));
      setConnectingGoogle(false);
    }
  };
  const save = async () => {
    setBusy(true);
    try {
      const c = await adsApi.createConnection({
        provider,
        name: name.trim() || null,
        ad_account_id: provider === "meta" ? adAccountId.trim() || null : null,
        page_id: provider === "meta" ? pageId.trim() || null : null,
        pixel_id: provider === "meta" ? pixelId.trim() || null : null,
        customer_id: provider === "google" ? customerId.trim() || null : null,
        access_token: token.trim() || null,
      });
      toast.success("Ad account connected");
      onConnected(c);
    } catch (err) {
      toast.error(adsApiMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-4 rounded-lg border border-dashed border-border p-4">
      <div className="flex items-center gap-2">
        <Plug className="size-4 text-primary" />
        <p className="text-sm font-semibold text-foreground">
          Connect an ad account
        </p>

      </div>

      <SegmentedControl
        options={AD_PROVIDERS.map((p) => ({
          value: p,
          label: PROVIDER_LABEL[p],
        }))}
        value={provider}
        onValueChange={(v) => {
          setProvider(v as AdProvider);
          setManual(false);
        }}
        size="sm"
      />

      {provider === "meta" && !manual && (
        <div className="space-y-3">
          <div className="rounded-lg border border-border bg-muted/30 p-3">
            <p className="text-sm font-medium text-foreground">
              Connect your client&apos;s Meta ad account
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              They sign in to Facebook and approve access - then pick their ad
              account, Page, and pixel. No tokens to copy.
            </p>
          </div>
          <Button
            onClick={connectMeta}
            disabled={connectingMeta}
            className="w-full"
          >
            {connectingMeta ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <Plug className="size-4" />
            )}
            Connect with Meta
          </Button>
          <button
            type="button"
            onClick={() => setManual(true)}
            className="w-full text-center text-xs text-muted-foreground underline-offset-2 hover:underline"
          >
            Or enter an ad account id + token manually
          </button>
          {onCancel && (
            <div className="flex justify-end">
              <Button
                variant="outline"
                size="sm"
                onClick={onCancel}
                disabled={connectingMeta}
              >
                Cancel
              </Button>
            </div>
          )}
        </div>
      )}

      {provider === "google" && !manual && (
        <div className="space-y-3">
          <div className="rounded-lg border border-border bg-muted/30 p-3">
            <p className="text-sm font-medium text-foreground">
              Connect your client&apos;s Google Ads account
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              They sign in to Google and approve access - then pick their ad
              account (and conversion action). No customer id to type.
            </p>
          </div>
          <Button
            onClick={connectGoogle}
            disabled={connectingGoogle}
            className="w-full"
          >
            {connectingGoogle ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <Plug className="size-4" />
            )}
            Connect with Google
          </Button>
          <button
            type="button"
            onClick={() => setManual(true)}
            className="w-full text-center text-xs text-muted-foreground underline-offset-2 hover:underline"
          >
            Or enter a customer id manually
          </button>
          {onCancel && (
            <div className="flex justify-end">
              <Button
                variant="outline"
                size="sm"
                onClick={onCancel}
                disabled={connectingGoogle}
              >
                Cancel
              </Button>
            </div>
          )}
        </div>
      )}

      {manual && (
        <>
          <div className="space-y-1.5">
            <Label htmlFor="conn-name">Label</Label>
            <Input
              id="conn-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={
                provider === "meta" ? "Workspace - Meta" : "Workspace - Google"
              }
            />
          </div>

          {provider === "meta" ? (
            <>
              <div className="space-y-1.5">
                <Label htmlFor="conn-acct">Ad account id</Label>
                <Input
                  id="conn-acct"
                  value={adAccountId}
                  onChange={(e) => setAdAccountId(e.target.value)}
                  placeholder="Meta ad account ID"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="conn-page">Page id</Label>
                  <Input
                    id="conn-page"
                    value={pageId}
                    onChange={(e) => setPageId(e.target.value)}
                    placeholder="optional"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="conn-pixel">Pixel id</Label>
                  <Input
                    id="conn-pixel"
                    value={pixelId}
                    onChange={(e) => setPixelId(e.target.value)}
                    placeholder="optional"
                  />
                </div>
              </div>
            </>
          ) : (
            <div className="space-y-1.5">
              <Label htmlFor="conn-cust">Customer id</Label>
              <Input
                id="conn-cust"
                value={customerId}
                onChange={(e) => setCustomerId(e.target.value)}
                placeholder="Google customer ID"
              />
            </div>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="conn-token">
              {provider === "meta" ? "Access token" : "Access token (optional)"}
            </Label>
            <Input
              id="conn-token"
              type="password"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste your long-lived token"
            />
            <p className="text-xs text-muted-foreground">
              {provider === "meta"
                ? "Grab a long-lived token from Meta Business Settings → System Users → Generate token (ads_management + leads_retrieval scopes)."
                : "Leave blank to use the configured Google Ads connection."}
            </p>
          </div>

          <div className="flex justify-end gap-2">
            {manual && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setManual(false)}
                disabled={busy}
              >
                Back
              </Button>
            )}
            {onCancel && (
              <Button
                variant="outline"
                size="sm"
                onClick={onCancel}
                disabled={busy}
              >
                Cancel
              </Button>
            )}
            <Button size="sm" onClick={save} disabled={busy}>
              {busy ? "Connecting…" : "Connect"}
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
function TemplateStep({
  templates,
  value,
  onChange,
}: {
  templates: AdTemplate[];
  value: string | null;
  onChange: (id: string) => void;
}) {
  if (templates.length === 0) {
    return (
      <p className="rounded-lg border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
        No templates available yet. Create one in Ads → Templates.
      </p>
    );
  }
  return (
    <div className="space-y-3">
      <section
        aria-label="Campaign template"
        className="space-y-2 rounded-xl border border-border bg-card p-4"
      >
        <h3 className="text-sm font-semibold text-foreground">
          Which playbook builds it?
        </h3>
        <div className="grid gap-2.5 sm:grid-cols-2">
          {templates.map((t) => {
            const active = t.id === value;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => onChange(t.id)}
                className={cn(
                  "flex h-full flex-col gap-2 rounded-lg border p-3 text-left transition-colors",
                  active
                    ? "border-primary bg-primary/5 ring-1 ring-primary"
                    : "border-border hover:bg-muted/50",
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="text-sm font-semibold leading-snug text-foreground">
                    {t.name}
                  </p>
                  {active && <Check className="size-4 shrink-0 text-primary" />}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <PillBadge tone="outline" size="sm">
                    {PROVIDER_LABEL[t.provider]}
                  </PillBadge>
                  {t.vertical && (
                    <PillBadge tone="primary" size="sm">
                      {t.vertical}
                    </PillBadge>
                  )}
                  {t.shared && (
                    <PillBadge tone="violet" size="sm">
                      Shared
                    </PillBadge>
                  )}
                </div>
                {t.description && (
                  <p className="line-clamp-3 text-xs text-muted-foreground">
                    {t.description}
                  </p>
                )}
              </button>
            );
          })}
        </div>
      </section>
    </div>
  );
}
function AnswersStep({
  template,
  mergeFields,
  answers,
  onAnswer,
  budgetCents,
  onBudget,
  name,
  onName,
  provider,
}: {
  template: AdTemplate | null;
  mergeFields: string[];
  answers: Record<string, string>;
  onAnswer: (k: string, v: string) => void;
  budgetCents: number;
  onBudget: (cents: number) => void;
  name: string;
  onName: (v: string) => void;
  provider: AdProvider;
}) {
  if (!template) return null;
  const copy = templateCopy(template.structure);
  return (
    <div className="space-y-4">
      <section
        aria-label="Campaign name"
        className="space-y-1.5 rounded-xl border border-border bg-card p-4"
      >
        <h3 className="text-sm font-semibold text-foreground">Name it</h3>
        <div className="space-y-1.5">
          <Label htmlFor="launch-name">Campaign name</Label>
          <Input
            id="launch-name"
            value={name}
            onChange={(e) => onName(e.target.value)}
            placeholder={`${template.name}`}
          />
        </div>
      </section>

      <section
        aria-label="Campaign details"
        className="space-y-3 rounded-xl border border-border bg-card p-4"
      >
        <h3 className="text-sm font-semibold text-foreground">
          Fill in the blanks
        </h3>
        <div className="space-y-3">
          {mergeFields.map((field) => {
            const meta = MERGE_FIELD_META[field];
            const multiline = meta?.multiline;
            return (
              <div key={field} className="space-y-1.5">
                <Label htmlFor={`f-${field}`}>{mergeFieldLabel(field)}</Label>
                {multiline ? (
                  <textarea
                    id={`f-${field}`}
                    value={answers[field] ?? ""}
                    onChange={(e) => onAnswer(field, e.target.value)}
                    placeholder={meta?.placeholder}
                    rows={2}
                    className="w-full rounded-lg border border-input bg-transparent px-2.5 py-1.5 text-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
                  />
                ) : (
                  <Input
                    id={`f-${field}`}
                    value={answers[field] ?? ""}
                    onChange={(e) => onAnswer(field, e.target.value)}
                    placeholder={meta?.placeholder}
                  />
                )}
                {meta?.help && (
                  <p className="text-xs text-muted-foreground">{meta.help}</p>
                )}
              </div>
            );
          })}
        </div>
      </section>

      <section
        aria-label="Budget"
        className="space-y-2 rounded-xl border border-border bg-card p-4"
      >
        <h3 className="text-sm font-semibold text-foreground">
          Set the daily cap
        </h3>
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label htmlFor="budget">Daily budget</Label>
            <span className="text-sm font-semibold tabular-nums text-foreground">
              {formatCents(budgetCents)}
              /day
            </span>
          </div>
          <input
            id="budget"
            type="number"
            min={0.01}
            step={0.01}
            value={centsToDollars(budgetCents)}
            onChange={(e) => onBudget(dollarsToCents(e.target.value))}
            className="w-full accent-primary"
          />
        </div>
      </section>

      {(copy.headline || copy.primary || copy.description) && (
        <div className="space-y-2 rounded-lg border border-border bg-muted/30 p-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {provider === "meta" ? "Ad preview" : "Search ad preview"}
          </p>
          {copy.headline && (
            <p className="text-sm font-semibold text-foreground">
              {resolveTokens(copy.headline, answers)}
            </p>
          )}
          {copy.primary && (
            <p className="whitespace-pre-wrap text-xs text-foreground/90">
              {resolveTokens(copy.primary, answers)}
            </p>
          )}
          {copy.description && (
            <p className="text-xs text-muted-foreground">
              {resolveTokens(copy.description, answers)}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
function ReviewStep({
  connection,
  template,
  answers,
  budgetCents,
  name,
}: {
  connection: AdConnection | null;
  template: AdTemplate | null;
  answers: Record<string, string>;
  budgetCents: number;
  name: string;
}) {
  return (
    <div className="space-y-4">
      <section
        aria-label="Review"
        className="space-y-2 rounded-xl border border-border bg-card p-4"
      >
        <h3 className="text-sm font-semibold text-foreground">
          Check it before it builds
        </h3>
        <dl className="space-y-2 rounded-lg border border-border p-3 text-sm">
          <Row label="Account">
            {connection?.name ||
              (connection ? PROVIDER_LABEL[connection.provider] : " - ")}
          </Row>
          <Row label="Template">{template?.name ?? " - "}</Row>
          <Row label="Campaign">{name.trim() || template?.name || " - "}</Row>
          <Row label="Daily budget">{formatCents(budgetCents)}/day</Row>
          {answers.city && <Row label="Geo">{answers.city}</Row>}
          {answers.company && <Row label="Business">{answers.company}</Row>}
          {answers.destination_url && (
            <Row label="Destination">{answers.destination_url}</Row>
          )}
        </dl>
      </section>

      <div className="space-y-1.5 rounded-xl border border-rule-strong bg-panel-2 p-4">
        <p className="flex items-center gap-2 text-sm font-bold text-foreground">
          <ShieldAlert className="size-4" /> This launches PAUSED
        </p>
        <p className="text-xs leading-relaxed text-muted-foreground">
          We build the entire campaign - campaign, ad set, creative, and ad -
          but every object is created <strong>PAUSED</strong>. Nothing spends a
          cent. You review it and flip it live yourself in the{" "}
          {connection?.provider === "google" ? "Google Ads" : "Meta Ads"}{" "}
          Manager.
        </p>
      </div>
    </div>
  );
}
function Row({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </dt>
      <dd className="min-w-0 max-w-[60%] truncate text-right text-sm text-foreground">
        {children}
      </dd>
    </div>
  );
}
function LaunchResult({ launch }: { launch: AdLaunch }) {
  const pending = isLaunchPending(launch.status);
  const failed = launch.status === "failed";
  return (
    <div className="space-y-4 text-center">
      <div className="flex flex-col items-center gap-3 py-4">
        {pending ? (
          <Loader2 className="size-10 animate-spin text-primary" />
        ) : failed ? (
          <XCircle className="size-10 text-destructive" />
        ) : (
          <CheckCircle2 className="size-10 text-success" />
        )}
        <div>
          <p className="text-base font-semibold text-foreground">
            {pending
              ? "Building your PAUSED campaign…"
              : failed
                ? "Launch failed"
                : "Campaign built - PAUSED"}
          </p>
          <p className="mt-1 text-sm text-muted-foreground">
            {pending
              ? "Creating campaign → ad set → creative → ad. This takes a few seconds."
              : failed
                ? launch.error ||
                  "Something went wrong. Check the account token and try again."
                : "Every object is PAUSED. Activate it in your Ads Manager when you're ready."}
          </p>
        </div>
        <PillBadge tone={LAUNCH_TONE[launch.status]} dot>
          {humanizeLaunchStatus(launch.status)}
        </PillBadge>
      </div>

      {!pending && !failed && Object.keys(launch.external_ids).length > 0 && (
        <dl className="space-y-1.5 rounded-lg border border-border p-3 text-left text-sm">
          {Object.entries(launch.external_ids).map(([k, v]) => (
            <Row key={k} label={k.replace(/_/g, " ")}>
              <span className="font-mono text-xs">{String(v)}</span>
            </Row>
          ))}
        </dl>
      )}
    </div>
  );
}
