export const MODULE_LABELS: Record<string, string> = {
  contacts: "Contacts",
  conversations: "Conversations",
  opportunities: "Opportunities",
  calendar: "Calendars",
  automations: "Automation",
  billing: "Checkout payments",
  settings: "Settings",
  reporting: "Reporting",
  tasks: "Tasks",
};

export const MODULE_ORDER: string[] = [
  "contacts",
  "conversations",
  "opportunities",
  "calendar",
  "tasks",
  "reporting",
  "automations",
  "billing",
  "settings",
];

export function moduleLabel(key: string): string {
  return MODULE_LABELS[key] ?? key;
}

export function orderModules(modules: string[]): string[] {
  const set = new Set(modules);
  const ordered = MODULE_ORDER.filter((m) => set.has(m));
  const extra = modules.filter((m) => !MODULE_ORDER.includes(m));
  return [...ordered, ...extra];
}

export const ROLE_KIND_LABELS: Record<string, string> = {
  agency_admin: "Managing workspace admin",
  agency_user: "Managing workspace member",
  account_admin: "Account Admin",
  account_user: "Account User",
  client: "Client (white-label)",
};

export const ROLE_KINDS = [
  "account_admin",
  "account_user",
  "agency_admin",
  "agency_user",
  "client",
] as const;
