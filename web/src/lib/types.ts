export type OrgType = "platform" | "agency" | "client";

export interface EffectiveBranding {
  product_name: string;

  logo_url: string;

  logo_url_light?: string;

  logo_icon_url?: string;

  favicon_url?: string;

  apple_touch_icon_url?: string;

  accent_color: string;

  is_default?: boolean;
}

export interface Org {
  id: string;
  name: string;
  slug: string;
  role: string;
  parent_org_id?: string | null;

  is_agency?: boolean;

  org_type?: OrgType;

  is_client?: boolean;

  timezone?: string;

  effective_logo_url?: string | null;

  effective_branding?: EffectiveBranding | null;

  deactivated_at?: string | null;
}

export type ActivityKind =
  | "sms"
  | "email"
  | "call"
  | "note"
  | "task"
  | "tag_added"
  | "tag_removed"
  | "field_changed"
  | "stage_changed"
  | "opportunity_created"
  | "appointment"
  | "agent_action"
  | "lead_created";

export interface Activity {
  id: string;
  kind: ActivityKind;
  direction?: "inbound" | "outbound" | null;
  body?: string | null;
  meta?: Record<string, unknown> | null;
  actor?: string | null;
  conversation_id?: string | null;
  created_at: string;
}

export interface ActivityListResponse {
  items: Activity[];
}

export interface Snapshot {
  id: string;
  name: string;
  created_at: string;
  source_org_id?: string | null;
}
