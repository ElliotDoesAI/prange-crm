import * as React from "react";

import { cn } from "@/lib/utils";

export function PageToolbar({
  left,
  right,
  className,
}: {

  left?: React.ReactNode;

  right?: React.ReactNode;
  className?: string;
}) {
  if (!left && !right) return null;
  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      {left && <div className="flex flex-wrap items-center gap-2">{left}</div>}
      {right && <div className="ml-auto flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  );
}
