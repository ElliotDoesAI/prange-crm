

export interface Org {
  id: string;
  name: string;
  slug: string;
  is_agency: boolean;
}

export interface PermissionCell {
  enabled: boolean;
  view: boolean;
  edit: boolean;
}

export interface PermissionSet {
  id: string;
  name: string;
  role_kind: string;
  matrix: Record<string, PermissionCell>;
  is_system: boolean;
}

export interface ClientWindow {
  nav: string[];
  enabled: boolean;
}

export interface Me {
  user_id: string;
  email: string | null;
  org_id: string;
  org_name: string;
  role: string;
  is_client: boolean;
  is_agency_admin: boolean;
  assigned_data_only: boolean;
  permission_set: PermissionSet | null;
  modules: string[];
  client_window?: ClientWindow | null;
}

export const CLIENT_PRESET_NAV = [
  "/dashboard/get-started", // so a fresh buyer can return to finish onboarding
  "/dashboard/launchpad", // alias of get-started - see the lockstep note above
  "/dashboard/inbox",
  "/dashboard/contacts",
  "/dashboard/calendars",
  "/dashboard/reports",
];

export function clientNavSet(me: Me | null): Set<string> {
  const cw = me?.client_window;
  if (cw?.enabled && Array.isArray(cw.nav) && cw.nav.length > 0) {
    return new Set(cw.nav);
  }
  return new Set(CLIENT_PRESET_NAV);
}

/** True if the effective matrix grants `action` on `module` (mirrors web moduleAllows). */
export function moduleAllows(
  me: Me | null,
  module: string,
  action: "view" | "edit" = "view"
): boolean {
  if (!me) return false;
  if (me.role === "owner" || me.role === "admin") return true;
  if (!me.permission_set) return false;
  const cell = me.permission_set.matrix?.[module];
  if (!cell || !cell.enabled) return false;
  return action === "view" ? !!cell.view : !!cell.edit;
}

// --- Settings: team + tags -------------------------------------------------
export interface StaffMember {
  user_id: string;
  email: string | null;
  role: string;
  created_at?: string | null;
}

export interface Tag {
  id: string;
  name: string;
  color?: string | null;
  created_at?: string | null;
}

// --- Conversations / inbox -------------------------------------------------
export interface ConversationSummary {
  id: string;
  contact_id: string;
  contact_name: string;
  contact_phone: string;
  channel: string;
  last_message_at: string | null;
  last_message_preview: string | null;
  unread_count: number;
  status: string;
  assigned_to?: string | null;
}

export interface ConversationListResponse {
  conversations: ConversationSummary[];
  total: number;
}

export interface ThreadMessage {
  id: string;
  direction?: string | null;
  body: string;
  status?: string;
  created_at: string;
  kind: string;
  meta?: Record<string, unknown> | null;
  actor?: string | null;

  is_suggestion?: boolean;
}

// --- Contacts --------------------------------------------------------------
export interface ContactListItem {
  id: string;
  full_name: string | null;
  phone: string | null;
  email: string | null;
  company: string | null;
}

export interface ContactListResponse {
  contacts: ContactListItem[];
  total: number;
}

export interface Contact extends ContactListItem {
  first_name?: string | null;
  last_name?: string | null;
  source?: string | null;
  tags?: string[] | null;
  custom?: Record<string, unknown> | null;
  dnc?: boolean | null;
  notes?: string | null;
  created_at?: string | null;
}

/** Editable subset for the mobile contact create/update sheets. */
export interface ContactWrite {
  first_name?: string | null;
  last_name?: string | null;
  phone?: string | null;
  email?: string | null;
  company?: string | null;
  notes?: string | null;
}

export interface Activity {
  id: string;
  kind: string;
  body?: string | null;
  direction?: string | null;
  created_at: string;
  meta?: Record<string, unknown> | null;
  actor?: string | null;
}

export interface ActivityListResponse {
  items: Activity[];
}

// --- Pipeline / opportunities ----------------------------------------------
export interface OpportunityContact {
  id: string;
  full_name: string | null;
  phone: string | null;
  company: string | null;
}

export interface Opportunity {
  id: string;
  title: string;
  value: number | null;
  status: string;
  position: number;
  updated_at?: string | null;
  contact: OpportunityContact | null;
}

export interface BoardStage {
  id: string;
  name: string;
  position: number;
  opportunities: Opportunity[];
}

export interface Board {
  pipeline: { id: string; name: string };
  stages: BoardStage[];
}

export interface PipelineStageSummary {
  id: string;
  name: string;
  position: number;
}

export interface PipelineSummary {
  id: string;
  name: string;
  is_default: boolean;
  stages: PipelineStageSummary[];
}

/** A contact's linked opportunities (GET /contacts/{id}/opportunities). */
export interface OpportunitySummary {
  id: string;
  title: string;
  value: number | null;
  status: string;
  pipeline_id: string;
  stage_id: string;
  stage_name?: string | null;
}

// --- Reports / dashboard ---------------------------------------------------
export interface DashboardReport {
  days: number;
  stage_distribution: {
    stage_id: string;
    stage: string;
    count: number;
    value: number;
  }[];
  conversion: number;
  totals: {
    open_value: number;
    opportunities: number;
    new_contacts: number;
  };
  activity_volume?: { kind: string; count: number }[];
}

export interface Booking {
  id: string;
  calendar_id: string;
  event_type_id: string;
  contact_id: string | null;
  assigned_member_user_id: string | null;
  title: string;
  start: string;
  end: string;
  timezone: string;
  status: string;
  source: string;
}

export interface BookingListResponse {
  items: Booking[];
}

export interface Calendar {
  id: string;
  name: string;
  description: string | null;
  slug: string;
  calendar_type: string;
  is_active: boolean;
}

export interface EventType {
  id: string;
  calendar_id: string;
  name: string;
  slug: string;
  description: string | null;
  duration_min: number;
  is_active: boolean;
}

export interface Slot {
  start: string;
  end: string;
  seats_remaining?: number;
}

export const JOB_STATUSES = [
  "scheduled",
  "in_progress",
  "done",
  "cancelled",
  "invoiced",
] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];

export const JOB_VISIT_STATUSES = [
  "scheduled",
  "in_progress",
  "done",
  "cancelled",
] as const;
export type JobVisitStatus = (typeof JOB_VISIT_STATUSES)[number];

/** A scheduled unit of field work (lean - the crew's "job"). */
export interface Job {
  id: string;
  contact_id: string;
  quote_id: string | null;
  title: string;
  status: JobStatus;
  address: string | null;
  notes: string | null;
  recurrence: { freq?: string; count?: number } | null;
}

export interface JobListResponse {
  items: Job[];
}

/** A before/after field photo on a visit (`visit.photos` items). */
export interface VisitPhoto {
  url: string;
  path?: string | null;
  caption?: string | null;
  slot?: "before" | "after" | "other";
  taken_at?: string | null;
  by?: string | null;
}

/** One on-site checklist line (`visit.checklist` items). */
export interface ChecklistItem {
  label: string;
  done: boolean;
  note?: string | null;
}

/** One occurrence of work on a job - the field visit (GET /jobs/{id}/visits).
 * Carries the WS4 field-execution payload (photos / checklist / completion). */
export interface JobVisit {
  id: string;
  job_id: string;
  assigned_member_user_id: string | null;
  booking_id: string | null;
  title: string | null;
  status: JobVisitStatus;
  start: string;
  end: string;
  timezone: string;
  occurrence_key: string | null;
  notes: string | null;
  photos: VisitPhoto[];
  checklist: ChecklistItem[];
  completed_at: string | null;
  completed_by: string | null;
}

export interface JobVisitListResponse {
  items: JobVisit[];
}

/** A visit on the crew's "My Day" feed - the visit + its job/contact context. */
export interface MyDayVisit extends JobVisit {
  job_title: string | null;
  job_status: JobStatus;
  address: string | null;
  contact_id: string;
  contact_name: string | null;
}

/** GET /jobs/visits/my-day?date= - the logged-in member's visits for a day. */
export interface MyDayResponse {
  date: string;
  member_user_id: string;
  visits: MyDayVisit[];
}

/** One file/image attached to a team message (the shape `/team/.../upload` returns
 * and that the message POST stores verbatim in `attachments`). */
export interface TeamAttachment {
  type: "image" | "file";
  url: string;
  filename?: string | null;
  size?: number | null;
  content_type?: string | null;
}

/** A team channel (or DM channel) - `serialize_channel` + the DM-augmented fields. */
export interface TeamChannel {
  id: string;
  name: string;
  display_name: string;
  description?: string | null;
  kind: string; // 'channel' | 'dm'
  is_private: boolean;
  is_archived: boolean;
  purpose?: string | null;
  created_at?: string | null;
  /** Per-principal unread count (channel + dm list endpoints stamp it). */
  unread?: number;
  // DM-only (from /team/dms):
  peer_principal?: string | null;
  peer_email?: string | null;
}

/** A team message row (`serialize_message`). */
export interface TeamMessage {
  id: string;
  seq: number;
  channel_id: string;
  thread_root_id?: string | null;
  author: string;
  author_name?: string | null;
  is_bot: boolean;
  body: string | null;
  attachments: TeamAttachment[];
  mentions?: string[] | null;
  meta?: Record<string, unknown> | null;
  edited_at?: string | null;
  deleted_at?: string | null;
  created_at: string;
}

/** A directory entry for @mention / author display (`GET /team/directory`). */
export interface TeamDirectoryMember {
  principal: string;
  name: string;
  email?: string | null;
  is_self?: boolean;
  is_bot?: boolean;
}

/** The slimmer visit shape returned by /jobs/dispatch (no member/notes per visit). */
export interface DispatchVisit {
  id: string;
  job_id: string;
  title: string | null;
  status: JobVisitStatus;
  start: string;
  end: string;
  timezone: string;
}

/** GET /jobs/dispatch?date= - visits grouped by assigned member (null = Unassigned). */
export interface DispatchFeed {
  date: string;
  members: { member_user_id: string | null; visits: DispatchVisit[] }[];
}
