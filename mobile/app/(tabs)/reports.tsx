import React, { useState } from "react";
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { colors, formatCurrency } from "@/lib/theme";
import type { DashboardReport } from "@/lib/types";

const RANGES = [7, 30, 90] as const;

export default function ReportsScreen() {
  const { orgEpoch } = useAuth();
  const [days, setDays] = useState<(typeof RANGES)[number]>(30);

  const state = usePageData<DashboardReport>({
    deps: [orgEpoch, days],
    isEmpty: () => false,
    fetcher: (signal) =>
      apiFetch<DashboardReport>(`/api/v1/reports/dashboard?days=${days}`, {
        signal,
      }),
  });

  return (
    <View style={styles.screen}>
      <ScreenHeader title="Reports" />
      <View style={styles.rangeRow}>
        {RANGES.map((r) => (
          <TouchableOpacity
            key={r}
            style={[styles.rangeBtn, days === r && styles.rangeBtnActive]}
            onPress={() => setDays(r)}
          >
            <Text style={[styles.rangeText, days === r && styles.rangeTextActive]}>
              {r}d
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      <ContentState state={state}>
        {(data) => {
          const maxStage = Math.max(
            1,
            ...data.stage_distribution.map((s) => s.count)
          );
          const topKinds = [...(data.activity_volume ?? [])]
            .sort((a, b) => b.count - a.count)
            .slice(0, 6);
          return (
            <ScrollView
              contentContainerStyle={styles.body}
              refreshControl={makeRefreshControl(state)}
            >
              {/* KPI cards */}
              <View style={styles.kpiGrid}>
                <Kpi
                  label="Pipeline value"
                  value={formatCurrency(data.totals.open_value) ?? "$0"}
                  accent={colors.success}
                />
                <Kpi
                  label="Open opps"
                  value={String(data.totals.opportunities)}
                  accent={colors.primary}
                />
                <Kpi
                  label="Conversion"
                  value={`${Math.round((Number(data.conversion) || 0) * 100)}%`}
                  accent={colors.primary}
                />
                <Kpi
                  label={`New contacts (${data.days}d)`}
                  value={String(data.totals.new_contacts)}
                  accent={colors.success}
                />
              </View>

              {/* Stage distribution */}
              <Text style={styles.sectionTitle}>Pipeline by stage</Text>
              <View style={styles.card}>
                {data.stage_distribution.length === 0 ? (
                  <Text style={styles.empty}>No opportunities yet</Text>
                ) : (
                  data.stage_distribution.map((s) => (
                    <View key={s.stage_id} style={styles.stageRow}>
                      <View style={styles.stageTop}>
                        <Text style={styles.stageName} numberOfLines={1}>
                          {s.stage}
                        </Text>
                        <Text style={styles.stageCount}>
                          {s.count}
                          {s.value ? ` · ${formatCurrency(s.value)}` : ""}
                        </Text>
                      </View>
                      <View style={styles.barTrack}>
                        <View
                          style={[
                            styles.barFill,
                            { width: `${(s.count / maxStage) * 100}%` },
                          ]}
                        />
                      </View>
                    </View>
                  ))
                )}
              </View>

              {/* Activity volume */}
              {topKinds.length > 0 ? (
                <>
                  <Text style={styles.sectionTitle}>
                    Activity volume ({data.days}d)
                  </Text>
                  <View style={styles.card}>
                    {topKinds.map((k) => (
                      <View key={k.kind} style={styles.volRow}>
                        <Text style={styles.volKind}>
                          {k.kind.replace(/_/g, " ")}
                        </Text>
                        <Text style={styles.volCount}>{k.count}</Text>
                      </View>
                    ))}
                  </View>
                </>
              ) : null}
            </ScrollView>
          );
        }}
      </ContentState>
    </View>
  );
}

function Kpi({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent: string;
}) {
  return (
    <View style={styles.kpi}>
      <View style={[styles.kpiAccent, { backgroundColor: accent }]} />
      <Text style={styles.kpiValue} numberOfLines={1}>
        {value}
      </Text>
      <Text style={styles.kpiLabel}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  rangeRow: {
    flexDirection: "row",
    gap: 8,
    paddingHorizontal: 16,
    paddingVertical: 10,
    backgroundColor: colors.card,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  rangeBtn: {
    paddingHorizontal: 14,
    paddingVertical: 6,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.card,
  },
  rangeBtnActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  rangeText: { fontSize: 13, fontWeight: "600", color: colors.muted },
  rangeTextActive: { color: colors.primaryFg },
  body: { padding: 16, gap: 4, paddingBottom: 40 },
  kpiGrid: { flexDirection: "row", flexWrap: "wrap", gap: 12 },
  kpi: {
    width: "47%",
    flexGrow: 1,
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
    overflow: "hidden",
  },
  kpiAccent: { position: "absolute", left: 0, top: 0, bottom: 0, width: 3 },
  kpiValue: { fontSize: 22, fontWeight: "800", color: colors.foreground },
  kpiLabel: { fontSize: 12, color: colors.muted, marginTop: 2 },
  sectionTitle: {
    fontSize: 13,
    fontWeight: "700",
    color: colors.foreground,
    marginTop: 16,
    marginBottom: 8,
  },
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    overflow: "hidden",
  },
  empty: { fontSize: 13, color: colors.muted, padding: 14 },
  stageRow: {
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
    gap: 6,
  },
  stageTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  stageName: { fontSize: 14, fontWeight: "600", color: colors.foreground, flex: 1 },
  stageCount: { fontSize: 12, color: colors.muted },
  barTrack: {
    height: 6,
    borderRadius: 3,
    backgroundColor: colors.mutedBg,
    overflow: "hidden",
  },
  barFill: { height: 6, borderRadius: 3, backgroundColor: colors.primary },
  volRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  volKind: { fontSize: 14, color: colors.foreground, textTransform: "capitalize" },
  volCount: { fontSize: 14, fontWeight: "700", color: colors.foreground },
});
