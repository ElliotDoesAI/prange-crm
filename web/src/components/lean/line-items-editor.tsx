"use client";

import * as React from "react";
import { Plus, Trash2, BookOpen } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import {
  bpToPercent,
  centsToDollars,
  dollarsToCents,
  formatCents,
  percentToBp,
  previewTotals,
  type LineItemInput,
  type PriceBookItem,
} from "@/lib/lean-fsm";

export interface LineRow extends LineItemInput {

  rowKey: string;
}

let rowSeq = 0;
function newRowKey(prefix = "row"): string {
  rowSeq += 1;
  return `${prefix}-${Date.now().toString(36)}-${rowSeq}`;
}

export function keyLineItems(items: LineItemInput[]): LineRow[] {
  return items.map((it, i) => ({
    ...it,
    rowKey: it.price_book_item_id
      ? `pb-${it.price_book_item_id}-${i}`
      : newRowKey("free"),
  }));
}

function MoneyCell({
  cents,
  disabled,
  onCommit,
  label,
}: {
  cents: number;
  disabled?: boolean;
  onCommit: (cents: number) => void;
  label: string;
}) {
  const [draft, setDraft] = React.useState<string | null>(null);
  const shown = draft ?? centsToDollars(cents);
  return (
    <input
      type="text"
      inputMode="decimal"
      aria-label={label}
      value={shown}
      disabled={disabled}
      onChange={(e) => {
        setDraft(e.target.value);
        onCommit(dollarsToCents(e.target.value));
      }}
      onBlur={() => setDraft(null)}
      className="h-11 w-full rounded-[10px] border border-input bg-transparent px-2 text-right text-sm outline-none focus-visible:border-ring disabled:opacity-50"
    />
  );
}

function PercentCell({
  bp,
  disabled,
  onCommit,
  label,
}: {
  bp: number;
  disabled?: boolean;
  onCommit: (bp: number) => void;
  label: string;
}) {
  const [draft, setDraft] = React.useState<string | null>(null);
  const shown = draft ?? bpToPercent(bp);
  return (
    <input
      type="text"
      inputMode="decimal"
      aria-label={label}
      value={shown}
      disabled={disabled}
      onChange={(e) => {
        setDraft(e.target.value);
        onCommit(percentToBp(e.target.value));
      }}
      onBlur={() => setDraft(null)}
      className="h-11 w-full rounded-[10px] border border-input bg-transparent px-2 text-right text-sm outline-none focus-visible:border-ring disabled:opacity-50"
    />
  );
}

export function LineItemsEditor({
  items,
  onChange,
  priceBook,
  catalogFailed,
  resetKey,
  disabled,
}: {
  items: LineItemInput[];
  onChange: (items: LineItemInput[]) => void;
  priceBook: PriceBookItem[];

  catalogFailed?: boolean;

  resetKey?: string;
  disabled?: boolean;
}) {
  const [pickerOpen, setPickerOpen] = React.useState(false);

  const [keys, setKeys] = React.useState<string[]>(() =>
    keyLineItems(items).map((r) => r.rowKey),
  );
  const keysRef = React.useRef(keys);
  keysRef.current = keys;
  const resetRef = React.useRef(resetKey);
  if (resetRef.current !== resetKey) {
    resetRef.current = resetKey;
    const next = keyLineItems(items).map((r) => r.rowKey);
    keysRef.current = next;
    setKeys(next);
  }

  const prevItemsRef = React.useRef(items);
  React.useEffect(() => {
    if (items.length === keysRef.current.length) {
      prevItemsRef.current = items;
      return;
    }
    const prevItems = prevItemsRef.current;
    const prevKeys = keysRef.current;
    const taken = new Set<number>();
    const bucketOf = (it: LineItemInput): string =>
      it.price_book_item_id ? `pb:${it.price_book_item_id}` : "free";
    const next: string[] = items.map((it, n) => {
      const bucket = bucketOf(it);
      for (let i = 0; i < prevItems.length; i++) {
        if (taken.has(i) || bucketOf(prevItems[i]) !== bucket) continue;
        taken.add(i);
        return prevKeys[i] ?? newRowKey(it.price_book_item_id ? "pb" : "free");
      }
      if (!taken.has(n) && prevKeys[n] !== undefined) {
        taken.add(n);
        return prevKeys[n];
      }
      return newRowKey(it.price_book_item_id ? "pb" : "free");
    });
    prevItemsRef.current = items;
    keysRef.current = next;
    setKeys(next);
  }, [items]);
  const rowKey = (idx: number): string => keys[idx] ?? `row-${idx}`;

  const totals = previewTotals(
    items.map((i) => ({
      qty: i.qty,
      unit_price_cents: i.unit_price_cents,
      tax_rate_bp: i.tax_rate_bp,
    })),
  );

  const update = (idx: number, patch: Partial<LineItemInput>) => {
    onChange(items.map((it, i) => (i === idx ? { ...it, ...patch } : it)));
  };
  const remove = (idx: number) => {
    onChange(items.filter((_, i) => i !== idx));

    setKeys((prev) => {
      const next = prev.filter((_, i) => i !== idx);
      keysRef.current = next;
      prevItemsRef.current = items.filter((_, i) => i !== idx);
      return next;
    });
  };

  const addBlank = () => {
    onChange([
      ...items,
      { name: "", qty: 1, unit_price_cents: 0, tax_rate_bp: 0 },
    ]);
    const k = newRowKey("free");
    setKeys((prev) => {
      const next = [...prev, k];
      keysRef.current = next;
      return next;
    });
  };

  const addFromPriceBook = (p: PriceBookItem) => {
    onChange([
      ...items,
      {
        price_book_item_id: p.id,
        name: p.name,
        qty: 1,
        unit_price_cents: p.unit_price_cents,
        tax_rate_bp: p.tax_rate_bp,
        unit: p.unit,
        description: p.description ?? undefined,
      },
    ]);
    const k = newRowKey("pb");
    setKeys((prev) => {
      const next = [...prev, k];
      keysRef.current = next;
      return next;
    });
    setPickerOpen(false);
  };

  return (
    <div className="space-y-4">

      <div className="overflow-hidden rounded-xl border border-border">
        <table className="w-full text-sm">
          <thead className="hidden bg-panel-2 text-xs text-muted-foreground md:table-header-group">
            <tr>
              <th className="px-3 py-2.5 text-left font-medium">Item</th>
              <th className="w-16 px-3 py-2.5 text-right font-medium">Qty</th>
              <th className="w-28 px-3 py-2.5 text-right font-medium">Unit $</th>
              <th className="w-20 px-3 py-2.5 text-right font-medium">Tax %</th>
              <th className="w-24 px-3 py-2.5 text-right font-medium">Line</th>
              <th className="w-8 px-1 py-2.5" />
            </tr>
          </thead>
          <tbody className="block md:table-row-group">
            {items.map((it, idx) => {
              const lineSub = Math.max(it.qty, 0) * Math.max(it.unit_price_cents, 0);
              const lineTax =
                it.tax_rate_bp > 0
                  ? Math.round((lineSub * it.tax_rate_bp) / 10000)
                  : 0;
              return (
                <tr key={rowKey(idx)} className="grid grid-cols-6 gap-x-2 gap-y-3 border-t border-border p-4 first:border-t-0 md:table-row md:p-0 md:first:border-t">
                  <td className="col-span-6 block p-0 md:table-cell md:px-3 md:py-2">
                    <span className="mb-1 block text-xs font-medium text-muted-foreground md:hidden">Item · Row {idx + 1}</span>
                    <input
                      value={it.name}
                      disabled={disabled}
                      onChange={(e) => update(idx, { name: e.target.value })}
                      placeholder="Description"
                      aria-label={`Item name row ${idx + 1}`}
                      className="h-11 w-full rounded-[10px] border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring disabled:opacity-50"
                    />
                  </td>
                  <td className="col-span-2 block p-0 md:table-cell md:px-3 md:py-2">
                    <span className="mb-1 block text-xs font-medium text-muted-foreground md:hidden">Qty</span>
                    <input
                      type="number"
                      min={0}
                      value={it.qty}
                      disabled={disabled}
                      onChange={(e) =>
                        update(idx, {
                          qty: Math.max(parseInt(e.target.value || "0", 10), 0),
                        })
                      }
                      aria-label={`Quantity row ${idx + 1}`}
                      className="h-11 w-full rounded-[10px] border border-input bg-transparent px-2 text-right text-sm outline-none focus-visible:border-ring disabled:opacity-50"
                    />
                  </td>
                  <td className="col-span-2 block p-0 md:table-cell md:px-3 md:py-2">
                    <span className="mb-1 block text-xs font-medium text-muted-foreground md:hidden">Unit $</span>
                    <MoneyCell
                      label={`Unit price row ${idx + 1}`}
                      cents={it.unit_price_cents}
                      disabled={disabled}
                      onCommit={(unit_price_cents) => update(idx, { unit_price_cents })}
                    />
                  </td>
                  <td className="col-span-2 block p-0 md:table-cell md:px-3 md:py-2">
                    <span className="mb-1 block text-xs font-medium text-muted-foreground md:hidden">Tax %</span>
                    <PercentCell
                      label={`Tax rate row ${idx + 1}`}
                      bp={it.tax_rate_bp}
                      disabled={disabled}
                      onCommit={(tax_rate_bp) => update(idx, { tax_rate_bp })}
                    />
                  </td>
                  <td className="col-span-5 flex items-center p-0 md:table-cell md:px-3 md:py-2 md:text-right">
                    <span className="text-xs tabular-nums text-muted-foreground">
                      <span className="mr-1 font-medium md:hidden">Line total</span>
                      {formatCents(lineSub + lineTax)}
                    </span>
                  </td>
                  <td className="col-span-1 flex items-center justify-end p-0 md:table-cell md:px-1 md:py-2 md:text-right">
                    {!disabled && (
                      <button
                        type="button"
                        onClick={() => remove(idx)}
                        className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-destructive"
                        aria-label="Remove line"
                      >
                        <Trash2 className="size-3.5" />
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {!disabled && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" size="sm" onClick={addBlank}>
            <Plus className="size-3.5" /> Add row
          </Button>
          <Popover open={pickerOpen} onOpenChange={setPickerOpen}>
            <PopoverTrigger>
              <Button type="button" variant="outline" size="sm">
                <BookOpen className="size-3.5" /> Add from price book
              </Button>
            </PopoverTrigger>
            <PopoverContent align="start" className="w-80 p-1">
              {catalogFailed ? (
                <p className="px-2 py-3 text-xs text-amber-600">
                  Price-book load failed - free entry still works; retry from
                  Sales → Price Book.
                </p>
              ) : priceBook.length === 0 ? (
                <p className="px-2 py-3 text-xs text-muted-foreground">
                  No active price-book items. Add some in Sales → Price Book.
                </p>
              ) : (
                <ul className="max-h-72 overflow-y-auto">
                  {priceBook.map((p) => (
                    <li key={p.id}>
                      <button
                        type="button"
                        onClick={() => addFromPriceBook(p)}
                        className="flex w-full items-center justify-between gap-2 rounded-md px-2 py-2 text-left text-sm transition-colors hover:bg-muted"
                      >
                        <span className="min-w-0 flex-1 truncate">{p.name}</span>
                        <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                          {formatCents(p.unit_price_cents)}/{p.unit}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </PopoverContent>
          </Popover>
        </div>
      )}

      <div className="ml-auto w-full max-w-xs space-y-1 border-t border-border pt-3 text-sm">
        <div className="flex justify-between text-muted-foreground">
          <span>Subtotal</span>
          <span className="tabular-nums">{formatCents(totals.subtotal_cents)}</span>
        </div>
        <div className="flex justify-between text-muted-foreground">
          <span>Tax</span>
          <span className="tabular-nums">{formatCents(totals.tax_cents)}</span>
        </div>
        <div className="flex justify-between border-t border-border pt-1 font-semibold text-foreground">
          <span>Total</span>
          <span className="tabular-nums">{formatCents(totals.total_cents)}</span>
        </div>
      </div>
    </div>
  );
}
