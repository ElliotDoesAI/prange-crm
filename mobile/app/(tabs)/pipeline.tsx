import React, { useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  Modal,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { ChevronRight, Pencil } from "lucide-react-native";
import { useRouter } from "expo-router";

import { apiFetch, apiMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { Avatar } from "@/components/Avatar";
import { colors, formatCurrency } from "@/lib/theme";
import type { Board, Opportunity, PipelineSummary } from "@/lib/types";

/**
 * Pipeline (M2) - redesigned for phone: wrapped stage chips (no vertically-stretching
 * horizontal ScrollView - the old bug), a per-pipeline summary strip (deal count + Σ
 * value), clean deal cards (avatar + name + value pill), and a stage-move bottom sheet
 * (tap-to-move, not drag - phone-idiomatic).
 */
export default function PipelineScreen() {
  const router = useRouter();
  const { orgEpoch } = useAuth();
  const [pipelineId, setPipelineId] = useState<string | null>(null);
  const [activeStage, setActiveStage] = useState<string | null>(null);
  const [moving, setMoving] = useState<Opportunity | null>(null);
  const [editing, setEditing] = useState<Opportunity | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const pipelinesState = usePageData<PipelineSummary[]>({
    deps: [orgEpoch],
    fetcher: (signal) => apiFetch<PipelineSummary[]>("/api/v1/pipelines", { signal }),
  });
  const pipelines =
    pipelinesState.status === "success" ? pipelinesState.data : [];

  useEffect(() => {
    if (!pipelineId && pipelines.length > 0) {
      const def = pipelines.find((p) => p.is_default) ?? pipelines[0];
      setPipelineId(def.id);
    }
  }, [pipelines, pipelineId]);

  const boardState = usePageData<Board>({
    deps: [orgEpoch, pipelineId, reloadKey],
    isEmpty: (d) => d.stages.length === 0,
    fetcher: (signal) => {
      if (!pipelineId) return new Promise<Board>(() => {});
      return apiFetch<Board>(`/api/v1/pipelines/${pipelineId}/board`, { signal });
    },
  });

  const board = boardState.status === "success" ? boardState.data : null;

  // Default the active stage to the first stage that HAS deals (so the screen doesn't
  // open on an empty column when later stages are populated), else stage 0.
  useEffect(() => {
    if (!board) return;
    if (board.stages.some((s) => s.id === activeStage)) return;
    const firstWithDeals = board.stages.find((s) => s.opportunities.length > 0);
    setActiveStage((firstWithDeals ?? board.stages[0])?.id ?? null);
  }, [board, activeStage]);

  const currentStage = useMemo(
    () => board?.stages.find((s) => s.id === activeStage) ?? null,
    [board, activeStage]
  );

  // Pipeline-wide totals for the summary strip.
  const totals = useMemo(() => {
    if (!board) return { count: 0, value: 0 };
    let count = 0;
    let value = 0;
    for (const s of board.stages) {
      for (const o of s.opportunities) {
        count += 1;
        value += o.value ?? 0;
      }
    }
    return { count, value };
  }, [board]);

  const stageValue = useMemo(
    () =>
      (currentStage?.opportunities ?? []).reduce((n, o) => n + (o.value ?? 0), 0),
    [currentStage]
  );

  const moveTo = async (opp: Opportunity, stageId: string) => {
    setMoving(null);
    try {
      await apiFetch(`/api/v1/opportunities/${opp.id}`, {
        method: "PATCH",
        body: JSON.stringify({ stage_id: stageId }),
      });
      setReloadKey((k) => k + 1);
    } catch {
      /* keep board; a reload will resync */
    }
  };

  return (
    <View style={styles.screen}>
      <ScreenHeader title="Opportunities" subtitle={board?.pipeline.name} />

      {/* Pipeline switcher (wrapped chips, only if >1) */}
      {pipelines.length > 1 ? (
        <View style={styles.chipWrap}>
          {pipelines.map((p) => (
            <Chip
              key={p.id}
              label={p.name}
              active={p.id === pipelineId}
              onPress={() => {
                if (p.id === pipelineId) return;
                setPipelineId(p.id);
                setActiveStage(null);
              }}
            />
          ))}
        </View>
      ) : null}

      <ContentState state={boardState} empty={{ title: "No deals in this pipeline yet" }}>
        {(b) => (
          <View style={{ flex: 1 }}>
            {/* Summary strip */}
            <View style={styles.summary}>
              <Summary label="Deals" value={String(totals.count)} />
              <View style={styles.summaryDivider} />
              <Summary
                label="Pipeline value"
                value={formatCurrency(totals.value) ?? "$0"}
                accent
              />
            </View>

            {/* Stage selector - wrapped chips with counts */}
            <View style={styles.chipWrap}>
              {b.stages.map((s) => (
                <Chip
                  key={s.id}
                  label={s.name}
                  count={s.opportunities.length}
                  active={s.id === activeStage}
                  onPress={() => setActiveStage(s.id)}
                />
              ))}
            </View>

            {/* Selected stage header */}
            {currentStage ? (
              <View style={styles.stageHeader}>
                <Text style={styles.stageName}>{currentStage.name}</Text>
                <Text style={styles.stageMeta}>
                  {currentStage.opportunities.length} deal
                  {currentStage.opportunities.length === 1 ? "" : "s"}
                  {stageValue > 0 ? ` · ${formatCurrency(stageValue)}` : ""}
                </Text>
              </View>
            ) : null}

            <FlatList
              data={currentStage?.opportunities ?? []}
              keyExtractor={(o) => o.id}
              refreshControl={makeRefreshControl(boardState)}
              contentContainerStyle={styles.list}
              ListEmptyComponent={
                <Text style={styles.empty}>No deals in this stage</Text>
              }
              renderItem={({ item }) => (
                <View style={styles.card}>
                  <Avatar
                    name={item.contact?.full_name}
                    fallback={item.contact?.phone || item.title}
                    size={40}
                  />
                  <TouchableOpacity
                    style={styles.cardBody}
                    onPress={() => {
                      if (item.contact) router.push(`/contacts/${item.contact.id}`);
                    }}
                  >
                    <Text style={styles.dealTitle} numberOfLines={1}>
                      {item.contact?.full_name || item.title}
                    </Text>
                    {item.contact?.company || item.title ? (
                      <Text style={styles.dealSub} numberOfLines={1}>
                        {[item.contact?.company, item.title]
                          .filter(Boolean)
                          .join(" · ")}
                      </Text>
                    ) : null}
                  </TouchableOpacity>
                  <View style={styles.cardRight}>
                    <TouchableOpacity
                      style={styles.valuePill}
                      onPress={() => setEditing(item)}
                    >
                      <Text style={styles.valueText}>
                        {item.value != null ? formatCurrency(item.value) : "Set $"}
                      </Text>
                      <Pencil color={colors.success} size={11} />
                    </TouchableOpacity>
                    <TouchableOpacity
                      style={styles.moveBtn}
                      onPress={() => setMoving(item)}
                    >
                      <Text style={styles.moveText}>Move</Text>
                      <ChevronRight color={colors.primary} size={14} />
                    </TouchableOpacity>
                  </View>
                </View>
              )}
            />
          </View>
        )}
      </ContentState>

      {/* Stage-move picker */}
      <Modal
        visible={!!moving}
        transparent
        animationType="fade"
        onRequestClose={() => setMoving(null)}
      >
        <TouchableOpacity
          style={styles.backdrop}
          activeOpacity={1}
          onPress={() => setMoving(null)}
        >
          <View style={styles.sheet}>
            <Text style={styles.sheetTitle}>Move to stage</Text>
            {moving ? (
              <Text style={styles.sheetSub} numberOfLines={1}>
                {moving.contact?.full_name || moving.title}
              </Text>
            ) : null}
            {board?.stages.map((s) => (
              <TouchableOpacity
                key={s.id}
                style={styles.sheetRow}
                onPress={() => moving && moveTo(moving, s.id)}
              >
                <Text
                  style={[
                    styles.sheetRowText,
                    s.id === activeStage && styles.sheetRowActive,
                  ]}
                >
                  {s.name}
                </Text>
                <Text style={styles.sheetRowCount}>{s.opportunities.length}</Text>
              </TouchableOpacity>
            ))}
          </View>
        </TouchableOpacity>
      </Modal>

      {/* Edit deal value/title */}
      <EditOpportunityModal
        opportunity={editing}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          setReloadKey((k) => k + 1);
        }}
      />
    </View>
  );
}

/** Edit an opportunity's title + value (PATCH /opportunities/{id}). */
function EditOpportunityModal({
  opportunity,
  onClose,
  onSaved,
}: {
  opportunity: Opportunity | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [title, setTitle] = useState("");
  const [value, setValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (opportunity) {
      setTitle(opportunity.title ?? "");
      setValue(opportunity.value != null ? String(opportunity.value) : "");
      setError(null);
    }
  }, [opportunity]);

  const save = async () => {
    if (!opportunity) return;
    const numericValue = value.trim()
      ? Number(value.replace(/[^0-9.]/g, ""))
      : null;
    setSaving(true);
    setError(null);
    try {
      await apiFetch(`/api/v1/opportunities/${opportunity.id}`, {
        method: "PATCH",
        body: JSON.stringify({ title: title.trim() || "Opportunity", value: numericValue }),
      });
      onSaved();
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      visible={!!opportunity}
      transparent
      animationType="slide"
      onRequestClose={onClose}
    >
      <View style={styles.editBackdrop}>
        <View style={styles.editSheet}>
          <Text style={styles.sheetTitle}>Edit deal</Text>
          <Text style={styles.editLabel}>Title</Text>
          <TextInput
            style={styles.editInput}
            value={title}
            onChangeText={setTitle}
            placeholder="Deal title"
            placeholderTextColor={colors.muted}
          />
          <Text style={styles.editLabel}>Value ($)</Text>
          <TextInput
            style={styles.editInput}
            value={value}
            onChangeText={setValue}
            placeholder="0"
            placeholderTextColor={colors.muted}
            keyboardType="decimal-pad"
          />
          {error ? <Text style={styles.editError}>{error}</Text> : null}
          <View style={styles.editButtons}>
            <TouchableOpacity style={styles.editCancel} onPress={onClose}>
              <Text style={styles.editCancelText}>Cancel</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={[styles.editSave, saving && { opacity: 0.5 }]}
              onPress={save}
              disabled={saving}
            >
              {saving ? (
                <ActivityIndicator color={colors.primaryFg} size="small" />
              ) : (
                <Text style={styles.editSaveText}>Save</Text>
              )}
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

function Chip({
  label,
  count,
  active,
  onPress,
}: {
  label: string;
  count?: number;
  active: boolean;
  onPress: () => void;
}) {
  return (
    <TouchableOpacity
      style={[styles.chip, active && styles.chipActive]}
      onPress={onPress}
    >
      <Text style={[styles.chipText, active && styles.chipTextActive]}>
        {label}
      </Text>
      {count != null ? (
        <View style={[styles.chipCount, active && styles.chipCountActive]}>
          <Text style={[styles.chipCountText, active && styles.chipCountTextActive]}>
            {count}
          </Text>
        </View>
      ) : null}
    </TouchableOpacity>
  );
}

function Summary({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent?: boolean;
}) {
  return (
    <View style={styles.summaryCell}>
      <Text style={[styles.summaryValue, accent && { color: colors.success }]}>
        {value}
      </Text>
      <Text style={styles.summaryLabel}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  chipWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    paddingHorizontal: 12,
    paddingTop: 10,
    paddingBottom: 2,
  },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: 16,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
  },
  chipActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipText: { fontSize: 13, fontWeight: "600", color: colors.muted },
  chipTextActive: { color: colors.primaryFg },
  chipCount: {
    minWidth: 18,
    paddingHorizontal: 5,
    height: 18,
    borderRadius: 9,
    backgroundColor: colors.mutedBg,
    alignItems: "center",
    justifyContent: "center",
  },
  chipCountActive: { backgroundColor: "rgba(255,255,255,0.25)" },
  chipCountText: { fontSize: 11, fontWeight: "700", color: colors.muted },
  chipCountTextActive: { color: colors.primaryFg },
  summary: {
    flexDirection: "row",
    alignItems: "center",
    marginHorizontal: 12,
    marginTop: 10,
    padding: 14,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.card,
  },
  summaryCell: { flex: 1 },
  summaryDivider: {
    width: StyleSheet.hairlineWidth,
    alignSelf: "stretch",
    backgroundColor: colors.border,
    marginHorizontal: 12,
  },
  summaryValue: { fontSize: 20, fontWeight: "800", color: colors.foreground },
  summaryLabel: { fontSize: 12, color: colors.muted, marginTop: 2 },
  stageHeader: {
    flexDirection: "row",
    alignItems: "baseline",
    justifyContent: "space-between",
    paddingHorizontal: 16,
    paddingTop: 12,
    paddingBottom: 4,
  },
  stageName: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  stageMeta: { fontSize: 12, color: colors.muted },
  list: { paddingHorizontal: 12, paddingBottom: 16, gap: 10, flexGrow: 1 },
  card: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 12,
    gap: 12,
  },
  cardBody: { flex: 1 },
  dealTitle: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  dealSub: { fontSize: 12, color: colors.muted, marginTop: 2 },
  cardRight: { alignItems: "flex-end", gap: 8 },
  valuePill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 8,
    backgroundColor: "#ECFDF5",
  },
  valueText: { fontSize: 12, fontWeight: "700", color: colors.success },
  moveBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
    paddingHorizontal: 8,
    paddingVertical: 6,
    borderRadius: 8,
    backgroundColor: colors.mutedBg,
  },
  moveText: { fontSize: 12, fontWeight: "600", color: colors.primary },
  empty: { textAlign: "center", color: colors.muted, padding: 32 },
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.4)",
    justifyContent: "flex-end",
  },
  sheet: {
    backgroundColor: colors.card,
    borderTopLeftRadius: 16,
    borderTopRightRadius: 16,
    padding: 16,
    paddingBottom: 32,
  },
  sheetTitle: {
    fontSize: 15,
    fontWeight: "700",
    color: colors.foreground,
  },
  sheetSub: { fontSize: 13, color: colors.muted, marginTop: 2, marginBottom: 6 },
  sheetRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingVertical: 13,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  sheetRowText: { fontSize: 15, color: colors.foreground },
  sheetRowActive: { color: colors.primary, fontWeight: "700" },
  sheetRowCount: { fontSize: 13, color: colors.muted },
  // edit deal modal
  editBackdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.4)",
    justifyContent: "center",
    padding: 24,
  },
  editSheet: {
    backgroundColor: colors.card,
    borderRadius: 16,
    padding: 18,
    gap: 8,
  },
  editLabel: { fontSize: 12, fontWeight: "600", color: colors.muted, marginTop: 4 },
  editInput: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 11,
    fontSize: 15,
    color: colors.foreground,
  },
  editError: { color: colors.danger, fontSize: 12, marginTop: 4 },
  editButtons: { flexDirection: "row", gap: 10, marginTop: 12 },
  editCancel: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
  },
  editCancelText: { fontSize: 14, fontWeight: "700", color: colors.foreground },
  editSave: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 10,
    backgroundColor: colors.primary,
    alignItems: "center",
  },
  editSaveText: { fontSize: 14, fontWeight: "700", color: colors.primaryFg },
});
