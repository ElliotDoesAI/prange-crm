import React, { useMemo, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Plus } from "lucide-react-native";

import { apiFetch, apiMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usePageData } from "@/lib/use-page-data";
import { ContentState, makeRefreshControl } from "@/components/ContentState";
import { ScreenHeader } from "@/components/ScreenHeader";
import { colors } from "@/lib/theme";
import type {
  Booking,
  BookingListResponse,
  Calendar,
  ContactListItem,
  ContactListResponse,
  EventType,
  Slot,
} from "@/lib/types";

function fmtDay(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}
function fmtTime(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
}

export default function CalendarScreen() {
  const { orgEpoch } = useAuth();
  const [showBook, setShowBook] = useState(false);
  const [selected, setSelected] = useState<Booking | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const range = useMemo(() => {
    const now = new Date();
    const to = new Date(now);
    to.setDate(to.getDate() + 30);
    return { from: now.toISOString(), to: to.toISOString() };
  }, [orgEpoch]);

  const state = usePageData<BookingListResponse>({
    deps: [orgEpoch, reloadKey],
    isEmpty: (d) => (d.items ?? []).length === 0,
    fetcher: (signal) =>
      apiFetch<BookingListResponse>(
        `/api/v1/scheduling/bookings?from=${encodeURIComponent(
          range.from
        )}&to=${encodeURIComponent(range.to)}`,
        { signal }
      ),
  });

  // Group bookings by day for the agenda.
  const grouped = useMemo(() => {
    if (state.status !== "success") return [];
    const map = new Map<string, Booking[]>();
    for (const b of state.data.items ?? []) {
      const day = fmtDay(b.start);
      (map.get(day) ?? map.set(day, []).get(day)!).push(b);
    }
    return Array.from(map.entries());
  }, [state]);

  return (
    <View style={styles.screen}>
      <ScreenHeader
        title="Calendar"
        right={
          <TouchableOpacity style={styles.bookBtn} onPress={() => setShowBook(true)}>
            <Plus color={colors.primaryFg} size={16} />
            <Text style={styles.bookBtnText}>Book</Text>
          </TouchableOpacity>
        }
      />

      <ContentState
        state={state}
        empty={{
          title: "No upcoming bookings",
          description: "Booked appointments for the next 30 days appear here.",
        }}
      >
        {() => (
          <FlatList
            data={grouped}
            keyExtractor={([day]) => day}
            refreshControl={makeRefreshControl(state)}
            contentContainerStyle={styles.list}
            renderItem={({ item: [day, items] }) => (
              <View style={styles.dayBlock}>
                <Text style={styles.dayLabel}>{day}</Text>
                {items.map((b) => (
                  <TouchableOpacity
                    key={b.id}
                    style={styles.eventRow}
                    onPress={() => setSelected(b)}
                  >
                    <Text style={styles.eventTime}>{fmtTime(b.start)}</Text>
                    <View style={styles.eventBar} />
                    <View style={{ flex: 1 }}>
                      <Text style={styles.eventTitle}>
                        {b.title || "Appointment"}
                      </Text>
                      <Text style={styles.eventStatus}>{b.status}</Text>
                    </View>
                  </TouchableOpacity>
                ))}
              </View>
            )}
          />
        )}
      </ContentState>

      <BookModal
        visible={showBook}
        onClose={() => setShowBook(false)}
        onBooked={() => {
          setShowBook(false);
          setReloadKey((k) => k + 1);
        }}
      />

      <BookingActionsModal
        booking={selected}
        onClose={() => setSelected(null)}
        onChanged={() => {
          setSelected(null);
          setReloadKey((k) => k + 1);
        }}
      />
    </View>
  );
}

/** Tap a booking → reschedule (pick a new slot), cancel, or mark showed/no-show. */
function BookingActionsModal({
  booking,
  onClose,
  onChanged,
}: {
  booking: Booking | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [mode, setMode] = useState<"menu" | "reschedule">("menu");
  const [slots, setSlots] = useState<Slot[]>([]);
  const [slotsLoading, setSlotsLoading] = useState(false);
  const [busy, setBusy] = useState(false);

  // Reset to the menu each time a booking is opened.
  React.useEffect(() => {
    if (booking) {
      setMode("menu");
      setSlots([]);
    }
  }, [booking]);

  const loadSlots = async () => {
    if (!booking) return;
    setMode("reschedule");
    setSlotsLoading(true);
    try {
      const from = new Date().toISOString().slice(0, 10);
      const to = new Date(Date.now() + 14 * 86400000).toISOString().slice(0, 10);
      const res = await apiFetch<{ slots: Slot[] }>(
        `/api/v1/scheduling/event-types/${booking.event_type_id}/slots?from=${from}&to=${to}`
      );
      setSlots(res.slots ?? []);
    } catch (e) {
      Alert.alert("Couldn’t load times", apiMessage(e));
      setMode("menu");
    } finally {
      setSlotsLoading(false);
    }
  };

  const doReschedule = async (slot: Slot) => {
    if (!booking) return;
    setBusy(true);
    try {
      await apiFetch(`/api/v1/scheduling/bookings/${booking.id}/reschedule`, {
        method: "POST",
        body: JSON.stringify({ new_start: slot.start }),
      });
      onChanged();
    } catch (e) {
      Alert.alert("Couldn’t reschedule", apiMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const doCancel = () => {
    if (!booking) return;
    Alert.alert("Cancel appointment?", "The attendee will be notified.", [
      { text: "Keep", style: "cancel" },
      {
        text: "Cancel it",
        style: "destructive",
        onPress: async () => {
          setBusy(true);
          try {
            await apiFetch(`/api/v1/scheduling/bookings/${booking.id}/cancel`, {
              method: "POST",
              body: JSON.stringify({ notify: true }),
            });
            onChanged();
          } catch (e) {
            Alert.alert("Couldn’t cancel", apiMessage(e));
          } finally {
            setBusy(false);
          }
        },
      },
    ]);
  };

  const setStatus = async (status: "showed" | "no_show") => {
    if (!booking) return;
    setBusy(true);
    try {
      await apiFetch(`/api/v1/scheduling/bookings/${booking.id}/status`, {
        method: "POST",
        body: JSON.stringify({ status }),
      });
      onChanged();
    } catch (e) {
      Alert.alert("Couldn’t update", apiMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      visible={!!booking}
      transparent
      animationType="slide"
      onRequestClose={onClose}
    >
      <TouchableOpacity style={styles.actBackdrop} activeOpacity={1} onPress={onClose}>
        <View style={styles.actSheet}>
          <Text style={styles.actTitle} numberOfLines={1}>
            {booking?.title || "Appointment"}
          </Text>
          <Text style={styles.actSub}>
            {booking ? `${fmtDay(booking.start)} ${fmtTime(booking.start)}` : ""}
          </Text>

          {busy ? (
            <ActivityIndicator color={colors.primary} style={{ marginVertical: 20 }} />
          ) : mode === "menu" ? (
            <View style={{ marginTop: 8 }}>
              <ActRow label="Reschedule" onPress={loadSlots} />
              <ActRow label="Mark showed" onPress={() => setStatus("showed")} />
              <ActRow label="Mark no-show" onPress={() => setStatus("no_show")} />
              <ActRow label="Cancel appointment" danger onPress={doCancel} />
            </View>
          ) : slotsLoading ? (
            <ActivityIndicator color={colors.primary} style={{ marginVertical: 20 }} />
          ) : slots.length === 0 ? (
            <Text style={styles.hint}>No open slots in the next 14 days.</Text>
          ) : (
            <ScrollView style={{ maxHeight: 320 }}>
              <View style={styles.optionWrap}>
                {slots.slice(0, 30).map((s) => (
                  <TouchableOpacity
                    key={s.start}
                    style={styles.slot}
                    onPress={() => doReschedule(s)}
                  >
                    <Text style={styles.optionText}>
                      {fmtDay(s.start)} {fmtTime(s.start)}
                    </Text>
                  </TouchableOpacity>
                ))}
              </View>
            </ScrollView>
          )}
        </View>
      </TouchableOpacity>
    </Modal>
  );
}

function ActRow({
  label,
  onPress,
  danger,
}: {
  label: string;
  onPress: () => void;
  danger?: boolean;
}) {
  return (
    <TouchableOpacity style={styles.actRow} onPress={onPress}>
      <Text style={[styles.actRowText, danger && { color: colors.danger }]}>
        {label}
      </Text>
    </TouchableOpacity>
  );
}

function BookModal({
  visible,
  onClose,
  onBooked,
}: {
  visible: boolean;
  onClose: () => void;
  onBooked: () => void;
}) {
  const { orgEpoch } = useAuth();
  const [eventType, setEventType] = useState<EventType | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [contact, setContact] = useState<ContactListItem | null>(null);
  const [contactQuery, setContactQuery] = useState("");
  const [contactResults, setContactResults] = useState<ContactListItem[]>([]);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [slotsLoading, setSlotsLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Event types across all calendars (org-scoped).
  const etState = usePageData<EventType[]>({
    deps: [orgEpoch, visible],
    isEmpty: (d) => d.length === 0,
    fetcher: async (signal) => {
      if (!visible) return [];
      const cals = await apiFetch<{ items: Calendar[] }>(
        "/api/v1/scheduling/calendars",
        { signal }
      );
      const lists = await Promise.all(
        (cals.items ?? []).map((c) =>
          apiFetch<{ items: EventType[] }>(
            `/api/v1/scheduling/calendars/${c.id}/event-types`,
            { signal }
          ).catch(() => ({ items: [] }))
        )
      );
      return lists.flatMap((l) => l.items ?? []).filter((e) => e.is_active);
    },
  });

  // Load slots for the chosen event type (next 14 days).
  const loadSlots = async (et: EventType) => {
    setEventType(et);
    setSlot(null);
    setSlotsLoading(true);
    try {
      const from = new Date().toISOString().slice(0, 10);
      const to = new Date(Date.now() + 14 * 86400000).toISOString().slice(0, 10);
      const res = await apiFetch<{ slots: Slot[] }>(
        `/api/v1/scheduling/event-types/${et.id}/slots?from=${from}&to=${to}`
      );
      setSlots(res.slots ?? []);
    } catch (err) {
      setError(apiMessage(err));
      setSlots([]);
    } finally {
      setSlotsLoading(false);
    }
  };

  // Contact search.
  React.useEffect(() => {
    const q = contactQuery.trim();
    if (q.length < 2 || contact) {
      setContactResults([]);
      return;
    }
    let cancelled = false;
    const t = setTimeout(async () => {
      try {
        const data = await apiFetch<ContactListResponse>(
          `/api/v1/contacts?limit=6&q=${encodeURIComponent(q)}`
        );
        if (!cancelled) setContactResults(data.contacts ?? []);
      } catch {
        if (!cancelled) setContactResults([]);
      }
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [contactQuery, contact]);

  const reset = () => {
    setEventType(null);
    setSlot(null);
    setContact(null);
    setContactQuery("");
    setContactResults([]);
    setSlots([]);
    setError(null);
  };

  const submit = async () => {
    if (!eventType || !slot || !contact) return;
    setSubmitting(true);
    setError(null);
    try {
      await apiFetch("/api/v1/scheduling/book", {
        method: "POST",
        body: JSON.stringify({
          event_type_id: eventType.id,
          contact_id: contact.id,
          start: slot.start,
        }),
      });
      reset();
      onBooked();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
      <View style={styles.modal}>
        <View style={styles.modalHeader}>
          <Text style={styles.modalTitle}>Book appointment</Text>
          <TouchableOpacity onPress={() => { reset(); onClose(); }}>
            <Text style={styles.close}>Close</Text>
          </TouchableOpacity>
        </View>

        <ScrollView contentContainerStyle={styles.modalBody}>
          {/* 1. Event type */}
          <Text style={styles.step}>1. Service</Text>
          <ContentState
            state={etState}
            empty={{
              title: "No bookable services",
              description: "Create an event type on the web app first.",
            }}
          >
            {(types) => (
              <View style={styles.optionWrap}>
                {types.map((et) => (
                  <TouchableOpacity
                    key={et.id}
                    style={[
                      styles.option,
                      eventType?.id === et.id && styles.optionActive,
                    ]}
                    onPress={() => void loadSlots(et)}
                  >
                    <Text
                      style={[
                        styles.optionText,
                        eventType?.id === et.id && styles.optionTextActive,
                      ]}
                    >
                      {et.name} · {et.duration_min}m
                    </Text>
                  </TouchableOpacity>
                ))}
              </View>
            )}
          </ContentState>

          {/* 2. Slot */}
          {eventType ? (
            <>
              <Text style={styles.step}>2. Time</Text>
              {slotsLoading ? (
                <ActivityIndicator color={colors.primary} />
              ) : slots.length === 0 ? (
                <Text style={styles.hint}>No open slots in the next 14 days.</Text>
              ) : (
                <View style={styles.optionWrap}>
                  {slots.slice(0, 24).map((s) => (
                    <TouchableOpacity
                      key={s.start}
                      style={[
                        styles.slot,
                        slot?.start === s.start && styles.optionActive,
                      ]}
                      onPress={() => setSlot(s)}
                    >
                      <Text
                        style={[
                          styles.optionText,
                          slot?.start === s.start && styles.optionTextActive,
                        ]}
                      >
                        {fmtDay(s.start)} {fmtTime(s.start)}
                      </Text>
                    </TouchableOpacity>
                  ))}
                </View>
              )}
            </>
          ) : null}

          {/* 3. Contact */}
          {slot ? (
            <>
              <Text style={styles.step}>3. Contact</Text>
              {contact ? (
                <View style={styles.selectedContact}>
                  <Text style={styles.optionText}>
                    {contact.full_name || contact.phone || "Contact"}
                  </Text>
                  <TouchableOpacity onPress={() => setContact(null)}>
                    <Text style={styles.close}>Change</Text>
                  </TouchableOpacity>
                </View>
              ) : (
                <>
                  <TextInput
                    style={styles.search}
                    value={contactQuery}
                    onChangeText={setContactQuery}
                    placeholder="Search contact…"
                    placeholderTextColor={colors.muted}
                    autoCapitalize="none"
                  />
                  {contactResults.map((c) => (
                    <TouchableOpacity
                      key={c.id}
                      style={styles.resultRow}
                      onPress={() => {
                        setContact(c);
                        setContactResults([]);
                      }}
                    >
                      <Text style={styles.optionText}>
                        {c.full_name || c.phone || "Unnamed"}
                        {c.company ? ` · ${c.company}` : ""}
                      </Text>
                    </TouchableOpacity>
                  ))}
                </>
              )}
            </>
          ) : null}

          {error ? <Text style={styles.error}>{error}</Text> : null}
        </ScrollView>

        <TouchableOpacity
          style={[
            styles.submit,
            (!eventType || !slot || !contact || submitting) &&
              styles.submitDisabled,
          ]}
          onPress={submit}
          disabled={!eventType || !slot || !contact || submitting}
        >
          {submitting ? (
            <ActivityIndicator color={colors.primaryFg} />
          ) : (
            <Text style={styles.submitText}>Book appointment</Text>
          )}
        </TouchableOpacity>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  bookBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    backgroundColor: colors.primary,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 8,
  },
  bookBtnText: { color: colors.primaryFg, fontWeight: "700", fontSize: 13 },
  list: { padding: 16, gap: 16 },
  dayBlock: { gap: 8 },
  dayLabel: { fontSize: 13, fontWeight: "700", color: colors.muted },
  eventRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 12,
  },
  eventTime: { fontSize: 12, fontWeight: "700", color: colors.foreground, width: 60 },
  eventBar: { width: 3, alignSelf: "stretch", borderRadius: 2, backgroundColor: colors.primary },
  eventTitle: { fontSize: 14, fontWeight: "600", color: colors.foreground },
  eventStatus: { fontSize: 12, color: colors.muted, marginTop: 2, textTransform: "capitalize" },
  // modal
  modal: { flex: 1, backgroundColor: colors.background },
  modalHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingTop: 56,
    paddingHorizontal: 16,
    paddingBottom: 14,
    backgroundColor: colors.card,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  modalTitle: { fontSize: 18, fontWeight: "800", color: colors.foreground },
  close: { color: colors.primary, fontWeight: "600", fontSize: 14 },
  modalBody: { padding: 16, gap: 8 },
  step: { fontSize: 13, fontWeight: "700", color: colors.foreground, marginTop: 12 },
  optionWrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  option: {
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 10,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
  },
  slot: {
    paddingHorizontal: 12,
    paddingVertical: 9,
    borderRadius: 10,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
  },
  optionActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  optionText: { fontSize: 13, fontWeight: "600", color: colors.foreground },
  optionTextActive: { color: colors.primaryFg },
  hint: { fontSize: 13, color: colors.muted },
  search: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 9,
    fontSize: 13,
    color: colors.foreground,
    backgroundColor: colors.card,
  },
  resultRow: {
    paddingVertical: 11,
    paddingHorizontal: 10,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  selectedContact: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    padding: 12,
  },
  error: { color: colors.danger, fontSize: 13, marginTop: 8 },
  submit: {
    margin: 16,
    backgroundColor: colors.primary,
    borderRadius: 12,
    paddingVertical: 14,
    alignItems: "center",
  },
  submitDisabled: { opacity: 0.5 },
  submitText: { color: colors.primaryFg, fontWeight: "700", fontSize: 15 },
  // booking actions
  actBackdrop: { flex: 1, backgroundColor: "rgba(0,0,0,0.4)", justifyContent: "flex-end" },
  actSheet: {
    backgroundColor: colors.card,
    borderTopLeftRadius: 18,
    borderTopRightRadius: 18,
    padding: 18,
    paddingBottom: 32,
  },
  actTitle: { fontSize: 17, fontWeight: "800", color: colors.foreground },
  actSub: { fontSize: 13, color: colors.muted, marginTop: 2 },
  actRow: {
    paddingVertical: 14,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  actRowText: { fontSize: 16, color: colors.foreground, fontWeight: "600" },
});
