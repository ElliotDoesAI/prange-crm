"use client";

import { useMemo, useRef, useState } from "react";
import { Upload } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { apiUpload } from "@/lib/api";
import { toast } from "@/components/ui/sonner";

const FIELD_OPTIONS = [
  { value: "", label: " - Ignore - " },
  { value: "first_name", label: "First name" },
  { value: "last_name", label: "Last name" },
  { value: "phone", label: "Phone" },
  { value: "email", label: "Email" },
  { value: "company", label: "Company" },
  { value: "source", label: "Source" },
  { value: "notes", label: "Notes" },
  { value: "tags", label: "Tags (comma-separated)" },
  { value: "__custom__", label: "Custom field" },
];

interface ImportCounts {
  total_rows: number;
  created: number;
  updated: number;
  skipped: number;
  errors: { row: number; error: string }[];
}

function parseCsv(text: string, maxRows = 0): string[][] {
  const rows: string[][] = [];
  let field = "";
  let row: string[] = [];
  let inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(field);
      field = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(field);
      field = "";
      if (row.some((c) => c.trim() !== "")) rows.push(row);
      row = [];
      if (maxRows && rows.length >= maxRows) return rows;
    } else {
      field += ch;
    }
  }
  if (field !== "" || row.length > 0) {
    row.push(field);
    if (row.some((c) => c.trim() !== "")) rows.push(row);
  }
  return rows;
}

function guessField(header: string): string {
  const h = header.toLowerCase().replace(/[^a-z]/g, "");
  if (/(firstname|fname)/.test(h)) return "first_name";
  if (/(lastname|lname|surname)/.test(h)) return "last_name";
  if (/(phone|mobile|cell|number)/.test(h)) return "phone";
  if (/email/.test(h)) return "email";
  if (/(company|business|organization)/.test(h)) return "company";
  if (/source/.test(h)) return "source";
  if (/note/.test(h)) return "notes";
  if (/tag/.test(h)) return "tags";
  return "";
}

export function ImportWizard({ onImported, open: controlledOpen, onOpenChange, hideTrigger }: { onImported: () => void; open?: boolean; onOpenChange?: (v: boolean) => void; hideTrigger?: boolean }) {
  const [uncontrolledOpen, setUncontrolledOpen] = useState(false);
  const open = controlledOpen ?? uncontrolledOpen;
  const close = () => {
    if (controlledOpen === undefined) setUncontrolledOpen(false);
    onOpenChange?.(false);
    reset();
  };
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [file, setFile] = useState<File | null>(null);
  const [headers, setHeaders] = useState<string[]>([]);
  const [previewRows, setPreviewRows] = useState<string[][]>([]);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<ImportCounts | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const reset = () => {
    setStep(1);
    setFile(null);
    setHeaders([]);
    setPreviewRows([]);
    setMapping({});
    setResult(null);
    setRunning(false);
  };

  const handleFile = async (f: File) => {
    const text = await f.text();
    const rows = parseCsv(text, 11);
    if (rows.length < 2) {
      toast.error("CSV needs a header row and at least one data row");
      return;
    }
    const hdrs = rows[0].map((h) => h.trim());
    setFile(f);
    setHeaders(hdrs);
    setPreviewRows(rows.slice(1, 11));
    const auto: Record<string, string> = {};
    for (const h of hdrs) {
      const guess = guessField(h);
      if (guess) auto[h] = guess;
    }
    setMapping(auto);
    setStep(2);
  };

  const effectiveMapping = useMemo(() => {
    const out: Record<string, string> = {};
    for (const [header, target] of Object.entries(mapping)) {
      if (!target) continue;
      out[header] =
        target === "__custom__"
          ? `custom.${header.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "")}`
          : target;
    }
    return out;
  }, [mapping]);

  const mappedHeaders = headers.filter((h) => effectiveMapping[h]);
  const canRun =
    Object.values(effectiveMapping).includes("phone") ||
    Object.values(effectiveMapping).includes("email");

  const runImport = async () => {
    if (!file) return;
    setRunning(true);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("mapping", JSON.stringify(effectiveMapping));
      const counts = await apiUpload<ImportCounts>("/api/v1/contacts/import", form);
      setResult(counts);
      setStep(3);
      toast.success(`Imported: ${counts.created} created, ${counts.updated} updated`);
      onImported();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Import failed");
    } finally {
      setRunning(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (controlledOpen === undefined) setUncontrolledOpen(v);
        onOpenChange?.(v);
        if (!v) reset();
      }}
    >
      {hideTrigger ? null : (
        <DialogTrigger asChild>
          <Button variant="outline">
            <Upload className="size-4" /> Import
          </Button>
        </DialogTrigger>
      )}
      <DialogContent className="max-h-[calc(100dvh-2rem)] max-w-2xl overflow-y-auto">
        <DialogHeader className="pr-8">
          <DialogTitle>Import contacts</DialogTitle>
          <DialogDescription>
            {step === 1 && "Upload a CSV with a header row."}
          </DialogDescription>
        </DialogHeader>

        {step === 1 && (
          <div
            role="button"
            tabIndex={0}
            onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.current?.click(); } }}
            className="flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-input bg-secondary/40 px-5 py-10 text-center hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            onClick={() => fileInput.current?.click()}
          >
            <Upload className="size-6 text-muted-foreground" />
            <p className="text-sm font-medium">Click to choose a .csv file</p>
            <p className="text-xs text-muted-foreground">
              Dedup is automatic: existing contacts (matched by phone, then email) are
              updated, never duplicated.
            </p>
            <input
              ref={fileInput}
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleFile(f);
              }}
            />
          </div>
        )}

        {step === 2 && (
          <div className="space-y-4">
            <div className="grid gap-2 sm:grid-cols-2">
              {headers.map((h) => (
                <div key={h} className="min-w-0 space-y-2 rounded-lg border border-border p-3">
                  <span className="truncate text-sm font-medium" title={h}>
                    {h}
                  </span>
                  <select
                    aria-label={`Map ${h}`}
                    className="h-11 w-full rounded-lg border border-input bg-card px-3 text-sm"
                    value={mapping[h] ?? ""}
                    onChange={(e) =>
                      setMapping((prev) => ({ ...prev, [h]: e.target.value }))
                    }
                  >
                    {FIELD_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>

            {mappedHeaders.length > 0 && (
              <div className="max-h-52 overflow-auto rounded-md border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      {mappedHeaders.map((h) => (
                        <TableHead key={h} className="whitespace-nowrap text-xs">
                          {effectiveMapping[h]}
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {previewRows.slice(0, 5).map((row, i) => (
                      <TableRow key={i}>
                        {mappedHeaders.map((h) => (
                          <TableCell key={h} className="max-w-40 truncate text-xs">
                            {row[headers.indexOf(h)] ?? ""}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}

            {!canRun && (
              <p className="text-sm text-destructive">
                Map at least a Phone or Email column so rows can be deduped.
              </p>
            )}
            <DialogFooter>
              <Button variant="outline" onClick={reset}>
                Back
              </Button>
              <Button onClick={() => void runImport()} disabled={!canRun || running}>
                {running ? "Importing…" : `Import ${file?.name ?? ""}`}
              </Button>
            </DialogFooter>
          </div>
        )}

        {step === 3 && result && (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              <Badge variant="secondary">{result.total_rows} rows</Badge>
              <Badge>{result.created} created</Badge>
              <Badge variant="secondary">{result.updated} updated</Badge>
              <Badge variant="outline">{result.skipped} skipped</Badge>
              {result.errors.length > 0 && (
                <Badge variant="destructive">{result.errors.length} errors</Badge>
              )}
            </div>
            {result.errors.length > 0 && (
              <div className="max-h-40 overflow-auto rounded-md border p-2 text-xs text-muted-foreground">
                {result.errors.map((e, i) => (
                  <p key={i}>
                    Row {e.row}: {e.error}
                  </p>
                ))}
              </div>
            )}
            <DialogFooter>
              <Button onClick={() => close()}>Done</Button>
            </DialogFooter>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
