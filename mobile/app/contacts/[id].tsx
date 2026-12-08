import React, { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Linking,
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import {
  Ban,
  MessageSquare,
  Pencil,
  Phone,
  Plus,
  StickyNote,
  Target,
  X,
} from "lucide-react-native";

import { apiFetch, apiMessage } from "@/lib/api";

import { PHONE_URL } from "@/lib/env";
import { phoneFetch } from "@/lib/phone";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { Avatar } from "@/components/Avatar";
import { colors, formatCurrency, relativeTime } from "@/lib/theme";
import type {
  Activity,
  ActivityListResponse,
  Contact,
  ContactWrite,
  OpportunitySummary,
} from "@/lib/types";

interface DetailData {
  contact: Contact;
  activities: Activity[];
  opportunities: OpportunitySummary[];
}

export default function ContactDetailScreen() {
  const rawParams = useLocalSearchParams<{ id: string | string[] }>();
  const id = Array.isArray(rawParams.id) ? rawParams.id[0] : rawParams.id;
  const router = useRouter();
  const { orgEpoch } = useAuth();
  const [reloadKey, setReloadKey] = useState(0);
  const [editOpen, setEditOpen] = useState(false);
  const [noteOpen, setNoteOpen] = useState(false);
  const [tagOpen, setTagOpen] = useState(false);
  const [oppOpen, setOppOpen] = useState(false);

  const state = usePageData<DetailData>({
    deps: [orgEpoch, id, reloadKey],
    isEmpty: () => false,
    fetcher: async (signal) => {
      const [contact, acts, opps] = await Promise.all([
        apiFetch<Contact>(`/api/v1/contacts/${id}`, { signal }),
        apiFetch<ActivityListResponse>(
          `/api/v1/contacts/${id}/activities?limit=30`,
          { signal }
        ).catch(() => ({ items: [] })),
        apiFetch<OpportunitySummary[]>(
          `/api/v1/contacts/${id}/opportunities`,
          { signal }
        ).catch(() => []),
      ]);
      return {
        contact,
        activities: acts.items ?? [],
        opportunities: Array.isArray(opps) ? opps : [],
      };
    },
  });

  const reload = () => setReloadKey((k) => k + 1);

  // Quick action: open (or create) the SMS conversation and jump to the thread.
  const openThread = useCallback(
    async (contact: Contact) => {
      try {
        let conv: { id: string } | undefined;
        if (PHONE_URL) {
          const phone = (contact.phone || "").replace(/[^+0-9]/g, "");
          const found = await phoneFetch<{ conversations: { id: string; contact_phone: string }[] }>(
            `/conversations?search=${encodeURIComponent(phone)}`
          );
          conv = found.conversations.find((item) => item.contact_phone === phone);
          if (!conv) {
            Alert.alert("No incoming conversation", "This contact has no matching phone thread.");
            return;
          }
        } else {
          conv = await apiFetch<{ id: string }>(`/api/v1/contacts/${id}/conversations`, { method: "POST" });
        }
        router.push({
          pathname: "/inbox/[id]",
          params: {
            id: conv.id,
            name: contact.full_name || contact.phone || "",
            contactId: id,
          },
        });
      } catch (error) {
        Alert.alert("Cannot open conversation", apiMessage(error));
      }
    },
    [id, router]
  );

  const callContact = (contact: Contact) => {
    if (contact.phone && /^\+?[0-9 ()-]+$/.test(contact.phone)) {
      void Linking.openURL(`tel:${contact.phone.replace(/[^+0-9]/g, "")}`);
    }
  };

  const removeTag = async (name: string) => {
    try {
      await apiFetch(
        `/api/v1/contacts/${id}/tags/${encodeURIComponent(name)}`,
        { method: "DELETE" }
      );
      reload();
    } catch (e) {
      Alert.alert("Couldn’t remove tag", apiMessage(e));
    }
  };

  const toggleDnc = async (contact: Contact) => {
    const next = !contact.dnc;
    Alert.alert(
      next ? "Mark Do-Not-Contact?" : "Clear Do-Not-Contact?",
      next
        ? "This suppresses the contact from outbound sends."
        : "Outbound sends will be allowed again.",
      [
        { text: "Cancel", style: "cancel" },
        {
          text: next ? "Mark DNC" : "Clear DNC",
          style: next ? "destructive" : "default",
          onPress: async () => {
            try {
              await apiFetch(`/api/v1/contacts/${id}`, {
                method: "PATCH",
                body: JSON.stringify({ dnc: next }),
              });
              reload();
            } catch (e) {
              Alert.alert("Couldn’t update", apiMessage(e));
            }
          },
        },
      ]
    );
  };

  return (
    <View style={styles.screen}>
      <ContentState state={state}>
        {({ contact, activities, opportunities }) => (
          <ScrollView
            contentContainerStyle={styles.body}
            refreshControl={makeRefreshControl(state)}
          >
            <Stack.Screen
              options={{
                title: contact.full_name || "Contact",
                headerRight: () => (
                  <TouchableOpacity
                    onPress={() => setEditOpen(true)}
                    style={{ paddingHorizontal: 6 }}
                  >
                    <Pencil color={colors.primary} size={20} />
                  </TouchableOpacity>
                ),
              }}
            />
            <View style={styles.header}>
              <Avatar name={contact.full_name} fallback={contact.phone} size={56} />
              <Text style={styles.name}>
                {contact.full_name || "Unnamed contact"}
              </Text>
              {contact.company ? (
                <Text style={styles.company}>{contact.company}</Text>
              ) : null}
              {contact.dnc ? (
                <View style={styles.dncBadge}>
                  <Ban color={colors.danger} size={12} />
                  <Text style={styles.dncText}>Do Not Contact</Text>
                </View>
              ) : null}
            </View>

            {/* Quick actions */}
            <View style={styles.actions}>
              <Action
                icon={<MessageSquare color={colors.primary} size={20} />}
                label="Message"
                onPress={() => openThread(contact)}
              />
              <Action
                icon={<Phone color={colors.success} size={20} />}
                label="Call"
                disabled={!contact.phone}
                onPress={() => void callContact(contact)}
              />
              <Action
                icon={<StickyNote color={colors.foreground} size={20} />}
                label="Note"
                onPress={() => setNoteOpen(true)}
              />
            </View>

            {/* Fields */}
            <View style={styles.card}>
              <Field label="Phone" value={contact.phone} />
              <Field label="Email" value={contact.email} />
              <Field label="Source" value={contact.source} />
            </View>

            {/* Tags */}
            <View style={styles.sectionRow}>
              <Text style={styles.sectionTitle}>Tags</Text>
              <TouchableOpacity onPress={() => setTagOpen(true)}>
                <Plus color={colors.primary} size={18} />
              </TouchableOpacity>
            </View>
            <View style={styles.tagWrap}>
              {(contact.tags ?? []).length === 0 ? (
                <Text style={styles.emptyInline}>No tags</Text>
              ) : (
                (contact.tags ?? []).map((t) => (
                  <View key={t} style={styles.tagChip}>
                    <Text style={styles.tagText}>{t}</Text>
                    <TouchableOpacity onPress={() => removeTag(t)}>
                      <X color={colors.muted} size={13} />
                    </TouchableOpacity>
                  </View>
                ))
              )}
            </View>

            {/* Opportunities */}
            <View style={styles.sectionRow}>
              <Text style={styles.sectionTitle}>Opportunities</Text>
              <TouchableOpacity onPress={() => setOppOpen(true)}>
                <Plus color={colors.primary} size={18} />
              </TouchableOpacity>
            </View>
            <View style={styles.card}>
              {opportunities.length === 0 ? (
                <Text style={styles.empty}>No opportunities</Text>
              ) : (
                opportunities.map((o) => (
                  <View key={o.id} style={styles.oppRow}>
                    <Target color={colors.primary} size={16} />
                    <View style={{ flex: 1 }}>
                      <Text style={styles.oppTitle} numberOfLines={1}>
                        {o.title}
                      </Text>
                      <Text style={styles.oppSub}>
                        {o.stage_name || o.status}
                      </Text>
                    </View>
                    {o.value != null ? (
                      <Text style={styles.oppValue}>{formatCurrency(o.value)}</Text>
                    ) : null}
                  </View>
                ))
              )}
            </View>

            {/* DNC toggle */}
            <TouchableOpacity
              style={styles.dncBtn}
              onPress={() => toggleDnc(contact)}
            >
              <Ban color={contact.dnc ? colors.success : colors.danger} size={16} />
              <Text
                style={[
                  styles.dncBtnText,
                  { color: contact.dnc ? colors.success : colors.danger },
                ]}
              >
                {contact.dnc ? "Clear Do-Not-Contact" : "Mark Do-Not-Contact"}
              </Text>
            </TouchableOpacity>

            {/* Timeline */}
            <Text style={styles.sectionTitle}>Timeline</Text>
            <View style={styles.card}>
              {activities.length === 0 ? (
                <Text style={styles.empty}>No activity yet</Text>
              ) : (
                activities.map((a) => (
                  <View key={a.id} style={styles.actRow}>
                    <View style={styles.dot} />
                    <View style={{ flex: 1 }}>
                      <Text style={styles.actKind}>
                        {a.kind}
                        {a.direction ? ` · ${a.direction}` : ""}
                      </Text>
                      {a.body ? (
                        <Text style={styles.actBody} numberOfLines={3}>
                          {a.body}
                        </Text>
                      ) : null}
                      <Text style={styles.actTime}>
                        {relativeTime(a.created_at)}
                      </Text>
                    </View>
                  </View>
                ))
              )}
            </View>
          </ScrollView>
        )}
      </ContentState>

      {state.status === "success" ? (
        <>
          <EditContactModal
            visible={editOpen}
            contact={state.data.contact}
            onClose={() => setEditOpen(false)}
            onSaved={() => {
              setEditOpen(false);
              reload();
            }}
          />
          <NoteModal
            visible={noteOpen}
            contactId={id!}
            onClose={() => setNoteOpen(false)}
            onSaved={() => {
              setNoteOpen(false);
              reload();
            }}
          />
          <AddTagModal
            visible={tagOpen}
            contactId={id!}
            existing={state.data.contact.tags ?? []}
            onClose={() => setTagOpen(false)}
            onSaved={() => {
              setTagOpen(false);
              reload();
            }}
          />
          <CreateOpportunityModal
            visible={oppOpen}
            contactId={id!}
            defaultTitle={state.data.contact.full_name || ""}
            onClose={() => setOppOpen(false)}
            onSaved={() => {
              setOppOpen(false);
              reload();
            }}
          />
        </>
      ) : null}
    </View>
  );
}

// --------------------------------------------------------------------------- //
// Edit contact
// --------------------------------------------------------------------------- //
function EditContactModal({
  visible,
  contact,
  onClose,
  onSaved,
}: {
  visible: boolean;
  contact: Contact;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState<ContactWrite>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Seed the form from the contact each time the sheet opens.
  React.useEffect(() => {
    if (visible) {
      setForm({
        first_name: contact.first_name ?? "",
        last_name: contact.last_name ?? "",
        phone: contact.phone ?? "",
        email: contact.email ?? "",
        company: contact.company ?? "",
        notes: contact.notes ?? "",
      });
      setError(null);
    }
  }, [visible, contact]);

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await apiFetch(`/api/v1/contacts/${contact.id}`, {
        method: "PATCH",
        body: JSON.stringify(form),
      });
      onSaved();
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <SheetModal
      visible={visible}
      title="Edit contact"
      onClose={onClose}
      onSubmit={save}
      submitLabel="Save"
      submitting={saving}
      error={error}
    >
      <LabeledInput
        label="First name"
        value={form.first_name ?? ""}
        onChangeText={(v) => setForm((f) => ({ ...f, first_name: v }))}
      />
      <LabeledInput
        label="Last name"
        value={form.last_name ?? ""}
        onChangeText={(v) => setForm((f) => ({ ...f, last_name: v }))}
      />
      <LabeledInput
        label="Phone"
        value={form.phone ?? ""}
        onChangeText={(v) => setForm((f) => ({ ...f, phone: v }))}
        keyboardType="phone-pad"
      />
      <LabeledInput
        label="Email"
        value={form.email ?? ""}
        onChangeText={(v) => setForm((f) => ({ ...f, email: v }))}
        keyboardType="email-address"
        autoCapitalize="none"
      />
      <LabeledInput
        label="Company"
        value={form.company ?? ""}
        onChangeText={(v) => setForm((f) => ({ ...f, company: v }))}
      />
    </SheetModal>
  );
}

// --------------------------------------------------------------------------- //
// Add note
// --------------------------------------------------------------------------- //
function NoteModal({
  visible,
  contactId,
  onClose,
  onSaved,
}: {
  visible: boolean;
  contactId: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [body, setBody] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  React.useEffect(() => {
    if (visible) {
      setBody("");
      setError(null);
    }
  }, [visible]);

  const save = async () => {
    if (!body.trim()) return;
    setSaving(true);
    setError(null);
    try {
      await apiFetch(`/api/v1/contacts/${contactId}/notes`, {
        method: "POST",
        body: JSON.stringify({ body: body.trim() }),
      });
      onSaved();
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <SheetModal
      visible={visible}
      title="Add note"
      onClose={onClose}
      onSubmit={save}
      submitLabel="Add note"
      submitting={saving}
      submitDisabled={!body.trim()}
      error={error}
    >
      <TextInput
        style={styles.noteInput}
        value={body}
        onChangeText={setBody}
        placeholder="Write a note…"
        placeholderTextColor={colors.muted}
        multiline
        autoFocus
      />
    </SheetModal>
  );
}

// --------------------------------------------------------------------------- //
// Add tag
// --------------------------------------------------------------------------- //
function AddTagModal({
  visible,
  contactId,
  existing,
  onClose,
  onSaved,
}: {
  visible: boolean;
  contactId: string;
  existing: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  React.useEffect(() => {
    if (visible) {
      setName("");
      setError(null);
    }
  }, [visible]);

  const save = async () => {
    const tag = name.trim();
    if (!tag) return;
    if (existing.includes(tag)) {
      onSaved();
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await apiFetch(`/api/v1/contacts/${contactId}/tags`, {
        method: "POST",
        body: JSON.stringify({ name: tag }),
      });
      onSaved();
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <SheetModal
      visible={visible}
      title="Add tag"
      onClose={onClose}
      onSubmit={save}
      submitLabel="Add tag"
      submitting={saving}
      submitDisabled={!name.trim()}
      error={error}
    >
      <LabeledInput
        label="Tag"
        value={name}
        onChangeText={setName}
        placeholder="e.g. hot-lead"
        autoFocus
      />
    </SheetModal>
  );
}

// --------------------------------------------------------------------------- //
// Create opportunity
// --------------------------------------------------------------------------- //
function CreateOpportunityModal({
  visible,
  contactId,
  defaultTitle,
  onClose,
  onSaved,
}: {
  visible: boolean;
  contactId: string;
  defaultTitle: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { orgEpoch } = useAuth();
  const [title, setTitle] = useState(defaultTitle);
  const [value, setValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Pull pipelines (for the default pipeline + its first stage).
  const pipelines = usePageData<
    { id: string; is_default: boolean; stages: { id: string; position: number }[] }[]
  >({
    deps: [orgEpoch, visible],
    isEmpty: (d) => d.length === 0,
    fetcher: (signal) => {
      if (!visible) return Promise.resolve([]);
      return apiFetch("/api/v1/pipelines", { signal });
    },
  });

  React.useEffect(() => {
    if (visible) {
      setTitle(defaultTitle);
      setValue("");
      setError(null);
    }
  }, [visible, defaultTitle]);

  const save = async () => {
    if (pipelines.status !== "success" || pipelines.data.length === 0) {
      setError("No pipeline available.");
      return;
    }
    const pl =
      pipelines.data.find((p) => p.is_default) ?? pipelines.data[0];
    const firstStage = [...pl.stages].sort((a, b) => a.position - b.position)[0];
    if (!firstStage) {
      setError("Pipeline has no stages.");
      return;
    }
    const numericValue = value.trim() ? Number(value.replace(/[^0-9.]/g, "")) : null;
    setSaving(true);
    setError(null);
    try {
      await apiFetch("/api/v1/opportunities", {
        method: "POST",
        body: JSON.stringify({
          contact_id: contactId,
          pipeline_id: pl.id,
          stage_id: firstStage.id,
          title: title.trim() || "Opportunity",
          value: numericValue,
        }),
      });
      onSaved();
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <SheetModal
      visible={visible}
      title="New opportunity"
      onClose={onClose}
      onSubmit={save}
      submitLabel="Create"
      submitting={saving}
      submitDisabled={pipelines.status !== "success"}
      error={error}
    >
      <LabeledInput
        label="Title"
        value={title}
        onChangeText={setTitle}
        placeholder="Opportunity name"
      />
      <LabeledInput
        label="Value ($)"
        value={value}
        onChangeText={setValue}
        placeholder="0"
        keyboardType="decimal-pad"
      />
    </SheetModal>
  );
}

// --------------------------------------------------------------------------- //
// Shared bits
// --------------------------------------------------------------------------- //
function Action({
  icon,
  label,
  onPress,
  disabled,
}: {
  icon: React.ReactNode;
  label: string;
  onPress: () => void;
  disabled?: boolean;
}) {
  return (
    <TouchableOpacity
      style={[styles.action, disabled && styles.actionDisabled]}
      onPress={onPress}
      disabled={disabled}
    >
      {icon}
      <Text style={styles.actionLabel}>{label}</Text>
    </TouchableOpacity>
  );
}

function Field({ label, value }: { label: string; value?: string | null }) {
  return (
    <View style={styles.field}>
      <Text style={styles.fieldLabel}>{label}</Text>
      <Text style={styles.fieldValue}>{value || " - "}</Text>
    </View>
  );
}

function LabeledInput({
  label,
  ...props
}: { label: string } & React.ComponentProps<typeof TextInput>) {
  return (
    <View style={styles.labeledField}>
      <Text style={styles.labeledLabel}>{label}</Text>
      <TextInput
        style={styles.labeledInput}
        placeholderTextColor={colors.muted}
        {...props}
      />
    </View>
  );
}

/** A bottom-anchored form sheet with a title bar, scrollable body, and submit row. */
function SheetModal({
  visible,
  title,
  onClose,
  onSubmit,
  submitLabel,
  submitting,
  submitDisabled,
  error,
  children,
}: {
  visible: boolean;
  title: string;
  onClose: () => void;
  onSubmit: () => void;
  submitLabel: string;
  submitting?: boolean;
  submitDisabled?: boolean;
  error?: string | null;
  children: React.ReactNode;
}) {
  return (
    <Modal
      visible={visible}
      transparent
      animationType="slide"
      onRequestClose={onClose}
    >
      <View style={styles.backdrop}>
        <View style={styles.sheet}>
          <View style={styles.sheetHeader}>
            <Text style={styles.sheetTitle}>{title}</Text>
            <TouchableOpacity onPress={onClose}>
              <Text style={styles.sheetClose}>Close</Text>
            </TouchableOpacity>
          </View>
          <ScrollView
            contentContainerStyle={styles.sheetBody}
            keyboardShouldPersistTaps="handled"
          >
            {children}
            {error ? <Text style={styles.sheetError}>{error}</Text> : null}
          </ScrollView>
          <TouchableOpacity
            style={[
              styles.sheetSubmit,
              (submitting || submitDisabled) && styles.sheetSubmitDisabled,
            ]}
            onPress={onSubmit}
            disabled={submitting || submitDisabled}
          >
            {submitting ? (
              <ActivityIndicator color={colors.primaryFg} />
            ) : (
              <Text style={styles.sheetSubmitText}>{submitLabel}</Text>
            )}
          </TouchableOpacity>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  body: { padding: 16, gap: 12, paddingBottom: 40 },
  header: { alignItems: "center", gap: 6, marginBottom: 4 },
  name: { fontSize: 18, fontWeight: "800", color: colors.foreground },
  company: { fontSize: 13, color: colors.muted },
  dncBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: "#FEF2F2",
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
    marginTop: 4,
  },
  dncText: { fontSize: 11, fontWeight: "700", color: colors.danger },
  actions: { flexDirection: "row", gap: 10 },
  action: {
    flex: 1,
    flexDirection: "row",
    gap: 6,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 12,
    paddingVertical: 12,
  },
  actionDisabled: { opacity: 0.4 },
  actionLabel: { fontSize: 13, fontWeight: "600", color: colors.foreground },
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    overflow: "hidden",
  },
  field: {
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  fieldLabel: { fontSize: 11, color: colors.muted, marginBottom: 2 },
  fieldValue: { fontSize: 14, color: colors.foreground },
  sectionRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: 4,
  },
  sectionTitle: { fontSize: 13, fontWeight: "700", color: colors.foreground },
  tagWrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  emptyInline: { fontSize: 13, color: colors.muted, paddingVertical: 4 },
  tagChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 999,
    backgroundColor: colors.mutedBg,
  },
  tagText: { fontSize: 12, color: colors.foreground, fontWeight: "600" },
  oppRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  oppTitle: { fontSize: 14, fontWeight: "600", color: colors.foreground },
  oppSub: { fontSize: 12, color: colors.muted, marginTop: 2, textTransform: "capitalize" },
  oppValue: { fontSize: 13, fontWeight: "700", color: colors.success },
  dncBtn: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    paddingVertical: 12,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.card,
  },
  dncBtnText: { fontSize: 14, fontWeight: "700" },
  actRow: {
    flexDirection: "row",
    gap: 10,
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  dot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: colors.primary,
    marginTop: 5,
  },
  actKind: {
    fontSize: 13,
    fontWeight: "600",
    color: colors.foreground,
    textTransform: "capitalize",
  },
  actBody: { fontSize: 13, color: colors.muted, marginTop: 2 },
  actTime: { fontSize: 11, color: colors.muted, marginTop: 4 },
  empty: { fontSize: 13, color: colors.muted, padding: 14 },
  // modal / sheet
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.4)",
    justifyContent: "flex-end",
  },
  sheet: {
    backgroundColor: colors.background,
    borderTopLeftRadius: 18,
    borderTopRightRadius: 18,
    maxHeight: "88%",
    paddingBottom: 24,
  },
  sheetHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 18,
    paddingTop: 16,
    paddingBottom: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  sheetTitle: { fontSize: 17, fontWeight: "800", color: colors.foreground },
  sheetClose: { fontSize: 14, fontWeight: "600", color: colors.primary },
  sheetBody: { padding: 18, gap: 12 },
  sheetError: { color: colors.danger, fontSize: 13 },
  sheetSubmit: {
    marginHorizontal: 18,
    backgroundColor: colors.primary,
    borderRadius: 12,
    paddingVertical: 14,
    alignItems: "center",
  },
  sheetSubmitDisabled: { opacity: 0.5 },
  sheetSubmitText: { color: colors.primaryFg, fontWeight: "700", fontSize: 15 },
  // labeled inputs
  labeledField: { gap: 5 },
  labeledLabel: { fontSize: 12, fontWeight: "600", color: colors.muted },
  labeledInput: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 11,
    fontSize: 15,
    color: colors.foreground,
    backgroundColor: colors.card,
  },
  noteInput: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    padding: 12,
    minHeight: 120,
    fontSize: 15,
    color: colors.foreground,
    backgroundColor: colors.card,
    textAlignVertical: "top",
  },
});
