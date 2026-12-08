"use client";

import { ContactPanel } from "@/components/contact-panel";

export function ConversationRightRail({ contactId }: { contactId: string }) {
  return (
    <div data-ui-surface="dark" className="flex min-h-full flex-col bg-background text-foreground">
      <ContactPanel key={contactId} contactId={contactId} showHeader showTasks showAppointments />
    </div>
  );
}
