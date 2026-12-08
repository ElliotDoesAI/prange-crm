import { Redirect } from "expo-router";

// The root layout's auth gate does the real redirect; this just lands somewhere.
export default function Index() {
  return <Redirect href="/(tabs)" />;
}
