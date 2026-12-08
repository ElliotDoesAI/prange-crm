"use client";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import type { TriggerLink } from "@/lib/trigger-links";
import { useDiscardGuard } from "@/lib/use-discard-guard";
export function LinkEditor({
  open,
  onOpenChange,
  link,
  onSave,
  saving,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  link: TriggerLink | null;
  onSave: (body: { name: string; destination_url: string }) => Promise<void>;
  saving: boolean;
}) {
  const [name, setName] = React.useState("");
  const [destinationUrl, setDestinationUrl] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (open) {
      setName(link?.name ?? "");
      setDestinationUrl(link?.destination_url ?? "");
      setError(null);
    }
  }, [open, link]);
  const isEdit = link !== null;
  const isDirty =
    name !== (link?.name ?? "") ||
    destinationUrl !== (link?.destination_url ?? "");
  const guard = useDiscardGuard({
    isDirty,
    onClose: () => onOpenChange(false),
    description: "Your link edits will be lost.",
  });
  async function handleSave() {
    if (!name.trim()) {
      setError("Name is required.");
      return;
    }
    if (!/^https?:\/\//i.test(destinationUrl.trim())) {
      setError("Destination URL must start with http:// or https://.");
      return;
    }
    setError(null);
    try {
      await onSave({
        name: name.trim(),
        destination_url: destinationUrl.trim(),
      });
    } catch {
      setError("Couldn't save the link.");
    }
  }
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v) guard.requestClose();
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{isEdit ? "Edit link" : "New trigger link"}</DialogTitle>
          <DialogDescription>
            Wrap any URL in a trackable redirect that identifies the clicking
            contact.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-2">
          <section
            aria-label="Link identity"
            className="space-y-3 rounded-xl border border-border bg-card p-4"
          >
            <div className="space-y-1.5">
              <Label htmlFor="link-name">Name</Label>
              <Input
                id="link-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Spring promo"
              />
            </div>
          </section>
          <section
            aria-label="Destination"
            className="space-y-3 rounded-xl border border-border bg-card p-4"
          >
            <div className="space-y-1.5">
              <Label htmlFor="link-destination">Destination URL</Label>
              <Input
                id="link-destination"
                value={destinationUrl}
                onChange={(e) => setDestinationUrl(e.target.value)}
                placeholder="https://example.com/promo"
              />
              <p className="text-xs text-muted-foreground">
                Contacts who click get identified; clicks can fire automations.
              </p>
            </div>
          </section>
          {error && (
            <p className="text-xs font-medium text-destructive">{error}</p>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={guard.requestClose}>
            Cancel
          </Button>
          <Button onClick={handleSave} disabled={saving}>
            {saving ? "Saving…" : isEdit ? "Save" : "Create link"}
          </Button>
        </DialogFooter>
      </DialogContent>
      <ConfirmDialog {...guard.dialogProps} />
    </Dialog>
  );
}
