import { describe, expect, it } from "vitest";
import { extractPin, matchAlerts, spokenAdvisory, whatsappLink, type PublicAlert } from "./publicAlerts";

const tri = (s: string) => ({ hi: s, mr: s, en: s });
const alert = (pins: string[], areas: string[], sample = false): PublicAlert => ({
  key: pins.join("-"), area: areas[0], areas, pins, group: "diarrhoea", illness: tri("loose motions"),
  since: "2026-11-11", since_text: tri("11 November"), headline: tri("More cases"), advice: { hi: ["x"], mr: ["x"], en: ["x"] },
  health_centre: tri("centre"), go_to: tri("Go"), helplines: [], share_text: tri("Share me & more"), sample,
  sample_note: sample ? tri("Sample data") : {}, published: !sample, published_at: "",
});
const A = alert(["400019", "400022"], ["Matunga", "Sion / Chunabhatti"]);
const B = alert(["400024", "400070"], ["Kurla East / Nehru Nagar", "Kurla West"]);

describe("extractPin", () => {
  it("reads typed, spaced, spoken and Devanagari pins", () => {
    expect(extractPin("400022")).toBe("400022");
    expect(extractPin("pin 400 022")).toBe("400022");
    expect(extractPin("four zero zero zero two two")).toBe("400022");
    expect(extractPin("४०००२२")).toBe("400022");
    expect(extractPin("Sion")).toBeNull();
    expect(extractPin("40002")).toBeNull();
  });
});

describe("matchAlerts", () => {
  it("matches by pin", () => {
    expect(matchAlerts([A, B], "400022")).toEqual([A]);
    expect(matchAlerts([A, B], "400050")).toEqual([]);
  });
  it("matches by area name, case-insensitive, prefix of a word", () => {
    expect(matchAlerts([A, B], "sion")).toEqual([A]);
    expect(matchAlerts([A, B], "Chunabhatti me kya chal raha")).toEqual([A]);
    expect(matchAlerts([A, B], "kurla")).toEqual([B]);
    expect(matchAlerts([A, B], "Bandra")).toEqual([]);
  });
  it("returns nothing for an empty or too-short query", () => {
    expect(matchAlerts([A, B], "")).toEqual([]);
    expect(matchAlerts([A, B], "a b")).toEqual([]);
  });
});

describe("advisory text", () => {
  it("adds the sample note when sample", () => {
    expect(spokenAdvisory(alert(["1"], ["X"], true), "en")).toContain("Sample data");
    expect(spokenAdvisory(A, "en")).not.toContain("Sample");
  });
  it("builds a wa.me link with encoded text", () => {
    expect(whatsappLink(A, "en")).toBe("https://wa.me/?text=Share%20me%20%26%20more");
  });
});
