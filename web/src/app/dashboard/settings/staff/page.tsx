"use client";

import * as React from "react";
import { useCallback, useEffect, useState } from "react";
import {
  Users,
  UserPlus,
  X,
  Shield,
  Plus,
  Copy,
  Pencil,
  Trash2,
  Lock,
  RotateCcw,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { SlideOverPanel } from "@/components/ui/slide-over-panel";
import { formatDate } from "@/lib/format";
import { apiFetch, ApiError } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { SettingsHeading } from "@/components/settings-heading";
import { ContentState } from "@/components/ui/content-state";
import { usePageData, type PageLoadState } from "@/lib/use-page-data";
import { useMe, type Me, type PermissionSet, type PermissionCell } from "@/lib/use-me";
import {
  moduleLabel,
  orderModules,
  ROLE_KIND_LABELS,
  ROLE_KINDS,
} from "@/lib/permission-modules";

type StaffRole = "owner" | "admin" | "member";

interface StaffMember {
  user_id: string;
  email: string;
  role: StaffRole;
  created_at: string;
}

interface MemberPerm {
  user_id: string;
  permission_set_id: string | null;
  assigned_data_only: boolean;
  is_client: boolean;
}

type MemberPermissionsResponse = Omit<
  Me,
  "email" | "org_name" | "org_type" | "client_window"
>;

interface InviteDelivery {
  email: boolean;
  sms: boolean;
  channels: string[];
  notes: string[];
}

interface InviteResponse {
  status: "invited";
  user_id: string;
  role: StaffRole;
  is_new_user: boolean;
  already_member: boolean;
  link_sent: boolean;
  delivery: InviteDelivery;
}

const ROLES: StaffRole[] = ["owner", "admin", "member"];

function describeDelivery(res: InviteResponse): string {
  const { delivery, link_sent, already_member } = res;
  const prefix = already_member ? "Already a member" : "Invited";
  if (!link_sent) {
    return `${prefix}, but the login link could not be generated. Add the user manually or retry.`;
  }
  if (delivery.channels.length === 0) {
    const reason = delivery.notes.includes("email_unavailable")
      ? "no mailbox connected and no phone provided"
      : "delivery failed";
    return `${prefix} - link created but NOT sent (${reason}). Connect a mailbox or add a phone, then re-invite.`;
  }
  const via = delivery.channels
    .map((c) => (c === "email" ? "email" : "SMS"))
    .join(" + ");
  return `${prefix} - login link sent via ${via}.`;
}

function apiMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String((parsed as { detail: unknown }).detail);
      }
    } catch {

    }
    return body || fallback;
  }
  return fallback;
}

function MatrixEditor({
  modules,
  matrix,
  onChange,
  readOnly,
}: {
  modules: string[];
  matrix: Record<string, PermissionCell>;
  onChange: (next: Record<string, PermissionCell>) => void;
  readOnly?: boolean;
}) {
  const ordered = orderModules(modules);

  const cellOf = (m: string): PermissionCell =>
    matrix[m] ?? { enabled: false, view: false, edit: false };

  const set = (m: string, patch: Partial<PermissionCell>) => {
    if (readOnly) return;
    const cur = cellOf(m);
    let next: PermissionCell = { ...cur, ...patch };

    if (next.edit) next.view = true;
    if (!next.enabled) next = { enabled: false, view: false, edit: false };
    onChange({ ...matrix, [m]: next });
  };

  return (
    <div className="overflow-hidden rounded-lg border border-border/60">
      <Table>
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead>Module</TableHead>
            <TableHead className="w-24 text-center">Enabled</TableHead>
            <TableHead className="w-24 text-center">View</TableHead>
            <TableHead className="w-24 text-center">Edit</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {ordered.map((m) => {
            const c = cellOf(m);
            return (
              <TableRow key={m}>
                <TableCell className="font-medium text-foreground">
                  {moduleLabel(m)}
                </TableCell>
                <TableCell className="text-center">
                  <div className="flex justify-center">
                    <Switch
                      checked={c.enabled}
                      onCheckedChange={(v) => set(m, { enabled: v })}
                      disabled={readOnly}
                      aria-label={`${moduleLabel(m)} enabled`}
                    />
                  </div>
                </TableCell>
                <TableCell className="text-center">
                  <div className="flex justify-center">
                    <Switch
                      checked={c.view}
                      onCheckedChange={(v) => set(m, { view: v })}
                      disabled={readOnly || !c.enabled}
                      aria-label={`${moduleLabel(m)} view`}
                    />
                  </div>
                </TableCell>
                <TableCell className="text-center">
                  <div className="flex justify-center">
                    <Switch
                      checked={c.edit}
                      onCheckedChange={(v) => set(m, { edit: v })}
                      disabled={readOnly || !c.enabled}
                      aria-label={`${moduleLabel(m)} edit`}
                    />
                  </div>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}

type PresetKey = "blank" | "standard" | "full";

const PRESETS: {
  key: PresetKey;
  label: string;
  hint: string;
  name?: string;
  description?: string;
}[] = [
  { key: "blank", label: "Start blank", hint: "Every module off - build it up yourself." },
  {
    key: "standard",
    label: "Standard user",
    hint: "Day-to-day work modules. No billing or settings.",
  },
  { key: "full", label: "Full access", hint: "Every module on, view and edit." },
];

function presetMatrix(key: PresetKey, modules: string[]): Record<string, PermissionCell> {
  const off: PermissionCell = { enabled: false, view: false, edit: false };
  const editable: PermissionCell = { enabled: true, view: true, edit: true };
  const viewOnly: PermissionCell = { enabled: true, view: true, edit: false };


  const STANDARD_EDIT = new Set([
    "contacts",
    "conversations",
    "opportunities",
    "calendar",
    "tasks",
    "reporting",
  ]);
  const STANDARD_VIEW = new Set(["automations"]);
  const out: Record<string, PermissionCell> = {};
  for (const m of modules) {
    if (key === "full") out[m] = { ...editable };

    else if (key === "standard")
      out[m] = STANDARD_EDIT.has(m)
        ? { ...editable }
        : STANDARD_VIEW.has(m)
          ? { ...viewOnly }
          : { ...off };
    else out[m] = { ...off };
  }
  return out;
}

function PermissionSetEditor({
  open,
  onClose,
  set,
  modules,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  set: PermissionSet | null;
  modules: string[];
  onSaved: () => void;
}) {
  const isNew = set === null;
  const [name, setName] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [roleKind, setRoleKind] = React.useState<string>("account_user");
  const [matrix, setMatrix] = React.useState<Record<string, PermissionCell>>({});
  const [saving, setSaving] = React.useState(false);
  const [resetting, setResetting] = React.useState(false);
  const [resetAvailable, setResetAvailable] = React.useState(true);
  const [activePreset, setActivePreset] = React.useState<PresetKey | null>(null);

  const applyPreset = (key: PresetKey) => {
    const preset = PRESETS.find((p) => p.key === key);
    setActivePreset(key);
    setMatrix(presetMatrix(key, modules));

    if (preset?.name && !name.trim()) setName(preset.name);
    if (preset?.description && !description.trim()) setDescription(preset.description);
  };

  React.useEffect(() => {
    if (!open) return;
    setName(set?.name ?? "");
    setDescription(set?.description ?? "");
    setRoleKind(set?.role_kind ?? "account_user");
    setResetAvailable(true);
    setActivePreset(null);

    const seeded: Record<string, PermissionCell> = {};
    for (const m of modules) {
      seeded[m] = set?.matrix?.[m] ?? { enabled: false, view: false, edit: false };
    }
    setMatrix(seeded);
  }, [open, set, modules]);

  const isSystem = !!set?.is_system;

  const save = async () => {
    if (!name.trim()) {
      toast.error("Name is required");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        name: name.trim(),
        description: description.trim() || null,
        role_kind: roleKind,
        matrix,
      };
      if (isNew) {
        await apiFetch<PermissionSet>("/api/v1/permission-sets", {
          method: "POST",
          body: JSON.stringify(payload),
        });
      } else {
        await apiFetch<PermissionSet>(`/api/v1/permission-sets/${set!.id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
      }
      toast.success(isNew ? "Permission set created" : "Permission set saved");
      onSaved();
      onClose();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to save permission set"));
    } finally {
      setSaving(false);
    }
  };

  const resetToFactory = async () => {
    if (!set) return;
    if (!window.confirm(`Reset "${set.name}" to its factory defaults? This discards any edits.`)) return;
    setResetting(true);
    try {
      await apiFetch<PermissionSet>(`/api/v1/permission-sets/${set.id}/reset`, {
        method: "POST",
      });
      toast.success("Reset to factory defaults");
      onSaved();
      onClose();
    } catch (err) {
      if (err instanceof ApiError && (err.status === 404 || err.status === 405)) {
        setResetAvailable(false);
        toast("Reset isn't available yet on this server.");
      } else {
        toast.error(apiMessage(err, "Failed to reset"));
      }
    } finally {
      setResetting(false);
    }
  };

  return (
    <SlideOverPanel
      open={open}
      onClose={onClose}
      width="lg"
      title={isNew ? "New permission set" : `Edit ${set!.name}`}
      subtitle={
        isSystem
          ? "System default - editable for owner/admin. Reset any time to restore the factory matrix."
          : "Module rows x enabled / view / edit toggles."
      }
      footer={
        <>
          {isSystem && resetAvailable && (
            <Button variant="outline" onClick={resetToFactory} disabled={resetting || saving}>
              <RotateCcw className="size-4" />
              {resetting ? "Resetting…" : "Reset to factory defaults"}
            </Button>
          )}
          <Button variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving…" : isNew ? "Create set" : "Save changes"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="space-y-1.5">
          <Label htmlFor="ps-name">Name</Label>
          <Input
            id="ps-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Sales Rep"
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="ps-desc">Description</Label>
          <Input
            id="ps-desc"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Optional"
          />
        </div>
        <div className="space-y-1.5">
          <Label>Role kind</Label>
          <Select value={roleKind} onValueChange={setRoleKind}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {ROLE_KINDS.map((rk) => (
                <SelectItem key={rk} value={rk}>
                  {ROLE_KIND_LABELS[rk]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {isNew && (
          <div className="space-y-1.5 pt-1">
            <Label>Start from</Label>
            <div className="grid grid-cols-2 gap-2" data-testid="permset-presets">
              {PRESETS.map((p) => (
                <button
                  key={p.key}
                  type="button"
                  data-testid={`permset-preset-${p.key}`}
                  onClick={() => applyPreset(p.key)}
                  className={`rounded-lg border p-2.5 text-left transition-colors ${
                    activePreset === p.key
                      ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                      : "border-border/60 hover:border-border hover:bg-muted/40"
                  }`}
                >
                  <div className="text-sm font-medium text-foreground">{p.label}</div>
                  <div className="text-xs text-muted-foreground">{p.hint}</div>
                </button>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">
              A preset is just a starting point - adjust any toggle below before saving.
            </p>
          </div>
        )}

        <div className="space-y-1.5 pt-1">
          <Label>Module permissions</Label>
          <MatrixEditor
            modules={modules}
            matrix={matrix}
            onChange={(next) => {
              setActivePreset(null);
              setMatrix(next);
            }}
          />
        </div>
      </div>
    </SlideOverPanel>
  );
}

function StaffTable({
  staffState,
  memberPerms,
  sets,
  onRoleChange,
  onRemove,
  onPatchMember,
  rowBusy,
}: {
  staffState: PageLoadState<StaffMember[]>;
  memberPerms: Record<string, MemberPerm>;
  sets: PermissionSet[];
  onRoleChange: (member: StaffMember, role: StaffRole) => void;
  onRemove: (member: StaffMember) => void;
  onPatchMember: (userId: string, patch: Partial<MemberPerm>) => void;
  rowBusy: Record<string, boolean>;
}) {
  const memberOf = (userId: string): MemberPerm =>
    memberPerms[userId] ?? {
      user_id: userId,
      permission_set_id: null,
      assigned_data_only: false,
      is_client: false,
    };

  return (
    <ContentState
      state={staffState}
      variant="table"
      skeletonRows={3}
      empty={{
        icon: <Users className="size-5" />,
        title: "No team members yet",
        description: "Invite someone to get started.",
      }}
    >
      {(staffList) => (
        <div className="overflow-x-auto">
        <Table className="min-w-[760px]">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Email</TableHead>
              <TableHead className="w-28">Role</TableHead>
              <TableHead className="w-52">Permission set</TableHead>
              <TableHead className="w-32 text-center">Assigned only</TableHead>
              <TableHead className="w-24 text-center">Client</TableHead>
              <TableHead className="w-16 text-right">Remove</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {staffList.map((member) => {
              const busy = rowBusy[member.user_id] ?? false;
              const mp = memberOf(member.user_id);
              const isOwnerAdmin = member.role === "owner" || member.role === "admin";
              return (
                <TableRow key={member.user_id}>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-foreground">{member.email}</span>
                      {mp.is_client && (
                        <Badge variant="secondary" className="shrink-0">
                          Client
                        </Badge>
                      )}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      Joined {formatDate(member.created_at)}
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="w-28">
                      <Select
                        value={member.role}
                        onValueChange={(v) => onRoleChange(member, v as StaffRole)}
                      >
                        <SelectTrigger className="h-8">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {ROLES.map((r) => (
                            <SelectItem key={r} value={r}>
                              {r}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  </TableCell>
                  <TableCell>
                    <Select
                      value={mp.permission_set_id ?? "none"}
                      onValueChange={(v) =>
                        onPatchMember(member.user_id, {
                          permission_set_id: v === "none" ? null : v,
                        })
                      }
                    >
                      <SelectTrigger className="h-8">
                        <SelectValue placeholder="None" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="none">None (full access)</SelectItem>
                        {sets.map((s) => (
                          <SelectItem key={s.id} value={s.id}>
                            {s.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </TableCell>
                  <TableCell className="text-center">
                    <div className="flex justify-center">
                      <Switch
                        checked={mp.assigned_data_only}
                        onCheckedChange={(v) =>
                          onPatchMember(member.user_id, { assigned_data_only: v })
                        }
                        disabled={isOwnerAdmin}
                        aria-label="Only assigned data"
                      />
                    </div>
                  </TableCell>
                  <TableCell className="text-center">
                    <div className="flex justify-center">
                      <Switch
                        checked={mp.is_client}
                        onCheckedChange={(v) => onPatchMember(member.user_id, { is_client: v })}
                        disabled={isOwnerAdmin}
                        aria-label="White-label client"
                      />
                    </div>
                  </TableCell>
                  <TableCell className="text-right">
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Remove ${member.email}`}
                      disabled={busy}
                      onClick={() => onRemove(member)}
                    >
                      <X className="size-4" />
                    </Button>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
        </div>
      )}
    </ContentState>
  );
}

export default function StaffSettingsPage() {
  const { me } = useMe();
  const modules = me?.modules ?? [];

  const [staff, setStaff] = useState<StaffMember[] | null>(null);
  const [staffError, setStaffError] = useState<string | null>(null);
  const [rowBusy, setRowBusy] = useState<Record<string, boolean>>({});

  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [invitePhone, setInvitePhone] = useState("");
  const [inviteRole, setInviteRole] = useState<StaffRole>("member");
  const [inviteIsClient, setInviteIsClient] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [inviteError, setInviteError] = useState<string | null>(null);

  const [reloadKey, setReloadKey] = useState(0);
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  const loadStaff = useCallback(async () => {
    setStaffError(null);
    try {
      const data = await apiFetch<StaffMember[]>("/api/v1/staff");
      setStaff(data);
    } catch {
      setStaff([]);
      setStaffError("Couldn't load your team.");
      toast.error("Failed to load staff");
    }
  }, []);

  useEffect(() => {
    void loadStaff();
  }, [loadStaff, reloadKey]);

  const setsState = usePageData<PermissionSet[]>({
    cacheKey: "app/dashboard/settings/staff/page.tsx#sets",
    deps: [reloadKey],
    fetcher: (signal) => apiFetch<PermissionSet[]>("/api/v1/permission-sets", { signal }),
  });
  const sets = setsState.status === "success" ? setsState.data : ([] as PermissionSet[]);

  const [memberPerms, setMemberPerms] = useState<Record<string, MemberPerm>>({});

  useEffect(() => {
    if (!me) return;
    setMemberPerms((prev) => {
      if (prev[me.user_id]) return prev;
      return {
        ...prev,
        [me.user_id]: {
          user_id: me.user_id,
          permission_set_id: me.permission_set?.id ?? null,
          assigned_data_only: me.assigned_data_only,
          is_client: me.is_client,
        },
      };
    });
  }, [me]);

  useEffect(() => {
    if (!staff) return;
    let cancelled = false;
    void (async () => {
      for (const m of staff) {
        try {
          const data = await apiFetch<MemberPermissionsResponse>(
            `/api/v1/members/${m.user_id}/permissions`,
          );
          if (cancelled) return;
          setMemberPerms((prev) => {
            if (prev[m.user_id]) return prev;
            return {
              ...prev,
              [m.user_id]: {
                user_id: data.user_id,
                permission_set_id: data.permission_set?.id ?? null,
                assigned_data_only: data.assigned_data_only,
                is_client: data.is_client,
              },
            };
          });
        } catch {

        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [staff]);

  function setRowBusyFor(userId: string, busy: boolean) {
    setRowBusy((prev) => ({ ...prev, [userId]: busy }));
  }

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    const email = inviteEmail.trim();
    const phone = invitePhone.trim();
    if (!email && !phone) return;

    setInviting(true);
    setInviteError(null);
    try {
      const res = await apiFetch<InviteResponse>("/api/v1/staff/invite", {
        method: "POST",
        body: JSON.stringify({
          email: email || null,
          role: inviteRole,
          phone: phone || null,
          is_client: inviteIsClient,
        }),
      });
      setInviteEmail("");
      setInvitePhone("");
      setInviteRole("member");
      setInviteIsClient(false);
      setInviteOpen(false);
      const msg = describeDelivery(res);
      if (res.link_sent && res.delivery.channels.length > 0) {
        toast.success(msg);
      } else {
        toast(msg);
      }
      await loadStaff();
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setInviteError("You need to be an owner or admin to invite staff.");
      } else if (err instanceof ApiError && err.status === 503) {
        setInviteError(
          "Staff invites are not configured (missing Supabase service-role key).",
        );
      } else if (err instanceof ApiError && err.status === 502) {
        setInviteError("Could not create the user in Supabase. Try again.");
      } else if (err instanceof ApiError && err.status === 422) {
        setInviteError(apiMessage(err, "Add an email, a phone, or both."));
      } else {
        setInviteError("Failed to send invite.");
      }
    } finally {
      setInviting(false);
    }
  }

  async function handleRoleChange(member: StaffMember, role: StaffRole) {
    if (role === member.role) return;
    setRowBusyFor(member.user_id, true);
    try {
      await apiFetch(`/api/v1/staff/${member.user_id}`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      });
      await loadStaff();
    } catch {
      toast.error("Failed to change role");
    } finally {
      setRowBusyFor(member.user_id, false);
    }
  }

  async function handleRemove(member: StaffMember) {
    if (!window.confirm(`Remove ${member.email} from this client account?`)) return;
    setRowBusyFor(member.user_id, true);
    try {
      await apiFetch(`/api/v1/staff/${member.user_id}`, { method: "DELETE" });
      await loadStaff();
    } catch {
      toast.error("Failed to remove member");
    } finally {
      setRowBusyFor(member.user_id, false);
    }
  }

  const patchMember = async (userId: string, patch: Partial<MemberPerm>) => {
    setMemberPerms((prev) => ({
      ...prev,
      [userId]: {
        user_id: userId,
        permission_set_id: prev[userId]?.permission_set_id ?? null,
        assigned_data_only: prev[userId]?.assigned_data_only ?? false,
        is_client: prev[userId]?.is_client ?? false,
        ...patch,
      },
    }));
    try {
      const res = await apiFetch<MemberPerm>(`/api/v1/members/${userId}/permissions`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      });
      setMemberPerms((prev) => ({ ...prev, [userId]: res }));
    } catch (err) {
      toast.error(apiMessage(err, "Failed to update member"));
      reload();
    }
  };

  const staffState: PageLoadState<StaffMember[]> =
    staff === null
      ? { status: "loading" }
      : staffError
        ? { status: "error", error: staffError, retry: () => void loadStaff() }
        : staff.length === 0
          ? { status: "empty", retry: () => void loadStaff() }
          : { status: "success", data: staff, retry: () => void loadStaff() };

  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<PermissionSet | null>(null);

  const openCreate = () => {
    setEditing(null);
    setEditorOpen(true);
  };
  const openEdit = (s: PermissionSet) => {
    setEditing(s);
    setEditorOpen(true);
  };

  const cloneSet = async (s: PermissionSet) => {
    const name = window.prompt(`Clone "${s.name}" as:`, `${s.name} copy`);
    if (!name?.trim()) return;
    try {
      await apiFetch<PermissionSet>(`/api/v1/permission-sets/${s.id}/clone`, {
        method: "POST",
        body: JSON.stringify({ name: name.trim() }),
      });
      toast.success("Permission set cloned");
      reload();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to clone"));
    }
  };

  const deleteSet = async (s: PermissionSet) => {
    if (s.is_system) {
      toast.error("System sets cannot be deleted");
      return;
    }
    if (!window.confirm(`Delete permission set "${s.name}"?`)) return;
    try {
      await apiFetch<void>(`/api/v1/permission-sets/${s.id}`, { method: "DELETE" });
      toast.success("Permission set deleted");
      reload();
    } catch (err) {
      toast.error(apiMessage(err, "Failed to delete"));
    }
  };

  return (
    <div className="w-full space-y-6">
      <SettingsHeading
        label="My Staff"
        description="Invite teammates, set their role and permission set, and control what data each person can see."
      />

      <section aria-label="People" className="border-b border-border pb-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
              <Users className="size-4 text-muted-foreground" />
              People
            </h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Invite teammates, set their role and permission set, and control what
              data each person can see.
            </p>
          </div>
          <Dialog open={inviteOpen} onOpenChange={(v) => { setInviteOpen(v); setInviteError(null); }}>
            <DialogTrigger asChild>
              <Button size="sm">
                <UserPlus className="size-4" /> Invite
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Invite a teammate</DialogTitle>
                <DialogDescription>
                  We&apos;ll create their account if needed and send a link to set a
                  password and sign in - by email, by SMS, or both if you fill in both.
                </DialogDescription>
              </DialogHeader>
              <form onSubmit={handleInvite} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="invite-email">Email</Label>
                  <Input
                    id="invite-email"
                    type="email"
                    placeholder="teammate@example.com"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    disabled={inviting}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="invite-phone">Phone</Label>
                  <Input
                    id="invite-phone"
                    type="tel"
                    placeholder="Phone number"
                    value={invitePhone}
                    onChange={(e) => setInvitePhone(e.target.value)}
                    disabled={inviting}
                  />
                </div>
                <p className="text-xs text-muted-foreground">
                  Enter an email, a phone, or both. If both are filled, the invite is sent by SMS
                  only.
                </p>
                <div className="space-y-1.5">
                  <Label>Role</Label>
                  <Select value={inviteRole} onValueChange={(v) => setInviteRole(v as StaffRole)}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {ROLES.map((r) => (
                        <SelectItem key={r} value={r}>
                          {r}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <label className="flex items-start gap-2 text-sm text-muted-foreground">
                  <input
                    type="checkbox"
                    className="mt-0.5 size-4 rounded border-input"
                    checked={inviteIsClient}
                    onChange={(e) => setInviteIsClient(e.target.checked)}
                    disabled={inviting}
                  />
                  <span>
                    Invite as <span className="font-medium text-foreground">client</span> (white-label)
                    <span className="block text-xs text-muted-foreground">
                      Restricts the member to client workspace access.
                    </span>
                  </span>
                </label>

                {inviteError && <p className="text-sm text-destructive">{inviteError}</p>}

                <DialogFooter>
                  <Button type="button" variant="outline" onClick={() => setInviteOpen(false)}>
                    Cancel
                  </Button>
                  <Button
                    type="submit"
                    disabled={inviting || (!inviteEmail.trim() && !invitePhone.trim())}
                  >
                    {inviting ? "Inviting…" : "Send invite"}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        </div>
        <div className="mt-4">
          <StaffTable
            staffState={staffState}
            memberPerms={memberPerms}
            sets={sets}
            onRoleChange={handleRoleChange}
            onRemove={handleRemove}
            onPatchMember={patchMember}
            rowBusy={rowBusy}
          />
          <p className="mt-3 text-xs text-muted-foreground">
            Owners and admins always have full access (enforced server-side) - the
            assigned-only and client toggles apply to standard members.
          </p>
        </div>
      </section>

      <section aria-label="Permission sets">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
              <Shield className="size-4 text-muted-foreground" />
              Permission sets
            </h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Cloneable per-module matrices. System defaults (Admin / Standard / Client)
              can be edited for owner/admin, or reset to their factory matrix any time.
            </p>
          </div>
          <Button size="sm" onClick={openCreate}>
            <Plus className="size-4" /> New set
          </Button>
        </div>
        <div className="mt-4">
          <ContentState
            state={setsState}
            variant="table"
            skeletonRows={3}
            empty={{
              icon: <Shield className="size-5" />,
              title: "No permission sets",
              description: "Create one or list the page to seed defaults.",
            }}
          >
            {(rows) => (
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Name</TableHead>
                    <TableHead>Role kind</TableHead>
                    <TableHead>Modules enabled</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((s) => {
                    const enabledCount = Object.values(s.matrix || {}).filter(
                      (c) => c.enabled
                    ).length;
                    return (
                      <TableRow key={s.id}>
                        <TableCell>
                          <div className="flex items-center gap-2 font-medium text-foreground">
                            {s.name}
                            {s.is_system && (
                              <Lock className="size-3 text-muted-foreground" />
                            )}
                          </div>
                          {s.description && (
                            <div className="text-xs text-muted-foreground">
                              {s.description}
                            </div>
                          )}
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {ROLE_KIND_LABELS[s.role_kind] ?? s.role_kind}
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {enabledCount} / {modules.length || Object.keys(s.matrix || {}).length}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center justify-end gap-1">
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => openEdit(s)}
                              aria-label={`Edit ${s.name}`}
                              title="Edit"
                            >
                              <Pencil className="size-4" />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => cloneSet(s)}
                              aria-label={`Clone ${s.name}`}
                              title="Clone"
                            >
                              <Copy className="size-4" />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => deleteSet(s)}
                              disabled={s.is_system}
                              aria-label={`Delete ${s.name}`}
                              title={s.is_system ? "System set (locked)" : "Delete"}
                            >
                              <Trash2 className="size-4" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            )}
          </ContentState>
        </div>
      </section>

      <PermissionSetEditor
        open={editorOpen}
        onClose={() => setEditorOpen(false)}
        set={editing}
        modules={modules}
        onSaved={reload}
      />
    </div>
  );
}
