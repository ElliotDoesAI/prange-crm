import React from "react";
import { StyleSheet, Text, View } from "react-native";

import { initialsOf, tintFor } from "@/lib/theme";

export function Avatar({
  name,
  fallback,
  size = 40,
}: {
  name?: string | null;
  fallback?: string | null;
  size?: number;
}) {
  const tint = tintFor(name?.trim() || fallback || "?");
  return (
    <View
      style={[
        styles.base,
        { width: size, height: size, borderRadius: size / 2, backgroundColor: tint.bg },
      ]}
    >
      <Text style={[styles.text, { color: tint.fg, fontSize: size * 0.36 }]}>
        {initialsOf(name, fallback)}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  base: { alignItems: "center", justifyContent: "center" },
  text: { fontWeight: "700" },
});
