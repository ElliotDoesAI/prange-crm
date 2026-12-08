"use client";

import * as React from "react";

export function useDiscardGuard({
  isDirty,
  onClose,
  description,
  onDirtyChange,
}: {
  isDirty: boolean;
  onClose: () => void;
  description: string;
  onDirtyChange?: (dirty: boolean) => void;
}) {
  const [discardOpen, setDiscardOpen] = React.useState(false);

  const requestClose = React.useCallback(() => {
    if (!isDirty) {
      onDirtyChange?.(false);
      onClose();
      return;
    }
    setDiscardOpen(true);
  }, [isDirty, onClose, onDirtyChange]);

  const confirmDiscard = React.useCallback(() => {
    setDiscardOpen(false);
    onDirtyChange?.(false);
    onClose();
  }, [onClose, onDirtyChange]);

  const dialogProps = {
    open: discardOpen,
    onOpenChange: setDiscardOpen,
    title: "Discard unsaved changes?",
    description,
    cancelLabel: "Keep editing",
    confirmLabel: "Discard changes",
    destructive: true,
    onConfirm: confirmDiscard,
  };

  return { discardOpen, setDiscardOpen, requestClose, confirmDiscard, dialogProps };
}
