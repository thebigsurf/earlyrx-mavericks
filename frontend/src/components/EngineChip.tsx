import { Cpu, Volume2 } from "lucide-react";
import type { Health } from "../types";

/** The health field's engine name in plain words. Any other value means the device speaks. */
const VOICES = new Map([["openrouter", "Gemini voice (OpenRouter)"], ["sarvam", "Sarvam Bulbul"], ["gemini", "Gemini speech"]]);

/** Who reads the order and who speaks the reply on this server, in plain words. */
export function engineWords(health: Pick<Health, "offline" | "speech"> | null | undefined): { reader: string; voice: string } {
  const voice = VOICES.get(health?.speech ?? "") ?? "this device's voice";
  return { reader: health && !health.offline ? "EarlyRx rules, then Gemini for hard lines" : "EarlyRx's own rules, no AI call", voice };
}

/** A small line under the mic that answers "what is running right now?" before a judge asks. */
export function EngineChip({ health }: { health: Health | null | undefined }) {
  if (!health) return null;
  const { reader, voice } = engineWords(health);
  return (
    <p className="m-0 flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-xs text-muted" aria-label="What is running on this server">
      <span className="inline-flex items-center gap-1.5">
        <Cpu size={14} aria-hidden="true" /> Reads with: <span className="font-semibold text-text">{reader}</span>
      </span>
      <span className="inline-flex items-center gap-1.5">
        <Volume2 size={14} aria-hidden="true" /> Speaks with: <span className="font-semibold text-text">{voice}</span>
      </span>
    </p>
  );
}
