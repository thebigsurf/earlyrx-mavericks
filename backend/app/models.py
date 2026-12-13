"""Pydantic models: the API types plus the schemas
we hand to Gemini as structured output."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator

LineStatus = Literal["matched", "uncertain", "unknown"]
Level = Literal["normal", "watch", "alert"]
AlertStatus = Literal["open", "confirmed", "dismissed"]
ActionName = Literal["distributor_note", "officer_note", "asha_visit_list"]


# --------------------------------------------------------------------------- orders


class Alternative(BaseModel):
    sku_id: str
    brand: str
    score: float


class OrderLine(BaseModel):
    """One line of an order. `reason` says in plain words why a line is not certain."""

    # Only a fresh catalogue check can declare that a spelling lesson resolves every remaining doubt.
    _name_only: bool = PrivateAttr(default=False)
    raw_text: str
    sku_id: str | None = None
    brand: str | None = None
    strength: str | None = None
    form: str | None = None
    molecule: str | None = None
    group: str | None = None
    qty: int = Field(default=1, ge=1, le=10000)
    unit: str | None = None
    confidence: float = Field(default=0.0, ge=0, le=1)
    status: LineStatus = "unknown"
    alternatives: list[Alternative] = Field(default_factory=list)
    reason: str | None = None
    # What the chemist said when EarlyRx asked about this line by voice (talk-back), if they were asked.
    chemist_answer: str | None = Field(default=None, max_length=120)
    # True when an earlier clerk correction for this shop's word chose the item (the reason says when).
    learned: bool = False
    # How this line was decided, in plain words: the catalogue match, the runner-up and the confidence sum.
    how: list[str] = Field(default_factory=list)


class ParsedOrder(BaseModel):
    message_id: str | None = None
    chemist_id: str
    language: str = "hi"
    transcript: str = ""
    lines: list[OrderLine] = Field(default_factory=list)
    not_available: list[str] = Field(default_factory=list)
    struck_out: list[str] = Field(default_factory=list)
    notes: str = ""
    model: str = ""
    latency_ms: int = 0
    cached: bool = False
    # How the whole order was decided: which reader ran, what it cost, which guards and fallbacks applied.
    decided: list[str] = Field(default_factory=list)


class OrderCreate(BaseModel):
    chemist_id: str
    message_id: str | None = None
    lines: list[OrderLine]
    approved_by: str = Field(min_length=1, max_length=80)
    original_lines: list[OrderLine] | None = Field(
        default=None, description="The lines as Gemini returned them. If omitted, the stored parse is used."
    )


class OrderRecord(BaseModel):
    order_id: str
    chemist_id: str
    pin: str
    message_id: str | None
    lines: list[OrderLine]
    approved_by: str
    created_at: str
    # Units per item that EarlyRx itself suggested because of an alert. The outbreak signal leaves them out.
    prompted: dict[str, int] = Field(default_factory=dict)


class OrderCreated(BaseModel):
    order_id: str


# ---------------------------------------------------- Gemini output schemas (parsing)


class ModelOrderLine(BaseModel):
    """What we ask Gemini to return for one order line."""

    raw_text: str = Field(description="The chemist's own words for this line.")
    sku_id: str | None = Field(default=None, description="Exact sku_id from the catalogue, or null.")
    raw_text_latin: str | None = Field(
        default=None,
        description="The medicine name in Latin (English) letters, as it would be spelt on a pack. Required whenever "
                    "raw_text is in Devanagari or another script; otherwise null.")
    brand: str | None = Field(default=None, description="Brand as heard or written, if different from raw_text.")
    strength: str | None = None
    qty: int | None = Field(default=None, description="Quantity as stated; null if not stated.")
    unit: str | None = Field(default=None, description="strip, box, bottle, sachet, tube or vial.")
    confidence: float = Field(default=0.7, description="Your own confidence from 0 to 1.")
    struck_through: bool = Field(
        default=False,
        description="True only if this item is crossed out, struck through or scribbled over on the page. Such an item "
                    "is cancelled and must NOT be returned as an order line; list it in struck_out instead.")

    @field_validator("qty")
    @classmethod
    def valid_count(cls, qty: int | None) -> int | None:
        # A missing count is held for clarification. Never treat zero as a confirmed single pack.
        return qty if qty is not None and 1 <= qty <= 10000 else None


class ModelOrderOut(BaseModel):
    language: str = Field(default="hi", description="hi, mr or en.")
    transcript: str = ""
    lines: list[ModelOrderLine] = Field(default_factory=list)
    not_available: list[str] = Field(default_factory=list)
    unplaced: list[str] = Field(
        default_factory=list,
        description="Words or numbers you heard or read that look like part of an order but that you could not "
                    "turn into a line. Empty if everything was placed.")
    struck_out: list[str] = Field(
        default_factory=list,
        description="Items on a handwritten list that are crossed out, struck through or scribbled over (cancelled by "
                    "the writer). Copy the item's words. Never also return them as lines.")
    notes: str = ""


AshaCount = Literal["households_visited", "fever", "diarrhoea", "cough", "breathing", "rash", "children_affected",
                    "referred"]


class AshaStructured(BaseModel):
    """Structured ASHA visit observation (counts only, never names)."""

    model_config = ConfigDict(extra="ignore")

    language: str = "hi"
    transcript: str = ""
    households_visited: int = Field(default=0, ge=0)
    fever: int = Field(default=0, ge=0)
    diarrhoea: int = Field(default=0, ge=0)
    cough: int = Field(default=0, ge=0)
    breathing: int = Field(default=0, ge=0)
    rash: int = Field(default=0, ge=0)
    children_affected: int = Field(default=0, ge=0)
    referred: int = Field(default=0, ge=0)
    water_issue_reported: bool = False
    notes: str = ""
    # Counts she said vaguely ("kuch", "about"), that were hard to hear, or that do not add up. The confirm screen
    # shows these in amber so she checks them before the report counts.
    unsure: list[AshaCount] = Field(default_factory=list)


class AshaReportResult(AshaStructured):
    alert_id: str | None = None
    new_confidence: float | None = None
    report_id: str = ""
    updates: list[dict] = Field(default_factory=list)
    model: str = ""
    latency_ms: int = 0


# ---------------------------------------------------------------------------- signal


class SeriesPoint(BaseModel):
    date: str
    units: float
    baseline: float


class Cell(BaseModel):
    pin: str
    group: str
    today: float
    baseline: float
    ratio: float
    z: float
    breadth: float
    level: Level
    series: list[SeriesPoint]
    ratio_raw: float = 0.0
    recent_units: float = 0.0
    recent_baseline: float = 0.0
    chemists_ordering: float = 0.0
    chemists_baseline: float = 0.0
    flags: list[str] = Field(default_factory=list)


class Suppressed(BaseModel):
    """High volume but not broad: deliberately not alerted (for example one shop bulk-buying)."""

    pin: str
    area: str
    group: str
    ratio: float
    breadth: float
    why: str


class SignalResponse(BaseModel):
    as_of: str
    cells: list[Cell]
    suppressed: list[Suppressed] = Field(default_factory=list)
    simulated: bool = True
    note: str = "Simulated history for demo. Live approved orders add to today."


class EwmaCheck(BaseModel):
    """The CDC's EWMA alert (ESSENCE method) on the same daily counts, as a second opinion beside EarlyRx's rule."""

    colour: Literal["red", "yellow", "blue", "grey"]
    p: float | None = None
    expected: float | None = None  # mean of the 28-day baseline ending 2 days before today
    today: float = 0.0
    pin: str = ""
    method: str = "CDC EWMA (ESSENCE): 28-day baseline, 2-day guardband, weights 0.4 and 0.9, Student-t"


class SeasonContext(BaseModel):
    """How the alert's month compares with the real IDSP outbreak record for Maharashtra (data/real)."""

    month: int
    by_month: list[int]  # outbreak reports per calendar month, January first
    total: int
    years: str
    busy: bool
    source: str = "IDSP weekly outbreak reports, Maharashtra (EpiClim dataset, CC BY 4.0)"


class TimeStep(BaseModel):
    """One leg of 7-1-7: how long it took (or has taken so far) against its target in days."""

    key: Literal["detect", "notify", "respond"]
    label: str
    target_days: int
    days: float | None = None
    status: Literal["met", "missed", "running", "late", "waiting"]
    start: str = ""
    end: str = ""
    started_at: str = ""
    ended_at: str = ""


class Timeliness(BaseModel):
    """7-1-7: detect within 7 days, notify within 1, start the response within 7."""

    steps: list[TimeStep]
    verdict: Literal["met", "on_track", "behind"]


class BlindSpot(BaseModel):
    kind: Literal["silent_chemist", "not_a_customer", "silent_asha", "no_asha"]
    id: str
    name: str
    pin: str
    area: str
    last: str = ""
    days_quiet: int | None = None
    why: str = ""


class BlindSpots(BaseModel):
    """Who in the alerting pin codes has gone quiet: the rise may be bigger than the orders show."""

    silent_chemists: list[BlindSpot] = Field(default_factory=list)
    not_customers: list[BlindSpot] = Field(default_factory=list)
    silent_ashas: list[BlindSpot] = Field(default_factory=list)
    no_asha: list[BlindSpot] = Field(default_factory=list)
    summary: str = ""
    as_of: str = ""


class PinDetail(BaseModel):
    pin: str
    area: str
    ratio: float
    breadth: float
    level: Level
    today: float
    ewma: EwmaCheck | None = None
    # What `ratio` is made of, so a screen can say exactly what it compares. `ratio` is the last `window_days` days
    # against the usual for those same days (ratio_raw = recent_units / recent_baseline), divided by chronic_factor.
    # `today` against `baseline_today` is the last point on the daily chart: one day, so a different number.
    window_days: int = 3
    recent_units: float = 0.0
    recent_baseline: float = 0.0
    ratio_raw: float = 0.0
    chronic_factor: float = 1.0
    baseline_today: float = 0.0


class ReportSummary(BaseModel):
    report_id: str
    delta: float = 0.0
    locality_id: str
    locality: str
    created_at: str
    effect: Literal["raised", "lowered", "neutral"]
    relevant_cases: int
    households_visited: int


class Alert(BaseModel):
    alert_id: str
    pins: list[str]
    group: str
    level: Literal["watch", "alert"]
    ratio: float
    breadth: float
    started: str
    confidence: float
    status: AlertStatus
    asha_reports: int
    reasons: list[str]
    group_label: str = ""
    base_confidence: float = 0.0
    pin_details: list[PinDetail] = Field(default_factory=list)
    reports: list[ReportSummary] = Field(default_factory=list)
    z: float = 0.0
    ewma: EwmaCheck | None = None  # the strongest pin's CDC EWMA verdict
    season: SeasonContext | None = None  # real IDSP record for this month, when data/real is present
    detected: str = ""  # first data day the alert would have shown, replaying the orders day by day
    timeliness: Timeliness | None = None
    blind_spots: BlindSpots | None = None


class RadarSku(BaseModel):
    sku_id: str
    brand: str
    suggested_qty: int
    reason: str
    days_of_cover: float | None = None


class RadarItem(BaseModel):
    pin: str
    area: str
    group: str
    skus: list[RadarSku]
    ratio: float
    chemists_affected: int
    level: Level = "alert"
    group_label: str = ""
    alert_id: str | None = None


# ---------------------------------------------------------------------------- agent


class LikelyCause(BaseModel):
    cause: str
    evidence: str
    confidence: float = Field(default=0.5, ge=0, le=1)


class VisitItem(BaseModel):
    locality_id: str
    name: str = ""
    landmark: str = ""
    priority: int = Field(default=1, ge=1)
    reason: str = ""


class Source(BaseModel):
    title: str
    url: str


class AgentActions(BaseModel):
    distributor_note: str
    officer_note: str
    asha_visit_list: list[VisitItem]


class Explanation(BaseModel):
    alert_id: str = ""
    summary: str
    likely_causes: list[LikelyCause]
    sources: list[Source]
    actions: AgentActions
    model: str = ""
    latency_ms: int = 0
    grounded: bool = False
    cached: bool = False
    search_note: str = ""
    search_queries: list[str] = Field(default_factory=list)


class ExplainRequest(BaseModel):
    alert_id: str
    refresh: bool = False


class ModelCause(BaseModel):
    cause: str
    evidence: str
    confidence: float


class ModelVisit(BaseModel):
    locality_id: str
    priority: int
    reason: str


class ModelExplain(BaseModel):
    """Schema for the reasoning call."""

    summary: str
    likely_causes: list[ModelCause]
    distributor_note: str
    officer_note: str
    asha_visit_list: list[ModelVisit]


class ActionApproveRequest(BaseModel):
    alert_id: str
    action: ActionName
    approved_by: str = Field(min_length=1, max_length=80)
    edited_text: str | None = Field(default=None, max_length=4000)
    visit_list: list[VisitItem] | None = Field(default=None, max_length=40)


class ActionApproved(BaseModel):
    approval_id: str
    alert_id: str
    action: ActionName
    approved_by: str
    created_at: str
    text: str
    edited: bool
    visit_list: list[VisitItem] = Field(default_factory=list)


# ----------------------------------------------------------------------------- misc


class AuditEntry(BaseModel):
    """Who did what and when. `before` and `after` hold the AI reading versus the approved value."""

    id: str
    ts: str
    actor: str
    approved_by: str
    kind: str
    ref_id: str
    summary: str
    before: dict | None = None
    after: dict | None = None
    detail: dict = Field(default_factory=dict)


class Metrics(BaseModel):
    orders_parsed: int
    lines_parsed: int
    auto_matched_pct: float
    uncertain_pct: float
    avg_latency_ms: int
    asha_reports: int
    alerts_confirmed: int
    orders_approved: int = 0
    unknown_pct: float = 0.0
    latency_p50_ms: int = 0
    latency_p95_ms: int = 0
    edit_rate_pct: float = 0.0
    minutes_saved_est: float = 0.0
    alert_precision: float | None = None
    reports_confirming: int = 0
    reports_cancelling: int = 0
    decoys_suppressed: int = 0
    alerts_raised: int = 0
    days_first_sign_to_action: float | None = None


class Health(BaseModel):
    status: str
    model_fast: str
    model_reason: str
    storage: str
    signal_backend: str
    offline: bool
    speech: str = "browser"  # who speaks new talk-back lines: "openrouter", "sarvam", "gemini", or "browser" (the device's own voice)
    version: str = ""
    data_loaded: bool = True
    demo_day: str = ""  # the day the demo data treats as today; screens say so, since it isn't the real date


class Telemetry(BaseModel):
    """Gemini usage since the server started."""

    calls: int
    by_model: dict[str, int]
    fallbacks: int
    errors: int
    avg_latency_ms: int
    grounded_sources_total: int
    cache_hits: int
    offline: bool


# ---------------------------------------------------- 10x: predictive reorder


class ReorderLine(BaseModel):
    sku_id: str
    brand: str
    strength: str = ""
    unit: str = ""
    group: str = ""
    qty: int = Field(ge=1)
    base_qty: int = Field(ge=0, description="A week's cover at this shop's own rate (0 for a radar-only top-up).")
    boost_qty: int = Field(default=0, ge=0, description="Extra because of an open alert on the shop's pin code.")
    per_week: float = 0.0
    days_left: int = 0
    runs_out: str = ""
    last_ordered: str = ""
    last_qty: int = 0
    reason: str = ""
    boost_reason: str | None = None


class ReorderSuggestion(BaseModel):
    chemist_id: str
    as_of: str
    today: str
    lines: list[ReorderLine] = Field(default_factory=list)
    rising: list[str] = Field(default_factory=list, description="Illness groups with an open alert on this pin code.")
    note: str = ""


class ReorderSendLine(BaseModel):
    sku_id: str
    qty: int = Field(ge=1, le=10000)
    boost_qty: int = Field(default=0, ge=0, le=10000)


class ReorderSend(BaseModel):
    chemist_id: str
    lines: list[ReorderSendLine] = Field(min_length=1, max_length=40)


# ------------------------------------------------------------- 10x: split one order across distributors


class SplitLine(BaseModel):
    sku_id: str
    brand: str
    unit: str
    qty: int
    price_rs: float
    amount_rs: float
    why: str = ""  # why this line went to a distributor other than the usual one


class SplitPart(BaseModel):
    distributor_id: str
    name: str
    short_name: str
    delivers: str
    lines: list[SplitLine]
    total_rs: float
    credit_room_rs: float
    over_credit: bool = False
    simulated: bool = True


class SplitPlan(BaseModel):
    parts: list[SplitPart]
    unfilled: list[SplitLine] = Field(default_factory=list)
    saving_rs: float = 0.0
    split: bool = False  # True when any of it goes somewhere other than the usual distributor
    lines_moved_for_stock: int = 0
    note: str = ""


class SplitItem(BaseModel):
    sku_id: str = Field(min_length=1, max_length=20)
    qty: int = Field(ge=1, le=9999)
    # The chemist's slip held this line (a doubt about the count or the pack). Absent means it was read as certain.
    # Kept None by default so a send without a hold has the same receipt digest as before these fields existed.
    status: LineStatus | None = None
    reason: str | None = Field(default=None, max_length=300)
    raw_text: str | None = Field(default=None, max_length=200)


class SplitRequest(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    lines: list[SplitItem] = Field(min_length=1, max_length=40)


class UnmatchedSaid(BaseModel):
    """A line the chemist said that matched nothing in the catalogue. It goes to the usual distributor's clerk."""

    raw_text: str = Field(min_length=1, max_length=200)
    qty: int = Field(default=1, ge=1, le=9999)


class SplitSend(SplitRequest):
    send_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{6,64}$")
    text: str = Field(default="", max_length=2000)  # what the chemist said, shown to the clerk beside the lines
    unmatched: list[UnmatchedSaid] = Field(default_factory=list, max_length=40)


# ---------------------------------------------------------------- same-salt swaps and Jan Aushadhi


class JanAushadhi(BaseModel):
    """The government generic for a salt, from the PMBJP product list (real)."""

    drug_code: str
    name: str
    unit_size: str
    mrp_rs: float
    per_pack_rs: float | None = None  # its MRP scaled to the catalogue item's pack
    pack: str = ""
    match: Literal["exact", "near"] = "exact"
    note: str = ""


class SaltLine(BaseModel):
    sku_id: str
    brand: str
    pack: str
    brand_mrp_rs: float | None = None  # real MRP for this pack, when the brand is in the A-Z list
    jan_aushadhi: JanAushadhi | None = None


class SwapLine(BaseModel):
    ref: int  # the line's place on the chemist's slip
    sku_id: str
    brand: str
    qty: int
    unit: str
    group: str
    to_sku_id: str
    to_brand: str
    to_group: str
    to_qty: int = 0  # packs of the new brand that hold what was asked; differs from qty when pack sizes differ
    from_price_rs: float | None = None
    to_price_rs: float
    why: str


class SwapPlan(BaseModel):
    home: str = ""  # the chemist's usual distributor, by its short name
    swaps: list[SwapLine] = Field(default_factory=list)
    salts: list[SaltLine] = Field(default_factory=list)
    note: str = ""


class SwapItem(BaseModel):
    ref: int = Field(ge=0, le=99)
    sku_id: str = Field(min_length=1, max_length=20)
    qty: int = Field(ge=1, le=9999)


class SwapRequest(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    lines: list[SwapItem] = Field(min_length=1, max_length=40)


# ---------------------------------------------------------------- 10x: expiry on the shelf and drafted returns

ExpiryAction = Literal["return", "wait", "keep", "too_late"]


class ExpiryLot(BaseModel):
    """One delivery's batch still on the chemist's shelf (estimated), with how much of it will not sell in time."""

    sku_id: str
    brand: str
    strength: str = ""
    unit: str = ""
    group: str = ""
    batch_no: str
    expiry: str  # YYYY-MM, as printed on the strip
    expires_on: str  # last day of that month
    days_left: int  # from the demo's today; negative once expired
    delivered_on: str
    left: int  # units estimated still on the shelf from this delivery
    sells: int  # of those, units likely to sell before expiry
    at_risk: int  # left - sells
    ptr_rs: float  # price to retailer per unit, as invoiced by the usual distributor (simulated)
    value_rs: float  # at_risk x ptr
    dormant: bool  # the shop has stopped ordering this item
    action: ExpiryAction
    advice: str  # one plain sentence: what to do and why
    return_opens: str = ""  # first day the usual distributor accepts it back, for action "wait"
    return_closes: str = ""
    claimed: int = 0  # units of this batch already sent back


class ReturnTerms(BaseModel):
    distributor: str
    opens_days_before: int
    closes_days_after: int
    min_value_rs: float
    checklist: list[str]


class ExpiryReport(BaseModel):
    chemist_id: str
    today: str
    home: str
    lots: list[ExpiryLot] = Field(default_factory=list)
    returnable_rs: float = 0.0  # value of what can go back now
    terms: ReturnTerms
    rejected: str = ""  # the usual distributor's own record of rejected expiry claims, one sentence
    note: str = ""


class ReturnLotIn(BaseModel):
    sku_id: str = Field(min_length=1, max_length=20)
    batch_no: str = Field(min_length=1, max_length=20)
    qty: int = Field(ge=1, le=9999)


class ReturnSend(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    lots: list[ReturnLotIn] = Field(min_length=1, max_length=40)
    photos_confirmed: bool = False  # the chemist ticked that each batch and expiry is photographed


class ReturnLine(BaseModel):
    sku_id: str
    brand: str
    batch_no: str
    expiry: str
    qty: int
    unit: str
    value_rs: float


class ReturnClaim(BaseModel):
    claim_id: str
    chemist_id: str
    distributor: str
    lines: list[ReturnLine]
    value_rs: float
    sent_at: str
    status: Literal["sent"] = "sent"
    note: str = ""


# ---------------------------------------------------------------- 10x: refill reminders for chronic patients

RefillStatus = Literal["lapsed", "due", "soon", "ok", "stopped"]


class RefillPatient(BaseModel):
    """A regular patient on a BP or diabetes medicine, as the shop knows them. The label is the shop's own way of
    naming them ("Sharma ji"); it stays on this shop's screen and never reaches the distributor or the signal."""

    patient_id: str
    label: str
    sku_id: str
    brand: str
    unit: str
    group: str
    qty: int  # units each time
    every_days: int
    last_bought: str
    due_on: str
    days_to_due: int  # negative once overdue
    status: RefillStatus
    reminded_on: str = ""
    lang: str = "hi"
    message: str  # the reminder, drafted in the patient's language
    simulated: bool = True


class RefillStock(BaseModel):
    sku_id: str
    brand: str
    unit: str
    qty: int  # units the refills due in the next week need
    patients: int
    lapsed_qty: int  # of those, for patients who had stopped coming: only a reminder brings them


class RefillReport(BaseModel):
    chemist_id: str
    today: str
    shop: str
    patients: list[RefillPatient] = Field(default_factory=list)
    stock: list[RefillStock] = Field(default_factory=list)
    stock_ordered_on: str | None = None  # the day this shop already ordered its refill stock, if today
    note: str = ""


class RefillVoice(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    text: str = Field(min_length=1, max_length=300)
    check: bool = Field(default=False, description="Read a new patient back without saving; 'check' comes back.")


class RefillVoiceResult(BaseModel):
    action: Literal["add", "already", "bought", "remind", "stop", "unclear", "check"]
    patient: RefillPatient | None = None
    reply: str
    report: RefillReport


class RefillAct(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    patient_id: str = Field(min_length=1, max_length=40)
    action: Literal["bought", "remind", "stop", "resume"]


class RefillStockSend(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)


# ---------------------------------------------------------------------------------------------------- udhaar book

LedgerStatus = Literal["overdue", "open", "settled"]


class LedgerEntry(BaseModel):
    entry_id: str
    day: str
    kind: Literal["credit", "paid"]
    amount_rs: int
    note: str = ""
    simulated: bool = True


class LedgerCustomer(BaseModel):
    """A regular who buys on credit, as the shop names them. Stays on this shop's screen."""

    customer_id: str
    label: str
    balance_rs: int
    since: str  # oldest unpaid credit, when anything is owed
    days_open: int
    last_paid: str
    status: LedgerStatus
    reminded_on: str = ""
    lang: str = "hi"
    message: str = ""  # the settle-up note, drafted for anyone a month or more behind
    entries: list[LedgerEntry] = Field(default_factory=list)
    simulated: bool = True


class LedgerDistributor(BaseModel):
    name: str
    owed_rs: int


class LedgerReport(BaseModel):
    chemist_id: str
    today: str
    shop: str
    customers: list[LedgerCustomer] = Field(default_factory=list)
    owed_to_you_rs: int = 0
    overdue_rs: int = 0
    owed_by_you_rs: int = 0
    distributors: list[LedgerDistributor] = Field(default_factory=list)
    note: str = ""


class LedgerVoice(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    text: str = Field(min_length=1, max_length=300)
    check: bool = Field(default=False, description="Read a credit or payment back without saving; 'check' comes back.")


class LedgerVoiceResult(BaseModel):
    action: Literal["credit", "paid", "balance", "remind", "unclear", "check"]
    customer: LedgerCustomer | None = None
    reply: str
    report: LedgerReport


class LedgerRemind(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    customer_id: str = Field(min_length=1, max_length=40)
