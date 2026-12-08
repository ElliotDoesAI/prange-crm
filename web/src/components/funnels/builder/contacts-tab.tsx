"use client";

import * as React from "react";
import Link from "next/link";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { PillBadge } from "@/components/ui/pill-badge";
import { funnelsApi, type FunnelLead } from "@/lib/funnels";

function tierTone(tier: string | null): "success" | "warning" | "neutral" {
  if (tier === "hot") return "success";
  if (tier === "warm") return "warning";
  return "neutral";
}

export function ContactsTab({ funnelId }: { funnelId: string }) {
  const state = usePageData<FunnelLead[]>({
    cacheKey: `funnels/builder/leads#${funnelId}`,
    fetcher: () => funnelsApi.leads(funnelId),
    isEmpty: (r) => !r || r.length === 0,
  });

  return (
    <div className="overflow-y-auto p-4 sm:p-6">
      <div className="mx-auto w-full max-w-4xl space-y-4">
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-foreground">Captured leads</h2>
          <p className="text-xs text-muted-foreground">
            Everyone this funnel captured. Names open the CRM contact.
          </p>
        </div>
      <ContentState
        state={state}
        empty={{ title: "No leads captured yet" }}
        variant="table"
      >
        {(leads) => (
          <>

            <ul className="divide-y divide-border rounded-xl border border-border bg-card md:hidden">
              {leads.map((l) => (
                <li key={l.session_id} className="flex flex-col gap-1 p-4">
                  <span className="flex items-start justify-between gap-2">
                    <Link
                      href={`/dashboard/contacts/${l.contact_id}`}
                      className="min-w-0 truncate text-sm font-semibold text-primary hover:underline"
                    >
                      {[l.first_name, l.last_name].filter(Boolean).join(" ") ||
                        "Unnamed lead"}
                    </Link>
                    {l.tier ? (
                      <PillBadge tone={tierTone(l.tier)} className="shrink-0 capitalize">
                        {l.tier}
                      </PillBadge>
                    ) : null}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {[l.email, l.phone].filter(Boolean).join(" · ") || "No contact details"}
                    {` · score ${l.score ?? 0}`}
                  </span>
                </li>
              ))}
            </ul>
            <div className="hidden overflow-x-auto rounded-xl border border-border bg-card md:block">
            <table className="w-full min-w-[640px] text-sm">
              <thead className="bg-muted/30 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="px-4 py-3 font-medium">Email</th>
                  <th className="px-4 py-3 font-medium">Phone</th>
                  <th className="px-4 py-3 font-medium">Score</th>
                  <th className="px-4 py-3 font-medium">Tier</th>
                  <th className="px-4 py-3 font-medium">Captured</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {leads.map((l) => (
                  <tr key={l.session_id} className="hover:bg-muted/20">
                    <td className="px-4 py-3">
                      <Link
                        href={`/dashboard/contacts/${l.contact_id}`}
                        className="font-medium text-primary hover:underline"
                      >
                        {[l.first_name, l.last_name].filter(Boolean).join(" ") ||
                          "Unnamed lead"}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">{l.email ?? "-"}</td>
                    <td className="px-4 py-3 text-muted-foreground">{l.phone ?? "-"}</td>
                    <td className="px-4 py-3">{l.score ?? 0}</td>
                    <td className="px-4 py-3">
                      {l.tier ? (
                        <PillBadge tone={tierTone(l.tier)} className="capitalize">
                          {l.tier}
                        </PillBadge>
                      ) : (
                        <span className="text-muted-foreground">-</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">
                      {l.completed_at
                        ? new Date(l.completed_at).toLocaleDateString()
                        : new Date(l.created_at).toLocaleDateString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </>
        )}
      </ContentState>
      </div>
    </div>
  );
}
