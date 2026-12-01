/** Public health advisories: fetch, and match a typed or spoken pin code / area name to alert cards. */

export type AdvisoryLang = "hi" | "mr" | "en";

export interface PublicAlert {
  key: string;
  area: string;
  areas: string[];
  pins: string[];
  group: string;
  illness: Record<AdvisoryLang, string>;
  since: string;
  since_text: Record<AdvisoryLang, string>;
  headline: Record<AdvisoryLang, string>;
  advice: Record<AdvisoryLang, string[]>;
  health_centre: Record<AdvisoryLang, string>;
  go_to: Record<AdvisoryLang, string>;
  helplines: { number: string; label: Record<AdvisoryLang, string> }[];
  share_text: Record<AdvisoryLang, string>;
  sample: boolean;
  sample_note: Partial<Record<AdvisoryLang, string>>;
  published: boolean;
  published_at: string;
}

const BASE = "";

export async function fetchPublicAlerts(): Promise<PublicAlert[]> {
  const res = await fetch(`${BASE}/api/public/alerts`);
  if (!res.ok) throw new Error("Could not load alerts");
  return (await res.json()) as PublicAlert[];
}

export async function fetchPublicPreview(id: string): Promise<PublicAlert> {
  const res = await fetch(`${BASE}/api/officer/alerts/${encodeURIComponent(id)}/public-preview`);
  if (!res.ok) throw new Error("Could not load the preview");
  return (await res.json()) as PublicAlert;
}

export async function publishAlert(id: string, by: string): Promise<PublicAlert> {
  const res = await fetch(`${BASE}/api/officer/alerts/${encodeURIComponent(id)}/publish`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ published_by: by || "Health officer" }),
  });
  if (!res.ok) throw new Error(res.status === 409 ? "Only a confirmed alert can be published." : "Could not publish.");
  return (await res.json()) as PublicAlert;
}

const DIGITS: Record<string, string> = {
  "०": "0", "१": "1", "२": "2", "३": "3", "४": "4", "५": "5", "६": "6", "७": "7", "८": "8", "९": "9",
};
const WORDS: Record<string, string> = {
  zero: "0", oh: "0", one: "1", two: "2", three: "3", four: "4", five: "5", six: "6", seven: "7", eight: "8", nine: "9",
  shunya: "0", ek: "1", do: "2", teen: "3", char: "4", chaar: "4", paanch: "5", panch: "5", chhe: "6", che: "6",
  saat: "7", aath: "8", nau: "9",
  शून्य: "0", एक: "1", दो: "2", तीन: "3", चार: "4", पांच: "5", पाँच: "5", छह: "6", सात: "7", आठ: "8", नौ: "9",
};

/** Pull a 6-digit pin out of typed or spoken text ("400 022", "four zero zero zero two two", "४०००२२"). */
export function extractPin(text: string): string | null {
  const mapped = text
    .toLowerCase()
    .replace(/\p{Nd}/gu, (d) => DIGITS[d] ?? d)
    .split(/[\s,.-]+/)
    .map((w) => WORDS[w] ?? w)
    .join(" ");
  const run = mapped.replace(/(\d)\s+(?=\d)/g, "$1");
  const m = run.match(/\d{6}/);
  return m ? m[0] : null;
}

const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{M}\p{N} ]+/gu, " ").replace(/\s+/g, " ").trim();

/** Alerts for a pin code or an area name (any word of 3+ letters matching an area). Empty query = nothing. */
export function matchAlerts(alerts: PublicAlert[], query: string): PublicAlert[] {
  const q = query.trim();
  if (!q) return [];
  const pin = extractPin(q);
  if (pin) return alerts.filter((a) => a.pins.includes(pin));
  const words = norm(q).split(" ").filter((w) => w.length >= 3);
  if (!words.length) return [];
  return alerts.filter((a) =>
    a.areas.some((area) => {
      const n = norm(area);
      return words.some((w) => n.split(" ").some((part) => part.startsWith(w)));
    }),
  );
}

/** The text read aloud by "Listen": headline, advice, where to go. */
export function spokenAdvisory(a: PublicAlert, lang: AdvisoryLang): string {
  return [a.headline[lang], ...a.advice[lang], a.go_to[lang], a.sample ? a.sample_note[lang] ?? "" : ""]
    .filter(Boolean)
    .join(" ");
}

export function whatsappLink(a: PublicAlert, lang: AdvisoryLang): string {
  return `https://wa.me/?text=${encodeURIComponent(a.share_text[lang])}`;
}

export const SAMPLE_PINS = ["400022", "400019", "400024", "400050"];
