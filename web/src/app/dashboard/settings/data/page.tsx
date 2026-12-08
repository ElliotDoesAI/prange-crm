"use client";
import * as React from "react";
import { useRouter } from "next/navigation";
import { SegmentedControl } from "@/components/ui/segmented-control";
import CustomFieldsPage from "@/components/settings/data/custom-fields";
import CustomValuesPage from "@/components/settings/data/custom-values";
import CustomObjectsPage from "@/components/settings/data/custom-objects";
type TabKey = "fields" | "values" | "objects";
const TABS: {
  value: TabKey;
  label: string;
}[] = [
  { value: "fields", label: "Fields" },
  { value: "values", label: "Values" },
  { value: "objects", label: "Objects" },
];
const TAB_KEYS = new Set<string>(TABS.map((t) => t.value));
export default function DataSettingsPage() {
  const router = useRouter();
  const [tab, setTab] = React.useState<TabKey>("fields");
  React.useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      const t = params.get("tab");
      if (t === "tags") router.replace("/dashboard/settings/tags");
      else if (t && TAB_KEYS.has(t)) setTab(t as TabKey);
    }
  }, [router]);
  return (
    <div className="w-full space-y-6">
      <div className="border-b border-border pb-4">
        <h2 className="text-lg font-bold tracking-tight text-foreground">
          Custom Data
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Fields, values, and objects your workspace uses across contacts and
          records.
        </p>
      </div>

      <div className="overflow-x-auto">
        <SegmentedControl
          options={TABS}
          value={tab}
          onValueChange={(v) => setTab(v as TabKey)}
          aria-label="Custom Data settings section"
        />
      </div>

      {tab === "fields" && <CustomFieldsPage />}
      {tab === "values" && <CustomValuesPage />}
      {tab === "objects" && <CustomObjectsPage />}
    </div>
  );
}
