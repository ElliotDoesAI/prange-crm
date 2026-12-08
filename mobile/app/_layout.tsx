import React, { useEffect, useRef } from "react";
import { ActivityIndicator, View } from "react-native";
import { Stack, useRouter, useSegments } from "expo-router";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { StatusBar } from "expo-status-bar";
import * as Notifications from "expo-notifications";

import { AuthProvider, useAuth } from "@/lib/auth";
import { colors } from "@/lib/theme";
import { registerDeviceToken } from "@/lib/push";

function routeForNotificationData(
  data: Record<string, unknown> | undefined
): string | null {
  if (!data) return null;

  // channel/DM thread (the fanout stamps `event` + `channel_id`).
  const event = data.event;
  if (
    typeof event === "string" &&
    (event === "team_message" || event === "team_dm" || event === "team_mention")
  ) {
    const channelId = data.channel_id;
    if (typeof channelId === "string" && channelId) {
      return `/team/${channelId}`;
    }
    return "/(tabs)/team";
  }
  const conversationId = data.conversation_id;
  if (typeof conversationId === "string" && conversationId) {
    return `/inbox/${conversationId}`;
  }
  const contactId = data.contact_id;
  if (typeof contactId === "string" && contactId) {
    return `/contacts/${contactId}`;
  }
  if (typeof event === "string" && event.startsWith("appointment")) {
    return "/(tabs)/calendar";
  }
  if (event === "lead_created" || event === "hot_lead" || event === "hot_lead_alert") {
    return "/(tabs)/contacts";
  }
  return null;
}

function RootNavigator() {
  const { ready, session, activeOrgId, orgEpoch } = useAuth();
  const segments = useSegments();
  const router = useRouter();

  useEffect(() => {
    if (!ready) return;
    const inAuthGroup = segments[0] === "(auth)";
    if (!session && !inAuthGroup) {
      router.replace("/(auth)/login");
    } else if (session && inAuthGroup) {
      router.replace("/(tabs)");
    }
  }, [ready, session, segments, router]);

  // Once signed in, register this device's push token with the CRM (fail-soft).
  // Org identity is the single re-registration trigger (signOut/switchOrg await
  // unregister first; they do not register themselves).
  useEffect(() => {
    if (ready && session) void registerDeviceToken();
  }, [ready, session, activeOrgId, orgEpoch]);

  // Deep-link a tapped push to its screen. Guarded on a signed-in session so we
  // never push a route under the auth gate. Handles BOTH a tap while running and
  // a COLD START where the app was launched from a notification.
  const handledColdStart = useRef(false);
  useEffect(() => {
    if (!ready || !session) return;

    const navigate = (data: Record<string, unknown> | undefined) => {
      const route = routeForNotificationData(data);
      if (route) router.push(route as never);
    };

    // App launched from a notification while not running.
    if (!handledColdStart.current) {
      handledColdStart.current = true;
      void Notifications.getLastNotificationResponseAsync().then((resp) => {
        const data = resp?.notification.request.content.data as
          | Record<string, unknown>
          | undefined;
        navigate(data);
      });
    }

    // App running / backgrounded → user taps a notification.
    const sub = Notifications.addNotificationResponseReceivedListener((resp) => {
      const data = resp.notification.request.content.data as
        | Record<string, unknown>
        | undefined;
      navigate(data);
    });
    return () => sub.remove();
  }, [ready, session, router]);

  if (!ready) {
    return (
      <View
        style={{
          flex: 1,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: colors.background,
        }}
      >
        <ActivityIndicator color={colors.primary} />
      </View>
    );
  }

  return (
    <Stack screenOptions={{ headerShown: false }}>
      <Stack.Screen name="(auth)" />
      <Stack.Screen name="(tabs)" />
      <Stack.Screen
        name="inbox/[id]"
        options={{ headerShown: true, title: "Conversation" }}
      />
      <Stack.Screen
        name="contacts/[id]"
        options={{ headerShown: true, title: "Contact" }}
      />
      <Stack.Screen
        name="team/[id]"
        options={{ headerShown: true, title: "Team" }}
      />
      <Stack.Screen
        name="jobs/[id]"
        options={{ headerShown: true, title: "Job" }}
      />
    </Stack>
  );
}

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <AuthProvider>
        {/* App chrome (tab headers) is light/white → dark status-bar content.
            The login screen uses a light status bar. */}
        <StatusBar style="dark" />
        <RootNavigator />
      </AuthProvider>
    </SafeAreaProvider>
  );
}
