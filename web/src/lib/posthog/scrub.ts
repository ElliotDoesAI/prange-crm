// Only these product events can leave the application. No message, URL or identifier is included.
const events = new Set(["application_error", "application_recovered"]);
export function scrubEvent(name: string) {
  return events.has(name) ? name : null;
}
