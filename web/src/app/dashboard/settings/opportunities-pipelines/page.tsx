"use client";

import { SettingsHeading } from "@/components/settings-heading";
import { PipelinesTab } from "@/components/pipeline/pipelines-tab";

export default function OpportunitiesPipelinesPage() {
  return (
    <div className="w-full space-y-6">
      <SettingsHeading
        label="Pipelines"
        description="Define stages once here. The board keeps its working view and links back here to manage."
      />
      <PipelinesTab />
    </div>
  );
}
