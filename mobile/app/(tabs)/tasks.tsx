import React, { useState } from "react";
import {
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { Check, CircleCheck, Circle, X } from "lucide-react-native";

import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { colors } from "@/lib/theme";

const PM_STATES = ["backlog", "todo", "in_progress", "done", "cancelled"] as const;
type PmState = (typeof PM_STATES)[number];

const STATE_LABEL: Record<PmState, string> = {
  backlog: "Backlog",
  todo: "To Do",
  in_progress: "In Progress",
  done: "Done",
  cancelled: "Cancelled",
};

const PRIORITY_COLOR: Record<string, string> = {
  urgent: "#b91c1c",
  high: "#EA580C",
  medium: "#CA8A04",
  low: "#475569",
  none: "transparent",
};

interface PmTask {
  id: string;
  identifier: string;
  title: string;
  // The board ships a bounded preview, never the full body: work-item contracts run to
  // hundreds of kilobytes and a phone should not pull them to render a sheet.
  description_preview: string | null;
  description_truncated: boolean;
  state: PmState;
  priority: string;
  due_date: string | null;
}
interface PmColumn {
  state: PmState;
  count: number;
  tasks: PmTask[];
}
interface PmBoard {
  board: { id: string; name: string };
  columns: PmColumn[];
}

export default function TasksScreen() {
  const { orgEpoch } = useAuth();
  const [reloadKey, setReloadKey] = useState(0);
  const [selected, setSelected] = useState<PmTask | null>(null);
  const [busy, setBusy] = useState(false);

  const boardState = usePageData<PmBoard>({
    deps: [orgEpoch, reloadKey],
    isEmpty: (d) => d.columns.every((c) => c.tasks.length === 0),
    fetcher: (signal) => apiFetch<PmBoard>("/api/v1/pm/board", { signal }),
  });

  const setState = async (task: PmTask, state: PmState) => {
    setBusy(true);
    try {
      await apiFetch(`/api/v1/pm/tasks/${task.id}`, {
        method: "PATCH",
        body: JSON.stringify({ state }),
      });
      setSelected((s) => (s && s.id === task.id ? { ...s, state } : s));
      setReloadKey((k) => k + 1);
    } catch {
      /* keep view; a reload resyncs */
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={styles.screen}>
      <ScreenHeader
        title="Tasks"
        subtitle={boardState.status === "success" ? boardState.data.board.name : undefined}
      />
      <ContentState state={boardState} empty={{ title: "No work items yet" }}>
        {(board: PmBoard) => (
          <ScrollView contentContainerStyle={styles.list}>
            {board.columns.map((col) =>
              col.tasks.length === 0 ? null : (
                <View key={col.state} style={styles.section}>
                  <Text style={styles.sectionTitle}>
                    {STATE_LABEL[col.state]}{" "}
                    <Text style={styles.sectionCount}>{col.tasks.length}</Text>
                  </Text>
                  {col.tasks.map((t) => (
                    <TaskRow
                      key={t.id}
                      task={t}
                      onOpen={() => setSelected(t)}
                      onToggle={() =>
                        setState(t, t.state === "done" ? "todo" : "done")
                      }
                    />
                  ))}
                </View>
              )
            )}
          </ScrollView>
        )}
      </ContentState>

      <Modal
        visible={!!selected}
        animationType="slide"
        transparent
        onRequestClose={() => setSelected(null)}
      >
        <View style={styles.sheetBackdrop}>
          <View style={styles.sheet}>
            <View style={styles.sheetHeader}>
              <Text style={styles.sheetIdent}>{selected?.identifier}</Text>
              <TouchableOpacity onPress={() => setSelected(null)}>
                <X color={colors.muted} size={22} />
              </TouchableOpacity>
            </View>
            <Text style={styles.sheetTitle}>{selected?.title}</Text>
            {selected?.description_preview ? (
              <>
                <Text style={styles.sheetDesc}>{selected.description_preview}</Text>
                {selected.description_truncated ? (
                  <Text style={styles.sheetLabel}>Preview only - open on the web to read it all</Text>
                ) : null}
              </>
            ) : null}

            <Text style={styles.sheetLabel}>State</Text>
            <View style={styles.chipRow}>
              {PM_STATES.map((s) => {
                const on = selected?.state === s;
                return (
                  <TouchableOpacity
                    key={s}
                    disabled={busy}
                    onPress={() => selected && setState(selected, s)}
                    style={[styles.chip, on && styles.chipOn]}
                  >
                    <Text style={[styles.chipText, on && styles.chipTextOn]}>
                      {STATE_LABEL[s]}
                    </Text>
                  </TouchableOpacity>
                );
              })}
            </View>

            <TouchableOpacity
              style={styles.doneBtn}
              disabled={busy}
              onPress={() => selected && setState(selected, "done")}
            >
              <Check color={colors.primaryFg} size={18} />
              <Text style={styles.doneBtnText}>Mark as Done</Text>
            </TouchableOpacity>
          </View>
        </View>
      </Modal>
    </View>
  );
}

function TaskRow({
  task,
  onOpen,
  onToggle,
}: {
  task: PmTask;
  onOpen: () => void;
  onToggle: () => void;
}) {
  const done = task.state === "done";
  return (
    <TouchableOpacity style={styles.row} onPress={onOpen} activeOpacity={0.7}>
      <TouchableOpacity onPress={onToggle} hitSlop={10} style={styles.check}>
        {done ? (
          <CircleCheck color={colors.success} size={22} />
        ) : (
          <Circle color={colors.muted} size={22} />
        )}
      </TouchableOpacity>
      <View style={styles.rowMain}>
        <View style={styles.rowTop}>
          <Text style={styles.ident}>{task.identifier}</Text>
          {task.priority !== "none" ? (
            <View
              style={[styles.prioDot, { backgroundColor: PRIORITY_COLOR[task.priority] }]}
            />
          ) : null}
        </View>
        <Text
          style={[styles.rowTitle, done && styles.rowTitleDone]}
          numberOfLines={2}
        >
          {task.title}
        </Text>
        {task.due_date ? <Text style={styles.due}>Due {task.due_date}</Text> : null}
      </View>
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  list: { padding: 12, paddingBottom: 40 },
  section: { marginBottom: 18 },
  sectionTitle: { fontSize: 14, fontWeight: "700", color: colors.foreground, marginBottom: 8 },
  sectionCount: { color: colors.muted, fontWeight: "500" },
  row: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 10,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    padding: 12,
    marginBottom: 8,
  },
  check: { paddingTop: 1 },
  rowMain: { flex: 1, gap: 3 },
  rowTop: { flexDirection: "row", alignItems: "center", gap: 6 },
  ident: { fontFamily: "monospace", fontSize: 11, color: colors.muted },
  prioDot: { width: 8, height: 8, borderRadius: 4 },
  rowTitle: { fontSize: 15, color: colors.foreground, lineHeight: 20 },
  rowTitleDone: { textDecorationLine: "line-through", color: colors.muted },
  due: { fontSize: 11, color: colors.muted },

  sheetBackdrop: { flex: 1, justifyContent: "flex-end", backgroundColor: "rgba(0,0,0,0.4)" },
  sheet: {
    backgroundColor: colors.card,
    borderTopLeftRadius: 18,
    borderTopRightRadius: 18,
    padding: 18,
    paddingBottom: 36,
    gap: 8,
  },
  sheetHeader: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  sheetIdent: { fontFamily: "monospace", fontSize: 12, color: colors.muted },
  sheetTitle: { fontSize: 18, fontWeight: "700", color: colors.foreground },
  sheetDesc: { fontSize: 14, color: colors.muted, lineHeight: 20 },
  sheetLabel: { fontSize: 12, fontWeight: "700", color: colors.foreground, marginTop: 10 },
  chipRow: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 6,
  },
  chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipText: { fontSize: 13, color: colors.muted, fontWeight: "600" },
  chipTextOn: { color: colors.primaryFg },
  doneBtn: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    backgroundColor: colors.primary,
    borderRadius: 10,
    paddingVertical: 13,
    marginTop: 16,
  },
  doneBtnText: { color: colors.primaryFg, fontSize: 15, fontWeight: "700" },
});
