import Constants from "expo-constants";

interface Extra {
  supabaseUrl: string;
  supabaseAnonKey: string;
  apiUrl: string;
  telephonyUrl?: string;
  eas?: { projectId?: string };
}

const extra = (Constants.expoConfig?.extra ?? {}) as Partial<Extra>;

function required(value: string | undefined, variable: string): string {
  if (!value?.trim()) throw new Error(`Set ${variable} in your Expo environment.`);
  return value.trim();
}

export const SUPABASE_URL = required(extra.supabaseUrl, "EXPO_PUBLIC_SUPABASE_URL");
export const SUPABASE_ANON_KEY = required(extra.supabaseAnonKey, "EXPO_PUBLIC_SUPABASE_ANON_KEY");
export const API_URL = required(extra.apiUrl, "EXPO_PUBLIC_API_URL").replace(/\/$/, "");
export const EAS_PROJECT_ID = extra.eas?.projectId;

export const APP_NAME = Constants.expoConfig?.name ?? "CRM";

export const PHONE_URL = extra.telephonyUrl?.trim().replace(/\/$/, "");
