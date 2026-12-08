import React, { useMemo, useState } from "react";
import {
  FlatList,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Image as ImageIcon,
  ListChecks,
  MapPin,
} from "lucide-react-native";

import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { colors } from "@/lib/theme";
import { checklistProgress, fmtTime, humanizeStatus, jobsApi, statusTint } from "@/lib/jobs";
import type { MyDayResponse, MyDayVisit } from "@/lib/types";

/**
 * My Day (WS4) - the field crew's home. The visits assigned to the logged-in
 * member for a chosen day (prev / today / next), pulled from /jobs/visits/my-day.
 * Photo-first, big-tap rows; tapping a visit opens the field-execution screen
 * (status flip / before-after photos / on-site checklist).
 */
export default function MyDayScreen() {
  const { orgEpoch } = useAuth();
  const router = useRouter();
  const [offset, setOffset] = useState(0); // days from today

  const dateStr = useMemo(() => {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return d.toISOString().slice(0, 10);
  }, [offset]);

  const dayLabel = useMemo(() => {
    if (offset === 0) return "Today";
    if (offset === 1) return "Tomorrow";
    if (offset === -1) return "Yesterday";
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return d.toLocaleDateString(undefined, {
      weekday: "short",
      month: "short",
      day: "numeric",
    });
  }, [offset]);

  const state = usePageData<MyDayResponse>({
    deps: [orgEpoch, dateStr],
    isEmpty: (d) => d.visits.length === 0,
    fetcher: (signal) => jobsApi.myDay(dateStr, signal),
  });

  const openVisit = (v: MyDayVisit) =>
    router.push({
      pathname: "/visits/[id]",
      params: {
        id: v.id,
        job: v.job_id,
        title: v.job_title ?? v.title ?? "Visit",
        address: v.address ?? "",
        contact: v.contact_name ?? "",
      },
    });

  return (
    <View style={styles.screen}>
      <ScreenHeader title="My Day" />
      <View style={styles.dateBar}>
        <TouchableOpacity style={styles.arrow} onPress={() => setOffset((o) => o - 1)}>
          <ChevronLeft color={colors.foreground} size={20} />
        </TouchableOpacity>
        <TouchableOpacity style={styles.dayPill} onPress={() => setOffset(0)}>
          <Text style={styles.dayLabel}>{dayLabel}</Text>
          <Text style={styles.daySub}>{dateStr}</Text>
        </TouchableOpacity>
        <TouchableOpacity style={styles.arrow} onPress={() => setOffset((o) => o + 1)}>
          <ChevronRight color={colors.foreground} size={20} />
        </TouchableOpacity>
      </View>

      <ContentState
        state={state}
        empty={{
          title: "Nothing scheduled",
          description: "Visits assigned to you for this day show up here.",
        }}
      >
        {(data) => {
          const doneCount = data.visits.filter((v) => v.status === "done").length;
          return (
            <FlatList
              data={data.visits}
              keyExtractor={(v) => v.id}
              refreshControl={makeRefreshControl(state)}
              contentContainerStyle={styles.list}
              ListHeaderComponent={
                <Text style={styles.summary}>
                  {data.visits.length} visit{data.visits.length === 1 ? "" : "s"}
                  {doneCount > 0 ? ` · ${doneCount} done` : ""}
                </Text>
              }
              renderItem={({ item }) => {
                const tint = statusTint(item.status);
                const photoN = (item.photos ?? []).length;
                const checkP = checklistProgress(item.checklist);
                return (
                  <TouchableOpacity style={styles.card} onPress={() => openVisit(item)}>
                    <View style={styles.time}>
                      <Text style={styles.timeText}>{fmtTime(item.start)}</Text>
                    </View>
                    <View style={{ flex: 1 }}>
                      <View style={styles.topRow}>
                        <Text style={styles.cardTitle} numberOfLines={1}>
                          {item.job_title || item.title || "Visit"}
                        </Text>
                        <View style={[styles.pill, { backgroundColor: tint.bg }]}>
                          <Text style={[styles.pillText, { color: tint.fg }]}>
                            {humanizeStatus(item.status)}
                          </Text>
                        </View>
                      </View>
                      {item.contact_name ? (
                        <Text style={styles.sub} numberOfLines={1}>
                          {item.contact_name}
                        </Text>
                      ) : null}
                      {item.address ? (
                        <View style={styles.metaRow}>
                          <MapPin color={colors.muted} size={12} />
                          <Text style={styles.metaText} numberOfLines={1}>
                            {item.address}
                          </Text>
                        </View>
                      ) : null}
                      <View style={styles.badges}>
                        {item.status === "done" ? (
                          <Badge
                            icon={<CheckCircle2 color={colors.success} size={13} />}
                            text="Done"
                          />
                        ) : null}
                        {photoN > 0 ? (
                          <Badge
                            icon={<ImageIcon color={colors.muted} size={13} />}
                            text={`${photoN} photo${photoN === 1 ? "" : "s"}`}
                          />
                        ) : null}
                        {checkP ? (
                          <Badge
                            icon={<ListChecks color={colors.muted} size={13} />}
                            text={checkP}
                          />
                        ) : null}
                      </View>
                    </View>
                  </TouchableOpacity>
                );
              }}
            />
          );
        }}
      </ContentState>
    </View>
  );
}

function Badge({ icon, text }: { icon: React.ReactNode; text: string }) {
  return (
    <View style={styles.badge}>
      {icon}
      <Text style={styles.badgeText}>{text}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  dateBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 12,
    paddingVertical: 10,
    backgroundColor: colors.card,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  arrow: {
    padding: 8,
    borderRadius: 10,
    backgroundColor: colors.mutedBg,
  },
  dayPill: { alignItems: "center" },
  dayLabel: { fontSize: 16, fontWeight: "800", color: colors.foreground },
  daySub: { fontSize: 12, color: colors.muted, marginTop: 1 },
  list: { padding: 12, gap: 10, flexGrow: 1 },
  summary: { fontSize: 14, fontWeight: "700", color: colors.foreground, paddingHorizontal: 2, paddingBottom: 2 },
  card: {
    flexDirection: "row",
    gap: 12,
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
  },
  time: { width: 62 },
  timeText: { fontSize: 14, fontWeight: "800", color: colors.foreground },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  cardTitle: { flex: 1, fontSize: 15, fontWeight: "700", color: colors.foreground },
  sub: { fontSize: 13, color: colors.muted, marginTop: 2 },
  metaRow: { flexDirection: "row", alignItems: "center", gap: 5, marginTop: 4 },
  metaText: { flex: 1, fontSize: 12, color: colors.muted },
  pill: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 10 },
  pillText: { fontSize: 11, fontWeight: "700" },
  badges: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 8 },
  badge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: colors.mutedBg,
    borderRadius: 8,
    paddingHorizontal: 8,
    paddingVertical: 4,
  },
  badgeText: { fontSize: 11, fontWeight: "600", color: colors.muted },
});
