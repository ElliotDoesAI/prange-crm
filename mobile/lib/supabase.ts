import "react-native-url-polyfill/auto";
import * as SecureStore from "expo-secure-store";
import { createClient, type SupportedStorage } from "@supabase/supabase-js";
import { Platform } from "react-native";

import { SUPABASE_URL, SUPABASE_ANON_KEY } from "@/lib/env";

const CHUNK_SIZE = 1800;

function chunkKey(key: string, i: number): string {
  // SecureStore keys must be alphanumeric/._- ; sanitize the supabase key.
  return `${key}.${i}`.replace(/[^a-zA-Z0-9._-]/g, "_");
}

function safeKey(key: string): string {
  return key.replace(/[^a-zA-Z0-9._-]/g, "_");
}

const SecureStoreAdapter: SupportedStorage = {
  async getItem(key) {
    const base = safeKey(key);
    const head = await SecureStore.getItemAsync(base);
    if (head === null) return null;
    // Non-chunked value (stored directly).
    if (!head.startsWith("__chunks__:")) return head;
    const count = parseInt(head.slice("__chunks__:".length), 10);
    let out = "";
    for (let i = 0; i < count; i++) {
      const part = await SecureStore.getItemAsync(chunkKey(key, i));
      if (part === null) return null;
      out += part;
    }
    return out;
  },
  async setItem(key, value) {
    const base = safeKey(key);
    if (value.length <= CHUNK_SIZE) {
      await SecureStore.setItemAsync(base, value);
      return;
    }
    const count = Math.ceil(value.length / CHUNK_SIZE);
    await SecureStore.setItemAsync(base, `__chunks__:${count}`);
    for (let i = 0; i < count; i++) {
      await SecureStore.setItemAsync(
        chunkKey(key, i),
        value.slice(i * CHUNK_SIZE, (i + 1) * CHUNK_SIZE)
      );
    }
  },
  async removeItem(key) {
    const base = safeKey(key);
    const head = await SecureStore.getItemAsync(base);
    if (head?.startsWith("__chunks__:")) {
      const count = parseInt(head.slice("__chunks__:".length), 10);
      for (let i = 0; i < count; i++) {
        await SecureStore.deleteItemAsync(chunkKey(key, i));
      }
    }
    await SecureStore.deleteItemAsync(base);
  },
};

export const supabase = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
  auth: {
    // On web (expo export --platform web sanity build), SecureStore is unavailable;
    // let supabase-js fall back to its default localStorage there.
    storage: Platform.OS === "web" ? undefined : SecureStoreAdapter,
    autoRefreshToken: true,
    persistSession: true,
    detectSessionInUrl: false,
  },
});
