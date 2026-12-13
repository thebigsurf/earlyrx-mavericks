"""Talk-back: when a line of a spoken order is unclear, ask the chemist a short question by voice and use the answer.

A clerk who can't tell "Dolo" from "Dolo 650" would phone the chemist. EarlyRx asks while the chemist is still
holding the phone: "“dolo” mein kaunsa: Dolo 650 ya Dolo 500?". The answer ("650 wala", "pehla", "Dolo 650",
"haan", "chhodo") is resolved by rules only, against the catalogue, so a product that isn't in the catalogue is never
chosen. The chosen item travels with the order to the distributor, who sees which lines the chemist settled by voice.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, create_model
from rapidfuzz import fuzz

from .catalogue import AMBIGUITY_MARGIN, CONFIDENCE_THRESHOLD, MIN_SUGGEST_UNNAMED, Catalogue, normalise
from .errors import UpstreamError
from .models import Alternative, OrderLine, ParsedOrder
from .order_reader import UNIT_WORDS, safe_to_show
from .spoken import ORDINALS, ordinal, to_latin, tokens, unclear_count, words_to_digits

if TYPE_CHECKING:
    from .gemini import GeminiClient

Lang = Literal["hi", "mr", "en"]
MAX_OPTIONS = 3
# An alternative this close to the top pick is worth offering; further down it is noise.
OPTION_FLOOR = 0.8
CONFIRMED_CONFIDENCE = 0.95


class ClarifyRequest(BaseModel):
    line: OrderLine
    lang: Lang = "hi"
    answer: str | None = Field(default=None, max_length=300)
    # Options already offered for this line, so "pehla" means what the chemist just heard.
    options: list[Alternative] | None = Field(default=None, max_length=MAX_OPTIONS)


class ClarifyResult(BaseModel):
    outcome: Literal["ask", "resolved", "skipped", "removed"]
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
_ALSO = re.compile(r"\b(bhi|bhee|aur|also|plus|and)\b|भी|और|पण|आणि", re.I)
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


# "Dolo mat bhejna", "isko hatao", "cancel": the asked line should not go at all. Not the same as "chhodo" (skip),
# which sends the line for the distributor to check.
_REMOVE = re.compile(r"\b(mat\s+bhej\w*|mat\s+dena|nahi\s+chahiye|nahin\s+chahiye|nai\s+chahiye|hata\s*do|hatao|hata\s*dijiye|"
                     r"cancel|remove|nako\s+pathav\w*|nahi\s+bhejna|don'?t\s+send)\b|मत\s+भेज|नहीं\s+चाहिए|हटा|नको\s+पाठव",
                     re.IGNORECASE)


def _removed_reply(lang: str) -> str:
    return {"hi": "Theek hai, yeh line hata di.", "mr": "ठीक आहे, ही ओळ काढली.",
            "en": "OK, that line is taken off."}.get(lang, "")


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
    for alt in sorted(line.alternatives, key=lambda a: a.score, reverse=True):
        if alt.sku_id in seen or catalogue.get(alt.sku_id) is None or alt.score < OPTION_FLOOR:
            continue
        out.append(_option(catalogue, alt.sku_id, alt.score))
        seen.add(alt.sku_id)
        if len(out) == MAX_OPTIONS:
            break
    return out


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


_LAST_TIME = re.compile(r"\b(last\s+time|same\s+as|pichli\s+baar|pichhli\s+baar|pichle\s+baar|jaisa\s+pehle|"
                        r"wahi\s+jo|jo\s+pichli)\b|पिछली\s+बार|मागच्या\s+वेळी", re.I)


def _pack_counts(answer: str) -> list[tuple[int, str]]:
    """A count is a number right before a unit. Keep the unit so tablets cannot turn into strips."""
    words = words_to_digits(to_latin(words_to_digits(answer))).lower().split()
    words = [w.strip(",.!?।") for w in words]
    return [(int(w), UNIT_WORDS[unit]) for w, unit in zip(words, words[1:]) if w.isdecimal() and unit in UNIT_WORDS]


def _without_names(catalogue: Catalogue, answer: str, sku_ids: list[str]) -> str:
    """The answer with these items' own names taken out. "Amlong 2.5", "Galvus Met 50/500" or "Redotil 10 Sachet" said
    as the choice is a name: its digits are not a fraction, a range or a pack count. A name with more digits or a dash
    run on to it ("Dolo 650-5") is left in, so that still reads as unclear."""
    names: set[str] = set()
    for sku_id in sku_ids:
        if (sku := catalogue.get(sku_id)) is not None:
            names |= {sku.brand, spoken_name(catalogue, sku_id)}
    for name in sorted(names, key=len, reverse=True):
        said = r"\s+".join(re.escape(part) for part in name.split()).replace("/", r"\s*/\s*")
        answer = re.sub(rf"(?<![\w./⁄–−-]){said}(?![\w/⁄–−-]|[.,]\d)", " ", answer, flags=re.I)
    return answer


def _kept_part(answer: str) -> str:
    """ "Dolo 650 nahi, 500" settles on what comes after the last "nahi": the part before it is ruled out."""
    found = list(_NO.finditer(answer))
    if not found:
        return answer
    before, after = answer[:found[-1].start()], answer[found[-1].end():]
    if normalise(_NO.sub(" ", before)) and normalise(after):
        return after.strip(" ,.")
    return answer


def _other_brand(catalogue: Catalogue, answer: str, options: list[Alternative]) -> bool:
    """The answer names a brand none of the options is ("Crocin 650 bhejo" when Dolo was asked about)."""
    offered = {w for o in options for w in re.findall(r"[a-z]+", o.brand.lower())}
    for w in tokens(to_latin(answer)):
        if len(w) < 4 or w in offered or w in _FILLER or w.isdigit():
            continue
        ranked = catalogue.rank(w, limit=1)
        if ranked and catalogue._names_a_brand(w, ranked[0]) and ranked[0].exact:
            return True
    return False


def _pick(catalogue: Catalogue, answer: str, options: list[Alternative], said: str = "") -> Alternative | None:
    """The option the answer names, if exactly one fits; rules only. `said` is the chemist's original word for the
    line: repeating it ("dolo") picks nothing."""
    words = tokens(answer)
    places: list[int] = []
    for i, w in enumerate(words):
        pos = ordinal(w, len(options)) if w in ORDINALS else None
        if i + 1 < len(words) and _NO.fullmatch(words[i + 1]):
            continue  # "pehla nahi, doosra": the first is the one ruled out
        if pos and 1 <= pos <= len(options) and pos not in places:
            places.append(pos)
    if len(places) == 1:
        return options[places[0] - 1]
    if len(places) > 1:
        return None  # "pehla aur doosra": two answers to a one-answer question
    nums = set(_numbers(answer)) - {n for n, _ in _pack_counts(answer)}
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


def _without_people(sku: Any, answer: str) -> str:
    """The chemist's answer as it is kept on the line, which the distributor sees: order words, numbers and the
    product's own words only. "Sunita ke liye 650 wala" keeps "ke liye 650 wala"; a name never goes with the order."""
    own = set(normalise(f"{sku.brand} {sku.strength} {sku.form}").split())
    kept = [w for w in answer.split() if safe_to_show(w) or (normalise(w) and normalise(w) in own)]
    return " ".join(kept)[:80].strip(" ,.")


# How the catalogue check marks a line whose count was never said (it assumes 1).
COUNT_UNSAID = "Quantity was not stated"


def confirmed_line(catalogue: Catalogue, line: OrderLine, sku_id: str, answer: str) -> OrderLine:
    """The line with the chemist's choice applied. The reason says it was settled by voice."""
    sku = catalogue.skus[sku_id]
    # A same-salt swap's answer is EarlyRx's own words ("Same salt: Electral Powder. ..."), kept as they are.
    said = answer.strip()[:120] if answer.startswith("Same salt:") else _without_people(sku, answer)
    count_unsaid = COUNT_UNSAID in (line.reason or "")
    counts = _pack_counts(_without_names(catalogue, _kept_part(answer), [sku_id]))
    if len(counts) == 1:
        count, unit = counts[0]
        if 0 < count <= 500 and unit == (line.unit or sku.unit):
            line = line.model_copy(update={"qty": count})  # "650, paanch patta": the count in the answer wins
            count_unsaid = False
    confirmed = f"Chemist confirmed by voice: “{said}”." if said else "Chemist confirmed by voice."
    line = line.model_copy(update={
        "sku_id": sku.sku_id, "brand": sku.brand, "strength": sku.strength, "form": sku.form,
        "molecule": sku.molecule, "group": sku.group, "unit": line.unit or sku.unit,
        "confidence": max(line.confidence, CONFIRMED_CONFIDENCE), "status": "matched", "alternatives": [],
        "reason": confirmed, "chemist_answer": said or sku.brand,
    })
    if count_unsaid:
        # "650 wala" settles which item, not how many: a count nobody said stays held for a person, never green.
        line = line.model_copy(update={
            "status": "uncertain", "confidence": min(line.confidence, CONFIDENCE_THRESHOLD - 0.05),
            "reason": f"{confirmed} {COUNT_UNSAID}; 1 is assumed."})
    return line


PICK_SYSTEM = """A chemist in India was asked which medicine they meant and answered by voice, in Hindi, Marathi,
English or a mix. Choose the option their answer picks. Answer "unclear" if the answer does not pick exactly one of the
options, if it names something else, if it says both or neither, or if you are not sure. Never guess."""


def _model_pick(gemini: GeminiClient, question: str, answer: str, options: list[Alternative]) -> str | None:
    """Gemini reads an answer the rules could not, but may only return an offered option or "unclear": the response
    schema is an enum of exactly those ids, so it cannot invent a product. (Idea from OpenNyAI Jugalbandi-Manager's
    option parser, Apache 2.0; written here.)"""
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


# "bhej do", "haan de do", "likh do", "भेज दो": send it. The verb "do" is not a count and these words name no option.
_SEND_WORDS = frozenset({"haan", "han", "haa", "ha", "ji", "yes", "ok", "okay", "theek", "thik", "hai", "sahi", "bhej",
                         "bhejo", "bhejna", "bhejdo", "bhejiye", "send", "it", "de", "do", "dedo", "dena", "dijiye",
                         "kar", "karo", "kardo", "likh", "likho", "please", "bhai", "bhaiya", "ho", "pathava", "pathva"})


def _only_send_words(answer: str) -> bool:
    """The answer says only "send it": there is nothing in it for the model to choose an option from."""
    words = tokens(to_latin(answer))
    return bool(words) and all(w in _SEND_WORDS for w in words)


def clarify(catalogue: Catalogue, req: ClarifyRequest, gemini: GeminiClient | None = None) -> ClarifyResult:
    """One turn of the talk-back: with no answer, the question; with an answer, resolve it or ask again."""
    lang = req.lang
    line = req.line
    offered = req.options if req.options is not None else options_for(catalogue, line)
    # Labels are rebuilt from the catalogue, so a client can't put words in EarlyRx's mouth.
    options = [_option(catalogue, o.sku_id, o.score) for o in offered if catalogue.get(o.sku_id) is not None][:MAX_OPTIONS]
    answer = (req.answer or "").strip()

    if not answer:
        return ClarifyResult(outcome="ask", question=_question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)

    if _REMOVE.search(answer):
        return ClarifyResult(outcome="removed", reply=_removed_reply(lang), reply_lang=lang)
    if _LAST_TIME.search(answer):
        # "same as last time": the last order isn't one of the choices here, so ask for the one meant.
        again = {"hi": "Naam boliye. ", "mr": "नाव सांगा. ", "en": "Please say which one. "}.get(lang, "")
        return ClarifyResult(outcome="ask", question=again + _question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)
    said_in_full = answer
    answer = _kept_part(answer)
    if _SKIP.search(answer):
        return ClarifyResult(outcome="skipped", reply=_skipped_reply(lang), reply_lang=lang)
    # With no replacement, "650 nahi" rejects 650. Never let the number picker choose it anyway.
    if _NO.search(answer) and (re.search(r"\bnot\b", answer, re.I) or
                               re.search(r"\d", words_to_digits(answer)) and not _NO.match(answer)):
        return ClarifyResult(outcome="ask", question=_question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)
    # The offered names are taken out first: "Amlong 2.5" or "Galvus Met 50/500" said as the choice is not a count.
    unnamed = _without_names(catalogue, answer, [o.sku_id for o in options])
    counts = _pack_counts(unnamed)
    if unclear_count(unnamed) or len(counts) > 1 or any(
        not 0 < count <= 500 or unit in {"tablet", "case"} or (line.unit and unit != line.unit)
        for count, unit in counts
    ):
        return ClarifyResult(outcome="ask", question=_question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)
    if _BOTH.search(answer) and len(options) > 1:
        both = {"hi": "Ek hi chuniye. ", "mr": "एकच निवडा. ", "en": "Just one, please. "}.get(lang, "")
        return ClarifyResult(outcome="ask", question=both + _question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)

    # Saying the same unclear word again ("dolo") settles nothing: ask again with the same choices.
    bare = " ".join(w for w in tokens(to_latin(answer)) if w not in _FILLER)  # "crocin wala" repeats "crocin"
    repeated = normalise(bare or to_latin(answer)) == normalise(to_latin(line.raw_text))
    fresh = [] if repeated else _fresh(catalogue, answer)
    offered_ids = {o.sku_id for o in options}
    if fresh and _ALSO.search(answer) and not ({f.sku_id for f in fresh} & offered_ids):
        # "Pan 40 bhi das" is more for the order, not an answer about this line: ask this line again, change nothing.
        first = {"hi": "Pehle is line ka jawab dijiye. ", "mr": "आधी या ओळीचे उत्तर द्या. ",
                 "en": "First, this line. "}.get(lang, "")
        return ClarifyResult(outcome="ask", question=first + _question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)
    if options and len(fresh) == 1 and fresh[0].sku_id not in offered_ids and not _NO.search(answer):
        # "Crocin" when Dolo was asked about: a different medicine than the one said. It needs a yes before it counts.
        return ClarifyResult(outcome="ask", question=_question(line.raw_text, fresh, lang), options=fresh,
                             reply_lang=lang)
    if len(fresh) == 1 and fresh[0].sku_id not in offered_ids and not _YES.fullmatch(answer.strip(" .!?")):
        # "nahi, Crocin 650": a clearly named item that wasn't offered beats any number or position in the answer.
        return ClarifyResult(outcome="resolved", line=confirmed_line(catalogue, line, fresh[0].sku_id, said_in_full),
                             options=fresh, reply=_resolved_reply(fresh[0], lang), reply_lang=lang)

    if options and _other_brand(catalogue, answer, options) and not fresh:
        # "Crocin 650 bhejo" when asked about Dolo, and the name didn't settle on one product: never pick by its number.
        again = {"hi": "Phir se boliye. ", "mr": "पुन्हा सांगा. ", "en": "Once more, please. "}.get(lang, "")
        return ClarifyResult(outcome="ask", question=again + _question(line.raw_text, options, lang), options=options,
                             reply_lang=lang)
    chosen = _pick(catalogue, answer, options, line.raw_text) if options else None
    if chosen is None and len(options) == 1 and _YES.search(answer) and not _NO.search(answer):
        chosen = options[0]
    if chosen is not None:
        return ClarifyResult(outcome="resolved", line=confirmed_line(catalogue, line, chosen.sku_id, said_in_full),
                             options=options, reply=_resolved_reply(chosen, lang), reply_lang=lang)

    if len(fresh) == 1 and not _YES.fullmatch(answer.strip(" .!?")):
        return ClarifyResult(outcome="resolved", line=confirmed_line(catalogue, line, fresh[0].sku_id, said_in_full),
                             options=fresh, reply=_resolved_reply(fresh[0], lang), reply_lang=lang)
    if fresh:
        return ClarifyResult(outcome="ask", question=_question(answer, fresh, lang), options=fresh, reply_lang=lang)

    if (gemini is not None and not gemini.offline and options and not repeated and not _NO.search(answer)
            and not _only_send_words(answer)):
        picked = _model_pick(gemini, _question(line.raw_text, options, lang), answer, options)
        if picked is not None:
            option = next(o for o in options if o.sku_id == picked)
            return ClarifyResult(outcome="resolved", line=confirmed_line(catalogue, line, picked, said_in_full),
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


class HeardLine(BaseModel):
    """One line of the read-back the chemist confirmed before sending: the order they agreed to."""

    sku_id: str = Field(min_length=1, max_length=40)
    qty: int = Field(ge=1, le=10000)


def sku_name(catalogue: Catalogue, sku_id: str) -> str:
    sku = catalogue.get(sku_id)
    if sku is None:
        return sku_id
    digits = re.sub(r"\D", "", sku.strength or "")
    return sku.brand if not digits or digits in sku.brand else f"{sku.brand} {sku.strength}"


SLIP_HOLD = "Held on the chemist's slip. Check with the chemist before it goes out."


def held_line(line: OrderLine, hold: dict[str, Any]) -> OrderLine:
    """`line` as the clerk must see it when the chemist's slip held that item: uncertain, with the slip's reason."""
    return line.model_copy(update={
        "status": "uncertain", "confidence": min(line.confidence, CONFIDENCE_THRESHOLD - 0.05),
        "reason": hold.get("reason") or SLIP_HOLD, "raw_text": hold.get("raw_text") or line.raw_text,
        "how": [*line.how, "The chemist's slip held this line when it was sent, so a person looks first."]})


def hold_as_sent(parsed: ParsedOrder, holds: list[dict[str, Any]]) -> ParsedOrder:
    """A split part is saved already read. Reading its text again must not turn a line the chemist's slip held green."""
    by_sku = {h["sku_id"]: h for h in holds}
    if not any(ln.sku_id in by_sku and ln.status == "matched" for ln in parsed.lines):
        return parsed
    return parsed.model_copy(update={"lines": [
        held_line(ln, by_sku[ln.sku_id]) if ln.sku_id in by_sku and ln.status == "matched" else ln
        for ln in parsed.lines]})


def hold_unheard(catalogue: Catalogue, parsed: ParsedOrder, heard: list[dict[str, Any]]) -> ParsedOrder:
    """Only the read-back the chemist confirmed can be billed. A line in the distributor's read that the chemist did not
    hear and confirm is held for the clerk, and anything they confirmed that this read lost is named in the notes."""
    want = Counter((h["sku_id"], int(h["qty"])) for h in heard if catalogue.get(h.get("sku_id")) is not None)
    if not want:
        return parsed
    said = ", ".join(f"{sku_name(catalogue, s)} × {q}" for (s, q), n in want.items() for _ in range(n))
    left = want.copy()
    lines: list[OrderLine] = []
    changed = False
    for ln in parsed.lines:
        key = (ln.sku_id, ln.qty)
        if ln.sku_id and left[key] > 0:
            left[key] -= 1
        elif ln.status == "matched":
            changed = True
            ln = ln.model_copy(update={
                "status": "uncertain", "confidence": min(ln.confidence, CONFIDENCE_THRESHOLD - 0.05),
                "reason": f"Not in the read-back the chemist confirmed ({said}); check before it goes out.",
                "how": [*ln.how, "The chemist heard and confirmed a different order, so a person looks first."]})
        lines.append(ln)
    lost = [f"{sku_name(catalogue, s)} × {q}" for (s, q), n in left.items() for _ in range(n)]
    notes = parsed.notes
    if lost:
        changed = True
        notes = f"{notes} The chemist confirmed {', '.join(lost)} on the read-back, but this read does not have it.".strip()
    if not changed:
        return parsed
    return parsed.model_copy(update={"lines": lines, "notes": notes})
