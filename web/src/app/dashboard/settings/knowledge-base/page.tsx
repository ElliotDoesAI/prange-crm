"use client";
import { SettingsHeading } from "@/components/settings-heading";
import { KbTab } from "@/components/settings/kb-tab";
export default function KnowledgeBaseSettingsPage() {
  return (
    <div className="w-full space-y-6">
      <SettingsHeading label="Knowledge Base" />
      <p className="text-sm text-muted-foreground" data-testid="kb-framing">
        Manage workspace articles and reference files.
      </p>
      <KbTab />
    </div>
  );
}
