import Link from "next/link";
import type { ReactNode } from "react";
const paths = [
  ["Team and permissions", "staff"],
  ["Profile", "my-profile"],
  ["Integrations", "integrations"],
  ["Billing", "invoice-settings"],
  ["Pipeline settings", "opportunities-pipelines"],
  ["Data", "data"],
  ["Custom fields", "custom-fields"],
  ["Custom values", "custom-values"],
  ["Objects", "objects"],
  ["Import", "import"],
  ["Knowledge base", "knowledge-base"],
  ["Chat widget", "chat-widget"],
  ["Branding", "branding"],
  ["Features", "features"],
  ["Snapshots", "snapshots"],
  ["Audit logs", "audit-logs"],
  ["Team", "team"],
  ["Price book", "price-book"],
  ["Mobile app", "mobile-app"],
  ["Subaccounts", "subaccounts"],
  ["Tags", "tags"],
  ["Calendars", "calendars"],
  ["Calendar connections", "calendar-connect"],
];
export default function SettingsLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <nav aria-label="Settings" className="mb-5 flex flex-wrap gap-3">
        {paths.map(([label, slug]) => (
          <Link key={slug} href={"/dashboard/settings/" + slug}>
            {label}
          </Link>
        ))}
      </nav>
      {children}
    </>
  );
}
