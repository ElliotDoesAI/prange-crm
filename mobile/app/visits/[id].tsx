import React, { useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Image,
  Linking,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import * as ImagePicker from "expo-image-picker";
import {
  Camera,
  CheckCircle2,
  Circle,
  Clock,
  ImagePlus,
  MapPin,
  Plus,
  User,
} from "lucide-react-native";

import { apiMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { colors } from "@/lib/theme";
import { fmtDay, fmtTime, humanizeStatus, jobsApi, mapsUrl, statusTint } from "@/lib/jobs";
import {
  JOB_VISIT_STATUSES,
  type ChecklistItem,
  type JobVisit,
  type JobVisitStatus,
  type VisitPhoto,
} from "@/lib/types";

type Slot = "before" | "after" | "other";

/**
 * Visit detail - the crew's photo-first field-execution screen (WS4). Big-tap,
 * one-handed, outdoor-on-a-phone UX:
 *   - Status flip: Scheduled → In progress → Done (PATCH; 'done' stamps completion
 *     server-side).
 *   - Before/after PHOTOS: capture (camera/library) → uploaded + EXIF auto-oriented
 *     server-side → thumbnail grid.
 *   - On-site CHECKLIST: tap to tick (optimistic) → PATCH the full list.
 * Reached from My Day or a job's visit row; needs the visit id + its `job` id.
 */
export default function VisitDetailScreen() {
  const params = useLocalSearchParams<{
    id: string | string[];
    job?: string | string[];
    title?: string | string[];
    address?: string | string[];
    contact?: string | string[];
  }>();
  const one = (v: string | string[] | undefined) =>
    Array.isArray(v) ? v[0] : v;
  const visitId = one(params.id) ?? "";
  const jobId = one(params.job) ?? "";
  const headerTitle = one(params.title) ?? "Visit";
  const address = one(params.address) ?? null;
  const contactName = one(params.contact) ?? null;

  const router = useRouter();
  const { orgEpoch } = useAuth();
  const [reloadKey, setReloadKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState<Slot | null>(null);

  // Local mirrors so the UI reflects edits instantly (usePageData has no mutate
  // handle); reconciled whenever a fresh fetch lands.
  const [status, setStatus] = useState<JobVisitStatus | null>(null);
  const [completedAt, setCompletedAt] = useState<string | null>(null);
  const [photos, setPhotos] = useState<VisitPhoto[]>([]);
  const [checklist, setChecklist] = useState<ChecklistItem[]>([]);
  const [newItem, setNewItem] = useState("");

  const state = usePageData<JobVisit>({
    deps: [orgEpoch, visitId, jobId, reloadKey],
    isEmpty: () => false,
    fetcher: async (signal) => {
      const v = await jobsApi.getVisit(jobId, visitId, signal);
      setStatus(v.status);
      setCompletedAt(v.completed_at);
      setPhotos(v.photos ?? []);
      setChecklist(v.checklist ?? []);
      return v;
    },
  });

  const reload = () => setReloadKey((k) => k + 1);

  // ----- status flip -----
  const flipStatus = async (next: JobVisitStatus) => {
    if (next === status) return;
    const prev = status;
    setStatus(next); // optimistic
    setBusy(true);
    try {
      const v = await jobsApi.updateVisit(jobId, visitId, { status: next });
      setStatus(v.status);
      setCompletedAt(v.completed_at);
    } catch (e) {
      setStatus(prev);
      Alert.alert("Couldn’t update status", apiMessage(e));
    } finally {
      setBusy(false);
    }
  };

  // ----- photo capture + upload -----
  const addPhoto = (slot: Slot) => {
    if (Platform.OS === "web") {
      void capture(slot, "library");
      return;
    }
    Alert.alert("Add photo", undefined, [
      { text: "Take photo", onPress: () => void capture(slot, "camera") },
      { text: "Choose from library", onPress: () => void capture(slot, "library") },
      { text: "Cancel", style: "cancel" },
    ]);
  };

  const capture = async (slot: Slot, source: "camera" | "library") => {
    try {
      const perm =
        source === "camera"
          ? await ImagePicker.requestCameraPermissionsAsync()
          : await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!perm.granted) {
        Alert.alert(
          "Permission needed",
          source === "camera"
            ? "Allow camera access to take job photos."
            : "Allow photo access to attach job photos."
        );
        return;
      }
      const res =
        source === "camera"
          ? await ImagePicker.launchCameraAsync({ quality: 0.7 })
          : await ImagePicker.launchImageLibraryAsync({
              mediaTypes: ImagePicker.MediaTypeOptions.Images,
              quality: 0.7,
            });
      if (res.canceled || !res.assets?.length) return;
      const a = res.assets[0];
      setUploading(slot);
      const updated = await jobsApi.uploadVisitPhoto(
        jobId,
        visitId,
        {
          uri: a.uri,
          name: a.fileName || `visit-${Date.now()}.jpg`,
          mimeType: a.mimeType || "image/jpeg",
        },
        { slot }
      );
      setPhotos(updated.photos ?? []);
    } catch (e) {
      Alert.alert("Couldn’t add photo", apiMessage(e));
    } finally {
      setUploading(null);
    }
  };

  // ----- checklist -----
  const persistChecklist = async (next: ChecklistItem[]) => {
    const prev = checklist;
    setChecklist(next); // optimistic
    try {
      const v = await jobsApi.updateVisit(jobId, visitId, { checklist: next });
      setChecklist(v.checklist ?? next);
    } catch (e) {
      setChecklist(prev);
      Alert.alert("Couldn’t save checklist", apiMessage(e));
    }
  };

  const toggleItem = (idx: number) =>
    persistChecklist(
      checklist.map((it, i) => (i === idx ? { ...it, done: !it.done } : it))
    );

  const addItem = () => {
    const label = newItem.trim();
    if (!label) return;
    setNewItem("");
    void persistChecklist([...checklist, { label, done: false }]);
  };

  const before = photos.filter((p) => p.slot === "before");
  const after = photos.filter((p) => p.slot === "after");
  const other = photos.filter((p) => p.slot !== "before" && p.slot !== "after");

  return (
    <View style={styles.screen}>
      <Stack.Screen options={{ title: headerTitle }} />
      <ContentState state={state}>
        {(visit) => {
          const cur = status ?? visit.status;
          return (
            <ScrollView
              contentContainerStyle={styles.body}
              refreshControl={makeRefreshControl(state)}
            >
              {/* Header */}
              <View style={styles.card}>
                <Text style={styles.title}>{headerTitle}</Text>
                <View style={styles.metaRow}>
                  <Clock color={colors.muted} size={14} />
                  <Text style={styles.metaText}>
                    {fmtDay(visit.start)} · {fmtTime(visit.start)} - {fmtTime(visit.end)}
                  </Text>
                </View>
                {contactName ? (
                  <View style={styles.metaRow}>
                    <User color={colors.muted} size={14} />
                    <Text style={styles.metaText}>{contactName}</Text>
                  </View>
                ) : null}
                {address ? (
                  <TouchableOpacity
                    style={styles.metaRow}
                    onPress={() => void Linking.openURL(mapsUrl(address))}
                  >
                    <MapPin color={colors.primary} size={14} />
                    <Text style={[styles.metaText, styles.link]} numberOfLines={2}>
                      {address}
                    </Text>
                  </TouchableOpacity>
                ) : null}
                {cur === "done" && (completedAt ?? visit.completed_at) ? (
                  <View style={styles.doneBanner}>
                    <CheckCircle2 color={colors.success} size={15} />
                    <Text style={styles.doneText}>
                      Completed {fmtTime((completedAt ?? visit.completed_at)!)}
                    </Text>
                  </View>
                ) : null}
              </View>

              {/* Status flip */}
              <Text style={styles.sectionLabel}>Status</Text>
              <View style={styles.statusRow}>
                {JOB_VISIT_STATUSES.map((s) => {
                  const active = cur === s;
                  const tint = statusTint(s);
                  return (
                    <TouchableOpacity
                      key={s}
                      style={[
                        styles.statusBtn,
                        active && { backgroundColor: tint.bg, borderColor: tint.fg },
                      ]}
                      onPress={() => flipStatus(s)}
                      disabled={busy}
                    >
                      <Text
                        style={[
                          styles.statusBtnText,
                          active && { color: tint.fg, fontWeight: "800" },
                        ]}
                      >
                        {humanizeStatus(s)}
                      </Text>
                    </TouchableOpacity>
                  );
                })}
              </View>

              {/* Photos */}
              <Text style={styles.sectionLabel}>Photos</Text>
              <PhotoSlot
                label="Before"
                slot="before"
                photos={before}
                uploading={uploading === "before"}
                onAdd={() => addPhoto("before")}
              />
              <PhotoSlot
                label="After"
                slot="after"
                photos={after}
                uploading={uploading === "after"}
                onAdd={() => addPhoto("after")}
              />
              {other.length > 0 ? (
                <PhotoSlot
                  label="Other"
                  slot="other"
                  photos={other}
                  uploading={uploading === "other"}
                  onAdd={() => addPhoto("other")}
                />
              ) : null}

              {/* Checklist */}
              <Text style={styles.sectionLabel}>Checklist</Text>
              <View style={styles.card}>
                {checklist.length === 0 ? (
                  <Text style={styles.empty}>
                    No checklist items yet. Add what the crew should confirm on site.
                  </Text>
                ) : (
                  checklist.map((it, idx) => (
                    <TouchableOpacity
                      key={`${it.label}-${idx}`}
                      style={styles.checkRow}
                      onPress={() => toggleItem(idx)}
                    >
                      {it.done ? (
                        <CheckCircle2 color={colors.success} size={22} />
                      ) : (
                        <Circle color={colors.muted} size={22} />
                      )}
                      <View style={{ flex: 1 }}>
                        <Text
                          style={[styles.checkLabel, it.done && styles.checkDone]}
                        >
                          {it.label}
                        </Text>
                        {it.note ? (
                          <Text style={styles.checkNote}>{it.note}</Text>
                        ) : null}
                      </View>
                    </TouchableOpacity>
                  ))
                )}
                <View style={styles.addRow}>
                  <TextInput
                    style={styles.addInput}
                    placeholder="Add a checklist item"
                    placeholderTextColor={colors.muted}
                    value={newItem}
                    onChangeText={setNewItem}
                    onSubmitEditing={addItem}
                    returnKeyType="done"
                  />
                  <TouchableOpacity
                    style={styles.addBtn}
                    onPress={addItem}
                    disabled={!newItem.trim()}
                  >
                    <Plus color={colors.primaryFg} size={18} />
                  </TouchableOpacity>
                </View>
              </View>

              <TouchableOpacity
                style={styles.jobLink}
                onPress={() => jobId && router.push(`/jobs/${jobId}`)}
              >
                <Text style={styles.jobLinkText}>View full job</Text>
              </TouchableOpacity>
            </ScrollView>
          );
        }}
      </ContentState>
    </View>
  );
}

function PhotoSlot({
  label,
  slot,
  photos,
  uploading,
  onAdd,
}: {
  label: string;
  slot: Slot;
  photos: VisitPhoto[];
  uploading: boolean;
  onAdd: () => void;
}) {
  return (
    <View style={styles.card}>
      <View style={styles.slotHeader}>
        <Text style={styles.slotLabel}>
          {label} {photos.length > 0 ? `(${photos.length})` : ""}
        </Text>
        <TouchableOpacity style={styles.addPhotoBtn} onPress={onAdd} disabled={uploading}>
          {uploading ? (
            <ActivityIndicator color={colors.primary} size="small" />
          ) : (
            <>
              {slot === "before" || slot === "after" ? (
                <Camera color={colors.primary} size={15} />
              ) : (
                <ImagePlus color={colors.primary} size={15} />
              )}
              <Text style={styles.addPhotoText}>Add</Text>
            </>
          )}
        </TouchableOpacity>
      </View>
      {photos.length === 0 ? (
        <Text style={styles.slotEmpty}>No {label.toLowerCase()} photos yet.</Text>
      ) : (
        <View style={styles.thumbGrid}>
          {photos.map((p, i) => (
            <TouchableOpacity
              key={`${p.url}-${i}`}
              onPress={() => void Linking.openURL(p.url)}
              style={styles.thumbWrap}
            >
              <Image source={{ uri: p.url }} style={styles.thumb} />
            </TouchableOpacity>
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  body: { padding: 14, gap: 10, paddingBottom: 40 },
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
    gap: 6,
  },
  title: { fontSize: 18, fontWeight: "800", color: colors.foreground },
  metaRow: { flexDirection: "row", alignItems: "center", gap: 7, paddingVertical: 3 },
  metaText: { flex: 1, fontSize: 14, color: colors.muted },
  link: { color: colors.primary, fontWeight: "600" },
  doneBanner: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginTop: 6,
    backgroundColor: "#D1FAE5",
    borderRadius: 8,
    paddingVertical: 7,
    paddingHorizontal: 10,
  },
  doneText: { color: "#047857", fontWeight: "700", fontSize: 13 },
  sectionLabel: {
    fontSize: 13,
    fontWeight: "800",
    color: colors.foreground,
    marginTop: 6,
    marginLeft: 2,
  },
  // status
  statusRow: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  statusBtn: {
    flexGrow: 1,
    minWidth: "47%",
    alignItems: "center",
    paddingVertical: 14,
    borderRadius: 12,
    borderWidth: 1.5,
    borderColor: colors.border,
    backgroundColor: colors.card,
  },
  statusBtnText: { fontSize: 14, fontWeight: "700", color: colors.muted },
  // photos
  slotHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  slotLabel: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  addPhotoBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 10,
    backgroundColor: colors.mutedBg,
    minWidth: 64,
    justifyContent: "center",
  },
  addPhotoText: { color: colors.primary, fontWeight: "700", fontSize: 13 },
  slotEmpty: { fontSize: 13, color: colors.muted, marginTop: 4 },
  thumbGrid: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 8 },
  thumbWrap: {
    borderRadius: 10,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: colors.border,
  },
  thumb: { width: 92, height: 92, backgroundColor: colors.mutedBg },
  // checklist
  checkRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingVertical: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  checkLabel: { fontSize: 15, color: colors.foreground },
  checkDone: { textDecorationLine: "line-through", color: colors.muted },
  checkNote: { fontSize: 12, color: colors.muted, marginTop: 2, fontStyle: "italic" },
  addRow: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: 10 },
  addInput: {
    flex: 1,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 14,
    color: colors.foreground,
    backgroundColor: colors.card,
  },
  addBtn: {
    backgroundColor: colors.primary,
    borderRadius: 10,
    width: 44,
    height: 42,
    alignItems: "center",
    justifyContent: "center",
  },
  empty: { fontSize: 13, color: colors.muted, lineHeight: 19 },
  jobLink: { alignItems: "center", paddingVertical: 14, marginTop: 4 },
  jobLinkText: { color: colors.primary, fontWeight: "700", fontSize: 14 },
});
