import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  KeyboardAvoidingView,
  Modal,
  Platform,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Stack, useLocalSearchParams } from "expo-router";
import {
  Archive,
  MailOpen,
  Send,
  Phone,
  MoreVertical,
  UserPlus,
} from "lucide-react-native";

import { PHONE_URL } from "@/lib/env";
import { phoneFetch } from "@/lib/phone";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { apiFetch, apiMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { colors } from "@/lib/theme";
import type { StaffMember, ThreadMessage } from "@/lib/types";

/**
 * Conversation thread + reply. Uses the SAME endpoints as the web inbox:
 *   GET  /api/v1/conversations/{id}/messages   (poll 5s)
 *   POST /api/v1/conversations/{id}/messages  { body }
 */
export default function ThreadScreen() {
  const params = useLocalSearchParams<{
    id: string | string[];
    name?: string | string[];
  }>();
  // Expo Router params are string | string[] at runtime (a crafted deep link can
  // pass the array form) - collapse to the first value so the API path is never garbled.
  const conversationId = Array.isArray(params.id) ? params.id[0] : params.id;
  const nameParam = Array.isArray(params.name) ? params.name[0] : params.name;
  const title = nameParam || "Conversation";

  const [messages, setMessages] = useState<ThreadMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [body, setBody] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const insets = useSafeAreaInsets();
  const [menuOpen, setMenuOpen] = useState(false);
  const [consentOpen, setConsentOpen] = useState(false);
  const [consentMethod, setConsentMethod] = useState("");
  const [assignOpen, setAssignOpen] = useState(false);
  const listRef = useRef<FlatList<ThreadMessage>>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const data = await phoneFetch<ThreadMessage[]>(
          `/conversations/${conversationId}/messages`,
          { signal }
        );
        if (signal?.aborted) return;
        setMessages(Array.isArray(data) ? data : []);
      } catch (err) {
        if (signal?.aborted || (err as Error)?.name === "AbortError") return;
        setMessages([]);
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [conversationId]
  );

  useEffect(() => {
    // Abort the in-flight load + poll tick on unmount / conversation change so
    // a late response never writes into an unmounted or switched thread.
    const controller = new AbortController();
    void load(controller.signal);
    const t = setInterval(() => void load(controller.signal), 5000);
    return () => {
      controller.abort();
      clearInterval(t);
    };
  }, [load]);

  const send = async () => {
    const text = body.trim();
    if (!text) return;
    setSending(true);
    setError(null);
    try {
      const msg = await phoneFetch<ThreadMessage>(
        `/conversations/${conversationId}/messages`,
        { method: "POST", body: JSON.stringify({ body: text }) }
      );
      setMessages((prev) => [...prev, msg]);
      setBody("");
      requestAnimationFrame(() =>
        listRef.current?.scrollToEnd({ animated: true })
      );
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setSending(false);
    }
  };

  // Conversation actions (mark unread / assign / archive) - mirror the web inbox kebab.
  const doAction = useCallback(
    async (action: "unread" | "archive", successMsg: string) => {
      setMenuOpen(false);
      try {
        const path =
          action === "archive"
            ? `/conversations/${conversationId}/archive`
            : `/conversations/${conversationId}/unread`;
        const opts =
          action === "archive"
            ? { method: "POST", body: JSON.stringify({ archived: true }) }
            : { method: "POST" };
        await phoneFetch(path, opts);
        Alert.alert("Done", successMsg);
      } catch (e) {
        Alert.alert("Couldn’t complete", apiMessage(e));
      }
    },
    [conversationId]
  );

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
      keyboardVerticalOffset={Platform.OS === "ios" ? 90 : 0}
    >
      <Stack.Screen
        options={{
          title,
          headerRight: () => (
            <TouchableOpacity
              onPress={() => setMenuOpen(true)}
              style={{ paddingHorizontal: 6 }}
            >
              <MoreVertical color={colors.foreground} size={22} />
            </TouchableOpacity>
          ),
        }}
      />
      {loading && messages.length === 0 ? (
        <View style={styles.center}>
          <ActivityIndicator color={colors.primary} />
        </View>
      ) : (
        <FlatList
          ref={listRef}
          data={messages.filter((item) => !item.is_suggestion)}
          keyExtractor={(m) => m.id}
          contentContainerStyle={styles.list}
          onContentSizeChange={() =>
            listRef.current?.scrollToEnd({ animated: false })
          }
          ListEmptyComponent={
            <Text style={styles.empty}>No messages yet.</Text>
          }
          renderItem={({ item }) => <Bubble m={item} />}
        />
      )}

      {error ? <Text style={styles.error}>{error}</Text> : null}

      <View style={[styles.composer, { paddingBottom: 10 + insets.bottom }]}>
        <TextInput
          style={styles.input}
          value={body}
          onChangeText={setBody}
          placeholder="Type a message…"
          placeholderTextColor={colors.muted}
          multiline
        />
        <TouchableOpacity
          style={[styles.sendBtn, (!body.trim() || sending) && styles.sendDisabled]}
          onPress={send}
          disabled={!body.trim() || sending}
        >
          {sending ? (
            <ActivityIndicator color={colors.primaryFg} size="small" />
          ) : (
            <Send color={colors.primaryFg} size={18} />
          )}
        </TouchableOpacity>
      </View>

      {/* Actions kebab menu */}
      <Modal
        visible={menuOpen}
        transparent
        animationType="fade"
        onRequestClose={() => setMenuOpen(false)}
      >
        <TouchableOpacity
          style={styles.menuBackdrop}
          activeOpacity={1}
          onPress={() => setMenuOpen(false)}
        >
          <View style={styles.menu}>
            <MenuItem
              icon={<MailOpen color={colors.foreground} size={18} />}
              label="Mark as unread"
              onPress={() => doAction("unread", "Marked unread.")}
            />
            {PHONE_URL && <MenuItem label="Record call permission" icon={<Phone color={colors.foreground} size={18} />}
              onPress={() => { setMenuOpen(false); setConsentMethod(""); setConsentOpen(true); }} />}
            {PHONE_URL ? <MenuItem
              icon={<Phone color={colors.foreground} size={18} />}
              label="Call contact"
              onPress={() => {
                setMenuOpen(false);
                Alert.alert("Call this contact?", "Your staff phone will ring first.", [
                  { text: "Cancel", style: "cancel" },
                  { text: "Call", onPress: () => {
                    void phoneFetch(`/conversations/${conversationId}/bridge`, { method: "POST" })
                      .then(() => Alert.alert("Calling your staff phone"))
                      .catch((err) => Alert.alert("Call failed", apiMessage(err)));
                  } },
                ]);
              }}
            /> : <MenuItem
              icon={<UserPlus color={colors.foreground} size={18} />}
              label="Assign to…"
              onPress={() => {
                setMenuOpen(false);
                setAssignOpen(true);
              }}
            />}
            <MenuItem
              icon={<Archive color={colors.danger} size={18} />}
              label="Archive"
              danger
              onPress={() => doAction("archive", "Conversation archived.")}
            />
          </View>
        </TouchableOpacity>
      </Modal>

      <Modal visible={consentOpen} transparent onRequestClose={() => setConsentOpen(false)}>
        <View style={styles.menuBackdrop}><View style={styles.menu}>
          <Text>How did the contact give or withdraw permission to call?</Text>
          {["In person", "Verbal", "Written"].map(method => (
            <TouchableOpacity key={method} accessibilityRole="radio"
              accessibilityState={{checked: consentMethod === method}} onPress={() => setConsentMethod(method)}>
              <Text>{consentMethod === method ? "✓ " : ""}{method}</Text>
            </TouchableOpacity>
          ))}
          {[true, false].map(granted => <TouchableOpacity key={String(granted)} disabled={!consentMethod.trim()}
            onPress={async () => {
              try {
                await phoneFetch(`/conversations/${conversationId}/call-consent`, {method: "POST",
                  body: JSON.stringify({granted, method: consentMethod.trim()})});
                setConsentOpen(false);
              } catch (err) { Alert.alert("Could not save permission", apiMessage(err)); }
            }}><Text>{granted ? "Record permission" : "Record withdrawal"}</Text></TouchableOpacity>)}
          <TouchableOpacity onPress={() => setConsentOpen(false)}><Text>Cancel</Text></TouchableOpacity>
        </View></View>
      </Modal>
      <AssignModal
        visible={assignOpen}
        conversationId={conversationId!}
        onClose={() => setAssignOpen(false)}
        onAssigned={() => setAssignOpen(false)}
      />
    </KeyboardAvoidingView>
  );
}

function MenuItem({
  icon,
  label,
  onPress,
  danger,
}: {
  icon: React.ReactNode;
  label: string;
  onPress: () => void;
  danger?: boolean;
}) {
  return (
    <TouchableOpacity style={styles.menuItem} onPress={onPress}>
      {icon}
      <Text style={[styles.menuLabel, danger && { color: colors.danger }]}>
        {label}
      </Text>
    </TouchableOpacity>
  );
}

/** Assign the conversation to a staff member (or unassign). */
function AssignModal({
  visible,
  conversationId,
  onClose,
  onAssigned,
}: {
  visible: boolean;
  conversationId: string;
  onClose: () => void;
  onAssigned: () => void;
}) {
  const { orgEpoch } = useAuth();
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!visible) return;
    let cancelled = false;
    void apiFetch<StaffMember[]>("/api/v1/staff")
      .then((r) => !cancelled && setStaff(Array.isArray(r) ? r : []))
      .catch(() => !cancelled && setStaff([]));
    return () => {
      cancelled = true;
    };
  }, [visible, orgEpoch]);

  const assign = async (userId: string | null) => {
    setBusy(true);
    try {
      await apiFetch(`/api/v1/conversations/${conversationId}/assign`, {
        method: "POST",
        body: JSON.stringify({ assigned_to: userId }),
      });
      onAssigned();
    } catch (e) {
      Alert.alert("Couldn’t assign", apiMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      visible={visible}
      transparent
      animationType="slide"
      onRequestClose={onClose}
    >
      <TouchableOpacity
        style={styles.menuBackdrop}
        activeOpacity={1}
        onPress={onClose}
      >
        <View style={styles.assignSheet}>
          <Text style={styles.assignTitle}>Assign conversation</Text>
          {busy ? (
            <ActivityIndicator color={colors.primary} style={{ marginVertical: 16 }} />
          ) : (
            <>
              <TouchableOpacity
                style={styles.assignRow}
                onPress={() => assign(null)}
              >
                <Text style={styles.assignRowText}>Unassigned</Text>
              </TouchableOpacity>
              {staff.map((m) => (
                <TouchableOpacity
                  key={m.user_id}
                  style={styles.assignRow}
                  onPress={() => assign(m.user_id)}
                >
                  <Text style={styles.assignRowText}>
                    {m.email || "Team member"}
                  </Text>
                  <Text style={styles.assignRole}>{m.role}</Text>
                </TouchableOpacity>
              ))}
              {staff.length === 0 ? (
                <Text style={styles.assignEmpty}>No team members found.</Text>
              ) : null}
            </>
          )}
        </View>
      </TouchableOpacity>
    </Modal>
  );
}

function Bubble({ m }: { m: ThreadMessage }) {
  // Outbound = right/blue; system events (non sms/email kinds) = centered chip.
  const isSystem = m.kind && !["sms", "email", "message"].includes(m.kind);
  if (isSystem) {
    return (
      <View style={styles.systemRow}>
        <Text style={styles.systemText}>{m.body || m.kind}</Text>
      </View>
    );
  }
  const outbound = (m.direction ?? "").toLowerCase() === "outbound";
  return (
    <View style={[styles.bubbleRow, outbound ? styles.alignEnd : styles.alignStart]}>
      <View style={[styles.bubble, outbound ? styles.out : styles.in]}>
        <Text style={[styles.bubbleText, outbound && styles.outText]}>{m.body}</Text>
        <Text style={[styles.time, outbound && styles.outTime]}>
          {new Date(m.created_at).toLocaleTimeString(undefined, {
            hour: "numeric",
            minute: "2-digit",
          })}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  list: { padding: 12, gap: 6, flexGrow: 1 },
  empty: { textAlign: "center", color: colors.muted, marginTop: 40 },
  bubbleRow: { flexDirection: "row" },
  alignEnd: { justifyContent: "flex-end" },
  alignStart: { justifyContent: "flex-start" },
  bubble: { maxWidth: "78%", borderRadius: 14, paddingHorizontal: 12, paddingVertical: 8 },
  in: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border },
  out: { backgroundColor: colors.primary },
  bubbleText: { fontSize: 14, color: colors.foreground },
  outText: { color: colors.primaryFg },
  time: { fontSize: 10, color: colors.muted, marginTop: 3, alignSelf: "flex-end" },
  outTime: { color: "rgba(255,255,255,0.8)" },
  systemRow: { alignItems: "center", paddingVertical: 4 },
  systemText: {
    fontSize: 11,
    color: colors.muted,
    backgroundColor: colors.mutedBg,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 10,
    overflow: "hidden",
  },

  error: { color: colors.danger, fontSize: 12, paddingHorizontal: 12, paddingTop: 4 },
  composer: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: 8,
    padding: 10,
    backgroundColor: colors.card,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  input: {
    flex: 1,
    maxHeight: 120,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 9,
    fontSize: 14,
    color: colors.foreground,
  },
  sendBtn: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
  },
  sendDisabled: { opacity: 0.5 },
  // actions menu
  menuBackdrop: { flex: 1, backgroundColor: "rgba(0,0,0,0.35)" },
  menu: {
    position: "absolute",
    top: 8,
    right: 8,
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    paddingVertical: 4,
    minWidth: 200,
    shadowColor: "#000",
    shadowOpacity: 0.12,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 4 },
    elevation: 6,
  },
  menuItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingHorizontal: 14,
    paddingVertical: 13,
  },
  menuLabel: { fontSize: 15, color: colors.foreground, fontWeight: "600" },
  // assign sheet
  assignSheet: {
    position: "absolute",
    left: 0,
    right: 0,
    bottom: 0,
    backgroundColor: colors.card,
    borderTopLeftRadius: 18,
    borderTopRightRadius: 18,
    padding: 18,
    paddingBottom: 32,
    maxHeight: "70%",
  },
  assignTitle: {
    fontSize: 16,
    fontWeight: "800",
    color: colors.foreground,
    marginBottom: 8,
  },
  assignRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingVertical: 13,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  assignRowText: { fontSize: 15, color: colors.foreground },
  assignRole: { fontSize: 12, color: colors.muted, textTransform: "capitalize" },
  assignEmpty: { fontSize: 13, color: colors.muted, paddingVertical: 12 },
});
