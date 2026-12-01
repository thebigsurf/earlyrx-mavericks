/** Patient reminders from a confirmed prescription: dose times, a calendar (.ics) file, WhatsApp text, check-ins. */

export type DoseSlot = "morning" | "afternoon" | "evening" | "night";

export interface ReminderLine {
  name: string;
  slots: string[];
  days: number | null;
  ongoing?: boolean;
  as_needed?: boolean;
  food?: string | null;
}

export const DEFAULT_TIMES: Record<DoseSlot, string> = {
  morning: "08:00",
  afternoon: "14:00",
  evening: "20:00",
  night: "22:00",
};

export const SLOT_ORDER: DoseSlot[] = ["morning", "afternoon", "evening", "night"];

/** "bedtime" folds into night. */
export function toDoseSlot(slot: string): DoseSlot | null {
  if (slot === "bedtime") return "night";
  return (SLOT_ORDER as string[]).includes(slot) ? (slot as DoseSlot) : null;
}

export interface Dose {
  slot: DoseSlot;
  time: string;
  medicines: string[];
  days: number;
}

/** One dose per slot used by any scheduled line; ongoing or unknown-days lines default to 30 days. */
export function buildDoses(lines: ReminderLine[], times: Record<DoseSlot, string> = DEFAULT_TIMES): Dose[] {
  const out: Dose[] = [];
  for (const slot of SLOT_ORDER) {
    const meds = lines.filter((l) => !l.as_needed || l.slots.length > 0).filter((l) => l.slots.some((s) => toDoseSlot(s) === slot));
    if (!meds.length) continue;
    const days = Math.max(...meds.map((l) => (l.ongoing || !l.days ? 30 : l.days)));
    out.push({ slot, time: times[slot], medicines: meds.map((l) => l.name), days });
  }
  return out;
}

const pad = (n: number) => String(n).padStart(2, "0");

function stamp(d: Date): string {
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}T${pad(d.getHours())}${pad(d.getMinutes())}00`;
}

function escapeIcs(text: string): string {
  return text.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\n/g, "\\n");
}

/** Next occurrence of HH:MM at or after `from`. */
export function nextAt(time: string, from: Date): Date {
  const [h, m] = time.split(":").map(Number);
  const d = new Date(from);
  d.setHours(h, m, 0, 0);
  if (d.getTime() < from.getTime()) d.setDate(d.getDate() + 1);
  return d;
}

/** A calendar file: one VEVENT per dose time, repeating daily COUNT=days, with an alarm at the dose time. */
export function buildIcs(doses: Dose[], now: Date = new Date()): string {
  const rows = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//EarlyRx//Dawa Samjho//EN", "CALSCALE:GREGORIAN"];
  doses.forEach((d, i) => {
    const start = nextAt(d.time, now);
    const end = new Date(start.getTime() + 15 * 60000);
    const summary = escapeIcs(`Medicine: ${d.medicines.join(", ")}`);
    rows.push(
      "BEGIN:VEVENT",
      `UID:dawa-${d.slot}-${i}-${stamp(now)}@earlyrx`,
      `DTSTAMP:${stamp(now)}`,
      `DTSTART:${stamp(start)}`,
      `DTEND:${stamp(end)}`,
      `RRULE:FREQ=DAILY;COUNT=${d.days}`,
      `SUMMARY:${summary}`,
      "BEGIN:VALARM",
      "ACTION:DISPLAY",
      `DESCRIPTION:${summary}`,
      "TRIGGER:PT0M",
      "END:VALARM",
      "END:VEVENT",
    );
  });
  rows.push("END:VCALENDAR");
  return rows.join("\r\n") + "\r\n";
}

const SLOT_LABEL: Record<string, Record<DoseSlot, string>> = {
  hi: { morning: "सुबह", afternoon: "दोपहर", evening: "शाम", night: "रात" },
  mr: { morning: "सकाळी", afternoon: "दुपारी", evening: "संध्याकाळी", night: "रात्री" },
  en: { morning: "Morning", afternoon: "Afternoon", evening: "Evening", night: "Night" },
};
const DAYS_WORD: Record<string, string> = { hi: "दिन", mr: "दिवस", en: "days" };
const HEAD: Record<string, string> = {
  hi: "मेरी दवाओं का समय:",
  mr: "माझ्या औषधांची वेळ:",
  en: "My medicine times:",
};

export const slotLabel = (slot: DoseSlot, lang: string) => (SLOT_LABEL[lang] ?? SLOT_LABEL.en)[slot];

export function scheduleText(doses: Dose[], lang: string): string {
  const lines = doses.map((d) => `${slotLabel(d.slot, lang)} ${d.time}: ${d.medicines.join(", ")} (${d.days} ${DAYS_WORD[lang] ?? "days"})`);
  return [HEAD[lang] ?? HEAD.en, ...lines].join("\n");
}

/** Click-to-chat with no number: the patient picks the family member in WhatsApp. */
export const whatsappLink = (text: string) => `https://wa.me/?text=${encodeURIComponent(text)}`;

/** Check-in key per day and slot, e.g. "2026-11-30:morning". */
export const takenKey = (slot: DoseSlot, day: Date = new Date()) =>
  `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}:${slot}`;

const STORE = "earlyrx.patient.taken";

export function loadTaken(): Record<string, boolean> {
  try {
    return JSON.parse(localStorage.getItem(STORE) ?? "{}") as Record<string, boolean>;
  } catch {
    return {};
  }
}

export function saveTaken(taken: Record<string, boolean>): void {
  try {
    localStorage.setItem(STORE, JSON.stringify(taken));
  } catch {
    /* private mode: check-ins just do not persist */
  }
}

/** Milliseconds until each dose today/tomorrow, for in-page reminders. */
export const msUntil = (time: string, now: Date = new Date()) => nextAt(time, now).getTime() - now.getTime();
