"use client";

import { useState } from "react";
import { Send, Tag } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { contactsExtraApi } from "@/lib/contacts-extra";
import { useDiscardGuard } from "@/lib/use-discard-guard";
import { liveActionIds, type ActionSnapshot } from "@/lib/contacts-workflow";
import { toast } from "@/components/ui/sonner";

export function BulkTagDialog({
  open,
  onOpenChange,
  snapshot,
  currentOrgId,
  currentScopeKey,
  onDone,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  snapshot: ActionSnapshot | null;
  currentOrgId: string;
  currentScopeKey: string;
  onDone: () => void;
}) {
  const [tagName, setTagName] = useState("");
  const [tagAction, setTagAction] = useState<"add" | "remove">("add");
  const [busy, setBusy] = useState(false);
  const ids = liveActionIds(snapshot, { orgId: currentOrgId, scopeKey: currentScopeKey }) ?? [];

  const guard = useDiscardGuard({
    isDirty: tagName !== "" || tagAction !== "add",
    onClose: () => onOpenChange(false),
    description: "Your bulk-tag details will be lost.",
  });

  const run = async () => {
    const name = tagName.trim();
    const live = liveActionIds(snapshot, { orgId: currentOrgId, scopeKey: currentScopeKey });
    if (!name || !live) {
      if (!live) {
        toast.error("Selection is no longer on this page. Nothing was changed.");
        onOpenChange(false);
      }
      return;
    }
    setBusy(true);
    try {
      const r = await contactsExtraApi.bulkTag(live, name, tagAction, snapshot?.orgId);
      toast.success(
        `${tagAction === "add" ? "Tagged" : "Untagged"} ${r.affected} contact${
          r.affected === 1 ? "" : "s"
        }`
      );
      onOpenChange(false);
      setTagName("");
      onDone();
    } catch {
      toast.error("Bulk tag failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) guard.requestClose(); }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>
            {tagAction === "add" ? "Tag" : "Remove tag from"} {ids.length} contacts
          </DialogTitle>
          <DialogDescription>Only visible selected contacts on this page change.</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <Select value={tagAction} onValueChange={(v) => setTagAction(v as "add" | "remove")}>
            <SelectTrigger className="h-11 min-h-11">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="add">Add tag</SelectItem>
              <SelectItem value="remove">Remove tag</SelectItem>
            </SelectContent>
          </Select>
          <div className="space-y-1.5">
            <Label htmlFor="bulk-tag-name">Tag name</Label>
            <Input
              id="bulk-tag-name"
              value={tagName}
              onChange={(e) => setTagName(e.target.value)}
              placeholder="Tag name"
              autoFocus
            />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={guard.requestClose}>
            Cancel
          </Button>
          <Button onClick={() => void run()} disabled={busy || !tagName.trim()}>
            <Tag className="size-3.5" />
            {busy ? "Applying…" : tagAction === "add" ? "Add tag" : "Remove tag"}
          </Button>
        </DialogFooter>
      </DialogContent>
      <ConfirmDialog {...guard.dialogProps} />
    </Dialog>
  );
}
