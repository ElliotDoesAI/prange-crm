import React, { useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Linking,
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import {
  CalendarRange,
  CheckCircle2,
  ExternalLink,
  FileText,
  MapPin,
  User,
} from "lucide-react-native";

import { apiFetch, apiMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { colors } from "@/lib/theme";
import {
  fmtDay,
  fmtTime,
  humanizeStatus,
  jobsApi,
  mapsUrl,
  statusTint,
} from "@/lib/jobs";
import {
  JOB_STATUSES,
  JOB_VISIT_STATUSES,
  type Contact,
  type Job,
  type JobStatus,
  type JobVisit,
  type JobVisitStatus,
} from "@/lib/types";

interface DetailData {
  job: Job;
  visits: JobVisit[];
  contactName: string | null;
}

export default function JobDetailScreen() {
  const rawParams = useLocalSearchParams<{ id: string | string[] }>();
  const id = Array.isArray(rawParams.id) ? rawParams.id[0] : rawParams.id;
  const router = useRouter();
  const { orgEpoch } = useAuth();
  const [reloadKey, setReloadKey] = useState(0);
  const [jobStatusOpen, setJobStatusOpen] = useState(false);
  const [visitPicker, setVisitPicker] = useState<JobVisit | null>(null);
  const [busy, setBusy] = useState(false);

  const state = usePageData<DetailData>({
    deps: [orgEpoch, id, reloadKey],
    isEmpty: () => false,
    fetcher: async (signal) => {
      const job = await jobsApi.get(id, signal);
      const [visitsRes, contact] = await Promise.all([
        jobsApi.listVisits(id, signal).catch(() => ({ items: [] })),
        apiFetch<Contact>(`/api/v1/contacts/${job.contact_id}`, { signal }).catch(
          () => null
        ),
      ]);
      const contactName =
        contact?.full_name?.trim() ||
        contact?.company ||
        contact?.phone ||
        contact?.email ||
        null;
      return { job, visits: visitsRes.items ?? [], contactName };
    },
  });

  const reload = () => setReloadKey((k) => k + 1);

  const setJobStatus = async (status: JobStatus) => {
    setJobStatusOpen(false);
    setBusy(true);
    try {
      await jobsApi.updateStatus(id, status);
      reload();
    } catch (e) {
      Alert.alert("Couldn’t update status", apiMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const setVisitStatus = async (visit: JobVisit, status: JobVisitStatus) => {
    setVisitPicker(null);
    setBusy(true);
    try {
      await jobsApi.updateVisit(visit.job_id, visit.id, { status });
      reload();
    } catch (e) {
      Alert.alert("Couldn’t update visit", apiMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const openMaps = (address: string) => {
    void Linking.openURL(mapsUrl(address)).catch(() =>
      Alert.alert("Couldn’t open maps")
    );
  };

  return (
    <View style={styles.screen}>
      <ContentState state={state}>
        {({ job, visits, contactName }) => {
          const tint = statusTint(job.status);
          return (
            <ScrollView
              contentContainerStyle={styles.body}
              refreshControl={makeRefreshControl(state)}
            >
              <Stack.Screen options={{ title: job.title || "Job" }} />

              {/* Header card */}
              <View style={styles.card}>
                <View style={styles.headerTop}>
                  <Text style={styles.title}>{job.title}</Text>
                  <TouchableOpacity
                    style={[styles.pill, { backgroundColor: tint.bg }]}
                    onPress={() => setJobStatusOpen(true)}
                    disabled={busy}
                  >
                    <Text style={[styles.pillText, { color: tint.fg }]}>
                      {humanizeStatus(job.status)}
                    </Text>
                  </TouchableOpacity>
                </View>

                {contactName ? (
                  <TouchableOpacity
                    style={styles.metaRow}
                    onPress={() => router.push(`/contacts/${job.contact_id}`)}
                  >
                    <User color={colors.muted} size={14} />
                    <Text style={[styles.metaText, styles.link]}>{contactName}</Text>
                  </TouchableOpacity>
                ) : (
                  <TouchableOpacity
                    style={styles.metaRow}
                    onPress={() => router.push(`/contacts/${job.contact_id}`)}
                  >
                    <User color={colors.muted} size={14} />
                    <Text style={[styles.metaText, styles.link]}>View contact</Text>
                  </TouchableOpacity>
                )}

                {job.address ? (
                  <TouchableOpacity
                    style={styles.metaRow}
                    onPress={() => openMaps(job.address!)}
                  >
                    <MapPin color={colors.muted} size={14} />
                    <Text style={[styles.metaText, styles.link]} numberOfLines={2}>
                      {job.address}
                    </Text>
                    <ExternalLink color={colors.primary} size={13} />
                  </TouchableOpacity>
                ) : null}

                {job.recurrence?.freq ? (
                  <View style={styles.metaRow}>
                    <CalendarRange color={colors.muted} size={14} />
                    <Text style={styles.metaText}>
                      {job.recurrence.freq}
                      {job.recurrence.count ? ` · ${job.recurrence.count}×` : ""}
                    </Text>
                  </View>
                ) : null}

                {job.quote_id ? (
                  <View style={styles.metaRow}>
                    <FileText color={colors.muted} size={14} />
                    <Text style={styles.metaText}>From quote</Text>
                  </View>
                ) : null}
              </View>

              {/* Notes */}
              {job.notes ? (
                <View style={styles.card}>
                  <Text style={styles.sectionLabel}>Notes</Text>
                  <Text style={styles.notes}>{job.notes}</Text>
                </View>
              ) : null}

              {/* Status quick action */}
              <TouchableOpacity
                style={styles.statusBtn}
                onPress={() => setJobStatusOpen(true)}
                disabled={busy}
              >
                <CheckCircle2 color={colors.primary} size={16} />
                <Text style={styles.statusBtnText}>Change job status</Text>
              </TouchableOpacity>

              {/* Visits */}
              <Text style={styles.visitsHeader}>
                Visits {visits.length > 0 ? `(${visits.length})` : ""}
              </Text>
              {visits.length === 0 ? (
                <View style={styles.card}>
                  <Text style={styles.empty}>
                    No visits scheduled. Schedule visits on the web app to put this
                    job on the dispatch board.
                  </Text>
                </View>
              ) : (
                visits.map((v) => {
                  const vt = statusTint(v.status);
                  return (
                    <TouchableOpacity
                      key={v.id}
                      style={styles.visitRow}
                      onPress={() => setVisitPicker(v)}
                      disabled={busy}
                    >
                      <View style={{ flex: 1 }}>
                        <Text style={styles.visitWhen}>
                          {fmtDay(v.start)} · {fmtTime(v.start)} - {fmtTime(v.end)}
                        </Text>
                        <Text style={styles.visitSub}>
                          {v.assigned_member_user_id
                            ? `Member ${v.assigned_member_user_id.slice(0, 8)}`
                            : "Unassigned"}
                        </Text>
                        {v.notes ? (
                          <Text style={styles.visitNote} numberOfLines={2}>
                            {v.notes}
                          </Text>
                        ) : null}
                      </View>
                      <View style={[styles.pill, { backgroundColor: vt.bg }]}>
                        <Text style={[styles.pillText, { color: vt.fg }]}>
                          {humanizeStatus(v.status)}
                        </Text>
                      </View>
                    </TouchableOpacity>
                  );
                })
              )}
            </ScrollView>
          );
        }}
      </ContentState>

      {/* Job status picker */}
      <StatusSheet
        visible={jobStatusOpen}
        title="Job status"
        options={JOB_STATUSES}
        onPick={(s) => setJobStatus(s as JobStatus)}
        onClose={() => setJobStatusOpen(false)}
      />

      {/* Visit status picker */}
      <StatusSheet
        visible={!!visitPicker}
        title="Visit status"
        subtitle={
          visitPicker ? `${fmtDay(visitPicker.start)} ${fmtTime(visitPicker.start)}` : ""
        }
        options={JOB_VISIT_STATUSES}
        onPick={(s) =>
          visitPicker && setVisitStatus(visitPicker, s as JobVisitStatus)
        }
        onClose={() => setVisitPicker(null)}
      />
    </View>
  );
}

/** A bottom-sheet status picker (job or visit). */
function StatusSheet({
  visible,
  title,
  subtitle,
  options,
  onPick,
  onClose,
}: {
  visible: boolean;
  title: string;
  subtitle?: string;
  options: readonly string[];
  onPick: (status: string) => void;
  onClose: () => void;
}) {
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <TouchableOpacity style={styles.backdrop} activeOpacity={1} onPress={onClose}>
        <View style={styles.sheet}>
          <Text style={styles.sheetTitle}>{title}</Text>
          {subtitle ? <Text style={styles.sheetSub}>{subtitle}</Text> : null}
          {options.map((s) => {
            const tint = statusTint(s);
            return (
              <TouchableOpacity
                key={s}
                style={styles.sheetRow}
                onPress={() => onPick(s)}
              >
                <View style={[styles.dot, { backgroundColor: tint.fg }]} />
                <Text style={styles.sheetRowText}>{humanizeStatus(s)}</Text>
              </TouchableOpacity>
            );
          })}
        </View>
      </TouchableOpacity>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  body: { padding: 14, gap: 12 },
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
    gap: 4,
  },
  headerTop: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: 8,
    marginBottom: 4,
  },
  title: { flex: 1, fontSize: 18, fontWeight: "800", color: colors.foreground },
  metaRow: { flexDirection: "row", alignItems: "center", gap: 7, paddingVertical: 5 },
  metaText: { flex: 1, fontSize: 14, color: colors.muted },
  link: { color: colors.primary, fontWeight: "600" },
  sectionLabel: {
    fontSize: 12,
    fontWeight: "700",
    color: colors.muted,
    marginBottom: 4,
  },
  notes: { fontSize: 14, color: colors.foreground, lineHeight: 20 },
  pill: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 10 },
  pillText: { fontSize: 12, fontWeight: "700" },
  statusBtn: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    backgroundColor: colors.mutedBg,
    borderRadius: 10,
    paddingVertical: 12,
  },
  statusBtnText: { fontSize: 14, fontWeight: "700", color: colors.primary },
  visitsHeader: {
    fontSize: 14,
    fontWeight: "800",
    color: colors.foreground,
    marginTop: 4,
  },
  visitRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 13,
  },
  visitWhen: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  visitSub: { fontSize: 12, color: colors.muted, marginTop: 2 },
  visitNote: { fontSize: 12, color: colors.muted, marginTop: 4, fontStyle: "italic" },
  empty: { fontSize: 13, color: colors.muted, lineHeight: 19 },
  // sheet
  backdrop: { flex: 1, backgroundColor: "rgba(0,0,0,0.4)", justifyContent: "flex-end" },
  sheet: {
    backgroundColor: colors.card,
    borderTopLeftRadius: 16,
    borderTopRightRadius: 16,
    padding: 16,
    paddingBottom: 32,
  },
  sheetTitle: { fontSize: 15, fontWeight: "700", color: colors.foreground },
  sheetSub: { fontSize: 13, color: colors.muted, marginTop: 2, marginBottom: 4 },
  sheetRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingVertical: 14,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  dot: { width: 8, height: 8, borderRadius: 4 },
  sheetRowText: { fontSize: 15, color: colors.foreground },
});
