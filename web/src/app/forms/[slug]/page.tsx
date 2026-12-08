"use client";

import * as React from "react";
import { useParams, useSearchParams } from "next/navigation";
import { Check, Loader2, X } from "lucide-react";

import { PublicFormRenderer } from "@/components/forms/public-form-renderer";
import { isSafeHttpUrl } from "@/lib/scheduling-view";
import { allFields, publicFormsApi, type PublicForm } from "@/lib/forms-public";



type Step = "loading" | "error" | "form" | "done" | "disqualified";

function postToParent(message: Record<string, unknown>) {
  try {
    window.parent?.postMessage(message, "*");
  } catch {

  }
}

export default function PublicFormPage() {
  const params = useParams<{ slug: string }>();
  const searchParams = useSearchParams();
  const embed = searchParams.get("embed") === "1";

  const [step, setStep] = React.useState<Step>("loading");
  const [form, setForm] = React.useState<PublicForm | null>(null);
  const [errorMsg, setErrorMsg] = React.useState("");
  const [resultMessage, setResultMessage] = React.useState<string | null>(null);
  const [submitting, setSubmitting] = React.useState(false);
  const [submitError, setSubmitError] = React.useState("");
  const rootRef = React.useRef<HTMLDivElement | null>(null);

  const [retryNonce, setRetryNonce] = React.useState(0);

  React.useEffect(() => {
    let active = true;
    setStep("loading");
    setForm(null);
    setErrorMsg("");
    setSubmitError("");
    publicFormsApi
      .get(params.slug)
      .then((f) => {
        if (!active) return;
        setForm(f);
        setStep("form");
      })
      .catch(() => {
        if (!active) return;
        setErrorMsg("This form is unavailable.");
        setStep("error");
      });
    return () => {
      active = false;
    };
  }, [params.slug, retryNonce]);

  React.useEffect(() => {
    if (!embed || !rootRef.current) return;
    const el = rootRef.current;
    const send = () => postToParent({ type: "crm-form:resize", height: el.scrollHeight });
    send();
    const ro = new ResizeObserver(send);
    ro.observe(el);
    return () => ro.disconnect();
  }, [embed, step]);

  const initialValues = React.useMemo(() => {
    if (!form) return {};
    const values: Record<string, string> = {};
    for (const f of allFields(form.schema)) {
      if (f.type === "hidden") {
        const fromQuery = f.query_param ? searchParams.get(f.query_param) : null;
        if (fromQuery) values[f.key || f.id] = fromQuery;
        else if (f.default) values[f.key || f.id] = f.default;
      }
    }
    return values;

  }, [form]);

  async function handleSubmit(values: Record<string, string | string[]>, hp: string) {
    if (!form) return;
    setSubmitting(true);
    setSubmitError("");
    try {

      const result = await publicFormsApi.submit(params.slug, {
        values,


        hp,
      });
      if (result.redirect_url && isSafeHttpUrl(result.redirect_url)) {
        if (embed) postToParent({ type: "crm-form:redirect", url: result.redirect_url });
        else window.location.href = result.redirect_url;
        return;
      }
      setResultMessage(result.message);
      setStep(result.status === "disqualified" ? "disqualified" : "done");
    } catch {
      setSubmitError("Something went wrong submitting the form. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  const wrapperClass = embed
    ? "min-h-0 bg-transparent px-4 py-4"
    : "mx-auto flex min-h-screen w-full max-w-xl flex-col justify-center bg-background px-4 py-8 text-foreground sm:py-12";

  return (
    <div ref={rootRef} className={wrapperClass}>
      {step === "loading" && (
        <div className="flex items-center justify-center py-10">
          <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-5 animate-spin" aria-hidden="true" />
            Loading form…
          </p>
        </div>
      )}
      {step === "error" && (
        <div role="alert" className={embed ? "py-6 text-center" : "rounded-2xl bg-card px-6 py-8 text-center shadow-sm ring-1 ring-border"}>
          <p className="text-lg font-semibold text-foreground">Form unavailable</p>
          <p className="mt-1 text-sm text-muted-foreground">{errorMsg}</p>
          <button
            type="button"
            onClick={() => setRetryNonce((n) => n + 1)}
            className="mt-4 inline-flex min-h-[44px] items-center rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            Retry
          </button>
        </div>
      )}
      {step === "form" && form && (
        <div className={embed ? "" : "rounded-2xl bg-card p-6 shadow-sm ring-1 ring-border sm:p-8"}>
          {!embed && <h1 className="mb-4 text-lg font-semibold text-foreground">{form.name}</h1>}
          {submitError && (
            <p role="alert" className="mb-4 rounded-lg border border-destructive/40 bg-card px-4 py-3 text-sm text-destructive">
              {submitError}
            </p>
          )}
          <PublicFormRenderer
            schema={form.schema}
            submitLabel={form.submit_label}
            initialValues={initialValues}
            submitting={submitting}
            onSubmit={handleSubmit}
          />
        </div>
      )}
      {(step === "done" || step === "disqualified") && (
        <div className={embed ? "py-6 text-center" : "rounded-2xl bg-card px-6 py-8 text-center shadow-sm ring-1 ring-border"}>
          {step === "done" ? (
            <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-green-100">
              <Check className="size-6 text-green-600" aria-hidden="true" />
            </div>
          ) : (
            <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-muted">
              <X className="size-6 text-muted-foreground" aria-hidden="true" />
            </div>
          )}
          <h2 className="mt-4 text-lg font-bold text-foreground">
            {step === "done" ? "Thanks!" : "Thanks for your interest"}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">{resultMessage || (step === "done" ? "Your response has been received." : "We're not able to help with this right now.")}</p>
        </div>
      )}
    </div>
  );
}
