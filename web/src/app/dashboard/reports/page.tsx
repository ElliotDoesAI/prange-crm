"use client";
import { useState } from "react";
import { WorkspaceSummary } from "@/components/reports/workspace-summary";
import { AppointmentsTab } from "@/components/reports/appointments-tab";
export default function Reports() {
  const [days, setDays] = useState(30);
  return (
    <>
      <h1 className="text-xl font-semibold">Workspace reports</h1>
      <label className="my-4 block">
        Period{" "}
        <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[7, 30, 90].map((n) => (
            <option key={n} value={n}>
              {n} days
            </option>
          ))}
        </select>
      </label>
      <WorkspaceSummary days={days} />
      <AppointmentsTab days={days} />
    </>
  );
}
