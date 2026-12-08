import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Image,
  KeyboardAvoidingView,
  Platform,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
  type ImageStyle,
} from "react-native";
import { Stack, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import * as ImagePicker from "expo-image-picker";
import * as DocumentPicker from "expo-document-picker";
import { Bot, FileText, ImagePlus, Paperclip, Send, X } from "lucide-react-native";

import { Avatar } from "@/components/Avatar";
import { apiMessage } from "@/lib/api";
import { teamApi } from "@/lib/team";
import { colors } from "@/lib/theme";
import type { TeamAttachment, TeamMessage } from "@/lib/types";

const POLL_MS = 4000;

export default function TeamThreadScreen() {
  const params = useLocalSearchParams<{
    id: string | string[];
    name?: string | string[];
    kind?: string | string[];
  }>();
  const channelId = Array.isArray(params.id) ? params.id[0] : params.id;
  const nameParam = Array.isArray(params.name) ? params.name[0] : params.name;
  const title = nameParam || "Team";

  const [messages, setMessages] = useState<TeamMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [body, setBody] = useState("");
  const [sending, setSending] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [pending, setPending] = useState<TeamAttachment[]>([]);
  const [error, setError] = useState<string | null>(null);

  const listRef = useRef<FlatList<TeamMessage>>(null);
  const insets = useSafeAreaInsets();
  // Highest seq we've seen - drives the incremental poll + the read receipt.
  const lastSeqRef = useRef<number>(0);

  const maxSeq = (rows: TeamMessage[]): number =>
    rows.reduce((m, r) => (r.seq > m ? r.seq : m), 0);

  // Mark the channel read up to the latest seq (best-effort, fire-and-forget).
  const markRead = useCallback(
    (seq: number) => {
      if (!channelId || seq <= 0) return;
      void teamApi.markRead(channelId, seq).catch(() => {});
    },
    [channelId]
  );

  // Full (re)load - used for the initial fetch.
  const loadInitial = useCallback(
    async (signal?: AbortSignal) => {
      if (!channelId) return;
      try {
        const rows = await teamApi.listMessages(channelId, { limit: 60 }, signal);
        if (signal?.aborted) return;
        setMessages(rows);
        const top = maxSeq(rows);
        lastSeqRef.current = top;
        markRead(top);
        setError(null);
      } catch (err) {
        if (signal?.aborted || (err as Error)?.name === "AbortError") return;
        setError(apiMessage(err));
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [channelId, markRead]
  );

  // Incremental poll - only pulls messages newer than what we have.
  const poll = useCallback(
    async (signal?: AbortSignal) => {
      if (!channelId) return;
      try {
        const rows = await teamApi.listMessages(
          channelId,
          { afterSeq: lastSeqRef.current, limit: 60 },
          signal
        );
        if (signal?.aborted || rows.length === 0) return;
        setMessages((prev) => {
          const seen = new Set(prev.map((m) => m.id));
          const merged = [...prev, ...rows.filter((r) => !seen.has(r.id))];
          merged.sort((a, b) => a.seq - b.seq);
          return merged;
        });
        const top = maxSeq(rows);
        if (top > lastSeqRef.current) {
          lastSeqRef.current = top;
          markRead(top);
        }
      } catch {
        // transient poll error - next tick retries
      }
    },
    [channelId, markRead]
  );

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    void loadInitial(controller.signal);
    const t = setInterval(() => void poll(controller.signal), POLL_MS);
    return () => {
      controller.abort();
      clearInterval(t);
    };
  }, [loadInitial, poll]);

  const send = async () => {
    const text = body.trim();
    if (!text && pending.length === 0) return;
    setSending(true);
    setError(null);
    try {
      const msg = await teamApi.postMessage(channelId!, {
        body: text || undefined,
        attachments: pending.length ? pending : undefined,
      });
      setMessages((prev) => {
        if (prev.some((m) => m.id === msg.id)) return prev;
        return [...prev, msg].sort((a, b) => a.seq - b.seq);
      });
      if (msg.seq > lastSeqRef.current) {
        lastSeqRef.current = msg.seq;
        markRead(msg.seq);
      }
      setBody("");
      setPending([]);
      requestAnimationFrame(() =>
        listRef.current?.scrollToEnd({ animated: true })
      );
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setSending(false);
    }
  };

  // Pick a photo → upload → stage the returned attachment for the next send.
  const pickImage = async () => {
    try {
      const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!perm.granted) {
        Alert.alert("Permission needed", "Allow photo access to attach an image.");
        return;
      }
      const res = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ImagePicker.MediaTypeOptions.Images,
        quality: 0.85,
      });
      if (res.canceled || !res.assets?.length) return;
      const a = res.assets[0];
      await uploadAndStage({
        uri: a.uri,
        name: a.fileName || `image-${Date.now()}.jpg`,
        mimeType: a.mimeType || "image/jpeg",
      });
    } catch (err) {
      setError(apiMessage(err));
    }
  };

  // Pick any document → upload → stage.
  const pickFile = async () => {
    try {
      const res = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true });
      if (res.canceled || !res.assets?.length) return;
      const a = res.assets[0];
      await uploadAndStage({ uri: a.uri, name: a.name, mimeType: a.mimeType });
    } catch (err) {
      setError(apiMessage(err));
    }
  };

  const uploadAndStage = async (file: {
    uri: string;
    name: string;
    mimeType?: string | null;
  }) => {
    setUploading(true);
    setError(null);
    try {
      const att = await teamApi.uploadAttachment(channelId!, file);
      setPending((prev) => [...prev, att]);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setUploading(false);
    }
  };

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
      keyboardVerticalOffset={Platform.OS === "ios" ? 90 : 0}
    >
      <Stack.Screen options={{ title }} />

      {loading && messages.length === 0 ? (
        <View style={styles.center}>
          <ActivityIndicator color={colors.primary} />
        </View>
      ) : (
        <FlatList
          ref={listRef}
          data={messages}
          keyExtractor={(m) => m.id}
          contentContainerStyle={styles.list}
          onContentSizeChange={() =>
            listRef.current?.scrollToEnd({ animated: false })
          }
          ListEmptyComponent={
            <Text style={styles.empty}>No messages yet - say hello.</Text>
          }
          renderItem={({ item }) => <MessageRow m={item} />}
        />
      )}

      {error ? <Text style={styles.error}>{error}</Text> : null}

      {/* Staged attachments preview */}
      {pending.length > 0 ? (
        <View style={styles.pendingRow}>
          {pending.map((a, i) => (
            <View key={`${a.url}-${i}`} style={styles.pendingChip}>
              {a.type === "image" ? (
                <AttachmentImage a={a} style={styles.pendingThumb} />
              ) : (
                <FileText color={colors.muted} size={16} />
              )}
              <Text style={styles.pendingName} numberOfLines={1}>
                {a.filename || (a.type === "image" ? "image" : "file")}
              </Text>
              <TouchableOpacity
                onPress={() => setPending((p) => p.filter((_, j) => j !== i))}
                hitSlop={8}
              >
                <X color={colors.muted} size={14} />
              </TouchableOpacity>
            </View>
          ))}
        </View>
      ) : null}

      <View style={[styles.composer, { paddingBottom: 10 + insets.bottom }]}>
        <TouchableOpacity
          style={styles.iconBtn}
          onPress={pickImage}
          disabled={uploading || sending}
        >
          <ImagePlus color={colors.muted} size={22} />
        </TouchableOpacity>
        <TouchableOpacity
          style={styles.iconBtn}
          onPress={pickFile}
          disabled={uploading || sending}
        >
          <Paperclip color={colors.muted} size={22} />
        </TouchableOpacity>
        <TextInput
          style={styles.input}
          value={body}
          onChangeText={setBody}
          placeholder={uploading ? "Uploading…" : "Message…"}
          placeholderTextColor={colors.muted}
          multiline
        />
        <TouchableOpacity
          style={[
            styles.sendBtn,
            (sending || uploading || (!body.trim() && pending.length === 0)) &&
              styles.sendDisabled,
          ]}
          onPress={send}
          disabled={sending || uploading || (!body.trim() && pending.length === 0)}
        >
          {sending ? (
            <ActivityIndicator color={colors.primaryFg} size="small" />
          ) : (
            <Send color={colors.primaryFg} size={18} />
          )}
        </TouchableOpacity>
      </View>
    </KeyboardAvoidingView>
  );
}

function MessageRow({ m }: { m: TeamMessage }) {
  if (m.deleted_at) {
    return (
      <View style={styles.systemRow}>
        <Text style={styles.systemText}>message deleted</Text>
      </View>
    );
  }
  const name = m.author_name || (m.is_bot ? "Assistant" : "Teammate");
  return (
    <View style={styles.msgRow}>
      <Avatar name={name} size={34} />
      <View style={styles.msgBody}>
        <View style={styles.msgHeader}>
          <Text style={styles.author} numberOfLines={1}>
            {name}
          </Text>
          {m.is_bot ? (
            <View style={styles.botBadge}>
              <Bot color={colors.suggestionAccent} size={11} />
              <Text style={styles.botBadgeText}>bot</Text>
            </View>
          ) : null}
          <Text style={styles.time}>
            {new Date(m.created_at).toLocaleTimeString(undefined, {
              hour: "numeric",
              minute: "2-digit",
            })}
          </Text>
        </View>
        {m.body ? <Text style={styles.msgText}>{m.body}</Text> : null}
        {(m.attachments ?? []).map((a, i) => (
          <Attachment key={`${a.url}-${i}`} a={a} />
        ))}
      </View>
    </View>
  );
}

function AttachmentImage({ a, style }: { a: TeamAttachment; style?: ImageStyle }) {
  const [uri, setUri] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    let objectUrl: string | null = null;
    setUri(null);
    teamApi
      .fetchAttachmentObjectUrl(a)
      .then((resolved) => {
        if (!alive) {
          if (resolved.startsWith("blob:")) URL.revokeObjectURL(resolved);
          return;
        }
        if (resolved.startsWith("blob:")) objectUrl = resolved;
        setUri(resolved);
      })
      .catch(() => {});
    return () => {
      alive = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [a]);
  if (!uri) return <View style={[style, { backgroundColor: colors.muted, opacity: 0.4 }]} />;
  return <Image source={{ uri }} style={style} resizeMode="cover" />;
}

function Attachment({ a }: { a: TeamAttachment }) {
  const open = () => void teamApi.downloadAttachment(a).catch(() => {});
  if (a.type === "image") {
    return (
      <TouchableOpacity onPress={open} activeOpacity={0.85}>
        <AttachmentImage a={a} style={styles.attachImage} />
      </TouchableOpacity>
    );
  }
  return (
    <TouchableOpacity
      style={styles.fileChip}
      onPress={open}
      activeOpacity={0.7}
    >
      <FileText color={colors.primary} size={16} />
      <Text style={styles.fileName} numberOfLines={1}>
        {a.filename || "Download file"}
      </Text>
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  list: { padding: 12, gap: 12, flexGrow: 1 },
  empty: { textAlign: "center", color: colors.muted, marginTop: 40 },
  msgRow: { flexDirection: "row", gap: 10, alignItems: "flex-start" },
  msgBody: { flex: 1 },
  msgHeader: { flexDirection: "row", alignItems: "center", gap: 6, marginBottom: 2 },
  author: { fontSize: 14, fontWeight: "800", color: colors.foreground, maxWidth: "60%" },
  botBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
    paddingHorizontal: 6,
    paddingVertical: 1,
    borderRadius: 6,
    backgroundColor: colors.suggestionBg,
    borderWidth: 1,
    borderColor: colors.suggestionBorder,
  },
  botBadgeText: { fontSize: 10, fontWeight: "700", color: colors.suggestionAccent },
  time: { marginLeft: "auto", fontSize: 11, color: colors.muted },
  msgText: { fontSize: 14, color: colors.foreground, lineHeight: 19 },
  attachImage: {
    width: 200,
    height: 150,
    borderRadius: 10,
    marginTop: 6,
    backgroundColor: colors.mutedBg,
  },
  fileChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    marginTop: 6,
    paddingHorizontal: 10,
    paddingVertical: 8,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.card,
    alignSelf: "flex-start",
    maxWidth: "85%",
  },
  fileName: { fontSize: 13, color: colors.primary, fontWeight: "600", flexShrink: 1 },
  systemRow: { alignItems: "center", paddingVertical: 4 },
  systemText: {
    fontSize: 11,
    color: colors.muted,
    fontStyle: "italic",
    backgroundColor: colors.mutedBg,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 10,
    overflow: "hidden",
  },
  error: { color: colors.danger, fontSize: 12, paddingHorizontal: 12, paddingTop: 4 },
  pendingRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    paddingHorizontal: 12,
    paddingTop: 8,
  },
  pendingChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: 8,
    paddingVertical: 6,
    borderRadius: 8,
    backgroundColor: colors.mutedBg,
    maxWidth: 180,
  },
  pendingThumb: { width: 24, height: 24, borderRadius: 4 },
  pendingName: { fontSize: 12, color: colors.foreground, flexShrink: 1 },
  composer: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: 6,
    padding: 10,
    backgroundColor: colors.card,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  iconBtn: { padding: 6 },
  input: {
    flex: 1,
    maxHeight: 120,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 9,
    fontSize: 14,
    color: colors.foreground,
  },
  sendBtn: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
  },
  sendDisabled: { opacity: 0.5 },
});
