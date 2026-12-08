import React, { useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { Plus } from "lucide-react-native";

import { apiFetch, apiMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useInfiniteList } from "@/lib/use-infinite-list";
import { InfiniteContentState, makeRefreshControl } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { Avatar } from "@/components/Avatar";
import { colors } from "@/lib/theme";
import type {
  Contact,
  ContactListResponse,
  ContactListItem,
  ContactWrite,
} from "@/lib/types";

const PAGE = 30;

export default function ContactsScreen() {
  const router = useRouter();
  const { orgEpoch } = useAuth();
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  // Debounce search → server q param (mirrors web contacts).
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 300);
    return () => clearTimeout(t);
  }, [query]);

  // Server search + OFFSET pagination - fixes the "contacts cap at 50" hard limit.
  const list = useInfiniteList<ContactListItem>({
    deps: [orgEpoch, debounced, reloadKey],
    keyOf: (c) => c.id,
    limit: PAGE,
    fetchPage: (offset, limit, signal) => {
      const params = new URLSearchParams({
        limit: String(limit),
        offset: String(offset),
      });
      if (debounced) params.set("q", debounced);
      return apiFetch<ContactListResponse>(
        `/api/v1/contacts?${params.toString()}`,
        { signal }
      ).then((r) => ({ items: r.contacts, total: r.total }));
    },
  });

  const total = list.state.status === "ready" ? list.state.total : 0;

  return (
    <View style={styles.screen}>
      <ScreenHeader
        title="Contacts"
        subtitle={total ? `${total.toLocaleString()} total` : undefined}
        right={
          <TouchableOpacity
            style={styles.addBtn}
            onPress={() => setCreateOpen(true)}
          >
            <Plus color={colors.primaryFg} size={16} />
            <Text style={styles.addBtnText}>New</Text>
          </TouchableOpacity>
        }
      />
      <View style={styles.controls}>
        <TextInput
          style={styles.search}
          value={query}
          onChangeText={setQuery}
          placeholder="Search name, phone, email…"
          placeholderTextColor={colors.muted}
          autoCapitalize="none"
        />
      </View>

      <InfiniteContentState
        state={list.state}
        empty={{
          title: debounced ? "No matching contacts" : "No contacts yet",
          description: debounced ? undefined : "Imported and inbound leads appear here.",
        }}
      >
        {(items) => (
          <FlatList
            data={items}
            keyExtractor={(c) => c.id}
            refreshControl={makeRefreshControl(list)}
            onEndReached={list.loadMore}
            onEndReachedThreshold={0.4}
            ListFooterComponent={
              list.loadingMore ? (
                <ActivityIndicator style={styles.footer} color={colors.primary} />
              ) : list.hasMore ? (
                <View style={styles.footer} />
              ) : null
            }
            renderItem={({ item }: { item: ContactListItem }) => (
              <TouchableOpacity
                style={styles.row}
                onPress={() => router.push(`/contacts/${item.id}`)}
              >
                <Avatar name={item.full_name} fallback={item.phone} />
                <View style={styles.body}>
                  <Text style={styles.name} numberOfLines={1}>
                    {item.full_name || item.company || item.phone || "Unnamed contact"}
                  </Text>
                  <Text style={styles.sub} numberOfLines={1}>
                    {[item.company, item.phone, item.email]
                      .filter(Boolean)
                      .join(" · ") || " - "}
                  </Text>
                </View>
              </TouchableOpacity>
            )}
          />
        )}
      </InfiniteContentState>

      <CreateContactModal
        visible={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(c) => {
          setCreateOpen(false);
          setReloadKey((k) => k + 1);
          router.push(`/contacts/${c.id}`);
        }}
      />
    </View>
  );
}

/** Create a contact, then jump to its detail. */
function CreateContactModal({
  visible,
  onClose,
  onCreated,
}: {
  visible: boolean;
  onClose: () => void;
  onCreated: (c: Contact) => void;
}) {
  const [form, setForm] = useState<ContactWrite>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  React.useEffect(() => {
    if (visible) {
      setForm({});
      setError(null);
    }
  }, [visible]);

  const hasIdentity =
    !!form.first_name?.trim() ||
    !!form.last_name?.trim() ||
    !!form.phone?.trim() ||
    !!form.email?.trim();

  const save = async () => {
    if (!hasIdentity) {
      setError("Add at least a name, phone, or email.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const created = await apiFetch<Contact>("/api/v1/contacts", {
        method: "POST",
        body: JSON.stringify(form),
      });
      onCreated(created);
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
      animationType="slide"
      onRequestClose={onClose}
    >
      <View style={styles.backdrop}>
        <View style={styles.sheet}>
          <View style={styles.sheetHeader}>
            <Text style={styles.sheetTitle}>New contact</Text>
            <TouchableOpacity onPress={onClose}>
              <Text style={styles.sheetClose}>Close</Text>
            </TouchableOpacity>
          </View>
          <ScrollView
            contentContainerStyle={styles.sheetBody}
            keyboardShouldPersistTaps="handled"
          >
            <CField
              label="First name"
              value={form.first_name ?? ""}
              onChangeText={(v) => setForm((f) => ({ ...f, first_name: v }))}
            />
            <CField
              label="Last name"
              value={form.last_name ?? ""}
              onChangeText={(v) => setForm((f) => ({ ...f, last_name: v }))}
            />
            <CField
              label="Phone"
              value={form.phone ?? ""}
              onChangeText={(v) => setForm((f) => ({ ...f, phone: v }))}
              keyboardType="phone-pad"
            />
            <CField
              label="Email"
              value={form.email ?? ""}
              onChangeText={(v) => setForm((f) => ({ ...f, email: v }))}
              keyboardType="email-address"
              autoCapitalize="none"
            />
            <CField
              label="Company"
              value={form.company ?? ""}
              onChangeText={(v) => setForm((f) => ({ ...f, company: v }))}
            />
            {error ? <Text style={styles.sheetError}>{error}</Text> : null}
          </ScrollView>
          <TouchableOpacity
            style={[styles.sheetSubmit, saving && { opacity: 0.5 }]}
            onPress={save}
            disabled={saving}
          >
            {saving ? (
              <ActivityIndicator color={colors.primaryFg} />
            ) : (
              <Text style={styles.sheetSubmitText}>Create contact</Text>
            )}
          </TouchableOpacity>
        </View>
      </View>
    </Modal>
  );
}

function CField({
  label,
  ...props
}: { label: string } & React.ComponentProps<typeof TextInput>) {
  return (
    <View style={{ gap: 5 }}>
      <Text style={styles.cfieldLabel}>{label}</Text>
      <TextInput
        style={styles.cfieldInput}
        placeholderTextColor={colors.muted}
        {...props}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.card },
  addBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    backgroundColor: colors.primary,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 8,
  },
  addBtnText: { color: colors.primaryFg, fontWeight: "700", fontSize: 13 },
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
  sheetSubmitText: { color: colors.primaryFg, fontWeight: "700", fontSize: 15 },
  cfieldLabel: { fontSize: 12, fontWeight: "600", color: colors.muted },
  cfieldInput: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 11,
    fontSize: 15,
    color: colors.foreground,
    backgroundColor: colors.card,
  },
  controls: {
    padding: 12,
    backgroundColor: colors.card,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  search: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 9,
    fontSize: 13,
    color: colors.foreground,
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  body: { flex: 1, marginLeft: 12 },
  name: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  sub: { fontSize: 12, color: colors.muted, marginTop: 2 },
  footer: { paddingVertical: 16 },
});
