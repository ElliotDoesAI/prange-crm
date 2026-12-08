import React, { useMemo } from "react";
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";

import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { Avatar } from "@/components/Avatar";
import { colors } from "@/lib/theme";
import type {
  BookingListResponse,
  ConversationListResponse,
  ContactListResponse,
} from "@/lib/types";

function todayRange(): { from: string; to: string } {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const end = new Date(start);
  end.setDate(end.getDate() + 1);
  return { from: start.toISOString(), to: end.toISOString() };
}

interface HomeData {
  unread: number;
  bookings: BookingListResponse["items"];
  contacts: ContactListResponse["contacts"];
}

export default function HomeScreen() {
  const router = useRouter();
  const { me, orgEpoch } = useAuth();
  const { from, to } = useMemo(todayRange, [orgEpoch]);

  const state = usePageData<HomeData>({
    deps: [orgEpoch],
    isEmpty: () => false, // home always renders its widget shells
    fetcher: async (signal) => {
      const [convs, bookings, contacts] = await Promise.all([
        apiFetch<ConversationListResponse>("/api/v1/conversations?limit=50", {
          signal,
        }).catch(() => ({ conversations: [], total: 0 })),
        apiFetch<BookingListResponse>(
          `/api/v1/scheduling/bookings?from=${encodeURIComponent(
            from
          )}&to=${encodeURIComponent(to)}`,
          { signal }
        ).catch(() => ({ items: [] })),
        apiFetch<ContactListResponse>("/api/v1/contacts?limit=5", {
          signal,
        }).catch(() => ({ contacts: [], total: 0 })),
      ]);
      const unread = convs.conversations.reduce(
        (n, c) => n + (c.unread_count > 0 ? 1 : 0),
        0
      );
      return {
        unread,
        bookings: bookings.items ?? [],
        contacts: contacts.contacts ?? [],
      };
    },
  });

  const greeting = me?.email ? me.email.split("@")[0] : "there";

  return (
    <View style={styles.screen}>
      <ScreenHeader title="Home" subtitle={me?.org_name ?? undefined} />
      <ContentState state={state}>
        {(data) => (
          <ScrollView
            contentContainerStyle={styles.body}
            refreshControl={makeRefreshControl(state)}
          >
            <Text style={styles.hello}>Hi, {greeting}</Text>

            {/* Metric row */}
            <View style={styles.metricRow}>
              <Metric label="Unread" value={String(data.unread)} accent={colors.primary} />
              <Metric
                label="Today's bookings"
                value={String(data.bookings.length)}
                accent={colors.success}
              />
            </View>

            {/* Today's appointments */}
            <Section title="Today's appointments">
              {data.bookings.length === 0 ? (
                <Empty text="No appointments today" />
              ) : (
                data.bookings.map((b) => (
                  <View key={b.id} style={styles.row}>
                    <View style={{ flex: 1 }}>
                      <Text style={styles.rowTitle}>{b.title || "Appointment"}</Text>
                      <Text style={styles.rowSub}>
                        {new Date(b.start).toLocaleTimeString(undefined, {
                          hour: "numeric",
                          minute: "2-digit",
                        })}{" "}
                        · {b.status}
                      </Text>
                    </View>
                  </View>
                ))
              )}
            </Section>

            {/* Recent leads */}
            <Section title="Recent leads">
              {data.contacts.length === 0 ? (
                <Empty text="No contacts yet" />
              ) : (
                data.contacts.map((c) => (
                  <TouchableOpacity
                    key={c.id}
                    style={styles.row}
                    onPress={() => router.push(`/contacts/${c.id}`)}
                  >
                    <Avatar name={c.full_name} fallback={c.phone} size={36} />
                    <View style={{ flex: 1, marginLeft: 10 }}>
                      <Text style={styles.rowTitle}>
                        {c.full_name || c.phone || "Unnamed contact"}
                      </Text>
                      {c.company ? (
                        <Text style={styles.rowSub}>{c.company}</Text>
                      ) : null}
                    </View>
                  </TouchableOpacity>
                ))
              )}
            </Section>
          </ScrollView>
        )}
      </ContentState>
    </View>
  );
}

function Metric({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent: string;
}) {
  return (
    <View style={styles.metric}>
      <View style={[styles.metricAccent, { backgroundColor: accent }]} />
      <Text style={styles.metricValue}>{value}</Text>
      <Text style={styles.metricLabel}>{label}</Text>
    </View>
  );
}

function Section({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <View style={styles.section}>
      <Text style={styles.sectionTitle}>{title}</Text>
      <View style={styles.card}>{children}</View>
    </View>
  );
}

function Empty({ text }: { text: string }) {
  return <Text style={styles.empty}>{text}</Text>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  body: { padding: 16, gap: 4 },
  hello: { fontSize: 16, fontWeight: "700", color: colors.foreground, marginBottom: 8 },
  metricRow: { flexDirection: "row", gap: 12, marginBottom: 8 },
  metric: {
    flex: 1,
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
    overflow: "hidden",
  },
  metricAccent: { position: "absolute", left: 0, top: 0, bottom: 0, width: 3 },
  metricValue: { fontSize: 24, fontWeight: "800", color: colors.foreground },
  metricLabel: { fontSize: 12, color: colors.muted, marginTop: 2 },
  section: { marginTop: 12 },
  sectionTitle: {
    fontSize: 13,
    fontWeight: "700",
    color: colors.foreground,
    marginBottom: 8,
  },
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    overflow: "hidden",
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  rowTitle: { fontSize: 14, fontWeight: "600", color: colors.foreground },
  rowSub: { fontSize: 12, color: colors.muted, marginTop: 2 },
  empty: { fontSize: 13, color: colors.muted, padding: 14 },
});
