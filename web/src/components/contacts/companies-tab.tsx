"use client";

import { useEffect, useState } from "react";
import { ArrowRight, Building2, Search, Users } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ContentState } from "@/components/ui/content-state";
import { usePageData } from "@/lib/use-page-data";
import { contactsExtraApi, type CompanyListResponse } from "@/lib/contacts-extra";

const PAGE = 50;

export function CompaniesTab({
  onSelectCompany,
  page,
  onPageChange,
}: {
  onSelectCompany: (company: string) => void;
  page: number;
  onPageChange: (page: number) => void;
}) {
  const [searchInput, setSearchInput] = useState("");
  const [q, setQ] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setQ(searchInput.trim()), 350);
    return () => clearTimeout(t);
  }, [searchInput]);

  const offset = Math.max(0, page) * PAGE;
  const state = usePageData<CompanyListResponse>({
    cacheKey: "components/contacts/companies-tab.tsx#1",
    deps: [q, offset],
    isEmpty: (d) => d.total === 0,
    fetcher: () =>
      contactsExtraApi.listCompanies({ q: q || undefined, limit: PAGE, offset }),
  });
  const total = state.status === "success" ? state.data.total : 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div><h2 className="text-lg font-semibold tracking-tight">Companies</h2><p className="mt-1 text-sm text-muted-foreground">Find a company and the people you know there.</p></div>
      <div className="relative w-full sm:w-[360px]">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={searchInput}
          onChange={(e) => {
            setSearchInput(e.target.value);
            onPageChange(0);
          }}
          placeholder="Search companies…"
          aria-label="Search companies"
          className="h-11 bg-card pl-9"
        />
      </div>
      </div>

      <Card className="overflow-hidden rounded-xl border border-border py-0 shadow-none ring-0">
        <CardContent className="p-0">
          <ContentState
            state={state}
            variant="card"
            empty={{
              icon: <Building2 className="size-5" />,
              title: q ? "No matching companies" : "No companies yet",
              description: q
                ? "Try a different search."
                : "Companies appear once your contacts have a company set.",
            }}
          >
            {(data) => (
              <ul className="divide-y divide-border">
                {data.items.map((c) => (
                  <li key={c.name}>
                    <button
                      type="button"
                      onClick={() => onSelectCompany(c.name)}
                      className="flex min-h-[72px] w-full items-center gap-3 px-4 py-4 text-left hover:bg-muted/40"
                    >
                      <span className="flex size-9 shrink-0 items-center justify-center rounded-full border border-border bg-secondary text-muted-foreground">
                        <Building2 className="size-4" />
                      </span>
                      <span className="min-w-0 flex-1 break-words text-sm font-semibold text-foreground">
                        {c.name}
                      </span>
                      <span className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground">
                        <Users className="size-3.5" />
                        {c.contact_count} <span className="hidden sm:inline">{c.contact_count === 1 ? "contact" : "contacts"}</span>
                      </span>
                      <ArrowRight className="size-4 shrink-0 text-muted-foreground" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </ContentState>
        </CardContent>
      </Card>

      {state.status === "success" && <p className="text-xs text-muted-foreground">{total.toLocaleString()} {total === 1 ? "company" : "companies"}</p>}
      {state.status === "success" && (total > PAGE || page > 0) && (
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <span>
            Page {page + 1} of {pageCount}
          </span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={page === 0} onClick={() => onPageChange(page - 1)}>
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={offset + PAGE >= total}
              onClick={() => onPageChange(page + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
