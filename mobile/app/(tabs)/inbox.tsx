import React, { useCallback, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";

import { phoneFetch } from "@/lib/phone";
import { useAuth } from "@/lib/auth";
import { useInfiniteList } from "@/lib/use-infinite-list";
import { InfiniteContentState, makeRefreshControl } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { Avatar } from "@/components/Avatar";
import { colors, relativeTime } from "@/lib/theme";
import type { ConversationListResponse, ConversationSummary } from "@/lib/types";

type Filter = "unread" | "all";

const PAGE = 30;

export default function InboxScreen() {
  const router = useRouter();
  const { orgEpoch } = useAuth();
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");

  // Debounce the search box → server-side global search (spans ALL conversations,
  // not just the loaded pages - so an old/read thread is still findable).
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  // Server-side filter (view=unread|all) + search + OFFSET pagination - fixes the
  // "inbox caps at 50 and won't scroll" bug (was a hard `?limit=50`, no offset).
  const list = useInfiniteList<ConversationSummary>({
    deps: [orgEpoch, filter, debounced],
    keyOf: (c) => c.id,
    limit: PAGE,
    pollMs: 10000,
    fetchPage: (offset, limit, signal) => {
      const params = new URLSearchParams({
        limit: String(limit),
        offset: String(offset),
      });
      // A search spans every conversation regardless of the unread/all view; with no
      // search we page within the chosen server view.
      if (debounced) params.set("search", debounced);
      else params.set("view", filter);
      return phoneFetch<ConversationListResponse>(
        `/conversations?${params.toString()}`,
        { signal }
      ).then((r) => ({ items: r.conversations, total: r.total }));
    },
  });

  const total = list.state.status === "ready" ? list.state.total : 0;
  const segLabel = useCallback(
    (f: Filter) =>
      filter === f && !debounced
        ? `${f === "unread" ? "Unread" : "All"} (${total})`
        : f === "unread"
          ? "Unread"
          : "All",
    [filter, debounced, total]
  );

  return (
    <View style={styles.screen}>
      <ScreenHeader title="Conversations" />
      <View style={styles.controls}>
        <View style={styles.segment}>
          {(["unread", "all"] as Filter[]).map((f) => (
            <TouchableOpacity
              key={f}
              style={[styles.segBtn, filter === f && styles.segBtnActive]}
              onPress={() => setFilter(f)}
            >
              <Text style={[styles.segText, filter === f && styles.segTextActive]}>
                {segLabel(f)}
              </Text>
            </TouchableOpacity>
          ))}
        </View>
        <TextInput
          style={styles.search}
          value={search}
          onChangeText={setSearch}
          placeholder="Search name, phone, email…"
          placeholderTextColor={colors.muted}
          autoCapitalize="none"
        />
      </View>

      <InfiniteContentState
        state={list.state}
        empty={{
          title: debounced
            ? "No matching conversations"
            : filter === "unread"
              ? "No unread conversations"
              : "No conversations yet",
          description: debounced
            ? undefined
            : "Inbound messages and calls will appear here.",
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
                <ActivityIndicator
                  style={styles.footer}
                  color={colors.primary}
                />
              ) : list.hasMore ? (
                <View style={styles.footer} />
              ) : null
            }
            renderItem={({ item }: { item: ConversationSummary }) => (
              <TouchableOpacity
                style={styles.row}
                onPress={() =>
                  router.push({
                    pathname: "/inbox/[id]",
                    params: {
                      id: item.id,
                      name: item.contact_name || item.contact_phone || "",
                      contactId: item.contact_id,
                    },
                  })
                }
              >
                <Avatar name={item.contact_name} fallback={item.contact_phone} />
                <View style={styles.rowBody}>
                  <View style={styles.rowTop}>
                    <Text style={styles.rowName} numberOfLines={1}>
                      {item.contact_name || item.contact_phone || "Unknown"}
                    </Text>
                    <Text style={styles.rowTime}>
                      {relativeTime(item.last_message_at)}
                    </Text>
                  </View>
                  <View style={styles.rowTop}>
                    <Text style={styles.rowPreview} numberOfLines={1}>
                      {item.last_message_preview || "No messages"}
                    </Text>
                    {item.unread_count > 0 ? (
                      <View style={styles.badge}>
                        <Text style={styles.badgeText}>{item.unread_count}</Text>
                      </View>
                    ) : null}
                  </View>
                </View>
              </TouchableOpacity>
            )}
          />
        )}
      </InfiniteContentState>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.card },
  controls: {
    paddingHorizontal: 12,
    paddingVertical: 10,
    gap: 8,
    backgroundColor: colors.card,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  segment: {
    flexDirection: "row",
    backgroundColor: colors.mutedBg,
    borderRadius: 8,
    padding: 2,
  },
  segBtn: { flex: 1, paddingVertical: 7, borderRadius: 6, alignItems: "center" },
  segBtnActive: { backgroundColor: colors.card },
  segText: { fontSize: 12, fontWeight: "600", color: colors.muted },
  segTextActive: { color: colors.foreground },
  search: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 8,
    fontSize: 13,
    color: colors.foreground,
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  rowBody: { flex: 1, marginLeft: 12 },
  rowTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  rowName: { flex: 1, fontSize: 14, fontWeight: "700", color: colors.foreground },
  rowTime: { fontSize: 11, color: colors.muted },
  rowPreview: { flex: 1, fontSize: 12, color: colors.muted, marginTop: 2 },
  badge: {
    minWidth: 18,
    height: 18,
    borderRadius: 9,
    paddingHorizontal: 5,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
  },
  badgeText: { color: colors.primaryFg, fontSize: 10, fontWeight: "700" },
  footer: { paddingVertical: 16 },
});
