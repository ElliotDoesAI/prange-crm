"use client";

import * as React from "react";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { PillBadge } from "@/components/ui/pill-badge";
import { SlideOverPanel, SlideOverField } from "@/components/ui/slide-over-panel";
import type { FormSubmissionRow } from "@/lib/forms";

const STATUS_TONE: Record<string, "success" | "warning" | "danger" | "neutral"> = {
  ok: "success",
  disqualified: "warning",
  duplicate: "neutral",
  spam: "danger",
};

export function SubmissionsTable({ rows }: { rows: FormSubmissionRow[] }) {
  const [selected, setSelected] = React.useState<FormSubmissionRow | null>(null);

  return (
    <>

      <ul className="divide-y divide-border rounded-xl border border-border bg-card md:hidden">
        {rows.map((r) => (
          <li key={r.id}>
            <button
              type="button"
              onClick={() => setSelected(r)}
              className="flex w-full flex-col gap-1.5 p-4 text-left"
            >
              <span className="flex items-start justify-between gap-2">
                <span className="min-w-0 truncate text-sm font-medium text-foreground">
                  {Object.entries(r.data || {})
                    .slice(0, 2)
                    .map(([k, v]) => `${k}: ${v}`)
                    .join(", ") || "Submission"}
                </span>
                <PillBadge tone={STATUS_TONE[r.status] || "neutral"}>{r.status}</PillBadge>
              </span>
              <span className="text-xs text-muted-foreground">
                {r.created_at ? new Date(r.created_at).toLocaleString() : "-"}
              </span>
            </button>
          </li>
        ))}
      </ul>
      <div className="hidden overflow-x-auto rounded-xl border border-border bg-card md:block">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Status</TableHead>
            <TableHead>Data</TableHead>
            <TableHead>Contact</TableHead>
            <TableHead>Submitted</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r.id} className="cursor-pointer" onClick={() => setSelected(r)}>
              <TableCell>
                <PillBadge tone={STATUS_TONE[r.status] || "neutral"}>{r.status}</PillBadge>
              </TableCell>
              <TableCell className="max-w-xs truncate text-sm">
                {Object.entries(r.data || {})
                  .slice(0, 3)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(", ")}
              </TableCell>
              <TableCell className="text-sm">{r.contact_id ? r.contact_id.slice(0, 8) : "-"}</TableCell>
              <TableCell className="text-sm text-muted-foreground">
                {r.created_at ? new Date(r.created_at).toLocaleString() : "-"}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      </div>

      <SlideOverPanel open={!!selected} onClose={() => setSelected(null)} title="Submission">
        {selected && (
          <div className="space-y-1">
            <SlideOverField label="Status">{selected.status}</SlideOverField>
            <SlideOverField label="Submitted">
              {selected.created_at ? new Date(selected.created_at).toLocaleString() : "-"}
            </SlideOverField>
            <SlideOverField label="Page URL">{selected.page_url || "-"}</SlideOverField>
            {Object.entries(selected.data || {}).map(([k, v]) => (
              <SlideOverField key={k} label={k}>
                {Array.isArray(v) ? v.join(", ") : String(v)}
              </SlideOverField>
            ))}
            {Object.keys(selected.utm || {}).length > 0 && (
              <SlideOverField label="UTM">
                {Object.entries(selected.utm)
                  .map(([k, v]) => `${k}=${v}`)
                  .join(" · ")}
              </SlideOverField>
            )}
          </div>
        )}
      </SlideOverPanel>
    </>
  );
}
