"""HTTP routes under /api. Thin: every behaviour lives in service.py, signal.py, agent.py."""

from __future__ import annotations

import mimetypes
import os
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from . import __version__, realdata
from .context import AppContext
from .errors import AppError, BadRequest, NotFound
from .fieldnote import FieldNote, FieldNoteRequest, SavedFieldNote
from .learned import apply_learned
from .models import (
    ActionApproved,
    ActionApproveRequest,
    Alert,
    AshaReportResult,
    AuditEntry,
    ExpiryReport,
    ExplainRequest,
    Explanation,
    Health,
    LedgerRemind,
    LedgerReport,
    LedgerVoice,
    LedgerVoiceResult,
    Metrics,
    OrderCreate,
    OrderCreated,
    OrderLine,
    OrderRecord,
    ParsedOrder,
    RadarItem,
    RefillAct,
    RefillReport,
    RefillStockSend,
    RefillVoice,
    RefillVoiceResult,
    ReorderSend,
    ReorderSuggestion,
    ReturnClaim,
    ReturnSend,
    SignalResponse,
    SplitPlan,
    SplitRequest,
    SplitSend,
    SwapPlan,
    SwapRequest,
    Telemetry,
)
from .parsing import MAX_MEDIA_BYTES, SUFFIX_BY_MIME, Upload, detect_mime, parse_order, prepare_audio
from .provenance import DataSources, load_sources
from .ratelimit import client_ip
from .store import LocalStore
from .talkback import Clarification, ClarifyRequest, ClarifyResult, clarify
from .tts import MAX_CHARS as SPEAK_MAX_CHARS
from .tts import cached as cached_speech
from .tts import spoken
from .readback import read_back
from .followup import fold_addons
from .followup import router as followup_router
from .reply import ReplyRequest, ReplyResult, understand
from .voice import (
    AskAnswer,
    AskRequest,
    PreviewRequest,
    Transcript,
    VoiceCommand,
    VoiceCommandRequest,
    answer_question,
    parse_command,
    transcribe,
)

router = APIRouter(prefix="/api")
_CLARIFICATIONS = TypeAdapter(list[Clarification])


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def _upload(file: UploadFile | None) -> Upload | None:
    if file is None or not file.filename:
        return None
    data = file.file.read(MAX_MEDIA_BYTES + 1)  # never buffer more than the limit plus one byte
    if len(data) > MAX_MEDIA_BYTES:
        raise BadRequest("The file is larger than 20 MB. Please send a shorter note.", code="too_large")
    return Upload(data=data, filename=file.filename, content_type=file.content_type)


def throttle(request: Request) -> None:
    """Dependency for endpoints that can spend Gemini money: a per-IP sliding window (429 with Retry-After)."""
    c = ctx(request)
    c.limiter.check(client_ip(request, trusted_proxy=c.settings.trusted_proxy))


def throttle_if_live(request: Request) -> None:
    """For voice turns that only call Gemini when a key is set: offline they are cheap rules, and a talk-back order
    plus a few hands-free edits must not hit the per-minute limit mid-demo (a venue may put everyone on one IP)."""
    if not ctx(request).gemini.offline:
        throttle(request)


# ------------------------------------------------------------------ reference


@router.get("/health", response_model=Health)
def health(request: Request) -> Health:
    c = ctx(request)
    return Health(
        status="ok", model_fast=c.settings.model_fast[0], model_reason=c.settings.model_reason[0],
        storage=c.settings.storage, signal_backend=c.settings.signal_backend, offline=c.gemini.offline,
        version=__version__,
    )


@router.get("/data/sources", response_model=DataSources)
def data_sources(request: Request) -> DataSources:
    """Which data files are real (with source and licence) and which are simulated. The UI labels screens from this."""
    return load_sources(ctx(request).settings.data_dir)


@router.get("/catalogue")
def catalogue(request: Request) -> list[dict[str, Any]]:
    """Catalogue rows; brands checked against the real A-Z medicine list carry maker, MRP and composition."""
    c = ctx(request)
    real = realdata.medicine_matches(c.settings.data_dir / "real" / "medicine_match.csv")
    return [{**row, "verified": row.get("sku_id") in real, **real.get(row.get("sku_id", ""), {})}
            for row in c.ref.catalogue]


@router.get("/groups")
def groups(request: Request) -> list[dict[str, Any]]:
    return ctx(request).ref.groups


@router.get("/pincodes")
def pincodes(request: Request) -> list[dict[str, Any]]:
    return ctx(request).ref.pincodes


@router.get("/chemists")
def chemists(request: Request) -> list[dict[str, Any]]:
    return ctx(request).ref.chemists


@router.get("/distributor")
def distributor(request: Request) -> dict[str, Any]:
    return ctx(request).ref.distributor


@router.get("/localities")
def localities(request: Request, pin: str | None = None) -> list[dict[str, Any]]:
    return [x for x in ctx(request).ref.localities if pin is None or x["pin"] == pin]


@router.get("/asha")
def asha_workers(request: Request) -> list[dict[str, Any]]:
    return ctx(request).ref.asha


# --------------------------------------------------------------------- orders


@router.get("/inbox")
def inbox(request: Request) -> list[dict[str, Any]]:
    return fold_addons(ctx(request).services.inbox())  # chemist add-ons shown on their order


def _media_response(request: Request, message_id: str) -> FileResponse:
    services = ctx(request).services
    item = services.find_message(message_id)
    if item is None or not item.get("media"):
        raise NotFound("Inbox media", message_id)
    path = services.message_media_path(item)
    if path is None:
        raise NotFound("Media file", item["media"])
    if item.get("media_file"):
        # An upload is served as the type it was checked to be when it arrived, never one guessed from its name.
        stored = item.get("mime_type")
        media_type = stored if stored in SUFFIX_BY_MIME else "application/octet-stream"
    else:
        media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"  # a bundled sample
    return FileResponse(path, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})


@router.get("/inbox/{message_id}/media")
def inbox_media(request: Request, message_id: str) -> FileResponse:
    return _media_response(request, message_id)


@router.get("/media/{message_id}")
def media(request: Request, message_id: str) -> FileResponse:
    """The audio or image of any inbox message (bundled sample or sent through the app), for replay."""
    return _media_response(request, message_id)


@router.post("/chemist/send", dependencies=[Depends(throttle)])
def chemist_send(
    request: Request,
    chemist_id: str = Form(...),
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    clarifications: str | None = Form(default=None, max_length=20000),
) -> dict[str, str]:
    """A chemist sends an order; it appears as a new message in the distributor inbox.

    `clarifications` is a JSON list of what the chemist settled by voice ({raw_text, sku_id, answer}), from talk-back.
    """
    answers: list[Clarification] | None = None
    if clarifications:
        try:
            answers = _CLARIFICATIONS.validate_json(clarifications)
        except ValidationError as err:
            raise BadRequest("clarifications must be a JSON list of {raw_text, sku_id, answer}.") from err
    return ctx(request).services.send_from_chemist(chemist_id, _upload(file), text, answers)


@router.get("/chemist/reorder", response_model=ReorderSuggestion)
def chemist_reorder(request: Request, chemist_id: str = Query(min_length=1, max_length=20)) -> ReorderSuggestion:
    """What this shop will run out of soon, from its own ordering, plus a capped extra where an alert is open."""
    return ctx(request).services.reorder_suggestion(chemist_id)


@router.post("/chemist/reorder", dependencies=[Depends(throttle)])
def chemist_reorder_send(request: Request, body: ReorderSend) -> dict[str, Any]:
    """The chemist accepts a suggested reorder; it reaches the inbox already read."""
    return ctx(request).services.send_reorder(body)


@router.post("/chemist/split/plan", response_model=SplitPlan)
def chemist_split_plan(request: Request, body: SplitRequest) -> SplitPlan:
    """Where each line of an order would go across the chemist's distributors, by price, stock and credit."""
    return ctx(request).services.split_plan(body)


@router.post("/chemist/swap/plan", response_model=SwapPlan)
def chemist_swap_plan(request: Request, body: SwapRequest) -> SwapPlan:
    """Same-salt swaps for lines the usual distributor can't fill, and the Jan Aushadhi price for each salt."""
    return ctx(request).services.swap_plan(body)


@router.get("/chemist/expiry", response_model=ExpiryReport)
def chemist_expiry(request: Request, chemist_id: str = Query(min_length=1, max_length=20)) -> ExpiryReport:
    """Batches on the shop's shelf that won't sell before they expire, and what to do about each."""
    return ctx(request).services.expiry_report(chemist_id)


@router.post("/chemist/returns", response_model=ReturnClaim, dependencies=[Depends(throttle)])
def chemist_return_send(request: Request, body: ReturnSend) -> ReturnClaim:
    """Send a checked expiry return to the usual distributor."""
    return ctx(request).services.send_return(body)


@router.get("/chemist/refills", response_model=RefillReport)
def chemist_refills(request: Request, chemist_id: str = Query(min_length=1, max_length=20)) -> RefillReport:
    """This shop's regular BP and diabetes patients and who is due a refill."""
    return ctx(request).services.refill_report(chemist_id)


@router.post("/chemist/refills", response_model=RefillReport, dependencies=[Depends(throttle)])
def chemist_refill_act(request: Request, body: RefillAct) -> RefillReport:
    """Mark a refill bought, send a (simulated) reminder, or stop reminding a patient."""
    return ctx(request).services.refill_act(body)


@router.post("/chemist/refills/voice", response_model=RefillVoiceResult, dependencies=[Depends(throttle_if_live)])
def chemist_refill_voice(request: Request, body: RefillVoice) -> RefillVoiceResult:
    """A spoken line about a patient: add them, they came, remind them, or stop."""
    return ctx(request).services.refill_voice(body)


@router.post("/chemist/refills/stock", dependencies=[Depends(throttle)])
def chemist_refill_stock(request: Request, body: RefillStockSend) -> dict[str, Any]:
    """Order the stock this week's refills need; lapsed patients' units are left out of the signal."""
    return ctx(request).services.send_refill_stock(body)


@router.get("/chemist/ledger", response_model=LedgerReport)
def chemist_ledger(request: Request, chemist_id: str = Query(min_length=1, max_length=20)) -> LedgerReport:
    """The shop's udhaar book: who owes what and since when, against what the shop owes its distributors."""
    return ctx(request).services.ledger_report(chemist_id)


@router.post("/chemist/ledger/voice", response_model=LedgerVoiceResult, dependencies=[Depends(throttle_if_live)])
def chemist_ledger_voice(request: Request, body: LedgerVoice) -> LedgerVoiceResult:
    """A spoken line for the udhaar book: credit given, money paid back, a balance, or a settle-up note."""
    return ctx(request).services.ledger_voice(body)


@router.post("/chemist/ledger/remind", response_model=LedgerReport, dependencies=[Depends(throttle)])
def chemist_ledger_remind(request: Request, body: LedgerRemind) -> LedgerReport:
    """Mark a settle-up note as sent (simulated)."""
    return ctx(request).services.ledger_remind(body)


@router.get("/salt/{sku_id}")
def salt(request: Request, sku_id: str) -> dict[str, Any]:
    """Every catalogue brand with this item's salt, with real MRPs where known, and the Jan Aushadhi generic."""
    return ctx(request).services.salt(sku_id)


@router.post("/chemist/split/send", dependencies=[Depends(throttle)])
def chemist_split_send(request: Request, body: SplitSend) -> dict[str, Any]:
    """Send an order split across distributors. Other distributors are simulated."""
    return ctx(request).services.send_split(body)


@router.post("/orders/parse", response_model=ParsedOrder, dependencies=[Depends(throttle)])
def orders_parse(
    request: Request,
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    chemist_id: str | None = Form(default=None),
    message_id: str | None = Form(default=None),
) -> ParsedOrder:
    return ctx(request).services.parse_order(chemist_id, message_id, _upload(file), text)


@router.post("/orders", response_model=OrderCreated)
def orders_create(request: Request, body: OrderCreate) -> OrderCreated:
    return OrderCreated(order_id=ctx(request).services.create_order(body))


@router.get("/orders", response_model=list[OrderRecord])
def orders_list(request: Request, limit: int = Query(default=50, ge=1, le=500)) -> list[dict[str, Any]]:
    return list(reversed(ctx(request).store.list_orders()))[:limit]


@router.get("/telemetry", response_model=Telemetry)
def telemetry(request: Request) -> dict[str, Any]:
    """Gemini usage: calls, models, fallbacks, latency, grounded sources, cache hits."""
    return ctx(request).gemini.telemetry()


@router.get("/ai/usage")
def ai_usage(request: Request) -> dict[str, Any]:
    """Every Gemini call, summed: tokens by type, cost in INR, per-job averages, cache and fallback rates, latency."""
    c = ctx(request)
    summary = c.gemini.ledger.summary()
    summary["limits"] = {"rate_limit_per_min_per_ip": c.settings.rate_limit_per_min,
                         "gemini_max_concurrency": c.settings.gemini_max_concurrency,
                         "max_upload_mb": MAX_MEDIA_BYTES // (1024 * 1024), "max_text_chars": c.settings.max_text_chars,
                         "image_resolution": c.settings.image_resolution, "offline": c.gemini.offline,
                         "model_fast": list(c.settings.model_fast), "model_reason": list(c.settings.model_reason)}
    return summary


@router.get("/audit", response_model=list[AuditEntry])
def audit(request: Request, limit: int = Query(default=200, ge=1, le=2000)) -> list[dict[str, Any]]:
    return list(reversed(ctx(request).store.list_audit()))[:limit]


# --------------------------------------------------------------------- signal


@router.get("/signal", response_model=SignalResponse)
def signal(request: Request, days: int = Query(default=30, ge=1, le=60)) -> SignalResponse:
    return ctx(request).signal.signal(days)


@router.get("/alerts", response_model=list[Alert])
def alerts(request: Request) -> list[Alert]:
    return ctx(request).signal.alerts()


@router.get("/alerts/{alert_id}", response_model=Alert)
def alert_detail(request: Request, alert_id: str) -> Alert:
    return ctx(request).signal.alert_detail(alert_id)


@router.get("/radar", response_model=list[RadarItem])
def radar(request: Request) -> list[RadarItem]:
    return ctx(request).signal.radar()


# ------------------------------------------------- simulated history, back-test, weather


def _with_note(rows: list[dict[str, Any]], note: str) -> JSONResponse:
    """A list response whose honest data note travels in the X-Data-Note header (the body stays a plain list)."""
    return JSONResponse(rows, headers={"X-Data-Note": note.encode("ascii", "replace").decode()})


@router.get("/overview")
def overview(request: Request) -> dict[str, Any]:
    """Landing-page tiles: 30 days of simulated history plus live approvals. Never zero when data/extended exists."""
    return ctx(request).services.overview()


@router.get("/backtest")
def backtest(request: Request, alert_id: str | None = None) -> dict[str, Any]:
    """The SIMULATED back-test: pharmacy signal vs ASHA vs official dates. Optionally filtered to one alert."""
    return ctx(request).services.backtest(alert_id)


@router.get("/environment")
def environment(request: Request, pin: str = Query(min_length=6, max_length=6),
                days: int = Query(default=30, ge=1, le=90)) -> JSONResponse:
    """REAL Open-Meteo weather and air quality for the pin's nearest grid point."""
    rows, note = ctx(request).services.environment(pin, days)
    return _with_note(rows, note)


@router.get("/stockouts")
def stockouts(request: Request, days: int = Query(default=14, ge=1, le=90)) -> JSONResponse:
    rows, note = ctx(request).services.stockouts(days)
    return _with_note(rows, note)


@router.get("/asha/history")
def asha_history(request: Request, pin: str | None = Query(default=None, min_length=6, max_length=6),
                 days: int = Query(default=30, ge=1, le=90)) -> JSONResponse:
    rows, note = ctx(request).services.asha_history(pin, days)
    return _with_note(rows, note)


# ---------------------------------------------------------------------- agent


@router.post("/agent/explain", response_model=Explanation, dependencies=[Depends(throttle)])
def agent_explain(request: Request, body: ExplainRequest) -> Explanation:
    return ctx(request).agent.explain(body.alert_id, body.refresh)


@router.post("/actions/approve", response_model=ActionApproved)
def actions_approve(request: Request, body: ActionApproveRequest) -> ActionApproved:
    return ctx(request).services.approve_action(body)


# ----------------------------------------------------------------------- ASHA


@router.get("/asha/visits")
def asha_visits(request: Request, asha_id: str = Query(min_length=1)) -> list[dict[str, Any]]:
    return ctx(request).services.asha_visits(asha_id)


@router.post("/asha/report", response_model=AshaReportResult, dependencies=[Depends(throttle)])
def asha_report(
    request: Request,
    asha_id: str = Form(...),
    locality_id: str = Form(...),
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    replaces: str | None = Form(default=None, max_length=64),
    draft: bool = Form(default=False),
) -> AshaReportResult:
    """With draft=true the report is only read back: nothing is saved or counted until she says haan."""
    return ctx(request).services.asha_report(asha_id, locality_id, _upload(file), text, replaces=replaces,
                                             draft=draft)


# ---------------------------------------------------------------------- voice


@router.post("/voice/command", response_model=VoiceCommand, dependencies=[Depends(throttle_if_live)])
def voice_command(request: Request, body: VoiceCommandRequest) -> VoiceCommand:
    """A spoken review command ("line 3 ko 10 patta karo") turned into one edit. The UI applies and reads it back."""
    c = ctx(request)
    return parse_command(body, c.catalogue, c.gemini)


@router.post("/voice/ask", response_model=AskAnswer, dependencies=[Depends(throttle_if_live)])
def voice_ask(request: Request, body: AskRequest) -> AskAnswer:
    """Ask EarlyRx by voice. Answers only from EarlyRx's own data, in the asker's language."""
    c = ctx(request)
    return answer_question(body, alerts=c.signal.alerts(), radar=c.signal.radar(), inbox=c.services.inbox(),
                           area_of=c.ref.area, known_pins={p["pin"] for p in c.ref.pincodes})


@router.post("/voice/preview", response_model=ParsedOrder, dependencies=[Depends(throttle_if_live)])
def voice_preview(request: Request, body: PreviewRequest) -> ParsedOrder:
    """The chemist hears their order read back before sending. Same parser as the inbox; nothing is stored."""
    c = ctx(request)
    chemist = c.ref.chemist(body.chemist_id)
    if chemist is None:
        raise NotFound("Chemist", body.chemist_id)
    parsed = apply_learned(c.store, c.catalogue, parse_order(c.gemini, c.catalogue, chemist, text=body.text))
    lang = parsed.language
    if lang == "en" and chemist.get("language") in ("hi", "mr") and not any(ln.status == "matched" for ln in parsed.lines):
        # "Xyzabc 200 teen patta" from a Hindi shop has no English in it: answer in the shop's own language.
        lang = chemist["language"]
    return parsed.model_copy(update={"readback": read_back(parsed.lines, lang, c.catalogue)})


@router.post("/voice/clarify", response_model=ClarifyResult, dependencies=[Depends(throttle_if_live)])
def voice_clarify(request: Request, body: ClarifyRequest) -> ClarifyResult:
    """Talk-back: the question to ask the chemist about an unsure line, or the line resolved from their answer.
    Rules first; with a key, Gemini reads an answer the rules could not, choosing only among the offered options."""
    c = ctx(request)
    return clarify(c.catalogue, body, c.gemini)


@router.post("/voice/reply", response_model=ReplyResult)
def voice_reply(request: Request, body: ReplyRequest) -> ReplyResult:
    """What the chemist's reply to the read-back means: yes, no, "galat hai", "samajh nahi aaya", or a change such as
    "ORS paanch nahi, das" (one line changed, the rest kept). Silence is never an answer. Rules only, no key needed."""
    return understand(ctx(request).catalogue, body)


class ReadBackRequest(BaseModel):
    lines: list[OrderLine] = Field(default_factory=list, max_length=60)
    lang: Literal["hi", "mr", "en"] = "hi"


class ReadBack(BaseModel):
    text: str
    lang: str


@router.post("/voice/readback", response_model=ReadBack)
def voice_readback(request: Request, body: ReadBackRequest) -> ReadBack:
    """The read-back sentence for the order as it stands now (after edits), counts in spoken words."""
    return ReadBack(text=read_back(body.lines, body.lang, ctx(request).catalogue), lang=body.lang)


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=SPEAK_MAX_CHARS)
    lang: Literal["hi", "mr", "en"] = "hi"


@router.post("/voice/speak", responses={200: {"content": {"audio/wav": {}}}, 204: {"description": "Use the browser voice"}})
def voice_speak(request: Request, body: SpeakRequest) -> Response:
    """A talk-back line spoken in a natural Hindi or Marathi voice (Gemini speech, kept on disk). 204 means no audio
    here (no key and not pre-warmed, or the model failed): the browser reads it with its own voice."""
    c = ctx(request)
    audio = cached_speech(c.gemini, body.text, body.lang)
    if audio is None and not c.gemini.offline:
        throttle(request)
        audio = spoken(c.gemini, body.text, body.lang)
    if audio is None:
        return Response(status_code=204)
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/field/read", response_model=FieldNote)
def field_read(request: Request, body: FieldNoteRequest) -> FieldNote:
    """A salesman's spoken visit note read into shop, ran-out, asked-for, competitor and scheme. Nothing is stored."""
    return ctx(request).services.read_field_note(body)


class FieldSave(FieldNoteRequest):
    salesman: str = Field(default="Salesman", max_length=60)


@router.post("/field/notes", response_model=SavedFieldNote, dependencies=[Depends(throttle)])
def field_save(request: Request, body: FieldSave) -> SavedFieldNote:
    """Save a visit note after the salesman's yes; ran-out and asked-for items join the stock-outs the radar reads."""
    return ctx(request).services.save_field_note(body, body.salesman)


@router.get("/field/notes")
def field_notes(request: Request, limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, Any]]:
    return ctx(request).services.field_notes(limit)


@router.post("/voice/transcribe", response_model=Transcript, dependencies=[Depends(throttle)])
def voice_transcribe(request: Request, file: UploadFile = File(...)) -> Transcript:
    """Fallback for browsers without in-browser speech recognition: a short recording to text via Gemini."""
    upload = _upload(file)
    if upload is None:
        raise BadRequest("Send a recording.")
    gemini = ctx(request).gemini
    if gemini.offline:
        return transcribe(gemini, b"", "", upload.filename)  # raises the "offline" error before touching the audio
    mime = detect_mime(upload, ("audio",))
    data, mime = prepare_audio(upload.data, mime)
    return transcribe(gemini, data, mime, upload.filename)


# -------------------------------------------------------------------- metrics


@router.get("/metrics", response_model=Metrics)
def metrics(request: Request) -> Metrics:
    return ctx(request).services.metrics()


@router.post("/demo/reset")
def demo_reset(request: Request) -> dict[str, str]:
    """Clear approvals, orders, audit and ASHA reports so the demo can be rerun. Local store only."""
    c = ctx(request)
    if os.getenv("ALLOW_DEMO_RESET", "1") != "1" or not isinstance(c.store, LocalStore):
        raise AppError(403, "forbidden", "Resetting demo state is disabled.")
    c.store.reset()
    return {"status": "reset"}


# Chemist follow-ups after sending (add-on by voice, order status by voice): app/followup.py
router.include_router(followup_router)
