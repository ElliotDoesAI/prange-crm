import { scrubEvent } from "./posthog/scrub";
export async function reportApplicationEvent(name: string) {
  const key = process.env.NEXT_PUBLIC_POSTHOG_KEY;
  const host = process.env.NEXT_PUBLIC_POSTHOG_HOST;
  const event = scrubEvent(name);
  if (!key || !host || !event) return;
  try {
    const url = new URL("/capture/", host);
    if (url.protocol !== "https:") return;
    await fetch(url, {
      method: "POST",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      keepalive: true,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        api_key: key,
        event,
        properties: {
          distinct_id: "application",
          $process_person_profile: false,
          $geoip_disable: true,
        },
      }),
    });
  } catch {
    /* Optional reporting must not interrupt error recovery. */
  }
}
