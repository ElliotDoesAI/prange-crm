import React, { useEffect, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Building2, Check, LogOut, Tag as TagIcon, Users } from "lucide-react-native";

import { apiFetch, apiMessage } from "@/lib/api";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/lib/auth";
import { ScreenHeader } from "@/components/ScreenHeader";
import { useRouter } from "expo-router";
import { APP_NAME, PHONE_URL } from "@/lib/env";
import { colors } from "@/lib/theme";
import type { StaffMember, Tag } from "@/lib/types";

export default function SettingsScreen() {
  const { me, session, orgs, activeOrgId, activeOrg, orgEpoch, switchOrg, signOut } =
    useAuth();
  const router = useRouter();

  const isClient = me?.is_client ?? false;
  const showSwitcher = !isClient && orgs.length > 1;


  // --- My profile (display name via Supabase user metadata) ---
  const metaName =
    (session?.user?.user_metadata?.full_name as string | undefined) ??
    (session?.user?.user_metadata?.name as string | undefined) ??
    "";
  const [name, setName] = useState(metaName);
  const [savingName, setSavingName] = useState(false);
  useEffect(() => setName(metaName), [metaName]);
  const nameDirty = name.trim() !== metaName.trim();

  const saveName = async () => {
    setSavingName(true);
    try {
      const { error } = await supabase.auth.updateUser({
        data: { full_name: name.trim() },
      });
      if (error) throw error;
      Alert.alert("Saved", "Your name was updated.");
    } catch (e) {
      Alert.alert("Couldn’t save", e instanceof Error ? e.message : "Try again.");
    } finally {
      setSavingName(false);
    }
  };

  const [pwOpen, setPwOpen] = useState(false);

  // --- Team + tags (best-effort, org-scoped; hidden when empty/unavailable) ---
  const [team, setTeam] = useState<StaffMember[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);
  useEffect(() => {
    let cancelled = false;
    void apiFetch<StaffMember[]>("/api/v1/staff")
      .then((r) => !cancelled && setTeam(Array.isArray(r) ? r : []))
      .catch(() => !cancelled && setTeam([]));
    void apiFetch<Tag[]>("/api/v1/tags")
      .then((r) => !cancelled && setTags(Array.isArray(r) ? r : []))
      .catch(() => !cancelled && setTags([]));
    return () => {
      cancelled = true;
    };
  }, [orgEpoch]);

  const confirmLogout = () => {
    Alert.alert("Log out", `Sign out of ${APP_NAME}?`, [
      { text: "Cancel", style: "cancel" },
      { text: "Log out", style: "destructive", onPress: () => void signOut() },
    ]);
  };

  return (
    <View style={styles.screen}>
      <ScreenHeader title="Settings" />
      {PHONE_URL && session?.user?.app_metadata?.phone_role === "admin" ? (
        <TouchableOpacity style={styles.linkRow} onPress={() => router.push("/phone-numbers")}>
          <Text style={styles.linkText}>Phone numbers</Text>
        </TouchableOpacity>
      ) : null}
      <ScrollView contentContainerStyle={styles.body}>
        {/* Account */}
        <Text style={styles.sectionTitle}>Account</Text>
        <View style={styles.card}>
          <Row label="Signed in as" value={me?.email ?? " - "} />
          <Row label="Organization" value={activeOrg?.name ?? me?.org_name ?? " - "} />
          <Row label="Role" value={me?.role ?? " - "} last />
        </View>

        {/* My profile */}
        <Text style={styles.sectionTitle}>My profile</Text>
        <View style={styles.card}>
          <View style={styles.fieldRow}>
            <Text style={styles.fieldLabel}>Display name</Text>
            <TextInput
              style={styles.input}
              value={name}
              onChangeText={setName}
              placeholder="Your name"
              placeholderTextColor={colors.muted}
            />
            {nameDirty ? (
              <TouchableOpacity
                style={styles.saveBtn}
                onPress={saveName}
                disabled={savingName}
              >
                {savingName ? (
                  <ActivityIndicator color={colors.primaryFg} size="small" />
                ) : (
                  <Text style={styles.saveText}>Save</Text>
                )}
              </TouchableOpacity>
            ) : null}
          </View>
          <TouchableOpacity
            style={[styles.linkRow, styles.lastRow]}
            onPress={() => setPwOpen(true)}
          >
            <Text style={styles.linkText}>Change password</Text>
            <Text style={styles.linkChevron}>›</Text>
          </TouchableOpacity>
        </View>


        {/* Subaccounts */}
        {showSwitcher ? (
          <>
            <Text style={styles.sectionTitle}>Subaccounts</Text>
            <View style={styles.card}>
              {orgs.map((org, i) => {
                const active = org.id === activeOrgId;
                return (
                  <TouchableOpacity
                    key={org.id}
                    style={[styles.orgRow, i === orgs.length - 1 && styles.lastRow]}
                    onPress={() => {
                      if (!active) void switchOrg(org.id);
                    }}
                  >
                    <Building2 color={colors.muted} size={18} />
                    <Text style={styles.orgName} numberOfLines={1}>
                      {org.name}
                    </Text>
                    {active ? <Check color={colors.primary} size={18} /> : null}
                  </TouchableOpacity>
                );
              })}
            </View>
          </>
        ) : null}

        {/* Team */}
        {team.length > 0 ? (
          <>
            <Text style={styles.sectionTitle}>Team ({team.length})</Text>
            <View style={styles.card}>
              {team.slice(0, 12).map((m, i) => (
                <View
                  key={m.user_id}
                  style={[styles.orgRow, i === Math.min(team.length, 12) - 1 && styles.lastRow]}
                >
                  <Users color={colors.muted} size={18} />
                  <Text style={styles.orgName} numberOfLines={1}>
                    {m.email || "Team member"}
                  </Text>
                  <Text style={styles.roleTag}>{m.role}</Text>
                </View>
              ))}
            </View>
          </>
        ) : null}

        {/* Tags */}
        {tags.length > 0 ? (
          <>
            <Text style={styles.sectionTitle}>Tags ({tags.length})</Text>
            <View style={[styles.card, styles.tagsCard]}>
              {tags.slice(0, 40).map((t) => (
                <View key={t.id} style={styles.tagChip}>
                  <TagIcon color={colors.muted} size={11} />
                  <Text style={styles.tagText}>{t.name}</Text>
                </View>
              ))}
            </View>
          </>
        ) : null}

        {/* Notifications */}
        <Text style={styles.sectionTitle}>Notifications</Text>
        <View style={styles.card}>
          <Text style={styles.note}>
            Push notifications are wired and will activate once the server-side
            device-token registration ships. Real push requires a dev/EAS build.
          </Text>
        </View>

        <TouchableOpacity style={styles.logout} onPress={confirmLogout}>
          <LogOut color={colors.danger} size={18} />
          <Text style={styles.logoutText}>Log out</Text>
        </TouchableOpacity>
      </ScrollView>

      <ChangePasswordModal visible={pwOpen} onClose={() => setPwOpen(false)} />
    </View>
  );
}

function ChangePasswordModal({
  visible,
  onClose,
}: {
  visible: boolean;
  onClose: () => void;
}) {
  const [pw, setPw] = useState("");
  const [confirm, setConfirm] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setPw("");
    setConfirm("");
    setError(null);
  };

  const submit = async () => {
    if (pw.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (pw !== confirm) {
      setError("Passwords don’t match.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const { error: err } = await supabase.auth.updateUser({ password: pw });
      if (err) throw err;
      reset();
      onClose();
      Alert.alert("Password changed", "Your password was updated.");
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      visible={visible}
      transparent
      animationType="fade"
      onRequestClose={() => {
        reset();
        onClose();
      }}
    >
      <View style={styles.backdrop}>
        <View style={styles.pwSheet}>
          <Text style={styles.pwTitle}>Change password</Text>
          <TextInput
            style={styles.pwInput}
            value={pw}
            onChangeText={setPw}
            placeholder="New password"
            placeholderTextColor={colors.muted}
            secureTextEntry
            autoCapitalize="none"
          />
          <TextInput
            style={styles.pwInput}
            value={confirm}
            onChangeText={setConfirm}
            placeholder="Confirm new password"
            placeholderTextColor={colors.muted}
            secureTextEntry
            autoCapitalize="none"
          />
          {error ? <Text style={styles.pwError}>{error}</Text> : null}
          <View style={styles.pwButtons}>
            <TouchableOpacity
              style={styles.pwCancel}
              onPress={() => {
                reset();
                onClose();
              }}
            >
              <Text style={styles.pwCancelText}>Cancel</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={[styles.pwSubmit, saving && { opacity: 0.6 }]}
              onPress={submit}
              disabled={saving}
            >
              {saving ? (
                <ActivityIndicator color={colors.primaryFg} size="small" />
              ) : (
                <Text style={styles.pwSubmitText}>Update</Text>
              )}
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

function Row({
  label,
  value,
  last,
}: {
  label: string;
  value: string;
  last?: boolean;
}) {
  return (
    <View style={[styles.row, last && styles.lastRow]}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={styles.rowValue} numberOfLines={1}>
        {value}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  body: { padding: 16, gap: 4, paddingBottom: 40 },
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    overflow: "hidden",
  },
  row: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingHorizontal: 14,
    paddingVertical: 13,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
    gap: 12,
  },
  lastRow: { borderBottomWidth: 0 },
  rowLabel: { fontSize: 13, color: colors.muted },
  rowValue: { fontSize: 13, fontWeight: "600", color: colors.foreground, flexShrink: 1 },
  sectionTitle: {
    fontSize: 12,
    fontWeight: "700",
    color: colors.muted,
    textTransform: "uppercase",
    marginTop: 16,
    marginBottom: 6,
  },
  // my profile
  fieldRow: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
    gap: 10,
  },
  fieldLabel: { fontSize: 13, color: colors.muted, width: 92 },
  input: {
    flex: 1,
    fontSize: 14,
    color: colors.foreground,
    paddingVertical: 4,
  },
  saveBtn: {
    backgroundColor: colors.primary,
    paddingHorizontal: 14,
    paddingVertical: 7,
    borderRadius: 8,
  },
  saveText: { color: colors.primaryFg, fontWeight: "700", fontSize: 13 },
  linkRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 14,
    paddingVertical: 14,
  },
  linkText: { fontSize: 14, color: colors.foreground, fontWeight: "600" },
  linkChevron: { fontSize: 20, color: colors.muted },
  // toggle
  toggleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingHorizontal: 14,
    paddingVertical: 12,
  },
  toggleIcon: {
    width: 34,
    height: 34,
    borderRadius: 8,
    backgroundColor: colors.mutedBg,
    alignItems: "center",
    justifyContent: "center",
  },
  toggleTitle: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  toggleSub: { fontSize: 12, color: colors.muted, marginTop: 2 },
  // org / team rows
  orgRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 14,
    paddingVertical: 13,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  orgName: { flex: 1, fontSize: 14, color: colors.foreground },
  roleTag: {
    fontSize: 11,
    fontWeight: "700",
    color: colors.muted,
    textTransform: "capitalize",
  },
  // tags
  tagsCard: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    padding: 12,
  },
  tagChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 999,
    backgroundColor: colors.mutedBg,
  },
  tagText: { fontSize: 12, color: colors.foreground, fontWeight: "600" },
  note: { fontSize: 13, color: colors.muted, padding: 14, lineHeight: 18 },
  logout: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    marginTop: 24,
    paddingVertical: 14,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.card,
  },
  logoutText: { fontSize: 15, fontWeight: "700", color: colors.danger },
  // password modal
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.4)",
    justifyContent: "center",
    padding: 24,
  },
  pwSheet: {
    backgroundColor: colors.card,
    borderRadius: 16,
    padding: 18,
    gap: 10,
  },
  pwTitle: { fontSize: 16, fontWeight: "800", color: colors.foreground, marginBottom: 2 },
  pwInput: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 14,
    color: colors.foreground,
  },
  pwError: { color: colors.danger, fontSize: 12 },
  pwButtons: { flexDirection: "row", gap: 10, marginTop: 4 },
  pwCancel: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
  },
  pwCancelText: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  pwSubmit: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 8,
    backgroundColor: colors.primary,
    alignItems: "center",
  },
  pwSubmitText: { fontSize: 14, fontWeight: "700", color: colors.primaryFg },
});
