import React, { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Hash, Lock } from "lucide-react-native";

import { Avatar } from "@/components/Avatar";
import { ScreenHeader } from "@/components/ScreenHeader";
import { useAuth } from "@/lib/auth";
import { teamApi } from "@/lib/team";
import { colors } from "@/lib/theme";
import type { TeamChannel } from "@/lib/types";

export default function TeamScreen() {
  const { orgEpoch } = useAuth();
  const router = useRouter();
  const insets = useSafeAreaInsets();

  const [channels, setChannels] = useState<TeamChannel[]>([]);
  const [dms, setDms] = useState<TeamChannel[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [ch, dm] = await Promise.all([
        teamApi.listChannels(),
        teamApi.listDms().catch(() => [] as TeamChannel[]),
      ]);
      if (signal?.aborted) return;
      setChannels(ch);
      setDms(dm);
      setError(null);
    } catch (err) {
      if (signal?.aborted) return;
      setError("Couldn’t load team chat.");
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    void load(controller.signal);
    return () => controller.abort();
  }, [load, orgEpoch]);

  // Re-pull on focus so unread badges reflect what you just read in a channel.
  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load])
  );

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  }, [load]);

  const open = (c: TeamChannel) => {
    router.push({
      pathname: "/team/[id]",
      params: { id: c.id, name: c.display_name, kind: c.kind },
    });
  };

  if (loading) {
    return (
      <View style={styles.screen}>
        <ScreenHeader title="Team" />
        <View style={styles.center}>
          <ActivityIndicator color={colors.primary} />
        </View>
      </View>
    );
  }

  return (
    <View style={styles.screen}>
      <ScreenHeader title="Team" />
      <ScrollView
        contentContainerStyle={[styles.body, { paddingBottom: 24 + insets.bottom }]}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={onRefresh}
            tintColor={colors.primary}
            colors={[colors.primary]}
          />
        }
      >
        {error ? <Text style={styles.error}>{error}</Text> : null}

        <Text style={styles.sectionLabel}>Channels</Text>
        {channels.length === 0 ? (
          <Text style={styles.empty}>No channels yet.</Text>
        ) : (
          channels.map((c) => (
            <ChannelRow key={c.id} channel={c} onPress={() => open(c)} />
          ))
        )}

        <Text style={[styles.sectionLabel, { marginTop: 18 }]}>Direct messages</Text>
        {dms.length === 0 ? (
          <Text style={styles.empty}>No direct messages yet.</Text>
        ) : (
          dms.map((c) => <DmRow key={c.id} channel={c} onPress={() => open(c)} />)
        )}
      </ScrollView>
    </View>
  );
}

function UnreadBadge({ n }: { n: number }) {
  if (!n) return null;
  return (
    <View style={styles.badge}>
      <Text style={styles.badgeText}>{n > 99 ? "99+" : n}</Text>
    </View>
  );
}

function ChannelRow({
  channel,
  onPress,
}: {
  channel: TeamChannel;
  onPress: () => void;
}) {
  const Icon = channel.is_private ? Lock : Hash;
  const unread = channel.unread ?? 0;
  return (
    <TouchableOpacity style={styles.row} onPress={onPress} activeOpacity={0.7}>
      <View style={styles.iconWrap}>
        <Icon color={colors.muted} size={18} />
      </View>
      <Text style={[styles.rowTitle, unread > 0 && styles.unreadTitle]} numberOfLines={1}>
        {channel.display_name}
      </Text>
      <UnreadBadge n={unread} />
    </TouchableOpacity>
  );
}

function DmRow({ channel, onPress }: { channel: TeamChannel; onPress: () => void }) {
  const unread = channel.unread ?? 0;
  const name = channel.display_name || "Direct message";
  return (
    <TouchableOpacity style={styles.row} onPress={onPress} activeOpacity={0.7}>
      <Avatar name={name} fallback={channel.peer_email} size={32} />
      <View style={styles.dmText}>
        <Text style={[styles.rowTitle, unread > 0 && styles.unreadTitle]} numberOfLines={1}>
          {name}
        </Text>
        {channel.peer_email ? (
          <Text style={styles.rowSub} numberOfLines={1}>
            {channel.peer_email}
          </Text>
        ) : null}
      </View>
      <UnreadBadge n={unread} />
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  body: { padding: 14 },
  sectionLabel: {
    fontSize: 12,
    fontWeight: "800",
    color: colors.muted,
    textTransform: "uppercase",
    letterSpacing: 0.5,
    marginBottom: 6,
  },
  empty: { fontSize: 13, color: colors.muted, paddingVertical: 8 },
  error: { color: colors.danger, fontSize: 13, marginBottom: 10 },
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingVertical: 12,
    paddingHorizontal: 6,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  iconWrap: {
    width: 32,
    height: 32,
    borderRadius: 8,
    backgroundColor: colors.mutedBg,
    alignItems: "center",
    justifyContent: "center",
  },
  dmText: { flex: 1 },
  rowTitle: { flex: 1, fontSize: 15, color: colors.foreground, fontWeight: "500" },
  unreadTitle: { fontWeight: "800" },
  rowSub: { fontSize: 12, color: colors.muted, marginTop: 1 },
  badge: {
    minWidth: 22,
    height: 22,
    borderRadius: 11,
    paddingHorizontal: 6,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
  },
  badgeText: { color: colors.primaryFg, fontSize: 11, fontWeight: "800" },
});
