import React from "react";
import { StyleSheet, View } from "react-native";
import { Tabs } from "expo-router";
import {
  LayoutDashboard,
  MessageSquare,
  MessagesSquare,
  Users,
  Target,
  Briefcase,
  Calendar,
  BarChart3,
  CheckSquare,
  ClipboardCheck,
  Settings as SettingsIcon,
} from "lucide-react-native";

import { useAuth } from "@/lib/auth";
import { useTeamAccess } from "@/lib/use-team-access";
import { moduleAllows, clientNavSet } from "@/lib/types";
import { colors } from "@/lib/theme";

const TAB_HREF = {
  conversations: "/dashboard/inbox",
  contacts: "/dashboard/contacts",
  opportunities: "/dashboard/pipeline",
  calendar: "/dashboard/calendars",
  reporting: "/dashboard/reports",
} as const;

export default function TabsLayout() {
  const { me } = useAuth();
  const team = useTeamAccess();
  const clientMode = (me?.is_client ?? false);
  const allowed = clientNavSet(me);

  const showTeam = team.allowed === true && !clientMode;

  // Secondary tabs: in client mode gate on the curated window; otherwise the
  // permission matrix. Home + Settings are never gated.
  const show = (module: keyof typeof TAB_HREF): boolean => {
    if (clientMode) return allowed.has(TAB_HREF[module]);
    return moduleAllows(me, module, "view");
  };

  return (
    <View style={styles.root}>
      <Tabs
        screenOptions={{
          headerShown: false,
          tabBarActiveTintColor: colors.primary,
          tabBarInactiveTintColor: colors.muted,
          tabBarStyle: {
            backgroundColor: colors.card,
            borderTopColor: colors.border,
          },
          tabBarLabelStyle: { fontSize: 11, fontWeight: "600" },
        }}
      >
        <Tabs.Screen
          name="index"
          options={{
            title: "Home",
            tabBarIcon: ({ color, size }) => (
              <LayoutDashboard color={color} size={size} />
            ),
          }}
        />
        <Tabs.Screen
          name="inbox"
          options={{
            title: "Inbox",
            href: show("conversations") ? undefined : null,
            tabBarIcon: ({ color, size }) => (
              <MessageSquare color={color} size={size} />
            ),
          }}
        />
        <Tabs.Screen
          name="team"
          options={{
            title: "Team",
            href: showTeam ? undefined : null,
            tabBarBadge: showTeam && team.unread > 0 ? team.unread : undefined,
            tabBarBadgeStyle: { backgroundColor: colors.primary, color: colors.primaryFg },
            tabBarIcon: ({ color, size }) => (
              <MessagesSquare color={color} size={size} />
            ),
          }}
        />
        <Tabs.Screen
          name="tasks"
          options={{
            title: "Tasks",
            href: clientMode ? null : undefined,
            tabBarIcon: ({ color, size }) => (
              <CheckSquare color={color} size={size} />
            ),
          }}
        />
        <Tabs.Screen
          name="contacts"
          options={{
            title: "Contacts",
            href: show("contacts") ? undefined : null,
            tabBarIcon: ({ color, size }) => <Users color={color} size={size} />,
          }}
        />
        <Tabs.Screen
          name="pipeline"
          options={{
            title: "Pipeline",
            href: show("opportunities") ? undefined : null,
            tabBarIcon: ({ color, size }) => <Target color={color} size={size} />,
          }}
        />
        <Tabs.Screen
          name="my-day"
          options={{
            title: "My Day",
            href: show("opportunities") ? undefined : null,
            tabBarIcon: ({ color, size }) => (
              <ClipboardCheck color={color} size={size} />
            ),
          }}
        />
        <Tabs.Screen
          name="jobs"
          options={{
            title: "Jobs",
            href: show("opportunities") ? undefined : null,
            tabBarIcon: ({ color, size }) => <Briefcase color={color} size={size} />,
          }}
        />
        <Tabs.Screen
          name="calendar"
          options={{
            title: "Calendar",
            href: show("calendar") ? undefined : null,
            tabBarIcon: ({ color, size }) => <Calendar color={color} size={size} />,
          }}
        />
        <Tabs.Screen
          name="reports"
          options={{
            title: "Reports",
            href: show("reporting") ? undefined : null,
            tabBarIcon: ({ color, size }) => (
              <BarChart3 color={color} size={size} />
            ),
          }}
        />
        <Tabs.Screen
          name="settings"
          options={{
            title: "Settings",
            tabBarIcon: ({ color, size }) => (
              <SettingsIcon color={color} size={size} />
            ),
          }}
        />
      </Tabs>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
});
