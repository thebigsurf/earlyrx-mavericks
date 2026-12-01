import { describe, expect, it } from "vitest";
import { buildDoses, buildIcs, DEFAULT_TIMES, msUntil, nextAt, scheduleText, takenKey, toDoseSlot, whatsappLink } from "./reminders";

const LINES = [
  { name: "Augmentin 625 Duo", slots: ["morning", "evening"], days: 5, food: "after" },
  { name: "Dolo 650", slots: [], days: null, as_needed: true },
  { name: "Montair-LC", slots: ["bedtime"], days: 10 },
  { name: "Telma 40", slots: ["morning"], days: null, ongoing: true },
];

describe("reminders", () => {
  it("folds bedtime into night and ignores unknown slots", () => {
    expect(toDoseSlot("bedtime")).toBe("night");
    expect(toDoseSlot("noon")).toBeNull();
  });

  it("builds one dose per used slot with defaults", () => {
    const doses = buildDoses(LINES);
    expect(doses.map((d) => d.slot)).toEqual(["morning", "evening", "night"]);
    expect(doses[0]).toMatchObject({ time: "08:00", medicines: ["Augmentin 625 Duo", "Telma 40"], days: 30 });
    expect(doses[1].days).toBe(5);
    expect(doses[2]).toMatchObject({ time: "22:00", days: 10 });
  });

  it("skips as-needed lines", () => {
    expect(buildDoses([LINES[1]])).toEqual([]);
  });

  it("uses edited times", () => {
    const doses = buildDoses(LINES, { ...DEFAULT_TIMES, morning: "07:30" });
    expect(doses[0].time).toBe("07:30");
  });

  it("next occurrence rolls to tomorrow when passed", () => {
    const now = new Date(2026, 10, 30, 21, 0);
    expect(nextAt("20:00", now).getDate()).toBe(1);
    expect(nextAt("22:00", now).getHours()).toBe(22);
    expect(msUntil("22:00", now)).toBe(3600000);
  });

  it("writes a valid ics with RRULE COUNT and an alarm per dose", () => {
    const ics = buildIcs(buildDoses(LINES), new Date(2026, 10, 30, 7, 0));
    expect(ics.startsWith("BEGIN:VCALENDAR\r\n")).toBe(true);
    expect(ics.trim().endsWith("END:VCALENDAR")).toBe(true);
    expect(ics.match(/BEGIN:VEVENT/g)).toHaveLength(3);
    expect(ics.match(/BEGIN:VALARM/g)).toHaveLength(3);
    expect(ics).toContain("RRULE:FREQ=DAILY;COUNT=5");
    expect(ics).toContain("DTSTART:20261130T080000");
    expect(ics).toContain("SUMMARY:Medicine: Augmentin 625 Duo\\, Telma 40");
  });

  it("writes schedule text in Hindi and a number-free WhatsApp link", () => {
    const text = scheduleText(buildDoses(LINES), "hi");
    expect(text).toContain("सुबह 08:00");
    const link = whatsappLink(text);
    expect(link.startsWith("https://wa.me/?text=")).toBe(true);
    expect(decodeURIComponent(link.split("text=")[1])).toBe(text);
  });

  it("keys check-ins per day and slot", () => {
    expect(takenKey("morning", new Date(2026, 0, 5))).toBe("2026-01-05:morning");
  });
});
