import { describe, expect, it } from "vitest";
import { engineWords } from "./EngineChip";

describe("engineWords", () => {
  it("says the rules reader and the device voice when no key is set", () => {
    expect(engineWords({ offline: true, speech: "browser" })).toEqual({ reader: "EarlyRx's own rules, no AI call", voice: "this device's voice" });
    expect(engineWords({ offline: true })).toEqual({ reader: "EarlyRx's own rules, no AI call", voice: "this device's voice" }); // an older server
  });
  it("names the speech engine, and still says rules when the key is used for speech only", () => {
    expect(engineWords({ offline: true, speech: "sarvam" })).toEqual({ reader: "EarlyRx's own rules, no AI call", voice: "Sarvam Bulbul" });
    expect(engineWords({ offline: false, speech: "gemini" })).toEqual({ reader: "EarlyRx rules, then Gemini for hard lines", voice: "Gemini speech" });
    expect(engineWords({ offline: true, speech: "openrouter" })).toEqual({ reader: "EarlyRx's own rules, no AI call", voice: "Gemini voice (OpenRouter)" });
    expect(engineWords({ offline: true, speech: "toString" }).voice).toBe("this device's voice"); // an engine this build does not know
  });
});
