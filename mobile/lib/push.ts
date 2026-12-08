import { Platform } from "react-native";
import * as Notifications from "expo-notifications";
import Constants from "expo-constants";

import { apiFetch } from "@/lib/api";
import { EAS_PROJECT_ID } from "@/lib/env";

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldPlaySound: true,
    shouldSetBadge: true,
    shouldShowBanner: true,
    shouldShowList: true,
  }),
});

const ANDROID_CHANNEL_ID = "default";

async function ensureAndroidChannel(): Promise<void> {
  if (Platform.OS !== "android") return;
  try {
    await Notifications.setNotificationChannelAsync(ANDROID_CHANNEL_ID, {
      name: "Notifications",
      importance: Notifications.AndroidImportance.HIGH,
      vibrationPattern: [0, 250, 250, 250],
      lightColor: "#475569",
    });
  } catch {
    // channel setup failure is non-fatal - registration just degrades
  }
}

/**
 * Get this device's Expo push token, or null if unavailable (web, simulator, no
 * permission, offline, or no projectId). Never throws.
 */
export async function getExpoPushToken(): Promise<string | null> {
  if (Platform.OS === "web") return null;

  try {
    await ensureAndroidChannel();

    const { status: existing } = await Notifications.getPermissionsAsync();
    let status = existing;
    if (status !== "granted") {
      const req = await Notifications.requestPermissionsAsync();
      status = req.status;
    }
    if (status !== "granted") return null; // user declined - respect it

    const projectId =
      EAS_PROJECT_ID ??
      (Constants?.expoConfig?.extra as { eas?: { projectId?: string } } | undefined)
        ?.eas?.projectId ??
      Constants?.easConfig?.projectId;
    if (!projectId) return null;

    const token = await Notifications.getExpoPushTokenAsync({ projectId });
    return token?.data ?? null;
  } catch {
    // simulator / offline / Expo push service error - degrade silently, retry
    // happens naturally on the next login / app open.
    return null;
  }
}

/**
 * Register this device's push token with the CRM for the active org. Fail-soft:
 * any error (no token, offline, API down, not-yet-deployed endpoint) is
 * swallowed so it can never break the login flow that calls it.
 */
export async function registerDeviceToken(): Promise<void> {
  if (Platform.OS === "web") return;
  try {
    const token = await getExpoPushToken();
    if (!token) return;
    await apiFetch("/api/v1/device-tokens", {
      method: "POST",
      body: JSON.stringify({ expo_push_token: token, platform: Platform.OS }),
    });
  } catch {

  }
}

export async function unregisterDeviceToken(): Promise<void> {
  if (Platform.OS === "web") return;
  try {
    const token = await getExpoPushToken();
    if (!token) return;
    await apiFetch(`/api/v1/device-tokens/${encodeURIComponent(token)}`, {
      method: "DELETE",
    });
  } catch {

  }
}
