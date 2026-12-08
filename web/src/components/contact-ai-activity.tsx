"use client";

import { useId } from "react";
import { ContentState } from "@/components/ui/content-state";
import { useConversationTransport } from "@/lib/conversations-state";
import { usePageData } from "@/lib/use-page-data";
import type { ActivityListResponse } from "@/lib/types";

export function ContactAiActivity({ contactId }: { contactId: string }) {
  const mount = useId();
  const { request } = useConversationTransport(contactId);
  const state = usePageData<ActivityListResponse>({
    cacheKey: `contact-ai-activity:${mount}:${contactId}`,
    fetcher: signal => request(`/api/v1/contacts/${contactId}/activities?limit=200`, { signal }),
    isEmpty: data => !data.items.some(item => item.actor?.startsWith("agent:")),
  });
  if (state.status === "empty") return null;
  return (
    <section aria-label="Recent AI activity">
      <ContentState state={state} variant="plain" skeletonRows={1} empty={{ title: "No recent AI activity" }}>
        {data => <>
          <h3 className="mb-1.5 text-[15px] font-semibold text-foreground">Recent AI activity</h3>
          <ol className="divide-y divide-border rounded-md border border-border px-2.5">
            {data.items.filter(item => item.actor?.startsWith("agent:")).slice(0, 3).map(item => {
              const at = new Date(item.created_at);
              return <li key={item.id} className="py-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="capitalize">{item.actor!.slice(6)}</span>
                  {!Number.isNaN(at.getTime()) && <time className="text-xs text-muted-foreground" dateTime={item.created_at}>{at.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</time>}
                </div>
                <p className="mt-1 truncate text-muted-foreground" title={item.body || item.kind.replaceAll("_", " ")}>{item.body || item.kind.replaceAll("_", " ")}</p>
              </li>;
            })}
          </ol>
        </>}
      </ContentState>
    </section>
  );
}
