"""How EarlyRx decided an order, in plain words, for the "How it decided" panel on the clerk's screen.

Built only from what the pipeline actually did (reader, cache, fallback, guards and the checked lines), so a mentor can
see the logic beyond the model call. Nothing here changes the order.
"""

from __future__ import annotations

from .models import ParsedOrder

_READERS = {
    "offline-rules": "Read on this machine by EarlyRx's own rules: no AI call, works without internet.",
    "offline-sample": "Pre-recorded labelled answer for this demo sample (the live model was off or down).",
    "offline-none": "Live model is off and this file is not a bundled sample, so it was not read.",
    "repeat-last-order": "Recognised \"same as last time\": no speech to read, so no AI call.",
}


def explain_order(parsed: ParsedOrder, *, catalogue_size: int, live: bool, budget_inr: float) -> ParsedOrder:
    steps: list[str] = []
    model = parsed.model or ""
    if model in _READERS:
        steps.append(_READERS[model])
    elif model:
        steps.append(f"Read by {model}" + (" (answer reused from the cache, no new call)." if parsed.cached else "."))
    if parsed.latency_ms:
        steps.append(f"Took {parsed.latency_ms:,} ms.")
    notes = parsed.notes or ""
    if "Same as the last order" in notes:
        steps.append("\"Same as last time\" filled in from the shop's own last order; anything said again overrides it.")
    if "symptom was named" in notes:
        steps.append("A symptom was asked for: EarlyRx never picks a medicine for a symptom, it asks which medicine.")
    if "Nothing that sounds like a medicine" in notes:
        steps.append("Only filler or test words were heard, so no line was made up from them.")
    if parsed.lines:
        steps.append(f"Every product was checked against the {catalogue_size}-item catalogue: the reader can suggest, "
                     "but only a catalogue item can be ordered.")
        counts = {s: sum(1 for ln in parsed.lines if ln.status == s) for s in ("matched", "uncertain", "unknown")}
        steps.append(f"{counts['matched']} green, {counts['uncertain']} to check, {counts['unknown']} not in the "
                     "catalogue. Yellow and red lines wait for a person.")
    learned = sum(1 for ln in parsed.lines if ln.learned)
    if learned:
        steps.append(f"{learned} line{'s' if learned != 1 else ''} used an earlier clerk correction for the same word.")
    if parsed.struck_out:
        steps.append(f"Struck out when the speaker changed their mind: {', '.join(parsed.struck_out)}.")
    if parsed.not_available:
        steps.append("Said to be out of stock, so not ordered: " + ", ".join(parsed.not_available) + ".")
    if live:
        steps.append(f"If the model fails: next model in the fallback chain, then labelled cached answers. Daily AI "
                     f"spend is capped at ₹{budget_inr:,.0f}.")
    else:
        steps.append("Live AI is off here, so nothing was sent to any outside service.")
    return parsed.model_copy(update={"decided": steps})
