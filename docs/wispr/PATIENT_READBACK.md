# Dawa Samjho: the patient read-back at the counter

30 Nov 2026. Route: `/chemist/counter` (nav item "Explain to patient · दवा समझो" in the chemist workspace).

## What it does

1. **Language.** The chemist picks the patient's language: Hindi, Marathi or English. Tamil and Bengali are not
   offered: their templates have not had a native review, and a wrong dose sentence is worse than no sentence.
2. **Prescription in.** The chemist speaks one line at a time ("Augmentin 625 subah shaam khane ke baad paanch din"),
   types it, or taps a sample prescription. Rules, not a model, read each line (`backend/app/rx_counter.py`):
   - medicine matched to our 160-brand catalogue with strict bands: sure only with an exact name, or a score of
     0.85+ and a 0.05 lead; 0.70 to 0.85 is "check" with options; below 0.70 the name is not guessed;
   - time words in Hindi, Marathi and English, in Latin or Devanagari (subah/सुबह/सकाळी, dopahar, shaam,
     raat, sone se pehle/झोपण्यापूर्वी), 1-0-1 patterns, "do baar", OD/BD/TDS, "once a day";
   - food rule (khane ke baad/pehle, khali pet, जेवणानंतर), read before time words so "sone se pehle" is never
     "before food";
   - days (paanch din, ek hafta, ek mahina, 5/7, divas), ongoing ("lagatar"), "as needed" ("bukhar ho to",
     "ulti ho to", SOS) with a daily limit ("din mein teen baar tak");
   - spoken self-correction: "5 din nahi 7 din" keeps 7;
   - Indian number words through the shared `spoken.py` (das, दहा, aadhi, dedh, dhai).
3. **Asked back.** An unclear name, a missing time, missing days or a syrup with no ml becomes one question with
   tap options (and the chemist can answer by voice). "Not written" is a valid answer: the patient then hears that
   the days are not written and to ask the chemist. A tablet amount that was not said is shown as "1 tablet (not
   said, check)" and read back as "(maana)".
4. **Chemist confirms.** The whole prescription is read back in counter Hinglish; the chemist says "haan" (or taps).
5. **Patient hears it.** One card at a time, from fixed templates only (`backend/app/rx_templates.py`): "medicine
   number one", the name as printed, what it is for (only for molecules with reviewed wording), when, how many,
   food rule, days. Numbers are words. Look-alike names are said aloud with both names. Play again, a Simpler
   version, and a Slow switch.
6. **Teach-back.** The patient says it back (Web Speech in their language), types it, or taps pictures. Each card
   is scored on time slots, food rule and days: correct, partial, wrong or unclear, with a tick or cross per slot
   and per row. Rules (`frontend/src/lib/counterFlow.ts`): never "wrong" twice in a row (the second miss replays
   calmly); silence is never wrong (one nudge, then pictures); "samajh nahi aaya" explains again more simply;
   a bare "haan" never counts; a days number that differs is read back ("Aapne kaha saat din, sahi hai?") before it
   can count; after three misses the card is marked "needs help" and we move on. "Shaam" and "raat" count as the
   same evening dose.
7. **Out.** A printable slip in the patient's language with time-of-day pictograms (sunrise, sun, sunset, moon,
   bed) and the 108 line, plus a short record for the chemist on screen: "Understood: ..." and "Needs help on X:
   night dose, food rule".

## Safety gate (runs first on everything the patient says, in this order)

1. **Emergency words** in Hindi, Marathi and English (saans nahi, behosh, seene mein dard, chest pain, श्वास घेता
   येत नाही, बेशुद्ध, khoon ki ulti, daura...) -> "108 par call kijiye" with a red Call 108 button. Always wins,
   even inside a question about stopping the medicine.
2. **Clinical-judgement questions** (stop, skip or forgot a dose, double dose, alcohol, pregnancy or breastfeeding,
   side effects, other medicines, a cheaper substitute, changing the dose) -> "doctor ya chemist se poochiye".
   We never substitute.
3. **A medicine not on this prescription** (exact catalogue name, no fuzzy guessing) -> "X aapki parchi mein
   nahi hai".
4. "Samajh nahi aaya" -> explain again, simpler. 5. A bare "haan" -> "say it in your own words".

Timing questions such as "raat ko kaun si dawa?" pass the gate (tested), so the refusal list is not over-broad.

## Keyless

Everything works with no API key: browser speech recognition (hi-IN, mr-IN, en-IN), the browser's voice (a small
note shows when no voice for that language is installed), typing, tap answers and four sample prescriptions. The
existing `speak()` tries the Gemini voice first for Hindi and Marathi when a key is set and falls back at once
when it is not; every spoken line is capped so a browser with no voice never stalls the flow.

## API

`POST /api/counter/parse` (text -> lines), `/answer` (apply a question's answer), `/cards` (lines + language ->
cards, phrases, chemist read-back; refuses while questions remain), `/hear` (patient words or taps -> gate result
or score, or a number check).

## Tests

- `backend/tests/test_rx_counter.py`: 72 tests (17 realistic spoken lines in Hinglish, Devanagari Hindi, Marathi
  and English; questions; templates in 3 languages; teach-back verdicts; number read-back; the gate; API round trip).
- `frontend/src/lib/counterFlow.test.ts`: 13 tests for the teach-back state machine.
- Driven in headless Chromium at 390 px: sample -> questions -> read-back -> haan -> partial answer with marks ->
  number check -> correct -> emergency -> clinical refusal -> slip and chemist record. No console errors, no
  horizontal scroll.

## Limits

- Brand names outside our catalogue are kept as written by the chemist, with no purpose line and no look-alike check.
- Purpose wording exists only for about a dozen molecule families; others say nothing about purpose.
- Recognition alternatives (n-best) are supported by `/hear` but the shared `useListen` hook passes only the top
  result today.
- Tamil and Bengali are not offered. Marathi templates were written in-house and need a native read before a pilot.
- The record lives on screen and in the printout; it is not stored.
