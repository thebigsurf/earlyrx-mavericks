"""Patient side of Dawa Samjho: answer a patient's own question about their CONFIRMED prescription.

Answers come only from the confirmed Rx lines through fixed templates. The rx_counter safety gate runs first:
emergency -> 108; clinical judgement (stop/skip/double/alcohol/pregnancy/side effects/other medicines) -> ask the
doctor or chemist; a medicine not on the prescription -> say so. No model call, no key."""

from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .catalogue import Catalogue
from .counter_api import check_size
from .errors import BadRequest
from .rx_counter import RxLine, gate, named_medicines, prepare
from .rx_templates import FOOD_WORDS, PHRASES, SLOT_WORDS, PatientLang, num, render_card

AskKind = Literal["emergency", "clinical", "not_in_plan", "silence", "which", "when", "food", "days", "times",
                  "amount", "all"]

router = APIRouter(prefix="/api/patient", tags=["patient"])

_FOOD = re.compile(r"khan[ae]|khali\s*pet|pehle|pahle|baad|\bbad\b|food|meal|empty|jevan|jewan|upashi")
_DAYS = re.compile(r"kitne\s*din|kab\s*tak|how\s*long|how\s*many\s*days|kiti\s*divas|din\s*tak|\bdays\b")
_TIMES = re.compile(r"kitni\s*baa?r|kitne\s*baa?r|how\s*(?:many\s*times|often)|\btimes\b|kiti\s*vel")
_AMOUNT = re.compile(r"kitni\s*goli|kitna\s*le|how\s*much|kiti\s*goli|\bdose\b|kitni\s*ml|chammach")
_WHEN = re.compile(r"\bkab\b|\bwhen\b|kitne\s*baje|\btime\b|samay|kadhi|kevha")

T = {
    "which": {"hi": "आप किस दवा के बारे में पूछ रहे हैं? दवा का नाम बोलिए: {names}।",
              "mr": "कोणत्या औषधाबद्दल विचारत आहात? औषधाचे नाव सांगा: {names}.",
              "en": "Which medicine do you mean? Say its name: {names}."},
    "when": {"hi": "{name}: {slots}।", "mr": "{name}: {slots}.", "en": "{name}: {slots}."},
    "when_prn": {"hi": "{name}: ज़रूरत होने पर ही लीजिए।", "mr": "{name}: गरज असेल तेव्हाच घ्या.",
                 "en": "{name}: take only when needed."},
    "food": {"hi": "{name}: {food} लीजिए।", "mr": "{name}: {food} घ्या.", "en": "{name}: take {food}."},
    "food_none": {"hi": "{name}: पर्ची में खाने का कुछ नहीं लिखा। केमिस्ट से पूछिए।",
                  "mr": "{name}: चिठ्ठीत जेवणाबद्दल काही लिहिलेले नाही. केमिस्टला विचारा.",
                  "en": "{name}: the prescription does not say before or after food. Ask your chemist."},
    "days": {"hi": "{name}: {n} दिन तक लीजिए। बीच में बंद मत कीजिए।",
             "mr": "{name}: {n} दिवस घ्या. मध्येच बंद करू नका.",
             "en": "{name}: take it for {n} days. Do not stop early."},
    "days_ongoing": {"hi": "{name}: रोज़ लेते रहिए, जब तक डॉक्टर बंद न कहें।",
                     "mr": "{name}: डॉक्टर सांगेपर्यंत रोज घेत राहा.",
                     "en": "{name}: keep taking it daily until your doctor says stop."},
    "days_none": {"hi": "{name}: पर्ची में दिन नहीं लिखे। डॉक्टर या केमिस्ट से पूछिए।",
                  "mr": "{name}: चिठ्ठीत दिवस लिहिलेले नाहीत. डॉक्टर किंवा केमिस्टला विचारा.",
                  "en": "{name}: the prescription does not say how many days. Ask your doctor or chemist."},
    "times": {"hi": "{name}: दिन में {n} बार।", "mr": "{name}: दिवसातून {n} वेळा.", "en": "{name}: {n} times a day."},
    "times_max": {"hi": "{name}: ज़रूरत पर, दिन में {n} बार से ज़्यादा नहीं।",
                  "mr": "{name}: गरज असेल तेव्हा, दिवसातून {n} वेळापेक्षा जास्त नाही.",
                  "en": "{name}: only when needed, not more than {n} times a day."},
    "amount": {"hi": "{name}: हर बार {amount}।", "mr": "{name}: प्रत्येक वेळी {amount}.",
               "en": "{name}: {amount} each time."},
}


def _t(key: str, lang: str, **kw: object) -> str:
    return T[key][lang].format(**kw)


def detect_intent(text: str) -> str:
    t = prepare(text or "")
    for name, rx in (("days", _DAYS), ("times", _TIMES), ("amount", _AMOUNT), ("food", _FOOD), ("when", _WHEN)):
        if rx.search(t):
            return name
    return "all"


def pick_line(text: str, lines: list[RxLine], catalogue: Catalogue) -> RxLine | None:
    ids = named_medicines(text, catalogue)
    for line in lines:
        if line.sku_id and line.sku_id in ids:
            return line
    words = set(re.findall(r"[a-z0-9]+", prepare(text or "")))
    for line in lines:
        first = re.findall(r"[a-z0-9]+", line.name.lower())[:1]
        if first and first[0] in words:
            return line
    return lines[0] if len(lines) == 1 else None


def _amount(line: RxLine, lang: PatientLang) -> str | None:
    for row in render_card(line, 1, lang).rows:
        if row.key == "amount":
            return row.text
    return None


def answer_for(line: RxLine, intent: str, lang: PatientLang) -> tuple[str, str]:
    name = line.name
    if intent == "when":
        if line.as_needed and not line.slots:
            return "when", _t("when_prn", lang, name=name)
        if line.slots:
            parts = [SLOT_WORDS[lang][s] for s in line.slots]
            if line.food:
                parts.append(FOOD_WORDS[lang][line.food])
            return "when", _t("when", lang, name=name, slots=", ".join(parts))
    if intent == "food":
        if line.food:
            return "food", _t("food", lang, name=name, food=FOOD_WORDS[lang][line.food])
        return "food", _t("food_none", lang, name=name)
    if intent == "days":
        if line.ongoing:
            return "days", _t("days_ongoing", lang, name=name)
        if line.days:
            return "days", _t("days", lang, name=name, n=num(line.days, lang))
        return "days", _t("days_none", lang, name=name)
    if intent == "times":
        if line.as_needed and line.max_per_day:
            return "times", _t("times_max", lang, name=name, n=num(line.max_per_day, lang))
        if line.slots:
            return "times", _t("times", lang, name=name, n=num(len(line.slots), lang))
    if intent == "amount":
        amt = _amount(line, lang)
        if amt:
            return "amount", _t("amount", lang, name=name, amount=amt)
    return "all", render_card(line, 1, lang).speech


class AskRequest(BaseModel):
    lines: list[RxLine] = Field(max_length=12)
    question: str = Field(default="", max_length=600)
    lang: PatientLang = "hi"


class AskResponse(BaseModel):
    kind: AskKind
    answer: str
    medicine: str | None = None


def ask(body: AskRequest, catalogue: Catalogue) -> AskResponse:
    lang = body.lang
    plan = {ln.sku_id for ln in body.lines if ln.sku_id}
    g = gate(body.question, plan, catalogue)
    if g is not None:
        if g.kind in ("emergency", "clinical", "silence"):
            return AskResponse(kind=g.kind, answer=PHRASES[g.kind][lang])
        if g.kind == "not_in_plan":
            return AskResponse(kind="not_in_plan", answer=PHRASES["not_in_plan"][lang].format(name=g.medicine),
                               medicine=g.medicine)
    line = pick_line(body.question, body.lines, catalogue)
    if line is None:
        return AskResponse(kind="which", answer=_t("which", lang, names=", ".join(ln.name for ln in body.lines)))
    kind, text = answer_for(line, detect_intent(body.question), lang)
    return AskResponse(kind=kind, answer=text, medicine=line.name)  # type: ignore[arg-type]


@router.post("/ask", response_model=AskResponse)
def ask_route(body: AskRequest, request: Request) -> AskResponse:
    if not body.lines:
        raise BadRequest("Add your prescription first.", code="empty")
    check_size(body.lines)
    return ask(body, request.app.state.ctx.catalogue)
