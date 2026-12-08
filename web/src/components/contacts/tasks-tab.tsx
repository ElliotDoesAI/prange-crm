"use client";

import { ContactTasks } from "@/components/contacts/contact-tasks";
import type { TaskBucket } from "@/lib/contacts-workflow";

export function TasksTab({
  bucket,
  page,
  onBucketChange,
  onPageChange,
  onOpenContact,
}: {
  bucket: TaskBucket;
  page: number;
  onBucketChange: (next: TaskBucket) => void;
  onPageChange: (next: number) => void;
  onOpenContact: (id: string) => void;
}) {
  return (
    <div className="space-y-5">
      <div><h2 className="text-lg font-semibold tracking-tight">Tasks</h2><p className="mt-1 text-sm text-muted-foreground">Follow-ups and next steps for your contacts.</p></div>
    <ContactTasks
      mode="org"
      bucket={bucket}
      page={page}
      onBucketChange={onBucketChange}
      onPageChange={onPageChange}
      onOpenContact={onOpenContact}
      cacheKey="components/contacts/tasks-tab.tsx#workflow"
    />
    </div>
  );
}
