"""Business operations behind the API: inbox, parsing, order approval, ASHA loop, approvals, metrics.

Design for blame: every approval, every clerk edit and every accepted uncertain line is written
to the audit log with who did it and when. Nothing is silently corrected.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Any, TypeVar

from . import ledger as lb
from . import realdata
from . import refill as rf
from .catalogue import Catalogue
from .config import MANUAL_MIN_PER_10_LINES, REVIEW_MIN_PER_10_LINES, Settings
from .errors import AppError, BadRequest, Conflict, NotFound
from .expiry import deliveries, rejected_sentence, shelf_report
from .extended import ExtendedData, nearest_pin_factory
from .fieldnote import FieldNote, FieldNoteRequest, SavedFieldNote, read_note
from .gemini import GeminiClient
from .learned import apply_learned, learn_from_approval
from .models import (
    ActionApproved,
    ActionApproveRequest,
    Alert,
    AshaReportResult,
    ExpiryReport,
    Explanation,
    LedgerRemind,
    LedgerReport,
    LedgerVoice,
    LedgerVoiceResult,
    Metrics,
    OrderCreate,
    OrderLine,
    OrderRecord,
    ParsedOrder,
    RefillAct,
    RefillReport,
    RefillStockSend,
    RefillVoice,
    RefillVoiceResult,
    ReorderLine,
    ReorderSend,
    ReorderSuggestion,
    ReturnClaim,
    ReturnLine,
    ReturnLotIn,
    ReturnSend,
    SplitPlan,
    SplitRequest,
    SplitSend,
    SwapPlan,
    SwapRequest,
    VisitItem,
)
from .parsing import (
    SUFFIX_BY_MIME,
    Upload,
    detect_mime,
    offline_media_guidance,
    parse_asha_report,
    parse_order,
    with_count_checks,
)
from .reorder import order_text
from .reorder import suggest as suggest_reorder
from .signal import SignalService, report_delta
from .split import HOME, load_accounts, plan_split
from .store import Reference, Store, new_id, utc_now
from .swap import load_jan_aushadhi, plan_swaps, salt_line, same_salt, shop_stocked
from .talkback import Clarification, apply_clarifications

NOTES_MAX = 300
_F = TypeVar("_F", bound=Callable[..., Any])


def serial(fn: _F) -> _F:
    """Check-then-write steps (is it still on the shelf, is it still owed, was it already ordered) run one at a time:
    FastAPI runs sync endpoints on a thread pool, and the store's lock only covers each single write."""
    @wraps(fn)
    def run(self: Services, *a: Any, **kw: Any) -> Any:
        with self._write_lock:
            return fn(self, *a, **kw)
    return run  # type: ignore[return-value]


class Services:
    def __init__(self, settings: Settings, ref: Reference, store: Store, catalogue: Catalogue,
                 gemini: GeminiClient, signal: SignalService, extended: ExtendedData | None = None) -> None:
        self.settings, self.ref, self.store = settings, ref, store
        self.catalogue, self.gemini, self.signal = catalogue, gemini, signal
        self.extended = extended or ExtendedData(settings)
        self._write_lock = threading.RLock()

    @property
    def media_dir(self) -> Path:
        """Where media sent through the app is kept so it can be replayed (next to the state file)."""
        return self.settings.state_file.parent / "media"

    # ------------------------------------------------------------------ inbox

    def all_messages(self) -> list[dict[str, Any]]:
        """Bundled demo messages, then messages chemists sent through the app (oldest first)."""
        return [*self.ref.inbox, *self.store.list_messages()]

    def find_message(self, message_id: str | None) -> dict[str, Any] | None:
        if not message_id:
            return None
        return next((m for m in self.all_messages() if m.get("id") == message_id), None)

    def message_media_path(self, message: dict[str, Any]) -> Path | None:
        """Resolve a message's media file: a bundled sample under data/, or an upload under .state/media."""
        media = message.get("media")
        if not media:
            return None
        if message.get("media_file"):
            root = self.media_dir.resolve()
            candidate = (root / Path(message["media_file"]).name).resolve()
            return candidate if candidate.is_file() and root in candidate.parents else None
        return self.ref.resolve_data_path(media)

    def send_from_chemist(self, chemist_id: str, upload: Upload | None, text: str | None,
                          clarifications: list[Clarification] | None = None) -> dict[str, Any]:
        """A chemist sends an order (voice note, photo or text). It lands in the distributor inbox as a new message."""
        chemist = self.ref.chemist(chemist_id)
        if chemist is None:
            raise NotFound("Chemist", chemist_id)
        text = (text or "").strip() or None
        if upload is None and not text:
            raise BadRequest("Send a voice note, a photo of the list, or some text.")
        message_id = new_id("msg")
        result = {"message_id": message_id, "status": "new"}
        msg: dict[str, Any] = {
            "id": message_id, "chemist_id": chemist_id,
            "received_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "type": "text", "text": text, "media": None, "expected": None, "source": "chemist_send",
        }
        if clarifications:
            # Only answers to a valid catalogue item are kept; the parse of this message applies them to its lines.
            msg["clarifications"] = [c.model_dump() for c in clarifications[:20]
                                     if c.sku_id is None or self.catalogue.get(c.sku_id) is not None]
        if upload is not None:
            mime = detect_mime(upload, ("audio", "image"))  # raises 400 for junk, before anything is stored
            if self.gemini.offline and not text and self.gemini.offline_samples.lookup(data=upload.data) is None:
                result["warning"] = offline_media_guidance(self.gemini, "order", "a sample")
            filename = f"{message_id}{SUFFIX_BY_MIME[mime]}"  # from the checked type, never the sender's filename
            self.media_dir.mkdir(parents=True, exist_ok=True)
            (self.media_dir / filename).write_bytes(upload.data)
            msg.update(type="voice" if mime.startswith("audio/") else "photo", media=f"uploads/{filename}",
                       media_file=filename, media_url=f"/api/media/{message_id}", mime_type=mime)
        self.store.add_message(msg)
        self.store.add_audit(chemist.get("owner_first_name") or chemist_id, "message_received", message_id,
                             f"{chemist['shop_name']} sent a {msg['type']} order through the app.",
                             detail={"chemist_id": chemist_id, "type": msg["type"]})
        return result

    def inbox(self) -> list[dict[str, Any]]:
        approved = {o.get("message_id"): o["order_id"] for o in self.store.list_orders() if o.get("message_id")}
        out = []
        for msg in self.all_messages():
            parsed = self.store.get_parse(msg["id"])
            status = "approved" if msg["id"] in approved else "parsed" if parsed else "new"
            chemist = self.ref.chemist(msg.get("chemist_id", "")) or {}
            out.append({**msg, "status": status, "parsed": parsed, "order_id": approved.get(msg["id"]),
                        "chemist": {"shop_name": chemist.get("shop_name"), "owner_first_name": chemist.get("owner_first_name"),
                                    "pin": chemist.get("pin"), "language": chemist.get("language")} if chemist else None})
        return out

    # ---------------------------------------------------------------- parsing

    def parse_order(self, chemist_id: str | None, message_id: str | None, upload: Upload | None,
                    text: str | None) -> ParsedOrder:
        item = self.find_message(message_id)
        if message_id and item is None and not upload and not text:
            raise NotFound("Inbox message", message_id)
        chemist_id = chemist_id or (item or {}).get("chemist_id")
        if not chemist_id:
            raise BadRequest("chemist_id is required.")
        chemist = self.ref.chemist(chemist_id)
        if chemist is None:
            raise NotFound("Chemist", chemist_id)

        expected_hint: dict[str, Any] | None = None
        if item and not upload and not text:
            if item.get("type") == "text":
                text = item.get("text")
            elif item.get("media"):
                path = self.message_media_path(item)
                if path is None:
                    raise NotFound("Sample file", item["media"])
                upload = Upload(data=path.read_bytes(), filename=path.name)
        if item and item.get("expected"):
            expected_path = self.ref.resolve_data_path(item["expected"])
            if expected_path is not None:
                expected_hint = json.loads(expected_path.read_text(encoding="utf-8"))

        parsed = parse_order(self.gemini, self.catalogue, chemist, message_id=message_id, upload=upload, text=text,
                             expected_hint=expected_hint)
        if item and item.get("clarifications") and text == item.get("text"):
            answers = [Clarification.model_validate(c) for c in item["clarifications"]]
            parsed = apply_clarifications(self.catalogue, parsed, answers)
        parsed = apply_learned(self.store, self.catalogue, parsed)
        self.store.save_parse(message_id or f"chemist:{chemist_id}", parsed.model_dump())
        self._record_stockouts(chemist, message_id, parsed)
        counts = {s: sum(1 for ln in parsed.lines if ln.status == s) for s in ("matched", "uncertain", "unknown")}
        self.store.log_parse({"at": utc_now(), "chemist_id": chemist_id, "message_id": message_id,
                              "lines": len(parsed.lines), "model": parsed.model, "latency_ms": parsed.latency_ms,
                              "cached": parsed.cached, **counts})
        return parsed

    # ------------------------------------------------------------ field notes

    def read_field_note(self, req: FieldNoteRequest) -> FieldNote:
        """A salesman's spoken visit note, read into structured demand. Nothing is stored."""
        return read_note(req, self.catalogue, self.ref.chemists, self.ref.area)

    def save_field_note(self, req: FieldNoteRequest, salesman: str) -> SavedFieldNote:
        """Store a visit note and add what ran out or was asked for to the stock-outs the radar reads."""
        note = self.read_field_note(req)
        chemist = self.ref.chemist(note.chemist_id or "")
        if chemist is None:
            raise BadRequest("Say or pick which shop this note is about.")
        note_id = new_id("fld")
        added = 0
        for kind, items in (("ran_out", note.ran_out), ("asked_for", note.asked_for)):
            for m in items:
                added += self.store.add_stockout({
                    "key": f"{note_id}|{m.sku_id}", "at": utc_now(), "chemist_id": chemist["chemist_id"],
                    "pin": chemist["pin"], "sku_id": m.sku_id, "qty_wanted": m.qty or 0, "text": m.said[:120],
                    "message_id": None, "source": "salesman", "kind": kind, "note_id": note_id,
                })
        self.store.add_field_note({"note_id": note_id, "at": utc_now(), "salesman": salesman[:60],
                                   "note": note.model_dump()})
        self.store.add_audit(salesman[:60] or "salesman", "field_note", note_id,
                             f"Visit note for {chemist['shop_name']}: {len(note.ran_out)} ran out, "
                             f"{len(note.asked_for)} asked for.", detail={"chemist_id": chemist["chemist_id"]})
        return SavedFieldNote(note_id=note_id, stockouts_added=added, note=note)

    def field_notes(self, limit: int = 20) -> list[dict[str, Any]]:
        return sorted(self.store.list_field_notes(), key=lambda n: n.get("at", ""), reverse=True)[:limit]

    def _record_stockouts(self, chemist: dict[str, Any], message_id: str | None, parsed: ParsedOrder) -> None:
        """Remember 'not available' mentions that name a catalogue item, once per message (feeds /api/stockouts)."""
        for phrase in parsed.not_available:
            sku_id = self.catalogue.resolve_name(phrase)
            if sku_id is None:
                continue
            key = f"{message_id or chemist['chemist_id']}|{sku_id}"
            self.store.add_stockout({"key": key, "at": utc_now(), "chemist_id": chemist["chemist_id"],
                                     "pin": chemist["pin"], "sku_id": sku_id, "qty_wanted": 0, "text": phrase[:120],
                                     "message_id": message_id})

    # ----------------------------------------------------------------- orders

    @serial
    def create_order(self, body: OrderCreate) -> str:
        chemist = self.ref.chemist(body.chemist_id)
        if chemist is None:
            raise NotFound("Chemist", body.chemist_id)
        if not body.lines:
            raise BadRequest("An order needs at least one line.")
        if body.message_id and any(o.get("message_id") == body.message_id for o in self.store.list_orders()):
            raise Conflict("This message already has an approved order.")
        final: list[OrderLine] = []
        for i, line in enumerate(body.lines, start=1):
            if self.catalogue.get(line.sku_id) is None:
                raise BadRequest(f"Line {i} ('{line.raw_text}') has no catalogue item. Pick one or remove the line.",
                                 code="line_without_sku")
            final.append(self.catalogue.enrich(line))

        original_lines = self._original_lines(body)
        order_id = new_id("ord")
        now = utc_now()
        prompted = self._prompted_for(body.message_id, final)
        record = OrderRecord(order_id=order_id, chemist_id=body.chemist_id, pin=chemist["pin"],
                             message_id=body.message_id, lines=final, approved_by=body.approved_by, created_at=now,
                             prompted=prompted)
        self.store.add_order(record.model_dump())

        edits, accepted = self._audit_line_changes(order_id, body.approved_by, original_lines, final)
        learn_from_approval(self.store, self.catalogue, chemist_id=body.chemist_id, order_id=order_id,
                            actor=body.approved_by, original=original_lines, final=final)
        units = sum(ln.qty for ln in final)
        self.store.add_audit(
            body.approved_by, "order_approved", order_id,
            f"Approved {len(final)} lines ({units} units) for {chemist['shop_name']}; {edits} edited, "
            f"{accepted} uncertain accepted as read.",
            detail={"chemist_id": body.chemist_id, "message_id": body.message_id, "lines": len(final), "units": units,
                    "edited_lines": edits, "uncertain_lines_accepted": accepted,
                    "ai_reading_found": original_lines is not None},
        )
        return order_id

    def _prompted_for(self, message_id: str | None, final: list[OrderLine]) -> dict[str, int]:
        """Units EarlyRx itself suggested for this order because of an alert, capped at what was approved per item."""
        msg = self.find_message(message_id) if message_id else None
        asked = (msg or {}).get("prompted") or {}
        approved: dict[str, int] = {}
        for ln in final:
            if ln.sku_id:
                approved[ln.sku_id] = approved.get(ln.sku_id, 0) + ln.qty
        return {sku: min(int(n), approved[sku]) for sku, n in asked.items() if sku in approved and int(n) > 0}

    # ------------------------------------------------------- 10x: predictive reorder

    def reorder_suggestion(self, chemist_id: str) -> ReorderSuggestion:
        chemist = self.ref.chemist(chemist_id)
        if chemist is None:
            raise NotFound("Chemist", chemist_id)
        return suggest_reorder(
            chemist, self.catalogue, self.signal.alerts(), as_of=self.signal.engine.as_of,
            orders=self.extended.frame("orders"), lines=self.extended.frame("order_lines"),
            shortages=self.extended.frame("not_available_log"), live_orders=self.store.list_orders(),
            area=self.ref.area(chemist["pin"]), radar=self.signal.radar(),
        )

    @serial
    def send_reorder(self, body: ReorderSend) -> dict[str, Any]:
        """The chemist accepts a suggested reorder (as is or edited). It lands in the inbox already read, and the
        alert-driven extra is recorded so the outbreak signal does not count EarlyRx's own nudge."""
        chemist = self.ref.chemist(body.chemist_id)
        if chemist is None:
            raise NotFound("Chemist", body.chemist_id)
        lines: list[ReorderLine] = []
        for i, item in enumerate(body.lines, start=1):
            sku = self.catalogue.get(item.sku_id)
            if sku is None:
                raise BadRequest(f"Line {i} has no catalogue item.", code="line_without_sku")
            boost = min(item.boost_qty, item.qty)
            lines.append(ReorderLine(sku_id=sku.sku_id, brand=sku.brand, strength=sku.strength, unit=sku.unit,
                                     group=sku.group, qty=item.qty, base_qty=item.qty - boost, boost_qty=boost))
        prompted = {ln.sku_id: ln.boost_qty for ln in lines if ln.boost_qty}
        extra = sum(prompted.values())
        return self._send_suggested(
            chemist, body.chemist_id, lines, source="reorder",
            notes="Suggested by EarlyRx from this shop's own ordering and accepted by the chemist.",
            model="EarlyRx reorder (no AI reading needed)", kind="reorder_sent",
            summary=f"{chemist['shop_name']} accepted a suggested reorder of {len(lines)} lines"
            + (f", {extra} units of it suggested because of an alert." if extra else "."),
        )

    def _send_suggested(self, chemist: dict[str, Any], chemist_id: str, lines: list[ReorderLine], *, source: str,
                        notes: str, model: str, kind: str, summary: str) -> dict[str, Any]:
        """An order EarlyRx drafted and the chemist accepted: it lands in the inbox already read. Each line's
        boost_qty is prompted demand, recorded so the outbreak signal leaves it out."""
        text = order_text(lines)
        message_id = new_id("msg")
        prompted = {ln.sku_id: ln.boost_qty for ln in lines if ln.boost_qty}
        self.store.add_message({
            "id": message_id, "chemist_id": chemist_id,
            "received_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "type": "text", "text": text, "media": None, "expected": None, "source": source, "prompted": prompted,
        })
        parsed = ParsedOrder(
            message_id=message_id, chemist_id=chemist_id, language=chemist.get("language") or "hi", transcript=text,
            lines=[self.catalogue.enrich(OrderLine(raw_text=f"{ln.brand} {ln.qty} {ln.unit}", sku_id=ln.sku_id, qty=ln.qty,
                                                   unit=ln.unit, confidence=1.0, status="matched")) for ln in lines],
            notes=notes, model=model,
        )
        self.store.save_parse(message_id, parsed.model_dump())
        self.store.add_audit(chemist.get("owner_first_name") or chemist_id, kind, message_id, summary,
                             detail={"chemist_id": chemist_id, "lines": len(lines), "prompted": prompted})
        return {"message_id": message_id, "status": "parsed", "text": text}

    # ------------------------------------------------------- 10x: split one order across distributors

    def split_plan(self, body: SplitRequest) -> SplitPlan:
        chemist = self.ref.chemist(body.chemist_id)
        if chemist is None:
            raise NotFound("Chemist", body.chemist_id)
        for i, item in enumerate(body.lines, start=1):
            if self.catalogue.get(item.sku_id) is None:
                raise BadRequest(f"Line {i} has no catalogue item.", code="line_without_sku")
        accounts = load_accounts(body.chemist_id, self.extended.dir, self.extended.frame("distributor_offers"),
                                 self.extended.frame("distributor_credit"))
        return plan_split([(i.sku_id, i.qty) for i in body.lines], accounts, self.catalogue)

    # ------------------------------------------------------- 10x: same-salt swaps and Jan Aushadhi

    def _real_prices(self) -> tuple[Any, Any]:
        real_dir = self.settings.data_dir / "real"
        return load_jan_aushadhi(real_dir / "jan_aushadhi.csv"), realdata.medicine_matches(real_dir / "medicine_match.csv")

    def swap_plan(self, body: SwapRequest) -> SwapPlan:
        """Lines the usual distributor can't fill that a same-salt brand in its stock can, and the Jan Aushadhi
        price for each salt on the order."""
        if self.ref.chemist(body.chemist_id) is None:
            raise NotFound("Chemist", body.chemist_id)
        for item in body.lines:
            if self.catalogue.get(item.sku_id) is None:
                raise BadRequest(f"Line {item.ref + 1} has no catalogue item.", code="line_without_sku")
        accounts = load_accounts(body.chemist_id, self.extended.dir, self.extended.frame("distributor_offers"),
                                 self.extended.frame("distributor_credit"))
        ja, real = self._real_prices()
        return plan_swaps([(i.ref, i.sku_id, i.qty) for i in body.lines], accounts.get(HOME), self.catalogue, ja,
                          real, self._stocked(body.chemist_id))

    def _stocked(self, chemist_id: str) -> Any:
        orders, lines = self.extended.frame("orders"), self.extended.frame("order_lines")
        rows: list[tuple[str, str]] = []
        if orders is not None and lines is not None:
            mine = orders.loc[orders["chemist_id"] == chemist_id, ["order_id", "chemist_id"]]
            merged = lines.merge(mine, on="order_id")
            rows = list(zip(merged["chemist_id"], merged["sku_id"].astype(str), strict=True))
        rows += [(o.get("chemist_id", ""), ln["sku_id"]) for o in self.store.list_orders()
                 for ln in o.get("lines", []) if ln.get("sku_id")]
        return shop_stocked(chemist_id, rows)

    def salt(self, sku_id: str) -> dict[str, Any]:
        """Every catalogue brand with this item's salt, and the Jan Aushadhi generic for it."""
        sku = self.catalogue.get(sku_id)
        if sku is None:
            raise NotFound("Item", sku_id)
        ja, real = self._real_prices()
        return {"item": salt_line(sku, ja, real).model_dump(),
                "same_salt": [salt_line(s, ja, real).model_dump() for s in same_salt(self.catalogue, sku)]}

    # ------------------------------------------------------- 10x: expiry on the shelf and drafted returns

    def _home_name(self, chemist_id: str) -> str:
        accounts = load_accounts(chemist_id, self.extended.dir, self.extended.frame("distributor_offers"),
                                 self.extended.frame("distributor_credit"))
        home = accounts.get(HOME)
        return home.short_name if home else "Your distributor"

    def _claimed(self, chemist_id: str) -> dict[tuple[str, str], int]:
        out: dict[tuple[str, str], int] = {}
        for claim in self.store.list_returns():
            if claim.get("chemist_id") == chemist_id:
                for ln in claim.get("lines", []):
                    key = (ln["sku_id"], ln["batch_no"])
                    out[key] = out.get(key, 0) + int(ln["qty"])
        return out

    def expiry_report(self, chemist_id: str) -> ExpiryReport:
        """Batches on this shop's shelf that won't sell before they expire, with what to do about each."""
        chemist = self.ref.chemist(chemist_id)
        if chemist is None:
            raise NotFound("Chemist", chemist_id)
        prices_frame = self.extended.frame("sku_prices")
        prices = ({str(k): float(v) for k, v in zip(prices_frame["sku_id"], prices_frame["ptr_rs"], strict=True)}
                  if prices_frame is not None else {})
        home = self._home_name(chemist_id)
        report = shelf_report(
            chemist, self.catalogue, today=self.signal.engine.as_of + timedelta(days=1), home=home,
            orders=self.extended.frame("orders"), lines=self.extended.frame("order_lines"),
            batches=self.extended.frame("batches"), prices=prices, live_orders=self.store.list_orders(),
            alerts=self.signal.alerts(), area=self.ref.area(chemist["pin"]), claimed=self._claimed(chemist_id),
        )
        report.rejected = rejected_sentence(self.extended.frame("returns_claims"), home)
        return report

    @serial
    def send_return(self, body: ReturnSend) -> ReturnClaim:
        """Send an expiry return to the usual distributor. Only batches EarlyRx traced to its deliveries and that are
        inside its return window can go, never more than is on the shelf, and only once each batch is photographed:
        the reasons expiry claims get rejected. A return is not demand, so the outbreak signal never sees it."""
        chemist = self.ref.chemist(body.chemist_id)
        if chemist is None:
            raise NotFound("Chemist", body.chemist_id)
        if not body.photos_confirmed:
            raise BadRequest("Photograph each batch number and expiry first.", code="photos_missing")
        report = self.expiry_report(body.chemist_id)
        lots = {(lot.sku_id, lot.batch_no): lot for lot in report.lots}
        lines: list[ReturnLine] = []
        asked: dict[tuple[str, str], int] = {}
        for item in body.lots:  # the same batch listed twice is one batch: add it up before checking the shelf
            asked[(item.sku_id, item.batch_no)] = asked.get((item.sku_id, item.batch_no), 0) + item.qty
        for (sku_id, batch_no), qty in asked.items():
            item = ReturnLotIn.model_construct(sku_id=sku_id, batch_no=batch_no, qty=qty)
            lot = lots.get((item.sku_id, item.batch_no))
            if lot is None:
                raise BadRequest(f"Batch {item.batch_no} is not on this shop's shelf from {report.home}.",
                                 code="batch_not_supplied")
            if lot.action not in ("return", "wait") or not (lot.return_opens <= report.today <= lot.return_closes):
                raise BadRequest(f"Batch {item.batch_no} is outside {report.home}'s return window.",
                                 code="outside_return_window")
            if item.qty > lot.left:
                raise BadRequest(f"Only {lot.left} of batch {item.batch_no} are on the shelf.", code="more_than_left")
            lines.append(ReturnLine(sku_id=lot.sku_id, brand=lot.brand, batch_no=lot.batch_no, expiry=lot.expiry,
                                    qty=item.qty, unit=lot.unit, value_rs=round(item.qty * lot.ptr_rs, 2)))
        value = round(sum(ln.value_rs for ln in lines), 2)
        if value <= 0:
            raise BadRequest("This return has no value at your invoiced price.", code="zero_value")
        claim = ReturnClaim(
            claim_id=new_id("ret"), chemist_id=body.chemist_id, distributor=report.home, lines=lines, value_rs=value,
            sent_at=datetime.now().astimezone().isoformat(timespec="seconds"),
            note="Simulated: the return reaches the demo distributor's records, not a real one.",
        )
        self.store.add_return(claim.model_dump())
        self.store.add_audit(
            chemist.get("owner_first_name") or body.chemist_id, "return_sent", claim.claim_id,
            f"{chemist['shop_name']} sent an expiry return of {len(lines)} batches to {report.home}, "
            f"worth Rs {value:,.0f} at invoiced price.",
            detail={"chemist_id": body.chemist_id, "batches": [ln.batch_no for ln in lines], "value_rs": value},
        )
        return claim

    # ------------------------------------------------------- 10x: refill reminders for chronic patients

    def _today(self) -> date:
        return self.signal.engine.as_of + timedelta(days=1)

    def _register(self, chemist_id: str) -> tuple[dict[str, Any], list[rf.Patient]]:
        chemist = self.ref.chemist(chemist_id)
        if chemist is None:
            raise NotFound("Chemist", chemist_id)
        today = self._today()
        delivered = deliveries(chemist_id, self.extended.frame("orders"), self.extended.frame("order_lines"), [], today)
        seeded = rf.seed(chemist, self.catalogue, delivered, today, self.ref.is_chronic)
        return chemist, rf.replay(seeded, self.store.list_refill_events(), chemist_id)

    def refill_report(self, chemist_id: str) -> RefillReport:
        """This shop's regular BP and diabetes patients: who is due, lapsed or fine, each with a drafted reminder."""
        chemist, patients = self._register(chemist_id)
        report = rf.report(chemist, self.catalogue, patients, self._today())
        today = self._today().isoformat()
        if any(e.get("kind") == "stock_ordered" and e.get("chemist_id") == chemist_id and e.get("day") == today
               for e in self.store.list_refill_events()):
            report.stock_ordered_on = today
        return report

    def _refill_event(self, chemist: dict[str, Any], kind: str, p: rf.Patient, **extra: Any) -> None:
        self.store.add_refill_event({"kind": kind, "chemist_id": chemist["chemist_id"], "patient_id": p.patient_id,
                                     "day": self._today().isoformat(), "at": utc_now(), **extra})
        if kind == "remind":
            # The audit names the medicine, never the patient: the register stays on the shop's screen.
            sku = self.catalogue.get(p.sku_id)
            self.store.add_audit(chemist.get("owner_first_name") or chemist["chemist_id"], "refill_reminded",
                                 p.patient_id, f"{chemist['shop_name']} sent a refill reminder for "
                                 f"{sku.brand if sku else p.sku_id} (simulated, not really sent).",
                                 detail={"chemist_id": chemist["chemist_id"], "sku_id": p.sku_id})

    @serial
    def refill_act(self, body: RefillAct) -> RefillReport:
        chemist, patients = self._register(body.chemist_id)
        p = next((x for x in patients if x.patient_id == body.patient_id), None)
        if p is None:
            raise NotFound("Patient", body.patient_id)
        self._refill_event(chemist, body.action, p)
        return self.refill_report(body.chemist_id)

    @serial
    def refill_voice(self, body: RefillVoice) -> RefillVoiceResult:
        """What the chemist said about a patient: added, came for a refill, remind them, or stop reminding."""
        chemist, patients = self._register(body.chemist_id)
        lang = chemist.get("language") or "hi"
        text = body.text.strip()
        action = rf.intent(text)
        if action != "add":
            pool = [x for x in patients if not x.stopped] or patients
            p = rf.narrow(rf.find_patient(text, pool), pool, text,
                          lambda sku_id: (s.brand if (s := self.catalogue.get(sku_id)) else sku_id))
            if p is None:
                return RefillVoiceResult(action="unclear", reply=rf.reply("unclear", lang),
                                         report=self.refill_report(body.chemist_id))
            self._refill_event(chemist, action, p)
            sku = self.catalogue.get(p.sku_id)
            after = rf.replay([p], [{"kind": action, "chemist_id": chemist["chemist_id"], "patient_id": p.patient_id,
                                     "day": self._today().isoformat()}], chemist["chemist_id"])[0]
            due = after.last_bought + timedelta(days=after.every_days)
            report = self.refill_report(body.chemist_id)
            return RefillVoiceResult(
                action=action,  # type: ignore[arg-type]
                patient=next((r for r in report.patients if r.patient_id == p.patient_id), None),
                reply=rf.reply(action, lang, after, sku.brand if sku else "", sku.unit if sku else "", due),
                report=report)
        parsed = parse_order(self.gemini, self.catalogue, chemist, text=text)
        line = next((ln for ln in parsed.lines if ln.sku_id), None)
        label = rf.label_before(text, line.raw_text) if line else ""
        sku = self.catalogue.get(line.sku_id) if line and line.sku_id else None
        if sku is None or not label:
            return RefillVoiceResult(action="unclear", reply=rf.reply("unclear", lang),
                                     report=self.refill_report(body.chemist_id))
        assert line is not None
        p = rf.Patient(new_id("pt"), label, sku.sku_id, max(1, min(line.qty, 20)), rf.every_from(text), self._today(),
                       lang, simulated=False)
        self._refill_event(chemist, "add", p, label=p.label, sku_id=p.sku_id, qty=p.qty, every_days=p.every_days,
                           lang=lang)
        report = self.refill_report(body.chemist_id)
        return RefillVoiceResult(action="add", patient=next((r for r in report.patients if r.patient_id == p.patient_id), None),
                                 reply=rf.reply("add", lang, p, sku.brand, sku.unit), report=report)

    # -------------------------------------------------------------------------------------------- udhaar book

    def _book(self, chemist_id: str) -> tuple[dict[str, Any], dict[str, lb.Account]]:
        chemist = self.ref.chemist(chemist_id)
        if chemist is None:
            raise NotFound("Chemist", chemist_id)
        return chemist, lb.replay(lb.seed(chemist_id, self._today()), self.store.list_ledger_events(), chemist_id)

    def ledger_report(self, chemist_id: str) -> LedgerReport:
        """Who owes the shop what and since when, against what the shop owes its distributors."""
        chemist, accounts = self._book(chemist_id)
        dists = load_accounts(chemist_id, self.extended.dir, self.extended.frame("distributor_offers"),
                              self.extended.frame("distributor_credit"))
        owed = [(a.short_name, a.outstanding) for a in dists.values()]
        return lb.report(chemist, accounts, self._today(), owed)

    def _ledger_event(self, chemist: dict[str, Any], kind: str, label: str, **extra: Any) -> None:
        self.store.add_ledger_event({"kind": kind, "chemist_id": chemist["chemist_id"], "customer": label,
                                     "day": self._today().isoformat(), "at": utc_now(), **extra})

    def _customer(self, report: LedgerReport, label: str) -> Any:
        cid = lb.customer_id(label)
        return next((c for c in report.customers if c.customer_id == cid), None)

    @serial
    def ledger_remind(self, body: LedgerRemind) -> LedgerReport:
        chemist, accounts = self._book(body.chemist_id)
        acc = next((a for a in accounts.values() if lb.customer_id(a.label) == body.customer_id), None)
        if acc is None:
            raise NotFound("Customer", body.customer_id)
        self._remind_ledger(chemist, acc)
        return self.ledger_report(body.chemist_id)

    def _remind_ledger(self, chemist: dict[str, Any], acc: lb.Account) -> None:
        self._ledger_event(chemist, "remind", acc.label)
        # The audit records that a note was drafted, never who it was for or how much: the book is the shop's alone.
        self.store.add_audit(chemist.get("owner_first_name") or chemist["chemist_id"], "ledger_reminded",
                             chemist["chemist_id"], f"{chemist['shop_name']} drafted a settle-up note for a credit "
                             "customer (simulated, not sent).", detail={"chemist_id": chemist["chemist_id"]})

    @serial
    def ledger_voice(self, body: LedgerVoice) -> LedgerVoiceResult:
        """A spoken line for the udhaar book: credit given, money paid back, what someone owes, or a settle-up note."""
        chemist, accounts = self._book(body.chemist_id)
        lang = chemist.get("language") or "hi"
        text = body.text.strip()
        action = lb.intent(text)
        fits = lb.candidates(text, accounts)
        acc = fits[0] if len(fits) == 1 else None
        parsed = parse_order(self.gemini, self.catalogue, chemist, text=text) if action == "credit" else None
        items = [ln for ln in parsed.lines if ln.sku_id] if parsed else []
        masked = lb.mask_items(text, [ln.raw_text for ln in items])
        said = lb.amount_in(text, masked)

        def which() -> LedgerVoiceResult:
            joined = (" or " if lang == "en" else " ya ").join(a.label for a in fits[:3])
            return done("unclear", reply=lb.reply("which", lang, joined))

        def done(act: str, label: str = "", reply: str = "") -> LedgerVoiceResult:
            report = self.ledger_report(body.chemist_id)
            return LedgerVoiceResult(action=act, reply=reply or lb.reply(act, lang),  # type: ignore[arg-type]
                                     customer=self._customer(report, label) if label else None, report=report)

        if action == "unclear":
            return done("unclear")
        if action == "credit":
            if said is None:
                return done("unclear", reply=lb.reply("no_amount", lang))
            name = lb.name_before(text, said[1], masked)
            if name:
                key = name.lower()
                if key in accounts:
                    acc = accounts[key]
                elif len(fits) > 1:
                    return which()  # "Sharma" with Sharma ji and Sharma aunty on the book: ask, never open a third
                elif not (acc and len(name.split()) == 1 and acc.label.split()[0].lower() == key):
                    acc = lb.Account(name, lang=lang)  # someone new
            if acc is None:
                return which() if len(fits) > 1 else done("unclear", reply=lb.reply("who", lang))
            note = ", ".join(dict.fromkeys(s.brand for ln in items if (s := self.catalogue.get(ln.sku_id or ""))))
            self._ledger_event(chemist, "credit", acc.label, amount=said[0], note=note[:120], entry_id=new_id("ud"),
                               lang=acc.lang)
            return done("credit", acc.label, lb.reply("credit", lang, acc.label, said[0], acc.balance + said[0]))
        if acc is None:
            return which() if len(fits) > 1 else done("unclear", reply=lb.reply("who", lang))
        if action == "balance":
            return done("balance", acc.label, lb.reply("balance", lang, acc.label, balance=acc.balance))
        if action == "remind":
            if acc.balance <= 0:
                return done("balance", acc.label, lb.reply("balance", lang, acc.label, balance=0))
            self._remind_ledger(chemist, acc)
            return done("remind", acc.label, lb.reply("remind", lang, acc.label))
        # paid
        if said is None:
            return done("unclear", acc.label, lb.reply("no_amount", lang))
        if said[0] > acc.balance:
            return done("unclear", acc.label, lb.reply("overpaid", lang, acc.label, balance=max(acc.balance, 0)))
        self._ledger_event(chemist, "paid", acc.label, amount=said[0], entry_id=new_id("ud"), lang=acc.lang)
        return done("paid", acc.label, lb.reply("paid", lang, acc.label, said[0], acc.balance - said[0]))

    @serial
    def send_refill_stock(self, body: RefillStockSend) -> dict[str, Any]:
        """Order what the week's refills need. Units for patients who had lapsed are prompted demand (only the
        reminder brings them back), so the outbreak signal's chronic yardstick never moves because of EarlyRx."""
        report = self.refill_report(body.chemist_id)
        chemist = self.ref.chemist(body.chemist_id) or {}
        if not report.stock:
            raise BadRequest("No refills are due this week.", code="nothing_due")
        if report.stock_ordered_on:  # once a day: a reload or a second tap must not order the same stock again
            raise Conflict("This week's refill stock was already ordered today.")
        lines: list[ReorderLine] = []
        for s in report.stock:
            sku = self.catalogue.get(s.sku_id)
            if sku is not None:
                lines.append(ReorderLine(sku_id=sku.sku_id, brand=sku.brand, strength=sku.strength, unit=sku.unit,
                                         group=sku.group, qty=s.qty, base_qty=s.qty - s.lapsed_qty,
                                         boost_qty=s.lapsed_qty))
        lapsed = sum(s.lapsed_qty for s in report.stock)
        out = self._send_suggested(
            chemist, body.chemist_id, lines, source="refill",
            notes="Stock for this week's refill reminders, accepted by the chemist. No patient details are sent.",
            model="EarlyRx refills (no AI reading needed)", kind="refill_stock_sent",
            summary=f"{chemist.get('shop_name', body.chemist_id)} ordered stock for {sum(s.patients for s in report.stock)} "
            f"refills due this week" + (f"; {lapsed} units are for lapsed patients and left out of the signal." if lapsed else "."),
        )
        self.store.add_refill_event({"kind": "stock_ordered", "chemist_id": body.chemist_id, "patient_id": "",
                                     "day": self._today().isoformat(), "at": utc_now(), "message_id": out["message_id"]})
        return {**out, "prompted_units": lapsed}

    @serial
    def send_split(self, body: SplitSend) -> dict[str, Any]:
        """Send each part of the plan to its distributor. The usual distributor's part (plus anything nobody has in
        stock, so it can source it) lands in the inbox already read; other parts go to the simulated distributors and
        count towards the outbreak signal straight away."""
        plan = self.split_plan(body)
        over = [p.short_name for p in plan.parts if p.over_credit]
        if over:
            raise BadRequest(f"Over your credit room at {', '.join(over)}. Clear some dues or take lines off first.",
                             code="over_credit")
        chemist = self.ref.chemist(body.chemist_id) or {}
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        home = next((p for p in plan.parts if p.distributor_id == HOME), None)
        home_lines = [(ln.sku_id, ln.qty) for ln in (home.lines if home else [])] + [(u.sku_id, u.qty) for u in plan.unfilled]
        others = [p for p in plan.parts if p.distributor_id != HOME]
        elsewhere = "; ".join(f"{p.short_name}: " + ", ".join(f"{ln.brand} {ln.qty}" for ln in p.lines) for p in others)

        unmatched = [u for u in body.unmatched if u.raw_text.strip()]
        message_id = None
        if home_lines or unmatched:
            message_id = new_id("msg")
            spoken = body.text.strip()
            self.store.add_message({
                "id": message_id, "chemist_id": body.chemist_id, "received_at": now, "type": "text",
                "text": spoken or ", ".join([f"{self.catalogue.get(s).brand} {q}" for s, q in home_lines]  # type: ignore[union-attr]
                                            + [f"{u.raw_text.strip()} {u.qty}" for u in unmatched]),
                "media": None, "expected": None, "source": "split", "split_elsewhere": elsewhere,
            })
            lines = [self.catalogue.enrich(OrderLine(raw_text=f"{self.catalogue.get(s).brand} {q}", sku_id=s, qty=q,  # type: ignore[union-attr]
                                                     unit=self.catalogue.get(s).unit, confidence=1.0, status="matched"))  # type: ignore[union-attr]
                     for s, q in home_lines]
            # Lines nobody could match still reach the clerk, so a split never quietly drops what was said.
            lines += [OrderLine(raw_text=u.raw_text.strip(), qty=u.qty, status="unknown",
                                reason="Not matched to the catalogue. Check with the chemist.") for u in unmatched]
            note = f"Split order. Sent elsewhere for price or stock: {elsewhere}." if elsewhere else ""
            self.store.save_parse(message_id, ParsedOrder(
                message_id=message_id, chemist_id=body.chemist_id, language=chemist.get("language") or "hi",
                transcript=spoken, lines=lines, notes=note, model="EarlyRx split (read before sending)",
            ).model_dump())

        sent_parts: list[dict[str, Any]] = []
        for part in others:
            ext_id = new_id("ext")
            ext_lines: list[dict[str, Any]] = []
            for ln in part.lines:
                sku = self.catalogue.get(ln.sku_id)
                ext_lines.append({"sku_id": ln.sku_id, "brand": ln.brand, "qty": ln.qty, "unit": ln.unit,
                              "group": sku.group if sku else None, "price_rs": ln.price_rs})
            self.store.add_external_order({
                "order_id": ext_id, "distributor_id": part.distributor_id, "distributor": part.name,
                "chemist_id": body.chemist_id, "pin": chemist.get("pin"), "lines": ext_lines, "total_rs": part.total_rs,
                "created_at": now, "simulated": True,
            })
            sent_parts.append({"order_id": ext_id, "distributor": part.short_name, "lines": len(ext_lines),
                               "total_rs": part.total_rs, "delivers": part.delivers})
        self.store.add_audit(
            chemist.get("owner_first_name") or body.chemist_id, "split_sent", message_id or sent_parts[0]["order_id"],
            f"{chemist.get('shop_name', body.chemist_id)} split an order across {len(plan.parts)} distributors"
            + (f", saving about ₹{plan.saving_rs:,.0f}." if plan.saving_rs else "."),
            detail={"chemist_id": body.chemist_id, "parts": [p.distributor_id for p in plan.parts],
                    "saving_rs": plan.saving_rs, "unfilled": len(plan.unfilled), "unmatched": len(unmatched)},
        )
        return {"message_id": message_id, "elsewhere": sent_parts, "saving_rs": plan.saving_rs}

    def _original_lines(self, body: OrderCreate) -> list[dict[str, Any]] | None:
        """The AI's reading to diff against: sent by the client, else the stored parse."""
        if body.original_lines is not None:
            return [ln.model_dump() for ln in body.original_lines]
        stored = self.store.get_parse(body.message_id or f"chemist:{body.chemist_id}")
        return stored.get("lines", []) if stored else None

    @staticmethod
    def _snap(line: dict[str, Any]) -> dict[str, Any]:
        keys = ("raw_text", "sku_id", "brand", "strength", "qty", "unit", "status", "confidence")
        return {k: line.get(k) for k in keys}

    def _audit_line_changes(self, order_id: str, actor: str, original: list[dict[str, Any]] | None,
                            final: list[OrderLine]) -> tuple[int, int]:
        """Compare approved lines with what the AI returned and log every difference (design for blame)."""
        if original is None:
            return 0, 0
        remaining = list(original)
        edits = accepted = 0
        for line in final:
            after = self._snap(line.model_dump())
            idx = next((i for i, o in enumerate(remaining) if o.get("raw_text") == line.raw_text), None)
            if idx is None:
                self.store.add_audit(actor, "line_added", order_id,
                                     f"Added '{line.raw_text}' as {line.brand} {line.strength}, qty {line.qty}.",
                                     after=after)
                edits += 1
                continue
            before = remaining.pop(idx)
            changed = [k for k in ("sku_id", "qty", "unit") if before.get(k) != getattr(line, k)]
            if changed:
                diff = ", ".join(f"{k} {before.get(k)} -> {getattr(line, k)}" for k in changed)
                self.store.add_audit(actor, "line_edited", order_id, f"'{line.raw_text}': {diff}",
                                     before=self._snap(before), after=after, detail={"changed": changed})
                edits += 1
            elif before.get("status") != "matched":
                pct = round(float(before.get("confidence") or 0) * 100)
                self.store.add_audit(
                    actor, "uncertain_accepted", order_id,
                    f"'{line.raw_text}' was {before.get('status')} ({pct}%) and was accepted as read: "
                    f"{line.brand} {line.strength}.",
                    before=self._snap(before), after=after)
                accepted += 1
        for gone in remaining:
            self.store.add_audit(actor, "line_removed", order_id,
                                 f"Removed '{gone.get('raw_text')}' (AI read it as {gone.get('brand') or 'unknown'}).",
                                 before=self._snap(gone))
            edits += 1
        return edits, accepted

    # ------------------------------------------------------------- ASHA loop

    def asha_report(self, asha_id: str, locality_id: str, upload: Upload | None, text: str | None,
                    replaces: str | None = None, draft: bool = False) -> AshaReportResult:
        """Store one ASHA visit report. `replaces` is the report_id of her earlier report for the same visit when she
        corrects it on the confirm screen: the correction takes its place instead of counting as a second visit."""
        asha = self.ref.asha_by_id(asha_id)
        if asha is None:
            raise NotFound("ASHA worker", asha_id)
        locality = self.ref.locality(locality_id)
        if locality is None:
            raise NotFound("Locality", locality_id)
        if locality["pin"] != asha["pin"]:
            raise AppError(422, "wrong_area",
                           f"{locality['name']} is outside this ASHA's area (pin {asha['pin']}). "
                           "Pick a locality from her own visit list.")
        if replaces is not None:
            earlier_report = next((r for r in self.store.list_asha_reports() if r.get("report_id") == replaces), None)
            if earlier_report is None:
                raise NotFound("ASHA report", replaces)
            if (earlier_report["asha_id"], earlier_report["locality_id"]) != (asha_id, locality_id):
                raise BadRequest("A correction must be for the same ASHA and the same locality as the report it fixes.")
        parsed = parse_asha_report(self.gemini, asha, upload=upload, text=text)
        report = with_count_checks(parsed.report.model_copy(update={"notes": parsed.report.notes[:NOTES_MAX]}))
        digest = hashlib.sha256(" ".join(report.transcript.lower().split()).encode("utf-8")).hexdigest()
        today = utc_now()[:10]
        for earlier in self.store.list_asha_reports():
            if earlier.get("report_id") == replaces:
                continue
            if (earlier["asha_id"], earlier["locality_id"], earlier.get("transcript_hash"),
                    str(earlier.get("created_at", ""))[:10]) == (asha_id, locality_id, digest, today):
                raise Conflict("This exact report was already submitted today for this locality; it was not counted twice.")

        if draft:
            # Read back only. Nothing is stored, counted or logged until she confirms.
            return AshaReportResult(**report.model_dump(), model=parsed.model, latency_ms=parsed.latency_ms)

        pin = locality["pin"]
        before = {a.alert_id: a for a in self.signal.alerts() if pin in a.pins}
        report_id = new_id("rep")
        record = {"report_id": report_id, "asha_id": asha_id, "locality_id": locality_id,
                  "locality": locality["name"], "pin": pin, "created_at": utc_now(),
                  "transcript_hash": digest, **report.model_dump()}
        if replaces is not None:
            record["replaces"] = replaces
        self.store.add_asha_report(record)

        updates: list[dict[str, Any]] = []
        for alert in self.signal.alerts():
            if pin not in alert.pins:
                continue
            old = before.get(alert.alert_id)
            updates.append({
                "alert_id": alert.alert_id, "group": alert.group, "group_label": alert.group_label,
                "old_confidence": old.confidence if old else alert.base_confidence,
                "new_confidence": alert.confidence, "old_status": old.status if old else "open",
                "new_status": alert.status, "delta": report_delta(alert.group, record),
            })
        updates.sort(key=lambda u: -abs(u["delta"]))
        moved = "; ".join(
            f"{u['group_label']} {round(u['old_confidence'] * 100)}% -> {round(u['new_confidence'] * 100)}%"
            for u in updates) or "no open alert covers this area"
        self.store.add_audit(
            asha_id, "asha_report", report_id,
            f"ASHA report from {locality['name']}: {report.households_visited} households visited; {moved}.",
            after=report.model_dump(exclude={"transcript"}),
            detail={"locality_id": locality_id, "pin": pin, "updates": [
                {k: u[k] for k in ("alert_id", "old_confidence", "new_confidence", "new_status")} for u in updates]},
        )
        primary = updates[0] if updates else None
        return AshaReportResult(
            **report.model_dump(), alert_id=primary["alert_id"] if primary else None,
            new_confidence=primary["new_confidence"] if primary else None, report_id=report_id,
            updates=updates, model=parsed.model, latency_ms=parsed.latency_ms,
        )

    def asha_visits(self, asha_id: str) -> list[dict[str, Any]]:
        asha = self.ref.asha_by_id(asha_id)
        if asha is None:
            raise NotFound("ASHA worker", asha_id)
        reported = {r["locality_id"] for r in self.store.list_asha_reports() if r["asha_id"] == asha_id}
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for approval in sorted(self.store.list_approvals(), key=lambda a: a["created_at"], reverse=True):
            if approval["action"] != "asha_visit_list":
                continue
            group = approval["alert_id"].rsplit("-", 1)[0]
            for visit in sorted(approval.get("visit_list", []), key=lambda v: v["priority"]):
                loc = self.ref.locality(visit["locality_id"])
                if not loc or loc["pin"] != asha["pin"] or visit["locality_id"] in seen:
                    continue
                seen.add(visit["locality_id"])
                out.append({**visit, "pin": loc["pin"], "alert_id": approval["alert_id"], "group": group,
                            "group_label": self.ref.group_label(group), "approved_by": approval["approved_by"],
                            "approved_at": approval["created_at"], "reported": visit["locality_id"] in reported})
        for rank, visit in enumerate(out, start=1):
            visit["priority"] = rank
        return out

    # ------------------------------------------------------- action approvals

    def approve_action(self, body: ActionApproveRequest) -> ActionApproved:
        self.signal.alert(body.alert_id)  # 404 if the alert no longer exists
        stored = self.store.get_explanation(body.alert_id)
        if stored is None:
            raise Conflict("Run the explanation for this alert first, so there is a draft to approve.")
        explanation = Explanation.model_validate(stored)
        visits: list[VisitItem] = []
        if body.action == "asha_visit_list":
            visits = explanation.actions.asha_visit_list
            original = "; ".join(f"{v.priority}. {v.name} ({v.landmark})" for v in visits)
        else:
            original = getattr(explanation.actions, body.action)
        final = (body.edited_text or "").strip() or original
        approval = ActionApproved(
            approval_id=new_id("apr"), alert_id=body.alert_id, action=body.action, approved_by=body.approved_by,
            created_at=utc_now(), text=final, edited=final != original, visit_list=visits,
        )
        self.store.add_approval(approval.model_dump())
        how = "after editing the draft" if approval.edited else "as drafted"
        self.store.add_audit(
            body.approved_by, "action_approved", body.alert_id,
            f"Approved {body.action.replace('_', ' ')} for {body.alert_id} {how}.",
            before={"text": original}, after={"text": final},
            detail={"action": body.action, "edited": approval.edited, "model": explanation.model,
                    "approved_text": final},
        )
        return approval

    # ------------------------------------------------------- extended data views

    def overview(self) -> dict[str, Any]:
        alerts = self.signal.alerts()
        channel_of = {"voice": "voice_note", "photo": "photo", "text": "whatsapp_text"}
        by_message = {m["id"]: channel_of.get(m.get("type", ""), "app") for m in self.all_messages()}
        return self.extended.overview(
            self.store.list_orders(), by_message,
            alerts_open=sum(1 for a in alerts if a.status == "open"),
            alerts_confirmed=sum(1 for a in alerts if a.status == "confirmed"))

    def stockouts(self, days: int) -> tuple[list[dict[str, Any]], str]:
        return self.extended.stockouts(days, self.store.list_stockouts(), self.catalogue)

    def backtest(self, alert_id: str | None) -> dict[str, Any]:
        if not alert_id:
            return self.extended.backtest()
        alert = self.signal.alert(alert_id)  # 404 for an unknown alert
        result = self.extended.backtest(set(alert.pins), alert.group)
        result["filtered_by"] = {"alert_id": alert.alert_id, "pins": alert.pins, "group": alert.group}
        return result

    def environment(self, pin: str, days: int) -> tuple[list[dict[str, Any]], str]:
        if self.ref.pin(pin) is None:
            raise NotFound("Pin code", pin)
        return self.extended.environment(pin, days, nearest_pin_factory(self.ref.pincodes))

    def asha_history(self, pin: str | None, days: int) -> tuple[list[dict[str, Any]], str]:
        if pin and self.ref.pin(pin) is None:
            raise NotFound("Pin code", pin)
        return self.extended.asha_history(pin, days, self.store.list_asha_reports())

    # ---------------------------------------------------------------- metrics

    def metrics(self) -> Metrics:
        log = self.store.parse_log()
        lines = sum(e["lines"] for e in log)

        def pct(n: float, d: float = lines) -> float:
            return round(100 * n / d, 1) if d else 0.0

        live = [e for e in log if not str(e["model"]).startswith("offline")] or log
        latencies = sorted(e["latency_ms"] for e in live)
        alerts = self.signal.alerts()
        decided = [a for a in alerts if a.asha_reports and a.status in {"confirmed", "dismissed"}]
        effects: dict[str, float] = {}
        for alert in alerts:
            for r in alert.reports:
                if abs(r.delta) >= abs(effects.get(r.report_id, 0.0)):
                    effects[r.report_id] = r.delta
        order_audits = [e for e in self.store.list_audit() if e["kind"] == "order_approved"]
        approved_lines = sum(e["detail"].get("lines", 0) for e in order_audits)
        edited_lines = sum(e["detail"].get("edited_lines", 0) for e in order_audits)
        saved = approved_lines / 10 * (MANUAL_MIN_PER_10_LINES - REVIEW_MIN_PER_10_LINES)
        return Metrics(
            orders_parsed=len(log), lines_parsed=lines,
            auto_matched_pct=pct(sum(e["matched"] for e in log)),
            uncertain_pct=pct(sum(e["uncertain"] for e in log)),
            unknown_pct=pct(sum(e["unknown"] for e in log)),
            avg_latency_ms=int(sum(e["latency_ms"] for e in log) / len(log)) if log else 0,
            latency_p50_ms=_percentile(latencies, 50), latency_p95_ms=_percentile(latencies, 95),
            asha_reports=len(self.store.list_asha_reports()),
            alerts_confirmed=sum(1 for a in alerts if a.status == "confirmed"),
            alerts_raised=sum(1 for a in alerts if a.level == "alert"),
            orders_approved=len(self.store.list_orders()),
            edit_rate_pct=pct(edited_lines, approved_lines),
            minutes_saved_est=round(saved, 1),
            alert_precision=(round(sum(1 for a in decided if a.status == "confirmed") / len(decided), 2)
                             if decided else None),
            reports_confirming=sum(1 for d in effects.values() if d > 0.2),
            reports_cancelling=sum(1 for d in effects.values() if d < -0.2),
            decoys_suppressed=len(self.signal.suppressed()),
            days_first_sign_to_action=self._days_to_action(alerts),
        )

    def _days_to_action(self, alerts: list[Alert]) -> float | None:
        """Mean days from EarlyRx first showing an alert to its first approved action. Both ends are on the clock:
        an alert's start is a date in the order data and is never subtracted from a clock time (see seven17.py)."""
        current = {a.alert_id for a in alerts}
        shown: dict[str, datetime] = {}
        for row in self.store.list_alerts_seen():
            if row["alert_id"] in current and row["alert_id"] not in shown:
                shown[row["alert_id"]] = datetime.fromisoformat(row["at"])
        first: dict[str, datetime] = {}
        for ap in sorted(self.store.list_approvals(), key=lambda x: x["created_at"]):
            if ap["alert_id"] in shown and ap["alert_id"] not in first:
                first[ap["alert_id"]] = datetime.fromisoformat(ap["created_at"])
        gaps = [max(0.0, (first[k] - shown[k]).total_seconds() / 86400) for k in first]
        return round(sum(gaps) / len(gaps), 1) if gaps else None


def _percentile(sorted_values: list[int], q: int) -> int:
    if not sorted_values:
        return 0
    idx = min(len(sorted_values) - 1, max(0, math.ceil(q / 100 * len(sorted_values)) - 1))
    return int(sorted_values[idx])
