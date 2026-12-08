import React, { useCallback, useEffect, useState } from "react";
import { Alert, Button, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { Stack } from "expo-router";

import { phoneFetch } from "@/lib/phone";
import { apiMessage } from "@/lib/api";
import { colors } from "@/lib/theme";

type NumberRow = { id?: string; phone_number: string };

export default function PhoneNumbersScreen() {
  const [owned, setOwned] = useState<NumberRow[]>([]);
  const [available, setAvailable] = useState<NumberRow[]>([]);
  const [area, setArea] = useState("");
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");

  const load = useCallback(async () => {
    setOwned(await phoneFetch<NumberRow[]>(`/numbers?page=${page}`));
  }, [page]);

  useEffect(() => {
    void load().catch((err) => setStatus(apiMessage(err)));
  }, [load]);

  async function search() {
    setBusy(true);
    try {
      const rows = await phoneFetch<NumberRow[]>(`/numbers/search?area_code=${encodeURIComponent(area)}`);
      setAvailable(rows);
      setStatus(rows.length ? "" : "No numbers available.");
    } catch (err) {
      setStatus(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  function confirm(row: NumberRow, buying: boolean) {
    const verb = buying ? "Order" : "Release";
    const detail = buying ? "The provider may charge your account." : "This removes the number from your account.";
    Alert.alert(`${verb} ${row.phone_number}?`, detail, [
      { text: "Cancel", style: "cancel" },
      { text: verb, onPress: async () => {
        setBusy(true);
        try {
          if (buying) {
            await phoneFetch("/numbers", { method: "POST", body: JSON.stringify({ phone_number: row.phone_number }) });
            setAvailable((items) => items.filter((item) => item.phone_number !== row.phone_number));
            setStatus("Order submitted. Refresh owned numbers to check its status.");
          } else {
            await phoneFetch(`/numbers/${encodeURIComponent(row.id!)}`, { method: "DELETE" });
            setStatus("Number released.");
          }
          await load();
        } catch (err) {
          setStatus(apiMessage(err));
        } finally {
          setBusy(false);
        }
      } },
    ]);
  }

  return <ScrollView contentContainerStyle={styles.container}>
    <Stack.Screen options={{ title: "Phone numbers" }} />
    <Text style={styles.heading}>Find a number</Text>
    <TextInput value={area} onChangeText={setArea} keyboardType="number-pad" maxLength={3}
      accessibilityLabel="US area code" placeholder="US area code" style={styles.input} />
    <Button title="Search" onPress={search} disabled={busy || !/^[2-9][0-9]{2}$/.test(area)} />
    {available.map((row) => <View style={styles.row} key={row.phone_number}>
      <Text>{row.phone_number}</Text><Button title="Order" onPress={() => confirm(row, true)} disabled={busy} />
    </View>)}
    <Text style={styles.heading}>Owned numbers</Text>
    <Button title="Refresh" onPress={() => void load().catch((err) => setStatus(apiMessage(err)))} disabled={busy} />
    {owned.map((row) => <View style={styles.row} key={row.id}>
      <Text>{row.phone_number}</Text><Button title="Release" onPress={() => confirm(row, false)} disabled={busy || !row.id} />
    </View>)}
    <View style={styles.row}>
      <Button title="Previous" onPress={() => setPage(page - 1)} disabled={page <= 1 || busy} />
      <Button title="Next" onPress={() => setPage(page + 1)} disabled={owned.length < 100 || busy} />
    </View>
    {status ? <Text accessibilityLiveRegion="polite">{status}</Text> : null}
  </ScrollView>;
}

const styles = StyleSheet.create({
  container: { padding: 20, gap: 12, backgroundColor: colors.card },
  heading: { color: colors.foreground, fontWeight: "700", fontSize: 18 },
  input: { borderWidth: 1, borderColor: colors.border, padding: 10, borderRadius: 6 },
  row: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
});
