"use client";

import * as React from "react";
import { Trash2, Star } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { toast } from "@/components/ui/sonner";
import { apiFetch } from "@/lib/api";
import {
  schedulingApi,
  PRIORITY_LABELS,
  COMMON_TIMEZONES,
  type CalendarMember,
  type MemberIn,
} from "@/lib/scheduling";
import { apiMessage } from "@/lib/scheduling-errors";

interface StaffMember {
  user_id: string;
  email: string;
  role: string;
}

interface MemberDraft {
  member_user_id: string;
  priority: number;
  is_primary: boolean;
  timezone: string;
}

export function MembersEditor({
  open,
  onClose,
  calendarId,
  current,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  calendarId: string;
  current: CalendarMember[];
  onSaved: () => void;
}) {
  const [staff, setStaff] = React.useState<StaffMember[]>([]);
  const [rows, setRows] = React.useState<MemberDraft[]>([]);
  const [saving, setSaving] = React.useState(false);

  React.useEffect(() => {
    if (!open) return;
    setRows(
      current.map((m) => ({
        member_user_id: m.member_user_id,
        priority: m.priority,
        is_primary: m.is_primary,
        timezone: m.timezone,
      }))
    );
    void apiFetch<StaffMember[]>("/api/v1/staff")
      .then(setStaff)
      .catch(() => setStaff([]));
  }, [open, current]);

  const emailOf = (userId: string) =>
    staff.find((s) => s.user_id === userId)?.email ?? userId.slice(0, 8);

  const availableStaff = staff.filter(
    (s) => !rows.some((r) => r.member_user_id === s.user_id)
  );

  const addRow = (userId: string) => {
    setRows((r) => [
      ...r,
      {
        member_user_id: userId,
        priority: 0.5,
        is_primary: r.length === 0,
        timezone: "UTC",
      },
    ]);
  };

  const patch = (idx: number, p: Partial<MemberDraft>) =>
    setRows((r) =>
      r.map((row, i) => {
        if (i !== idx) {

          if (p.is_primary) return { ...row, is_primary: false };
          return row;
        }
        return { ...row, ...p };
      })
    );

  const remove = (idx: number) =>
    setRows((r) => r.filter((_, i) => i !== idx));

  const save = async () => {
    setSaving(true);
    try {
      const payload: MemberIn[] = rows.map((r) => ({
        member_user_id: r.member_user_id,
        priority: r.priority,
        is_primary: r.is_primary,
        timezone: r.timezone,
      }));
      await schedulingApi.setMembers(calendarId, payload);
      toast.success("Members saved");
      onSaved();
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save members"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title="Calendar members"
      subtitle="Hosts, booking priority and time zones"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving…" : "Save members"}
          </Button>
        </>
      }
    >
      <div className="space-y-6">
        {rows.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border bg-muted/20 px-4 py-8 text-center text-sm text-muted-foreground">
            No members assigned yet.
          </p>
        ) : (
          <div className="space-y-4">
            {rows.map((row, idx) => (
              <div
                key={row.member_user_id}
                className="space-y-4 rounded-xl border border-border bg-card p-4"
              >
                <div className="flex items-center justify-between gap-3 border-b border-border pb-3">
                  <span className="min-w-0 break-all text-sm font-semibold text-foreground">
                    {emailOf(row.member_user_id)}
                  </span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    onClick={() => remove(idx)}
                    aria-label={`Remove ${emailOf(row.member_user_id)}`}
                  >
                    <Trash2 className="size-3.5" />
                  </Button>
                </div>
                <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
                  <div className="min-w-0 space-y-2">
                    <Label>Booking priority</Label>
                    <Select
                      value={String(row.priority)}
                      onValueChange={(v) =>
                        patch(idx, { priority: parseFloat(v) })
                      }
                    >
                      <SelectTrigger aria-label={`Booking priority for ${emailOf(row.member_user_id)}`}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {Object.entries(PRIORITY_LABELS).map(([v, label]) => (
                          <SelectItem key={v} value={v}>
                            {label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="min-w-0 space-y-2">
                    <Label>Time zone</Label>
                    <Select
                      value={row.timezone}
                      onValueChange={(v) => patch(idx, { timezone: v })}
                    >
                      <SelectTrigger aria-label={`Time zone for ${emailOf(row.member_user_id)}`}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {[row.timezone, ...COMMON_TIMEZONES]
                          .filter((tz, i, arr) => arr.indexOf(tz) === i)
                          .map((tz) => (
                            <SelectItem key={tz} value={tz}>
                              {tz}
                            </SelectItem>
                          ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
                <Button
                  type="button"
                  variant={row.is_primary ? "secondary" : "outline"}
                  size="sm"
                  onClick={() => patch(idx, { is_primary: !row.is_primary })}
                  aria-pressed={row.is_primary}
                  aria-label={`Primary owner: ${emailOf(row.member_user_id)}`}
                >
                  <Star className={`size-4 ${row.is_primary ? "fill-current text-accent-text" : ""}`} />
                  {row.is_primary ? "Primary owner" : "Set as primary owner"}
                </Button>
              </div>
            ))}
          </div>
        )}

        {availableStaff.length > 0 && (
          <div className="space-y-2 border-t border-border pt-5">
            <Label>Add a member</Label>
            <Select value="" onValueChange={(v) => v && addRow(v)}>
              <SelectTrigger aria-label="Add a member">
                <span className="text-muted-foreground">Choose a team member</span>
              </SelectTrigger>
              <SelectContent>
                {availableStaff.map((s) => (
                  <SelectItem key={s.user_id} value={s.user_id}>
                    {s.email}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">Available members come from Settings / My Staff.</p>
          </div>
        )}
      </div>
    </SlideOverPanel>
  );
}
