"use client";

import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { contactsExtraApi, createContactsExtraApi, type ContactsScopedRequest, type DraftListResponse } from "@/lib/contacts-extra";
import { getActiveOrgId } from "@/lib/api";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { MessageSquare } from "lucide-react";

const PAGE = 20;

export function SmsDrafts({
  contactId,
  cacheKey,
  onUseDraft,
  request,
}: {
  contactId: string;
  cacheKey: string;
  onUseDraft: (body: string) => void;
  request?: ContactsScopedRequest;
}) {
  const api = useMemo(() => request ? createContactsExtraApi(request) : contactsExtraApi, [request]);
  const orgId = getActiveOrgId() ?? "none";
  const [page, setPage] = useState(0);
  const offset = page * PAGE;
  const state = usePageData<DraftListResponse>({
    cacheKey,
    deps: [contactId, offset, orgId],
    isEmpty: (d) => d.total === 0,
    fetcher: () => {
      if (!contactId) return Promise.resolve({ items: [], total: 0 });
      return api.listDrafts({ contactId, limit: PAGE, offset });
    },
  });
  const total = state.status === "success" ? state.data.total : 0;
  const useDraft = (body: string) => {
    if (!contactId) return;
    onUseDraft(body);
  };

  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-muted-foreground">Saved SMS drafts</p>
      <ContentState
        state={state}
        variant="card"
        empty={{
          icon: <MessageSquare className="size-4" />,
          title: "No saved SMS drafts",
        }}
      >
        {(data) => (
          <ul className="space-y-2">
            {data.items.map((d) => (
              <li key={d.id} className="rounded-md border border-border p-2">
                <p className="whitespace-pre-wrap text-sm text-foreground">{d.body}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Saved draft for review. Not sent.
                </p>
                <Button
                  size="sm"
                  variant="outline"
                  className="mt-2"
                  onClick={() => useDraft(d.body)}
                >
                  Use draft
                </Button>
              </li>
            ))}
          </ul>
        )}
      </ContentState>
      {state.status === "success" && (total > PAGE || page > 0) && (
        <div className="flex items-center gap-2">
          <Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
            Previous
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={offset + PAGE >= total}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </Button>
        </div>
      )}
    </div>
  );
}
