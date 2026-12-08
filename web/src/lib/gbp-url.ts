export interface GbpUrlInput {
  name?: string | null;
  company?: string | null;
  city?: string | null;
  state?: string | null;
  place_id?: string | null;
  google_url?: string | null;
}

export function gbpUrl(lead: GbpUrlInput): string {
  const name = lead.company || lead.name || "";
  const query = encodeURIComponent([name, lead.city, lead.state].filter(Boolean).join(" "));
  const pid = lead.place_id?.trim();
  if (pid?.startsWith("ChIJ")) {
    return `https://www.google.com/maps/search/?api=1&query=${query}&query_place_id=${pid}`;
  }
  const hex = pid?.match(/^0x[0-9a-f]+:0x([0-9a-f]+)$/i);
  if (hex) {
    try {
      return `https://www.google.com/maps?cid=${BigInt("0x" + hex[1]).toString()}`;
    } catch {

    }
  }
  if (lead.google_url) return lead.google_url;
  return `https://www.google.com/maps/search/?api=1&query=${query}`;
}
