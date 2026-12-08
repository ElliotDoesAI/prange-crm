import React from "react";
import {
  ActivityIndicator,
  RefreshControl,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";

import { colors } from "@/lib/theme";
import type { PageLoadState } from "@/lib/use-page-data";
import type { InfiniteState } from "@/lib/use-infinite-list";

/**
 * Shared pull-to-refresh control for any ScrollView/FlatList, wired to a
 * usePageData state's `refreshing`/`refresh`. Keeps the spinner tint on-brand
 * across every screen (DRY - one definition, a consistent tint everywhere).
 */
export function makeRefreshControl(state: {
  refreshing: boolean;
  refresh: () => void;
}) {
  return (
    <RefreshControl
      refreshing={state.refreshing}
      onRefresh={state.refresh}
      tintColor={colors.primary}
      colors={[colors.primary]}
    />
  );
}

export function ContentState<T>({
  state,
  empty,
  children,
}: {
  state: PageLoadState<T>;
  empty?: { title: string; description?: string };
  children: (data: T) => React.ReactNode;
}) {
  if (state.status === "loading") {
    return (
      <View style={styles.center}>
        <ActivityIndicator color={colors.primary} />
      </View>
    );
  }
  if (state.status === "error") {
    return (
      <View style={styles.center}>
        <Text style={styles.title}>Something went wrong</Text>
        <Text style={styles.desc}>{state.error}</Text>
        <TouchableOpacity style={styles.retry} onPress={state.retry}>
          <Text style={styles.retryText}>Retry</Text>
        </TouchableOpacity>
      </View>
    );
  }
  if (state.status === "empty") {
    return (
      <View style={styles.center}>
        <Text style={styles.title}>{empty?.title ?? "Nothing here yet"}</Text>
        {empty?.description ? (
          <Text style={styles.desc}>{empty.description}</Text>
        ) : null}
      </View>
    );
  }
  return <>{children(state.data)}</>;
}

export function InfiniteContentState<T>({
  state,
  empty,
  children,
}: {
  state: InfiniteState<T>;
  empty?: { title: string; description?: string };
  children: (items: T[], total: number) => React.ReactNode;
}) {
  if (state.status === "loading") {
    return (
      <View style={styles.center}>
        <ActivityIndicator color={colors.primary} />
      </View>
    );
  }
  if (state.status === "error") {
    return (
      <View style={styles.center}>
        <Text style={styles.title}>Something went wrong</Text>
        <Text style={styles.desc}>{state.error}</Text>
        <TouchableOpacity style={styles.retry} onPress={state.retry}>
          <Text style={styles.retryText}>Retry</Text>
        </TouchableOpacity>
      </View>
    );
  }
  if (state.status === "empty") {
    return (
      <View style={styles.center}>
        <Text style={styles.title}>{empty?.title ?? "Nothing here yet"}</Text>
        {empty?.description ? (
          <Text style={styles.desc}>{empty.description}</Text>
        ) : null}
      </View>
    );
  }
  return <>{children(state.items, state.total)}</>;
}

const styles = StyleSheet.create({
  center: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    padding: 32,
    gap: 8,
  },
  title: { fontSize: 15, fontWeight: "600", color: colors.foreground },
  desc: { fontSize: 13, color: colors.muted, textAlign: "center" },
  retry: {
    marginTop: 8,
    paddingHorizontal: 16,
    paddingVertical: 8,
    borderRadius: 8,
    backgroundColor: colors.primary,
  },
  retryText: { color: colors.primaryFg, fontWeight: "600", fontSize: 13 },
});
