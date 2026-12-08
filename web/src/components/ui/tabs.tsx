"use client";
import * as React from "react";
import { cn } from "@/lib/utils";
interface TabsContextValue {
  value: string;
  setValue: (v: string) => void;
}
const TabsContext = React.createContext<TabsContextValue | null>(null);
function useTabs() {
  const ctx = React.useContext(TabsContext);
  if (!ctx) throw new Error("Tabs components must be used within <Tabs>");
  return ctx;
}
interface TabsProps extends React.ComponentProps<"div"> {
  value?: string;
  defaultValue?: string;
  onValueChange?: (v: string) => void;
}
function Tabs({
  value: controlledValue,
  defaultValue,
  onValueChange,
  className,
  children,
  ...props
}: TabsProps) {
  const [uncontrolled, setUncontrolled] = React.useState(defaultValue ?? "");
  const value = controlledValue ?? uncontrolled;
  const setValue = React.useCallback(
    (v: string) => {
      if (controlledValue === undefined) setUncontrolled(v);
      onValueChange?.(v);
    },
    [controlledValue, onValueChange],
  );
  return (
    <TabsContext.Provider value={{ value, setValue }}>
      <div
        data-slot="tabs"
        className={cn("flex flex-col gap-3", className)}
        {...props}
      >
        {children}
      </div>
    </TabsContext.Provider>
  );
}
function TabsList({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="tabs-list"
      role="tablist"
      className={cn(
        "inline-flex min-h-[44px] flex-wrap items-center gap-1 rounded-lg border-b border-border pb-2 text-muted-foreground",
        className,
      )}
      {...props}
    />
  );
}
function TabsTrigger({
  value,
  className,
  ...props
}: React.ComponentProps<"button"> & {
  value: string;
}) {
  const ctx = useTabs();
  const active = ctx.value === value;
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      data-state={active ? "active" : "inactive"}
      data-slot="tabs-trigger"
      onClick={() => ctx.setValue(value)}
      className={cn(
        "inline-flex min-h-[36px] items-center justify-center gap-1.5 whitespace-nowrap rounded-[8px] border border-transparent px-3 py-2 text-sm font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-accent-ring disabled:pointer-events-none disabled:opacity-50",
        active
          ? "border-rule-strong bg-panel-3 text-foreground"
          : "hover:text-foreground",
        className,
      )}
      {...props}
    />
  );
}
function TabsContent({
  value,
  className,
  ...props
}: React.ComponentProps<"div"> & {
  value: string;
}) {
  const ctx = useTabs();
  if (ctx.value !== value) return null;
  return (
    <div
      role="tabpanel"
      data-slot="tabs-content"
      className={cn("outline-none", className)}
      {...props}
    />
  );
}
export { Tabs, TabsList, TabsTrigger, TabsContent };
