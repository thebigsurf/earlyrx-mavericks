/** Client for /api/counter (Dawa Samjho). Rules and fixed templates on the server; no key needed. */
import type { HearResult, Part, PatientLang } from "./counterFlow";

export type Slot = "morning" | "afternoon" | "evening" | "night" | "bedtime";
export type Food = "after" | "before" | "empty";

export interface RxQuestion {
  field: "name" | "when" | "days" | "amount";
  ask: string;
  ask_en: string;
  options: { label: string; value: string }[];
}

export interface RxLine {
  said: string;
  name: string;
  sku_id: string | null;
  strength: string;
  form: string;
  match: "sure" | "check" | "unknown";
  name_options: string[];
  lasa: string[];
  amount: number | null;
  amount_unit: string | null;
  amount_assumed: boolean;
  slots: Slot[];
  as_needed: boolean;
  condition: "fever" | "pain" | "needed" | null;
  max_per_day: number | null;
  food: Food | null;
  days: number | null;
  days_unknown: boolean;
  ongoing: boolean;
  purpose: string | null;
  questions: RxQuestion[];
}

export interface CardRow {
  key: "purpose" | "when" | "amount" | "food" | "days" | "lasa" | "missing";
  text: string;
}

export interface RxCard {
  number: number;
  name: string;
  slots: Slot[];
  food: Food | null;
  days: number | null;
  ongoing: boolean;
  as_needed: boolean;
  rows: CardRow[];
  speech: string;
  simple: string;
  ask: string;
  lasa: string[];
}

export interface CardsResponse {
  intro: string;
  cards: RxCard[];
  phrases: Record<string, string>;
  chemist_readback: string;
}

export interface Tapped {
  slots: Slot[];
  food: Food | null;
  days: number | null;
  as_needed: boolean;
  ongoing: boolean;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/counter${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("We could not reach the server. Check the connection and try again.");
  }
  const data = (await res.json().catch(() => null)) as unknown;
  if (!res.ok) {
    const d = data as { message?: string; error?: { message?: string } } | null;
    throw new Error(d?.error?.message ?? d?.message ?? "That did not work. Please try again.");
  }
  return data as T;
}

export const parseRx = (text: string) => post<{ lines: RxLine[] }>("/parse", { text });
export const answerRx = (line: RxLine, field: string, value: string) => post<RxLine>("/answer", { line, field, value });
export const cardsFor = (lines: RxLine[], lang: PatientLang) =>
  post<CardsResponse>("/cards", { lines, lang, chemist_lang: "hi" });
export const hear = (lines: RxLine[], index: number, lang: PatientLang, said: string, extra: { confirmed_days?: number; tapped?: Tapped } = {}) =>
  post<HearResult & { parts: Part[] }>("/hear", { lines, index, lang, said, ...extra });

/** Sample prescriptions for judges without a microphone. Same pipeline as speaking them. */
export const RX_SAMPLES: { label: string; lines: string[] }[] = [
  {
    label: "Fever and chest infection",
    lines: ["Augmentin 625 subah shaam khane ke baad paanch din", "Dolo 650 bukhar ho to, din mein teen baar tak"],
  },
  {
    label: "Acidity and allergy (look-alike names)",
    lines: ["Pan 40 subah khali pet saat din", "Montair LC raat ko sone se pehle das din"],
  },
  {
    label: "Sugar and BP, Marathi line",
    lines: ["ग्लायकोमेट 500 सकाळी आणि रात्री जेवणानंतर तीस दिवस", "Telma 40 roz subah ek goli, lagatar"],
  },
  {
    label: "Unclear lines (asked back)",
    lines: ["Azithral 500 din mein ek baar khane se pehle teen din", "Ascoril LS syrup subah shaam"],
  },
];
