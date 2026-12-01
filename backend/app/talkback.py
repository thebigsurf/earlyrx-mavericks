"""Talk-back: when a line of a spoken order is unclear, ask the chemist a short question by voice and use the answer.

A clerk who can't tell "Dolo" from "Dolo 650" would phone the chemist. EarlyRx asks while the chemist is still
holding the phone: "“dolo” mein kaunsa: Dolo 650 ya Dolo 500?". The answer ("650 wala", "pehla", "Dolo 650",
"haan", "chhodo") is resolved by rules only, against the catalogue, so a product that isn't in the catalogue is never
chosen. The chosen item travels with the order to the distributor, who sees which lines the chemist settled by voice.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, create_model
from rapidfuzz import fuzz

from .catalogue import AMBIGUITY_MARGIN, MIN_SUGGEST_UNNAMED, Catalogue, normalise
from .errors import UpstreamError
from .models import Alternative, OrderLine, ParsedOrder
from .spoken import ORDINALS, ordinal, to_latin, tokens, words_to_digits

if TYPE_CHECKING:
    from .gemini import GeminiClient

Lang = Literal["hi", "mr", "en"]
MAX_OPTIONS = 3
# An alternative this close to the top pick is worth offering; further down it is noise.
OPTION_FLOOR = 0.8
FAMILY_FLOOR = 0.7
CONFIRMED_CONFIDENCE = 0.95


class ClarifyRequest(BaseModel):
    line: OrderLine
    lang: Lang = "hi"
    answer: str | None = Field(default=None, max_length=300)
    # Options already offered for this line, so "pehla" means what the chemist just heard.
    options: list[Alternative] | None = Field(default=None, max_length=MAX_OPTIONS)


class ClarifyResult(BaseModel):
    outcome: Literal["ask", "resolved", "skipped"]
    question: str = ""
    options: list[Alternative] = Field(default_factory=list)
    line: OrderLine | None = None
    reply: str = ""
    reply_lang: str = "hi"


class Clarification(BaseModel):
    """What the chemist settled by voice for one line, sent along with the order."""

    raw_text: str = Field(min_length=1, max_length=300)
    sku_id: str | None = Field(default=None, max_length=40)
    answer: str = Field(default="", max_length=300)


_SKIP = re.compile(r"\b(chhodo|chodo|chhod\s*do|rehne\s*do|rahne\s*do|skip|leave\s*it|pata\s*nahi|baad\s*mein|"
                   r"distributor\s*(dekh|check)\w*)\b|छोड़ो|छोड़\s*दो|रहने\s*दो|पता\s*नहीं|राहू\s*दे|सोडा", re.I)
_DEV_EDGE_L, _DEV_EDGE_R = r"(?<![\u0900-\u097F])", r"(?![\u0900-\u097F])"
_YES = re.compile(r"\b(haan|ha|haa|han|ho|yes|yeah|ok|okay|theek|thik|sahi|correct|wahi|vahi)\b|"
                  rf"{_DEV_EDGE_L}(हाँ|हां|हो|ठीक|सही|वही|बरोबर){_DEV_EDGE_R}", re.I)
_NO = re.compile(r"\b(nahi|nahin|nai|no|na|nako|naka|galat|wrong|not)\b|नहीं|नही|नाही|नको|गलत|चूक", re.I)
# "dono" (both) is not one choice: ask again rather than pick the first.
_BOTH = re.compile(r"\b(dono|donon|both|dono\s*hi)\b|दोनों|दोनो|दोन्ही", re.I)


def spoken_name(catalogue: Catalogue, sku_id: str) -> str:
    """How to say an item: "Dolo 650", "ORS Sachet". The strength is added only when another item has the same
    name ("Calpol 120 Suspension" is fine; two plain "Ondem" would become "Ondem 4" and "Ondem 8")."""
    sku = catalogue.skus[sku_id]
    name = re.sub(r"\s*\([^)]*\)", "", sku.brand).strip() or sku.brand
    twins = [s for s in catalogue.skus.values() if s.sku_id != sku_id and s.brand == sku.brand]
    first = re.match(r"\d+(?:\.\d+)?", sku.strength or "")
    if twins and first and first.group(0) not in name:
        return f"{name} {first.group(0)}"
    return name


def _option(catalogue: Catalogue, sku_id: str, score: float) -> Alternative:
    return Alternative(sku_id=sku_id, brand=spoken_name(catalogue, sku_id), score=round(score, 3))


def _label(option: Alternative) -> str:
    return option.brand


def _join(items: list[str], lang: str) -> str:
    word = {"hi": "ya", "mr": "की", "en": "or"}.get(lang, "or")
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} {word} {items[-1]}"


def _question(raw: str, options: list[Alternative], lang: str) -> str:
    raw = raw.strip()[:60]
    if len(options) >= 2:
        opts = _join([_label(o) for o in options], lang)
        return {"hi": f"“{raw}” mein kaunsa: {opts}?",
                "mr": f"“{raw}” साठी कोणते: {opts}?",
                "en": f"For “{raw}”, which one: {opts}?"}.get(lang, f"For “{raw}”, which one: {opts}?")
    if len(options) == 1:
        one = _label(options[0])
        return {"hi": f"“{raw}” matlab {one}, sahi? Haan ya nahi.",
                "mr": f"“{raw}” म्हणजे {one}, बरोबर? हो की नाही.",
                "en": f"By “{raw}”, did you mean {one}? Yes or no."}.get(lang, f"Did you mean {one}? Yes or no.")
    return {"hi": f"“{raw}” samajh nahi aaya. Dawai ka naam phir se boliye, ya “chhodo” boliye.",
            "mr": f"“{raw}” समजले नाही. औषधाचे नाव पुन्हा सांगा, किंवा “सोडा” म्हणा.",
            "en": f"I didn't catch “{raw}”. Say the medicine's name again, or say “skip”."}.get(lang, "")


def _resolved_reply(option: Alternative, lang: str) -> str:
    return {"hi": f"Theek hai, {option.brand}.", "mr": f"ठीक आहे, {option.brand}.",
            "en": f"OK, {option.brand}."}.get(lang, f"OK, {option.brand}.")


def _skipped_reply(lang: str) -> str:
    return {"hi": "Theek hai, yeh line distributor dekh lega.", "mr": "ठीक आहे, ही ओळ वितरक पाहील.",
            "en": "OK, the distributor will check that line."}.get(lang, "")


def _numbers(text: str) -> list[int]:
    """Numbers in a spoken answer, joining "chhe sau pachas" (6 100 50) into 650."""
    words = words_to_digits(to_latin(words_to_digits(text))).split()
    nums = [int(w) for w in re.findall(r"\d+", " ".join(words))]
    out: list[int] = []
    i = 0
    while i < len(nums):
        if i + 1 < len(nums) and nums[i + 1] == 100 and nums[i] < 10:
            value = nums[i] * 100
            i += 2
            if i < len(nums) and nums[i] < 100:
                value += nums[i]
                i += 1
            out.append(value)
        else:
            out.append(nums[i])
            i += 1
    return out


def options_for(catalogue: Catalogue, line: OrderLine) -> list[Alternative]:
    """What to offer the chemist for an unsure line: its own pick first, then near alternatives, at most three."""
    out: list[Alternative] = []
    seen: set[str] = set()
    if line.sku_id and (sku := catalogue.get(line.sku_id)) is not None:
        out.append(_option(catalogue, sku.sku_id, 1.0))
        seen.add(sku.sku_id)
    top = catalogue.get(line.sku_id) if line.sku_id else None
    family = _family_word(catalogue, line)
    for alt in sorted(line.alternatives, key=lambda a: a.score, reverse=True):
        if alt.sku_id in seen or (other := catalogue.get(alt.sku_id)) is None:
            continue
        # Same brand family ("क्रोसिन" heard, Crocin 650 offered) is worth offering a little further down the list.
        same_family = bool(family) and normalise(other.brand).split()[:1] == [family]
        if alt.score < (FAMILY_FLOOR if same_family else OPTION_FLOOR):
            continue
        # Offer only the same medicine: a different molecule (R-Cin for "Crocin") or, when the chemist named the
        # brand, a different brand (Calpol 650 for "Dolo") would read as a swap.
        if top is not None and other.molecule != top.molecule:
            continue
        if family and normalise(other.brand).split()[:1] != [family]:
            continue
        # "dolo 650": the strength was said and fits the pick, so Dolo 500 is not a fair option either.
        if top is not None and (said := _said_strengths(line, top)) and not said & _numbers_of(other):
            continue
        out.append(_option(catalogue, alt.sku_id, alt.score))
        seen.add(alt.sku_id)
        if len(out) == MAX_OPTIONS:
            break
    return out


def _numbers_of(sku: Any) -> set[int]:
    return {int(n) for n in re.findall(r"\d+", f"{sku.brand} {sku.strength}")}


def _said_strengths(line: OrderLine, top: Any) -> set[int]:
    """Strength numbers the chemist said for this line that the picked item has."""
    said = {int(n) for n in re.findall(r"\d+", words_to_digits(to_latin(line.raw_text))) if int(n) >= 50}
    return said & _numbers_of(top)


_HUSH = re.compile(r"^[\s.,!?]*(?:(?:um+|uh+|hm+|er+|erm|aa+|ah+|oh+)[\s.,!?]*)*$", re.I)
_REPEAT_Q = re.compile(r"\b(samajh\s*nahi[n]?\s*aaya|samjha\s*nahi|samjh\s*nahi|phir\s*se|fir\s*se|dobara|dubara|"
                       r"kya\s*bola|kya\s*kaha|repeat|again|once\s*more|pardon)\b|"
                       r"समझ\s*नहीं\s*आया|फिर\s*से|दोबारा|पुन्हा|समजले\s*नाही|परत\s*सांगा", re.I)


def _count_question(catalogue: Catalogue, line: OrderLine, lang: str) -> str:
    from .readback import number_words, part_words  # readback imports this module for spoken_name

    said = line.qty_said or 0
    low, high = number_words(int(said), lang), number_words(int(said) + 1, lang)
    name = spoken_name(catalogue, line.sku_id or "")
    part = part_words(said, line.unit, lang)
    if int(said) < 1:
        return {"hi": f"{name}, {part}. Poora hi jaata hai: {high} bhej doon?",
                "mr": f"{name}, {part}. पूर्णच जाते: {high} पाठवू का?",
                "en": f"{name}, {part}. Only whole packs go: send {high}?"}.get(lang, "")
    return {"hi": f"{name}, {part}. Poore hi jaate hain: {low} ya {high}?",
            "mr": f"{name}, {part}. पूर्णच जातात: {low} की {high}?",
            "en": f"{name}, {part}. Only whole packs go: {low} or {high}?"}.get(lang, "")


def _clarify_count(catalogue: Catalogue, line: OrderLine, answer: str, lang: str) -> ClarifyResult:
    """Ask, or settle, the whole count for a part count the chemist said ("dedh dabba": 1 or 2?)."""
    question = _count_question(catalogue, line, lang)
    if not answer or _HUSH.fullmatch(answer) or _REPEAT_Q.search(answer):
        return ClarifyResult(outcome="ask", question=question, reply_lang=lang)
    if _SKIP.search(answer):
        return ClarifyResult(outcome="skipped", reply=_skipped_reply(lang), reply_lang=lang)
    said = line.qty_said or 0
    low, high = int(said), int(said) + 1
    words = tokens(to_latin(answer))
    nums = [n for n in _numbers(answer) if 0 < n <= 999] or ([2] if "do" in words else [])
    qty: int | None = None
    if len(set(nums)) == 1:
        qty = nums[0]
    elif low < 1 and _YES.search(answer) and not _NO.search(answer):
        qty = high
    else:
        pos = next((ordinal(w, 2) for w in words if w in ORDINALS), None)
        qty = {1: low, 2: high}.get(pos or 0) if low >= 1 else None
    if qty is None:
        again = {"hi": "Phir se boliye. ", "mr": "पुन्हा सांगा. ", "en": "Once more, please. "}.get(lang, "")
        return ClarifyResult(outcome="ask", question=again + question, reply_lang=lang)
    from .readback import count_words

    name = spoken_name(catalogue, line.sku_id or "")
    settled = line.model_copy(update={
        "qty": qty, "qty_said": None, "status": "matched",
        "confidence": max(line.confidence, CONFIRMED_CONFIDENCE),
        "reason": f"Chemist confirmed the count by voice: “{answer.strip()[:80]}”.",
        "chemist_answer": line.chemist_answer or answer.strip()[:80],
    })
    reply = {"hi": f"Theek hai, {name}, {count_words(qty, line.unit, 'hi')}.",
             "mr": f"ठीक आहे, {name}, {count_words(qty, line.unit, 'mr')}.",
             "en": f"OK, {name}, {count_words(qty, line.unit, 'en')}."}.get(lang, "")
    return ClarifyResult(outcome="resolved", line=settled, reply=reply, reply_lang=lang)


def _family_word(catalogue: Catalogue, line: OrderLine) -> str | None:
    """The brand's first word when the chemist clearly said it ("crocin", "क्रोसिन" for Crocin Advance), else None."""
    sku = catalogue.get(line.sku_id) if line.sku_id else None
    if sku is None:
        return None
    brand_first = normalise(sku.brand).split()[:1]
    said_first = normalise(to_latin(line.raw_text)).split()[:1]
    if not brand_first or not said_first:
        return None
    b, w = brand_first[0], said_first[0]
    if w == b or (len(_sound(b)) >= 3 and _sound(w) == _sound(b)) or fuzz.ratio(w, b) >= 80:
        return b
    return None


def _names_something(catalogue: Catalogue, latin: str) -> bool:
    """The answer really names a medicine ("Dolo 500"), not an ordinary word that happens to look like one."""
    ranked = catalogue.rank(latin, limit=1)
    return bool(ranked) and catalogue._names_a_brand(latin, ranked[0])


_FILLER = frozenset({"wala", "wali", "wale", "vala", "vali", "vale", "haan", "han", "ha", "ji", "yes", "wo", "woh", "vo",
                     "yeh", "ye", "chahiye", "de", "dena", "bhai", "hi"})


def _sound(word: str) -> str:
    """A rough sound key, so a Devanagari "एडवांस" (edavans) still meets "advance": consonants only, c/k and w/v merged."""
    w = word.lower()
    for a, b in (("ph", "f"), ("sh", "s"), ("ce", "se"), ("ci", "si"), ("ck", "k"), ("c", "k"), ("q", "k"),
                 ("x", "ks"), ("w", "v"), ("z", "j")):
        w = w.replace(a, b)
    w = re.sub(r"[aeiouyh]", "", w)
    return re.sub(r"(.)\1+", r"\1", w)


def _by_distinct_word(answer: str, options: list[Alternative]) -> Alternative | None:
    """ "advance wala" picks Crocin Advance: a word of one option's name that the other options don't share."""
    names = [set(re.findall(r"[a-z]+", o.brand.lower())) for o in options]
    common = set.intersection(*names) if names else set()
    heard = tokens(to_latin(answer))
    hits: set[int] = set()
    for i, w in enumerate(heard):
        if w in _FILLER or (i + 1 < len(heard) and _NO.fullmatch(heard[i + 1])):
            continue
        for k, name in enumerate(names):
            for d in name - common:
                if w == d or (len(_sound(d)) >= 3 and _sound(w) == _sound(d)):
                    hits.add(k)
    return options[hits.pop()] if len(hits) == 1 else None


def _pick(catalogue: Catalogue, answer: str, options: list[Alternative], said: str = "") -> Alternative | None:
    """The option the answer names, if exactly one fits; rules only. `said` is the chemist's original word for the
    line: repeating it ("dolo") picks nothing."""
    words = tokens(answer)
    for i, w in enumerate(words):
        pos = ordinal(w, len(options)) if w in ORDINALS else None
        if i + 1 < len(words) and _NO.fullmatch(words[i + 1]):
            continue  # "pehla nahi, doosra": the first is the one ruled out
        if pos and 1 <= pos <= len(options):
            return options[pos - 1]
    nums = set(_numbers(answer))
    if nums:
        by_number = [o for o in options if nums & {int(n) for n in re.findall(r"\d+", o.brand)}]
        if len(by_number) == 1:
            return by_number[0]
    if (by_word := _by_distinct_word(answer, options)) is not None:
        return by_word
    latin = to_latin(answer)
    bare = " ".join(w for w in tokens(latin) if w not in _FILLER)  # "crocin wala" only repeats "crocin"
    if normalise(bare) and normalise(bare) != normalise(to_latin(said)):
        scored = sorted(((catalogue._score_sku(latin, o.sku_id), o) for o in options), key=lambda x: x[0], reverse=True)
        if scored and scored[0][0] >= MIN_SUGGEST_UNNAMED and (
            len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.05
        ) and _names_something(catalogue, latin):
            # A plain "haan" should not be read as a name; it must actually resemble the option.
            if not (_YES.search(answer) and len(words) <= 2):
                return scored[0][1]
    return None


def _fresh(catalogue: Catalogue, answer: str) -> list[Alternative]:
    """The chemist named something new ("nahi, Crocin"): rank it against the whole catalogue."""
    latin = words_to_digits(to_latin(_YES.sub(" ", _NO.sub(" ", answer))))
    if not normalise(latin):
        return []
    ranked = catalogue.rank(latin, limit=5)
    if not ranked or ranked[0].score < MIN_SUGGEST_UNNAMED or not catalogue._names_a_brand(latin, ranked[0]):
        return []
    top = ranked[0]
    clear = top.exact or len(ranked) == 1 or top.score - ranked[1].score >= AMBIGUITY_MARGIN
    keep = [top] if clear else [c for c in ranked if top.score - c.score < 0.08][:MAX_OPTIONS]
    return [_option(catalogue, c.sku_id, c.score) for c in keep]


def _same_family(catalogue: Catalogue, raw_text: str, sku_id: str) -> bool:
    """True when the item's brand shares a word with what the chemist first said ("crocin" and Crocin 650)."""
    sku = catalogue.get(sku_id)
    if sku is None:
        return False
    said = {w for w in tokens(normalise(to_latin(raw_text))) if len(w) >= 3 and not w.isdigit()}
    brand = [w for w in tokens(normalise(sku.brand)) if len(w) >= 3 and not w.isdigit()]
    return any(fuzz.ratio(w, b) >= 80 for w in said for b in brand)


def confirmed_line(catalogue: Catalogue, line: OrderLine, sku_id: str, answer: str) -> OrderLine:
    """The line with the chemist's choice applied. The reason says it was settled by voice."""
    sku = catalogue.skus[sku_id]
    said = answer.strip()[:80]
    return line.model_copy(update={
        "sku_id": sku.sku_id, "brand": sku.brand, "strength": sku.strength, "form": sku.form,
        "molecule": sku.molecule, "group": sku.group, "unit": line.unit or sku.unit,
        # A part count ("dedh dabba") is still to settle, so the line is asked once more, about the count only.
        "confidence": max(line.confidence, CONFIRMED_CONFIDENCE),
        "status": "uncertain" if line.qty_said is not None else "matched", "alternatives": [],
        "reason": f"Chemist confirmed by voice: “{said}”." if said else "Chemist confirmed by voice.",
        "chemist_answer": said or sku.brand,
    })


PICK_SYSTEM = """A chemist in India was asked which medicine they meant and answered by voice, in Hindi, Marathi,
English or a mix. Choose the option their answer picks. Answer "unclear" if the answer does not pick exactly one of the
options, if it names something else, if it says both or neither, or if you are not sure. Never guess."""


def _model_pick(gemini: GeminiClient, question: str, answer: str, options: list[Alternative]) -> str | None:
    """Gemini reads an answer the rules could not, but may only return an offered option or "unclear": the response
    schema is an enum of exactly those ids, so it cannot invent a product."""
    ids = [o.sku_id for o in options]
    choice_type: Any = Literal[(*ids, "unclear")]  # type: ignore[valid-type]
    pick_model = create_model("OptionPick", choice=(choice_type, ...))
    listed = "\n".join(f"{o.sku_id}: {o.brand}" for o in options)
    prompt = f"Question asked: {question}\nOptions:\n{listed}\n\nThe chemist answered: {answer[:300]}"
    try:
        result = gemini.generate_structured(gemini.settings.model_fast, prompt, pick_model, system=PICK_SYSTEM,
                                            thinking="minimal", job="talkback_pick", max_output_tokens=64,
                                            deadline_s=6)
        choice = str(pick_model.model_validate(result.json()).choice)  # type: ignore[attr-defined]
    except (UpstreamError, ValueError):
        return None
    return choice if choice in ids else None


def clarify(catalogue: Catalogue, req: ClarifyRequest, gemini: GeminiClient | None = None) -> ClarifyResult:
    """One turn of the talk-back: with no answer, the question; with an answer, resolve it or ask again."""
    lang = req.lang
    line = req.line
    offered = req.options if req.options is not None else options_for(catalogue, line)
    # Labels are rebuilt from the catalogue, so a client can't put words in EarlyRx's mouth.
    options = [_option(catalogue, o.sku_id, o.score) for o in offered if catalogue.get(o.sku_id) is not None][:MAX_OPTIONS]
    answer = (req.answer or "").strip()
    if line.qty_said is not None and line.sku_id and catalogue.get(line.sku_id) is not None and len(options) <= 1:
        return _clarify_count(catalogue, line, answer, lang)

    # Silence, filler or "samajh nahi aaya" is never an answer: ask the same question again.
    if not answer or _HUSH.fullmatch(answer) or _REPEAT_Q.search(answer):
        return ClarifyResult(outcome="ask", question=_question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)

    if _SKIP.search(answer):
        return ClarifyResult(outcome="skipped", reply=_skipped_reply(lang), reply_lang=lang)
    if _BOTH.search(answer) and len(options) > 1:
        both = {"hi": "Ek hi chuniye. ", "mr": "एकच निवडा. ", "en": "Just one, please. "}.get(lang, "")
        return ClarifyResult(outcome="ask", question=both + _question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)

    # Saying the same unclear word again ("dolo") settles nothing: ask again with the same choices.
    bare = " ".join(w for w in tokens(to_latin(answer)) if w not in _FILLER)  # "crocin wala" repeats "crocin"
    repeated = normalise(bare or to_latin(answer)) == normalise(to_latin(line.raw_text))
    fresh = [] if repeated else _fresh(catalogue, answer)
    offered_ids = {o.sku_id for o in options}
    if options and fresh and not _NO.search(answer):
        # A medicine that was not offered is only taken when it is the same family as the line ("Crocin 650" for
        # "crocin"), or when the chemist rejects the offer first ("nahi, Dolo"). "Dolo" to a Crocin question is
        # asked again, never swapped in.
        fresh = [f for f in fresh if f.sku_id in offered_ids or _same_family(catalogue, line.raw_text, f.sku_id)]
    if len(fresh) == 1 and fresh[0].sku_id not in offered_ids and not _YES.fullmatch(answer.strip(" .!?")):
        # "nahi, Crocin 650": a clearly named item that wasn't offered beats any number or position in the answer.
        return ClarifyResult(outcome="resolved", line=confirmed_line(catalogue, line, fresh[0].sku_id, answer),
                             options=fresh, reply=_resolved_reply(fresh[0], lang), reply_lang=lang)

    chosen = _pick(catalogue, answer, options, line.raw_text) if options else None
    if chosen is None and len(options) == 1 and _YES.search(answer) and not _NO.search(answer):
        chosen = options[0]
    if chosen is not None:
        return ClarifyResult(outcome="resolved", line=confirmed_line(catalogue, line, chosen.sku_id, answer),
                             options=options, reply=_resolved_reply(chosen, lang), reply_lang=lang)

    if len(fresh) == 1 and not _YES.fullmatch(answer.strip(" .!?")):
        return ClarifyResult(outcome="resolved", line=confirmed_line(catalogue, line, fresh[0].sku_id, answer),
                             options=fresh, reply=_resolved_reply(fresh[0], lang), reply_lang=lang)
    if fresh:
        return ClarifyResult(outcome="ask", question=_question(answer, fresh, lang), options=fresh, reply_lang=lang)

    if gemini is not None and not gemini.offline and options and not repeated and not _NO.search(answer):
        picked = _model_pick(gemini, _question(line.raw_text, options, lang), answer, options)
        if picked is not None:
            option = next(o for o in options if o.sku_id == picked)
            return ClarifyResult(outcome="resolved", line=confirmed_line(catalogue, line, picked, answer),
                                 options=options, reply=_resolved_reply(option, lang), reply_lang=lang)

    if _NO.search(answer):
        # "nahi" with nothing else: drop the offered pick and ask for the name.
        return ClarifyResult(outcome="ask", question=_question(line.raw_text, [], lang), options=[], reply_lang=lang)
    again = {"hi": "Phir se boliye. ", "mr": "पुन्हा सांगा. ", "en": "Once more, please. "}.get(lang, "")
    return ClarifyResult(outcome="ask", question=again + _question(line.raw_text, options, lang), options=options,
                         reply_lang=lang)


def needs_question(line: OrderLine) -> bool:
    return line.status != "matched"


def apply_clarifications(catalogue: Catalogue, parsed: ParsedOrder, clarifications: list[Clarification]) -> ParsedOrder:
    """Apply what the chemist settled by voice to the distributor's parse of the same words. Each answer is used once,
    on the line whose wording matches; a line the chemist chose to skip stays as the parser left it."""
    pending = [c for c in clarifications if c.sku_id and catalogue.get(c.sku_id) is not None]
    if not pending:
        return parsed
    lines = list(parsed.lines)
    for i, line in enumerate(lines):
        if not pending:
            break
        key = normalise(to_latin(line.raw_text))
        best = max(pending, key=lambda c: fuzz.ratio(key, normalise(to_latin(c.raw_text))))
        if fuzz.ratio(key, normalise(to_latin(best.raw_text))) < 85:
            continue
        pending.remove(best)
        lines[i] = confirmed_line(catalogue, line, best.sku_id or "", best.answer)
    return parsed.model_copy(update={"lines": lines})
