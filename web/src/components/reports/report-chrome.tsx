import * as React from "react";

import {
  Card,
  CardHeader,
  CardTitle,
  CardContent,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableRow,
  TableCell,
} from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { formatNumber } from "@/lib/format";
import type { DateRange, NamedCount } from "@/lib/reports";
import { isoDay } from "./scorecard-pieces";

export function BreakdownTable({
  title,
  rows,
  resolve,
}: {
  title: string;
  rows: NamedCount[];
  resolve?: (id: string | null, fallback: string) => string;
}) {
  return (
    <Card className="overflow-hidden">
      <CardHeader>
        <CardTitle className="text-[15px]">{title}</CardTitle>
      </CardHeader>
      <CardContent className="p-0">
        {rows.length === 0 ? (
          <p className="px-6 pb-5 text-xs text-muted-foreground">No data in window</p>
        ) : (
          <div className="overflow-x-auto">
          <Table>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={`${r.id ?? "none"}-${r.name}`}>
                  <TableCell className="font-medium text-foreground">{resolve ? resolve(r.id, r.name) : r.name}</TableCell>
                  <TableCell className="text-right tabular-nums text-muted-foreground">{formatNumber(r.count)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export function CustomRangeSlideOver({
  open,
  initial,
  onClose,
  onApply,
}: {
  open: boolean;
  initial: DateRange | null;
  onClose: () => void;
  onApply: (r: DateRange) => void;
}) {
  const todayStr = isoDay(new Date());
  const [from, setFrom] = React.useState(initial?.from ?? "");
  const [to, setTo] = React.useState(initial?.to ?? "");

  React.useEffect(() => {
    if (open) {
      setFrom(initial?.from ?? "");
      setTo(initial?.to ?? "");
    }
  }, [open, initial?.from, initial?.to]);

  const valid = !!from && (!to || to >= from);

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      title="Custom date range"
      subtitle="Both dates inclusive. Leave the end empty for 'from then to now'."
      width="sm"
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={!valid}
            onClick={() => onApply({ from, to: to || from })}
          >
            Apply
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        <div className="space-y-1.5">
          <label className="text-[13px] font-semibold">From</label>
          <Input type="date" value={from} max={to || todayStr} onChange={(e) => setFrom(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <label className="text-[13px] font-semibold">To</label>
          <Input type="date" value={to} min={from} max={todayStr} onChange={(e) => setTo(e.target.value)} />
        </div>
        {!valid && from && to && (
          <p className="text-xs text-destructive">The end date can&apos;t be before the start date.</p>
        )}
      </div>
    </SlideOverPanel>
  );
}
