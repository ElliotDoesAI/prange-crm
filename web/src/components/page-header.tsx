"use client";
import Link from "next/link";
import type { ReactNode } from "react";
export interface HeaderTab {
  label: string;
  href?: string;
  exact?: boolean;
  disabled?: boolean;
  comingSoon?: boolean;
  external?: boolean;
  icon?: ReactNode;
  onClick?: () => void;
  readiness?: number;
}
export function PageHeader({
  title,
  tabs,
  activeTab,
  right,
}: {
  title: string;
  tabs?: HeaderTab[];
  activeTab?: string;
  right?: ReactNode;
  readiness?: number;
  preserveTitle?: boolean;
}) {
  return (
    <header className="mb-4 border-b py-3">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">{title}</h1>
        {right}
      </div>
      <nav className="flex flex-wrap gap-4">
        {tabs
          ?.filter((tab) => !tab.comingSoon && !tab.disabled)
          .map((tab) =>
            tab.href ? (
              <Link
                key={tab.label}
                aria-current={tab.label === activeTab ? "page" : undefined}
                href={tab.href}
              >
                {tab.label}
              </Link>
            ) : (
              <button key={tab.label} onClick={tab.onClick}>
                {tab.label}
              </button>
            ),
          )}
      </nav>
    </header>
  );
}
