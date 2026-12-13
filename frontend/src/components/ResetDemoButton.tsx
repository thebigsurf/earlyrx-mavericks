import { useState } from "react";
import { resetDemo } from "../lib/demoReset";

type State = "idle" | "working" | "done" | "failed";

const LABEL: Record<State, string> = {
  idle: "Start the demo fresh",
  working: "Clearing…",
  done: "Demo data cleared",
  failed: "Reset is off on this server",
};

/** Clears demo orders, approvals, audit, ASHA reports and this browser's offline queue, so a rerun starts clean. */
export function ResetDemoButton() {
  const [state, setState] = useState<State>("idle");

  async function run() {
    if (!window.confirm("Clear all demo orders, approvals, audit entries and ASHA reports? Catalogue and outbreak data stay.")) return;
    setState("working");
    try {
      await resetDemo();
      setState("done");
    } catch {
      setState("failed");
    }
  }

  return (
    <button
      type="button"
      data-testid="reset-demo"
      onClick={run}
      disabled={state === "working"}
      className="font-semibold text-accentText underline-offset-2 hover:underline disabled:opacity-60"
      aria-live="polite"
    >
      {LABEL[state]}
    </button>
  );
}
