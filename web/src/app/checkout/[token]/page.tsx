"use client";

import Script from "next/script";
import { useParams } from "next/navigation";
import { FormEvent, useEffect, useRef, useState } from "react";
import { appName } from "@/lib/brand";
import { resolveApiUrl } from "@/lib/api";

type Summary = {
  status: string;
  amount_due_now_cents: number;
  terms: string;
  prefill_email?: string;
  payment_method_kind: string;
  offer?: { name: string; currency: string };
};
type CardField = { mount: (node: HTMLElement) => void; destroy: () => void };
type PaymentClient = {
  elements: () => { create: (type: "card") => CardField };
  createPaymentMethod: (data: {
    type: "card";
    card: CardField;
    billing_details: { email: string };
  }) => Promise<{
    paymentMethod?: { id: string };
    error?: { message?: string };
  }>;
};
declare global {
  interface Window {
    Stripe?: (key: string) => PaymentClient;
  }
}
const publicKey = process.env.NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY;

export default function Checkout() {
  const { token } = useParams<{ token: string }>();
  const base =
    resolveApiUrl() + "/api/v1/public/checkout/" + encodeURIComponent(token);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [mounted, setMounted] = useState(false);
  const holder = useRef<HTMLDivElement>(null);
  const client = useRef<PaymentClient | null>(null);
  const card = useRef<CardField | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    fetch(base, {
      signal: controller.signal,
      cache: "no-store",
      referrerPolicy: "no-referrer",
    })
      .then(async (res) => {
        if (!res.ok) throw new Error("This checkout link is unavailable.");
        const data: Summary = await res.json();
        if (!controller.signal.aborted) {
          setSummary(data);
          setEmail(data.prefill_email || "");
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [base]);
  const active =
    summary && ["active", "opened"].includes(summary.status) && !done;
  useEffect(() => {
    if (!active || !ready || !publicKey || !window.Stripe || !holder.current)
      return;
    client.current = window.Stripe(publicKey);
    const field = client.current.elements().create("card");
    field.mount(holder.current);
    card.current = field;
    setMounted(true);
    return () => {
      field.destroy();
      card.current = null;
      setMounted(false);
    };
  }, [active, ready]);
  async function pay(e: FormEvent) {
    e.preventDefault();
    if (busy || !client.current || !card.current) return;
    setBusy(true);
    setError("");
    try {
      if (password.length < 8)
        throw new Error("Enter a password with at least eight characters.");
      const result = await client.current.createPaymentMethod({
        type: "card",
        card: card.current,
        billing_details: { email },
      });
      if (!result.paymentMethod)
        throw new Error(result.error?.message || "Check your card details.");
      const completed = await fetch(base + "/complete", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          payment_method_id: result.paymentMethod.id,
          email,
          password,
        }),
      });
      if (!completed.ok)
        throw new Error(
          "Checkout did not complete. Check the link status before trying again.",
        );
      setDone(true);
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout unavailable.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="mx-auto max-w-lg space-y-4 p-6">
      <p>{appName}</p>
      <h1>{summary?.offer?.name || "Checkout"}</h1>
      {error && <p role="alert">{error}</p>}
      {!summary && !error && <p>Loading checkout…</p>}
      {summary &&
        (done || summary.status === "paid" ? (
          <p>Payment received.</p>
        ) : !active ? (
          <p>This link is closed.</p>
        ) : (
          <>
            <p>{summary.terms}</p>
            <p>
              Due now:{" "}
              {new Intl.NumberFormat(undefined, {
                style: "currency",
                currency: summary.offer?.currency || "USD",
              }).format(summary.amount_due_now_cents / 100)}
            </p>
            {summary.payment_method_kind !== "card" || !publicKey ? (
              <p>Contact the workspace for payment instructions.</p>
            ) : (
              <>
                <Script
                  src="https://js.stripe.com/v3/"
                  onReady={() => setReady(true)}
                  onError={() => setError("The payment form could not load.")}
                />
                <form onSubmit={pay} className="grid gap-3">
                  <label>
                    Email{" "}
                    <input
                      type="email"
                      autoComplete="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                    />
                  </label>
                  <label>
                    Account password{" "}
                    <input
                      type="password"
                      required
                      minLength={8}
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                    />
                  </label>
                  <div ref={holder} className="border p-3" />
                  <button disabled={busy || !mounted}>
                    {busy ? "Processing…" : "Confirm checkout"}
                  </button>
                </form>
              </>
            )}
          </>
        ))}
    </main>
  );
}
