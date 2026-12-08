import type { ConfigContext, ExpoConfig } from "expo/config";

export default ({ config }: ConfigContext): ExpoConfig => ({
  ...config,
  name: process.env.APP_NAME?.trim() || "CRM",
  slug: "crm-mobile",
  scheme: "crm-demo",
  version: "1.0.0",
  orientation: "portrait",
  ios: { supportsTablet: true, bundleIdentifier: "com.example.crmdemo" },
  android: { package: "com.example.crmdemo" },
  web: { bundler: "metro" },
  plugins: [
    "expo-router",
    "expo-secure-store",
    ["expo-notifications", { color: "#475569" }],
    ["expo-image-picker", {
      photosPermission: "Attach photos to team messages and job records.",
    }],
  ],
  extra: {
    supabaseUrl: process.env.EXPO_PUBLIC_SUPABASE_URL,
    supabaseAnonKey: process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY,
    telephonyUrl: process.env.EXPO_PUBLIC_TELEPHONY_URL,
    apiUrl: process.env.EXPO_PUBLIC_API_URL,
    eas: { projectId: process.env.EAS_PROJECT_ID },
  },
});
