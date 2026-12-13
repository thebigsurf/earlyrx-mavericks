"""HTTP routes for Dawa Samjho (the patient read-back at the counter). Rules and fixed templates only: no key, no
model call, so these are cheap and not rate-limited like the Gemini paths."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .catalogue import Catalogue
from .errors import BadRequest
from .rx_counter import (
    Part,
    RxLine,
    Slot,
    Food,
    Verdict,
    answer_question,
    best_of,
    gate,
    parse_line,
    score_teachback,
    Schedule,
    split_lines,
    check_line,
)
from .rx_templates import PHRASES, Card, PatientLang, chemist_readback, num, phrases, render_card

HearKind = Literal["silence", "emergency", "clinical", "not_in_plan", "confused", "only_yes", "score",
                   "number_check"]

router = APIRouter(prefix="/api/counter", tags=["counter"])
MAX_LINES = 12
MAX_CHARS = 600
# What a client may post back. The page never holds more than a prescription's worth of lines, and one line with its
# questions is well under 2 KB; anything far beyond that is not a prescription and is refused before any matching.
MAX_LINES_IN = 50
MAX_LINE_BYTES = 8000


def _catalogue(request: Request) -> Catalogue:
    return request.app.state.ctx.catalogue


def check_size(lines: list[RxLine]) -> None:
    """Refuse an oversized line: these routes need no sign-in, so nothing unbounded reaches the matcher."""
    if any(len(line.model_dump_json()) > MAX_LINE_BYTES for line in lines):
        raise BadRequest("That medicine line is too long.", code="too_long")


class ParseRequest(BaseModel):
    text: str = Field(max_length=4000)


class ParseResponse(BaseModel):
    lines: list[RxLine]


class AnswerRequest(BaseModel):
    line: RxLine
    field: str = Field(max_length=40)
    value: str = Field(max_length=200)


class CardsRequest(BaseModel):
    lines: list[RxLine] = Field(max_length=MAX_LINES_IN)
    lang: PatientLang = "hi"
    chemist_lang: str = Field(default="hi", max_length=10)


class CardsResponse(BaseModel):
    intro: str
    cards: list[Card]
    phrases: dict[str, str]
    chemist_readback: str


class Tapped(BaseModel):
    slots: list[Slot] = Field(default_factory=list)
    food: Food | None = None
    days: int | None = None
    as_needed: bool = False
    ongoing: bool = False


class HearRequest(BaseModel):
    lines: list[RxLine] = Field(max_length=MAX_LINES_IN)
    index: int
    lang: PatientLang = "hi"
    said: str = Field(default="", max_length=MAX_CHARS)
    alternatives: list[Annotated[str, Field(max_length=MAX_CHARS)]] = Field(default_factory=list, max_length=5)
    confirmed_days: int | None = None
    tapped: Tapped | None = None


class HearResponse(BaseModel):
    kind: HearKind
    verdict: Verdict | None = None
    parts: list[Part] = Field(default_factory=list)
    reply: str = ""
    said_days: int | None = None
    heard: str = ""


@router.post("/parse", response_model=ParseResponse)
def parse(body: ParseRequest, request: Request) -> ParseResponse:
    cat = _catalogue(request)
    raw = split_lines(body.text)
    if not raw:
        raise BadRequest("Say or type at least one medicine line.", code="empty")
    return ParseResponse(lines=[parse_line(t[:MAX_CHARS], cat) for t in raw[:MAX_LINES]])


@router.post("/answer", response_model=RxLine)
def answer(body: AnswerRequest, request: Request) -> RxLine:
    check_size([body.line])
    return answer_question(body.line, body.field, body.value, _catalogue(request))


@router.post("/cards", response_model=CardsResponse)
def cards(body: CardsRequest) -> CardsResponse:
    if not body.lines:
        raise BadRequest("Add at least one medicine first.", code="empty")
    check_size(body.lines)
    lines = [check_line(line) for line in body.lines[:MAX_LINES]]
    if any(line.questions for line in lines):
        raise BadRequest("Some lines still have a question. Answer them before explaining.", code="unanswered")
    return CardsResponse(intro=PHRASES["intro"][body.lang],
                         cards=[render_card(line, i, body.lang) for i, line in enumerate(lines, 1)],
                         phrases=phrases(body.lang), chemist_readback=chemist_readback(lines, body.chemist_lang))


@router.post("/hear", response_model=HearResponse)
def hear(body: HearRequest, request: Request) -> HearResponse:
    """One thing the patient said (or tapped) about card `index`: the safety gate first, then the teach-back score."""
    cat = _catalogue(request)
    if not 0 <= body.index < len(body.lines):
        raise BadRequest("That medicine is not on this prescription.", code="bad_index")
    check_size(body.lines)
    line = body.lines[body.index]
    words = PHRASES
    if body.tapped is not None:
        t = body.tapped
        sched = Schedule(slots=t.slots, food=t.food, foods=[t.food] if t.food else [], days=t.days,
                         as_needed=t.as_needed, ongoing=t.ongoing)
        score = score_teachback(line, sched, confirmed_days=t.days)
        return HearResponse(kind="score", verdict=score.verdict, parts=score.parts, heard="(tapped)")
    texts = [body.said, *body.alternatives]
    plan = {ln.sku_id for ln in body.lines if ln.sku_id}
    g = gate(body.said, plan, cat)
    if g is not None:
        reply = ""
        if g.kind in ("emergency", "clinical", "only_yes", "silence"):
            reply = words[g.kind][body.lang]
        elif g.kind == "not_in_plan":
            reply = words["not_in_plan"][body.lang].format(name=g.medicine)
        elif g.kind == "confused":
            reply = words["simpler"][body.lang]
        return HearResponse(kind=g.kind, reply=reply, heard=body.said)
    heard, score = best_of(line, texts, body.confirmed_days)
    if score.days_needs_check and score.said_days is not None:
        return HearResponse(kind="number_check", parts=score.parts, said_days=score.said_days, heard=heard,
                            reply=words["number_check"][body.lang].format(n=num(score.said_days, body.lang)))
    return HearResponse(kind="score", verdict=score.verdict, parts=score.parts, said_days=score.said_days, heard=heard)
