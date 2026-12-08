import React, { useMemo, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { Briefcase, CalendarRange, ChevronRight, MapPin } from "lucide-react-native";

import { apiFetch, apiMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { colors } from "@/lib/theme";
import {
  fmtTime,
  humanizeStatus,
  jobsApi,
  statusTint,
  todayDateStr,
} from "@/lib/jobs";
import type {
  ContactListItem,
  ContactListResponse,
  DispatchFeed,
  DispatchVisit,
  Job,
} from "@/lib/types";

type Mode = "jobs" | "today";

export default function JobsScreen() {
  const { orgEpoch } = useAuth();
  const [mode, setMode] = useState<Mode>("jobs");

  return (
    <View style={styles.screen}>
      <ScreenHeader title="Jobs" />
      <View style={styles.tabs}>
        <Tab label="Jobs" active={mode === "jobs"} onPress={() => setMode("jobs")} />
        <Tab label="Today" active={mode === "today"} onPress={() => setMode("today")} />
      </View>
      {mode === "jobs" ? (
        <JobsList orgEpoch={orgEpoch} />
      ) : (
        <TodayVisits orgEpoch={orgEpoch} />
      )}
    </View>
  );
}

// --------------------------------------------------------------------------- //
// Jobs list.
// --------------------------------------------------------------------------- //
interface JobsData {
  jobs: Job[];
  /** contact_id → display name (best-effort; the /jobs payload has no name). */
  names: Record<string, string>;
  /** job_id → next upcoming (or first) visit, for the row subtitle. */
  nextVisits: Record<string, DispatchVisit | undefined>;
}

function JobsList({ orgEpoch }: { orgEpoch: number }) {
  const router = useRouter();

  const state = usePageData<JobsData>({
    deps: [orgEpoch],
    isEmpty: (d) => d.jobs.length === 0,
    fetcher: async (signal) => {
      const { items: jobs } = await jobsApi.list({}, signal);

      // Resolve contact names in one search-less pass: the contacts list endpoint
      // returns id+name; we filter to the jobs' contacts client-side. (No bulk
      // by-id endpoint exists; this is the cheapest org-scoped lookup that works.)
      const names: Record<string, string> = {};
      if (jobs.length > 0) {
        try {
          const res = await apiFetch<ContactListResponse>(
            "/api/v1/contacts?limit=500",
            { signal }
          );
          const wanted = new Set(jobs.map((j) => j.contact_id));
          for (const c of res.contacts ?? []) {
            if (wanted.has(c.id)) names[c.id] = contactLabel(c);
          }
        } catch {
          /* names are a nicety - fall back to the job title only */
        }
      }

      // Today's dispatch gives a cheap "next visit" hint per job for active work.
      const nextVisits: Record<string, DispatchVisit | undefined> = {};
      try {
        const feed = await jobsApi.dispatch(todayDateStr(), signal);
        for (const m of feed.members) {
          for (const v of m.visits) {
            const cur = nextVisits[v.job_id];
            if (!cur || new Date(v.start) < new Date(cur.start)) {
              nextVisits[v.job_id] = v;
            }
          }
        }
      } catch {
        /* dispatch is optional context */
      }

      return { jobs, names, nextVisits };
    },
  });

  return (
    <ContentState
      state={state}
      empty={{
        title: "No jobs yet",
        description: "Jobs scheduled for your crew show up here.",
      }}
    >
      {({ jobs, names, nextVisits }) => (
        <FlatList
          data={jobs}
          keyExtractor={(j) => j.id}
          refreshControl={makeRefreshControl(state)}
          contentContainerStyle={styles.list}
          renderItem={({ item }) => {
            const tint = statusTint(item.status);
            const next = nextVisits[item.id];
            const name = names[item.contact_id];
            return (
              <TouchableOpacity
                style={styles.card}
                onPress={() => router.push(`/jobs/${item.id}`)}
              >
                <View style={{ flex: 1 }}>
                  <View style={styles.cardTop}>
                    <Text style={styles.jobTitle} numberOfLines={1}>
                      {name || item.title}
                    </Text>
                    <View style={[styles.pill, { backgroundColor: tint.bg }]}>
                      <Text style={[styles.pillText, { color: tint.fg }]}>
                        {humanizeStatus(item.status)}
                      </Text>
                    </View>
                  </View>
                  {name ? (
                    <Text style={styles.jobSub} numberOfLines={1}>
                      {item.title}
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
                  {next ? (
                    <View style={styles.metaRow}>
                      <CalendarRange color={colors.primary} size={12} />
                      <Text style={[styles.metaText, { color: colors.primary }]}>
                        Today · {fmtTime(next.start)}
                      </Text>
                    </View>
                  ) : item.recurrence?.freq ? (
                    <View style={styles.metaRow}>
                      <CalendarRange color={colors.muted} size={12} />
                      <Text style={styles.metaText}>{item.recurrence.freq}</Text>
                    </View>
                  ) : null}
                </View>
                <ChevronRight color={colors.muted} size={18} />
              </TouchableOpacity>
            );
          }}
        />
      )}
    </ContentState>
  );
}

// --------------------------------------------------------------------------- //
// Today's visits (this member's dispatch).
// --------------------------------------------------------------------------- //
interface TodayData {
  feed: DispatchFeed;
  mine: DispatchVisit[];
  others: number; // count of visits assigned to teammates/unassigned (context)
}

function TodayVisits({ orgEpoch }: { orgEpoch: number }) {
  const router = useRouter();
  const { me } = useAuth();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  // A local overlay so a just-completed visit reflects instantly (usePageData
  // has no mutate handle); cleared when a fresh fetch reflects server truth.
  const [doneIds, setDoneIds] = useState<Set<string>>(new Set());

  const myId = me?.user_id ?? null;

  const state = usePageData<TodayData>({
    deps: [orgEpoch, reloadKey],
    isEmpty: (d) => d.mine.length === 0 && d.others === 0,
    fetcher: async (signal) => {
      const feed = await jobsApi.dispatch(todayDateStr(), signal);
      let mine: DispatchVisit[] = [];
      let others = 0;
      for (const m of feed.members) {
        if (myId && m.member_user_id === myId) {
          mine = m.visits;
        } else {
          others += m.visits.length;
        }
      }
      // If we can't identify the member (no user_id), show ALL of today's visits
      // so the crew member still sees their day rather than an empty screen.
      if (!myId) {
        mine = feed.members.flatMap((m) => m.visits);
        others = 0;
      }
      return { feed, mine, others };
    },
  });

  const markComplete = async (v: DispatchVisit) => {
    setBusyId(v.id);
    try {
      await jobsApi.updateVisit(v.job_id, v.id, { status: "done" });
      setDoneIds((s) => new Set(s).add(v.id));
    } catch (e) {
      Alert.alert("Couldn’t update visit", apiMessage(e));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <ContentState
      state={state}
      empty={{
        title: "Nothing scheduled today",
        description: "Your visits for today will appear here.",
      }}
    >
      {({ mine, others }) => (
        <FlatList
          data={mine}
          keyExtractor={(v) => v.id}
          refreshControl={makeRefreshControl(state)}
          contentContainerStyle={styles.list}
          ListHeaderComponent={
            <View style={styles.todayHeader}>
              <Text style={styles.todayCount}>
                {mine.length} visit{mine.length === 1 ? "" : "s"} today
              </Text>
              {others > 0 ? (
                <Text style={styles.todayOthers}>
                  +{others} for the rest of the team
                </Text>
              ) : null}
            </View>
          }
          ListEmptyComponent={
            <Text style={styles.empty}>No visits assigned to you today</Text>
          }
          renderItem={({ item }) => {
            const completed = doneIds.has(item.id) || item.status === "done";
            const tint = statusTint(completed ? "done" : item.status);
            return (
              <View style={styles.visitCard}>
                <TouchableOpacity
                  style={styles.visitBody}
                  onPress={() =>
                    router.push({
                      pathname: "/visits/[id]",
                      params: {
                        id: item.id,
                        job: item.job_id,
                        title: item.title ?? "Visit",
                      },
                    })
                  }
                >
                  <Text style={styles.visitTime}>{fmtTime(item.start)}</Text>
                  <View style={{ flex: 1 }}>
                    <Text style={styles.visitTitle} numberOfLines={1}>
                      {item.title || "Visit"}
                    </Text>
                    <View style={[styles.pillSm, { backgroundColor: tint.bg }]}>
                      <Text style={[styles.pillText, { color: tint.fg }]}>
                        {humanizeStatus(completed ? "done" : item.status)}
                      </Text>
                    </View>
                  </View>
                </TouchableOpacity>
                {!completed ? (
                  <TouchableOpacity
                    style={styles.completeBtn}
                    onPress={() => markComplete(item)}
                    disabled={busyId === item.id}
                  >
                    {busyId === item.id ? (
                      <ActivityIndicator color={colors.primaryFg} size="small" />
                    ) : (
                      <Text style={styles.completeText}>Mark complete</Text>
                    )}
                  </TouchableOpacity>
                ) : null}
              </View>
            );
          }}
        />
      )}
    </ContentState>
  );
}

// --------------------------------------------------------------------------- //
// Bits.
// --------------------------------------------------------------------------- //
function contactLabel(c: ContactListItem): string {
  return c.full_name?.trim() || c.company || c.phone || c.email || "Unnamed";
}

function Tab({
  label,
  active,
  onPress,
}: {
  label: string;
  active: boolean;
  onPress: () => void;
}) {
  return (
    <TouchableOpacity
      style={[styles.tab, active && styles.tabActive]}
      onPress={onPress}
    >
      <Text style={[styles.tabText, active && styles.tabTextActive]}>{label}</Text>
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  tabs: {
    flexDirection: "row",
    gap: 8,
    paddingHorizontal: 12,
    paddingVertical: 10,
    backgroundColor: colors.card,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  tab: {
    paddingHorizontal: 16,
    paddingVertical: 7,
    borderRadius: 16,
    backgroundColor: colors.mutedBg,
  },
  tabActive: { backgroundColor: colors.primary },
  tabText: { fontSize: 13, fontWeight: "600", color: colors.muted },
  tabTextActive: { color: colors.primaryFg },
  list: { padding: 12, gap: 10, flexGrow: 1 },
  // Job card
  card: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
  },
  cardTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  jobTitle: { flex: 1, fontSize: 15, fontWeight: "700", color: colors.foreground },
  jobSub: { fontSize: 12, color: colors.muted, marginTop: 2 },
  metaRow: { flexDirection: "row", alignItems: "center", gap: 5, marginTop: 5 },
  metaText: { flex: 1, fontSize: 12, color: colors.muted },
  pill: {
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 10,
  },
  pillSm: {
    alignSelf: "flex-start",
    paddingHorizontal: 7,
    paddingVertical: 2,
    borderRadius: 8,
    marginTop: 4,
  },
  pillText: { fontSize: 11, fontWeight: "700" },
  empty: { textAlign: "center", color: colors.muted, padding: 32 },
  // Today
  todayHeader: { paddingHorizontal: 4, paddingBottom: 4 },
  todayCount: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  todayOthers: { fontSize: 12, color: colors.muted, marginTop: 2 },
  visitCard: {
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 12,
    gap: 10,
  },
  visitBody: { flexDirection: "row", alignItems: "center", gap: 12 },
  visitTime: {
    fontSize: 13,
    fontWeight: "800",
    color: colors.foreground,
    width: 64,
  },
  visitTitle: { fontSize: 14, fontWeight: "600", color: colors.foreground },
  completeBtn: {
    backgroundColor: colors.success,
    borderRadius: 8,
    paddingVertical: 10,
    alignItems: "center",
  },
  completeText: { color: colors.primaryFg, fontWeight: "700", fontSize: 13 },
});
