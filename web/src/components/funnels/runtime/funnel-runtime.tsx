"use client";

import { isSafeHttpUrl } from "@/lib/scheduling-view";
import * as React from "react";
import dynamic from "next/dynamic";
import { ChevronLeft, Loader2 } from "lucide-react";
import {
  publicFunnelApi,
  sendFunnelEvents,
  substituteTokens,
  type PublicFunnel,
  type PublicStep,
  type BeaconEvent,
} from "@/lib/funnels-public";
import { SlideRenderer, type RenderBlock } from "@/components/funnels/slide-renderer";
import { themeVars, isAnswerBlock } from "@/components/funnels/blocks/renderers";

const Confetti = dynamic(() => import("./confetti").then((m) => m.Confetti), {
  ssr: false,
});
const CalendarBooking = dynamic(
  () => import("./calendar-booking").then((m) => m.CalendarBooking),
  { ssr: false }
);

type Contact = {
  first_name?: string;
  last_name?: string;
  email?: string;
  phone?: string;
  company?: string;
};

function detect(step: PublicStep | null) {
  const blocks = step?.config.blocks ?? [];
  const answerBlock = blocks.find((b) => isAnswerBlock(b.type, b.props));
  const captureFields = blocks.filter((b) => b.props?.contact_field);
  const calendar = blocks.find((b) => b.type === "calendar");
  const redirect = blocks.find((b) => b.type === "redirect");
  const isResult =
    step?.kind === "result" ||
    blocks.some((b) => b.type === "thank_you" || b.type === "redirect");
  const confetti = blocks.some(
    (b) => b.type === "thank_you" && b.props?.confetti
  );
  return { blocks, answerBlock, captureFields, calendar, redirect, isResult, confetti };
}

function device(): string {
  if (typeof window === "undefined") return "desktop";
  const w = window.innerWidth;
  return w < 768 ? "mobile" : w < 1024 ? "tablet" : "desktop";
}

export function FunnelRuntime({
  funnel,
  previewToken,
}: {
  funnel: PublicFunnel;
  previewToken?: string;
}) {
  const [sessionId, setSessionId] = React.useState<string | null>(null);
  const [step, setStep] = React.useState<PublicStep | null>(null);
  const [history, setHistory] = React.useState<PublicStep[]>([]);
  const [values, setValues] = React.useState<Record<string, string | string[]>>({});
  const [contact, setContact] = React.useState<Contact>({});
  const [answers, setAnswers] = React.useState<Record<string, string | string[]>>({});
  const [params, setParams] = React.useState<Record<string, unknown>>({});
  const [busy, setBusy] = React.useState(false);
  const [terminal, setTerminal] = React.useState(false);
  const [starting, setStarting] = React.useState(true);
  const [dir, setDir] = React.useState<"fwd" | "back">("fwd");

  const viewed = React.useRef<Set<string>>(new Set());
  const beaconQueue = React.useRef<BeaconEvent[]>([]);
  const finalizedRef = React.useRef(false);

  const theme = funnel.theme;

  const flushBeacons = React.useCallback(() => {
    if (!sessionId || beaconQueue.current.length === 0) return;
    const batch = beaconQueue.current.splice(0, beaconQueue.current.length);
    sendFunnelEvents(sessionId, batch);
  }, [sessionId]);

  const markView = React.useCallback(
    (s: PublicStep | null) => {
      if (!s || viewed.current.has(s.id)) return;
      viewed.current.add(s.id);
      beaconQueue.current.push({ kind: "view", step_id: s.id, device: device() });

      flushBeacons();
    },
    [flushBeacons]
  );

  React.useEffect(() => {
    let alive = true;
    const search =
      typeof window !== "undefined" ? window.location.search : "";
    const sp = new URLSearchParams(search);
    const p: Record<string, string> = {};

    sp.forEach((v, k) => {
      p[k] = v;

    });
    setParams(p);

    void (async () => {
      try {
        const res = await publicFunnelApi.startSession(
          funnel.id,
          {

            device: device(),

          },
          previewToken
        );
        if (!alive) return;
        setSessionId(res.session_id);

        const first =
          res.step ??
          (funnel.first_step_id
            ? funnel.steps.find((s) => s.id === funnel.first_step_id)
            : funnel.steps[0]) ??
          funnel.steps[0] ??
          null;
        setStep(first ?? null);
      } catch {

        setStep(funnel.steps[0] ?? null);
      } finally {
        if (alive) setStarting(false);
      }
    })();
    return () => {
      alive = false;
    };

  }, [funnel.id, previewToken]);

  React.useEffect(() => {
    markView(step);
  }, [step, markView]);

  React.useEffect(() => {
    if (step && detect(step).isResult && !finalizedRef.current) {
      void finalize();
    }

  }, [step]);

  React.useEffect(() => {
    const onHide = () => flushBeacons();
    window.addEventListener("pagehide", onHide);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") flushBeacons();
    });
    return () => window.removeEventListener("pagehide", onHide);
  }, [flushBeacons]);

  React.useEffect(() => {
    if (!step) return;
    const idx = funnel.steps.findIndex((s) => s.id === step.id);
    const next = funnel.steps[idx + 1];
    next?.config.blocks?.forEach((b) => {
      if (b.type === "image" && typeof b.props?.url === "string") {
        const img = new Image();
        img.src = b.props.url as string;
      }
    });
  }, [step, funnel.steps]);

  const info = detect(step);
  const tokens = { answers, params, contact };

  const goToStep = React.useCallback(
    (next: PublicStep) => {
      setDir("fwd");
      setHistory((h) => (step ? [...h, step] : h));
      setStep(next);
      setValues({});
    },
    [step]
  );

  const finalize = React.useCallback(async () => {
    if (finalizedRef.current) return;
    finalizedRef.current = true;
    setTerminal(true);
    if (!sessionId) return;
    try {
      await publicFunnelApi.complete(sessionId, { ...contact });
    } catch {

    }

    const red = step?.config.blocks?.find((b) => b.type === "redirect");
    const url = red?.props?.url;
    if (typeof url === "string" && isSafeHttpUrl(url)) {
      flushBeacons();
      window.location.href = url;
    }
  }, [sessionId, contact, step, flushBeacons]);

  const advance = React.useCallback(
    async (answerValue?: string | string[]) => {
      if (!step || busy) return;
      setBusy(true);
      try {

        if (info.captureFields.length > 0 && sessionId) {
          const payload: Contact & { test?: boolean } = {};
          for (const b of info.captureFields) {
            const cf = b.props.contact_field as keyof Contact;
            const v = values[b.id];
            if (typeof v === "string" && v.trim())
              payload[cf] = v.trim() as never;
          }
          if (previewToken) payload.test = true;
          const merged = { ...contact, ...payload };
          setContact(merged);
          if (payload.email || payload.phone) {
            try {
              await publicFunnelApi.capture(sessionId, payload);
            } catch {

            }
          }
        }

        if (sessionId) {
          const res = await publicFunnelApi.answer(
            sessionId,
            step.id,
            answerValue ?? ""
          );
          if (info.answerBlock) {
            const key =
              (info.answerBlock.props?.key as string) || info.answerBlock.id;
            setAnswers((a) => ({ ...a, [key]: answerValue ?? "" }));
          }
          if (res.next) goToStep(res.next);
          else await finalize();
        } else {

          const idx = funnel.steps.findIndex((s) => s.id === step.id);
          const next = funnel.steps[idx + 1];
          if (next) goToStep(next);
          else await finalize();
        }
      } finally {
        setBusy(false);
      }
    },
    [step, busy, info, sessionId, values, contact, previewToken, goToStep, finalize, funnel.steps]
  );

  const back = React.useCallback(() => {
    setHistory((h) => {
      if (h.length === 0) return h;
      const prev = h[h.length - 1];
      setDir("back");
      setStep(prev);
      setValues({});
      return h.slice(0, -1);
    });
  }, []);

  const stepIndex = step
    ? Math.max(0, funnel.steps.findIndex((s) => s.id === step.id))
    : 0;
  const progress = ((stepIndex + 1) / Math.max(funnel.steps.length, 1)) * 100;
  const showProgress = step?.config.settings?.show_progress !== false;
  const showBack = step?.config.settings?.show_back !== false && history.length > 0;
  const nextLabel =
    step?.config.settings?.next_label ||
    (info.captureFields.length ? "Submit" : "Continue");

  const answerAutoAdvances =
    info.answerBlock?.type === "choice" ||
    info.answerBlock?.type === "dropdown";
  const hasExplicitButton = info.blocks.some((b) => b.type === "button");

  return (
    <div
      className="relative flex min-h-screen w-full flex-col items-center"
      style={themeVars(theme)}
      data-testid="funnel-runtime"
    >
      {info.confetti && terminal && <Confetti />}
      <div className="flex w-full max-w-[440px] flex-1 flex-col px-1">

        <div className="sticky top-0 z-10 px-4 pb-2 pt-5" style={{ background: "var(--funnel-bg)" }}>
          <div className="flex items-center gap-2">
            {showBack ? (
              <button
                type="button"
                onClick={back}
                aria-label="Back"
                data-testid="funnel-back"
                className="grid size-8 place-items-center rounded-full hover:bg-current/5"
              >
                <ChevronLeft className="size-5" />
              </button>
            ) : (
              <span className="size-8" />
            )}
            {theme.logo_url ? (

              <img src={theme.logo_url} alt="" className="mx-auto h-6 object-contain" />
            ) : (
              <span className="mx-auto text-sm font-semibold opacity-80">
                {funnel.name}
              </span>
            )}
            <span className="size-8" />
          </div>
          {showProgress && (
            <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-current/10">
              <div
                className="h-full rounded-full transition-all duration-300"
                style={{ width: `${progress}%`, background: "var(--funnel-primary)" }}
              />
            </div>
          )}
        </div>

        <div className="flex flex-1 flex-col justify-center">
          {starting ? (
            <div className="flex items-center justify-center py-16">
              <Loader2 className="size-6 animate-spin opacity-50" />
            </div>
          ) : step ? (
            <div
              key={step.id}
              className={
                dir === "fwd"
                  ? "animate-in fade-in slide-in-from-right-4 duration-300"
                  : "animate-in fade-in slide-in-from-left-4 duration-300"
              }
            >
              <SlideRenderer
                blocks={step.config.blocks as RenderBlock[]}
                mode="live"
                theme={theme}
                values={values}
                tokens={tokens}
                onAnswer={(block, v) => {
                  setValues((prev) => ({ ...prev, [block.id]: v }));

                  if (
                    isAnswerBlock(block.type, block.props) &&
                    (block.type === "choice" || block.type === "dropdown") &&
                    !info.captureFields.length
                  ) {
                    void advance(v);
                  }
                }}
                onAction={(action) => {
                  if (action === "submit" || action === "next") {
                    const val = info.answerBlock
                      ? values[info.answerBlock.id]
                      : undefined;
                    void advance(val);
                  }
                }}
                renderCalendar={(block) => (
                  <CalendarBooking
                    calendarSlug={(block.props?.calendar_slug as string) || ""}
                    contact={contact}
                    sessionId={sessionId ?? undefined}
                    onBooked={() => {
                      if (sessionId)
                        sendFunnelEvents(sessionId, [
                          { kind: "booking", step_id: step.id },
                        ]);
                      void advance("");
                    }}
                  />
                )}
              />
            </div>
          ) : (
            <p className="py-16 text-center text-sm opacity-60">
              This funnel has no pages yet.
            </p>
          )}
        </div>

        {step && !info.isResult && !info.calendar && !answerAutoAdvances && !hasExplicitButton && (
          <div className="px-5 pb-8 pt-2">
            <button
              type="button"
              disabled={busy}
              data-testid="funnel-continue"
              onClick={() =>
                void advance(
                  info.answerBlock ? values[info.answerBlock.id] : undefined
                )
              }
              style={{
                background: "var(--funnel-primary)",
                color: "var(--funnel-button-text)",
                borderRadius: "var(--funnel-radius)",
              }}
              className="flex w-full items-center justify-center px-6 py-3.5 text-base font-semibold transition active:scale-[0.99] disabled:opacity-60"
            >
              {busy ? <Loader2 className="size-5 animate-spin" /> : nextLabel}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
