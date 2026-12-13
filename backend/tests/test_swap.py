"""Same-salt swaps and the Jan Aushadhi generic: the salt match, the real price lists, the swap on hand-made stock,
then the full loop on the seed data (plan, send with the swap, approve) and that a swapped line still counts towards
the outbreak signal in the same illness group."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.split import HOME, Account, Offer
from app.swap import (
    load_jan_aushadhi,
    per_pack,
    plan_swaps,
    salt_key,
    same_salt,
    sku_salt,
    swap_qty,
)
from tests.conftest import needs_real_data

REAL = Path(__file__).resolve().parents[2] / "data" / "real"


def _home(offers: dict[str, Offer]) -> Account:
    return Account(HOME, "Sai Krupa Pharma Distributors", "Sai Krupa", "today", 1e6, 0, offers)


def test_salt_key_ignores_order_and_keeps_strength_and_form() -> None:
    assert salt_key("Montelukast + Levocetirizine", "10 mg + 5 mg", "tablet") == \
        salt_key("Levocetirizine + Montelukast", "5 mg + 10 mg", "tablet")
    assert salt_key("Paracetamol", "650 mg", "tablet") != salt_key("Paracetamol", "500 mg", "tablet")
    assert salt_key("Paracetamol", "250 mg/5 ml", "syrup") != salt_key("Paracetamol", "250 mg", "tablet")
    assert salt_key("Metformin", "500 mg", "tablet") != salt_key("Metformin (sustained release)", "500 mg", "tablet")
    # a shared "/5 ml" belongs to every part of a syrup
    assert salt_key("Ibuprofen + Paracetamol", "100 mg + 162.5 mg/5 ml", "syrup")[0] == (
        ("ibuprofen", "100mg/5ml"), ("paracetamol", "162.5mg/5ml"))


@needs_real_data
def test_same_salt_brands_share_molecule_strength_form_and_group(real_catalogue: Catalogue) -> None:
    dolo = real_catalogue.get("SKU0001")
    assert dolo is not None
    names = {s.brand for s in same_salt(real_catalogue, dolo)}
    assert names == {"Crocin 650", "Calpol 650", "Pacimol 650"}
    for sku in real_catalogue.skus.values():
        for other in same_salt(real_catalogue, sku):
            assert other.group == sku.group, f"{sku.brand} and {other.brand} share a salt but not a group"


@needs_real_data
def test_every_jan_aushadhi_row_joins_one_catalogue_salt(real_catalogue: Catalogue) -> None:
    with (REAL / "jan_aushadhi.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len({r["drug_code"] for r in rows}) == len(rows) >= 40
    salts = {sku_salt(s) for s in real_catalogue.skus.values()}
    keys = {row.drug_code: k for k, row in load_jan_aushadhi(REAL / "jan_aushadhi.csv").items()}
    # Prolonged-release metformin + glimepiride: no catalogue brand is marked as modified-release, so it stays
    # unjoined rather than matched to a plain tablet.
    unjoined = {"34"}
    for r in rows:
        if r["drug_code"] in unjoined:
            continue
        assert keys.get(r["drug_code"], salt_key(r["molecule"], r["strength"], r["form"])) in salts, r["generic_name"]
        assert 0 < float(r["mrp_rs"]) < 200 and r["match"] in {"exact", "near"}
    sources = json.loads((REAL.parent / "sources.json").read_text())["files"]
    assert sources["real/jan_aushadhi.csv"]["kind"] == "real"


@needs_real_data
def test_a_swap_only_when_the_usual_distributor_cannot_fill_the_line(real_catalogue: Catalogue) -> None:
    ja = load_jan_aushadhi(REAL / "jan_aushadhi.csv")
    home = _home({"SKU0001": Offer(30, 0), "SKU0006": Offer(10, 5), "SKU0009": Offer(12, 40),
                  "SKU0012": Offer(20, 40), "SKU0027": Offer(20, 100), "SKU0029": Offer(9, 100)})
    plan = plan_swaps([(0, "SKU0001", 10), (1, "SKU0027", 10)], home, real_catalogue, ja, {})
    assert [(s.ref, s.to_brand) for s in plan.swaps] == [(0, "Calpol 650")]  # cheapest with enough stock
    swap = plan.swaps[0]
    assert swap.why.startswith("Sai Krupa is out of Dolo 650.") and swap.group == swap.to_group == "fever"
    # Ondem 4 is in stock, so no swap for price, even though Emeset 4 is cheaper
    assert len(plan.salts) == 2

    # a brand this shop already sells comes before a cheaper one
    from collections import Counter
    stocked = plan_swaps([(0, "SKU0001", 10)], home, real_catalogue, ja, {}, Counter({"SKU0012": 4})).swaps[0]
    assert stocked.to_brand == "Pacimol 650" and stocked.why.endswith("You've stocked it before.")

    # nobody with enough: no swap (the split can take it elsewhere)
    assert plan_swaps([(0, "SKU0001", 60)], home, real_catalogue, ja, {}).swaps == []


@needs_real_data
def test_jan_aushadhi_price_is_scaled_to_the_brand_pack(real_catalogue: Catalogue, client: TestClient) -> None:
    ondem = client.get("/api/salt/SKU0027").json()
    item = ondem["item"]
    assert item["brand_mrp_rs"] == 58.27  # real A-Z MRP, strip of 10
    assert item["jan_aushadhi"]["drug_code"] == "209" and item["jan_aushadhi"]["per_pack_rs"] == 6.6
    assert {s["brand"] for s in ondem["same_salt"]} == {"Emeset 4"}
    azithral = client.get("/api/salt/SKU0053").json()["item"]["jan_aushadhi"]  # 3 tablets for 42, Azithral has 5
    assert azithral["per_pack_rs"] == 70.0
    glycomet = client.get("/api/salt/SKU0123").json()["item"]["jan_aushadhi"]  # 10 for 6.60, Glycomet has 20
    assert glycomet["per_pack_rs"] == 13.2
    assert client.get("/api/salt/nope").status_code == 404


def test_prices_scale_only_between_packs_that_measure_the_same_thing() -> None:
    assert per_pack(42.0, "5 tablets", "3's") == 70.0 and per_pack(34.27, "15 tablets", "strip of 15 tablets") == 34.27
    assert per_pack(76.99, "100 ml", "bottle of 50 ml Syrup") == 153.98
    assert per_pack(83.4, "15 g", "tube of 20 gm Cream") == 62.55
    assert per_pack(7.07, "5 respules", "packet of 2.5 ml Respules") == 35.35  # the listing is one 2.5 ml respule
    assert per_pack(50.0, "10 tablets", "60 ml") is None and per_pack(50.0, "10 tablets", "") is None


@needs_real_data
def test_the_demo_prices_are_the_real_mrps_wherever_the_brand_is_listed(client: TestClient) -> None:
    with (REAL.parent / "extended" / "sku_prices.csv").open(encoding="utf-8") as f:
        prices = {r["sku_id"]: r for r in csv.DictReader(f)}
    real = [r for r in prices.values() if r["mrp_source"] == "real"]
    assert len(real) >= 70
    for r in real:
        item = client.get(f"/api/salt/{r['sku_id']}").json()["item"]
        assert item["brand_mrp_rs"] == float(r["mrp_rs"]) and float(r["ptr_rs"]) == round(float(r["mrp_rs"]) * 0.8, 2)
    assert client.get("/api/salt/SKU0066").json()["item"]["brand_mrp_rs"] == 35.35  # Asthalin Respules, 5 of them


@needs_real_data
def test_unity_medical_gets_electral_for_ors_and_the_signal_keeps_counting_it(client: TestClient) -> None:
    lines = [{"ref": 0, "sku_id": "SKU0001", "qty": 10}, {"ref": 1, "sku_id": "SKU0021", "qty": 50},
             {"ref": 2, "sku_id": "SKU0036", "qty": 20}]
    plan = client.post("/api/chemist/swap/plan", json={"chemist_id": "CH020", "lines": lines}).json()
    assert [(s["ref"], s["to_brand"]) for s in plan["swaps"]] == [(1, "Electral Powder")]
    assert "out of ORS" in plan["swaps"][0]["why"]
    assert next(s for s in plan["salts"] if s["sku_id"] == "SKU0021")["jan_aushadhi"]["match"] == "near"

    # The chemist takes the swap: it travels as an answer on the ORS line, so the clerk sees what was said and why.
    text = "Dolo das patta, ORS pachaas"
    preview = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text}).json()
    ors = next(ln for ln in preview["lines"] if ln["sku_id"] == "SKU0021")
    answer = "Same salt: Electral Powder. Sai Krupa is out of ORS."
    sent = client.post("/api/chemist/send", data={"chemist_id": "CH020", "text": text, "clarifications": json.dumps(
        [{"raw_text": ors["raw_text"], "sku_id": "SKU0022", "answer": answer}])}).json()
    parsed = client.post("/api/orders/parse", data={"message_id": sent["message_id"]}).json()
    line = next(ln for ln in parsed["lines"] if ln["raw_text"] == ors["raw_text"])
    assert line["sku_id"] == "SKU0022" and line["chemist_answer"] == answer and line["group"] == "diarrhoea"

    signal = client.app.state.ctx.signal  # type: ignore[attr-defined]
    before = sum(c.units for c in signal._live_counts() if c.group == "diarrhoea")
    ok = client.post("/api/orders", json={"chemist_id": "CH020", "message_id": sent["message_id"],
                                          "lines": parsed["lines"], "approved_by": "Aman"})
    assert ok.status_code == 200, ok.text
    after = sum(c.units for c in signal._live_counts() if c.group == "diarrhoea")
    assert after - before == ors["qty"]  # the swapped ORS still counts as diarrhoea demand


@needs_real_data
def test_swap_plan_rejects_unknown_items_and_shops(client: TestClient) -> None:
    bad = client.post("/api/chemist/swap/plan", json={"chemist_id": "CH020", "lines": [{"ref": 0, "sku_id": "x", "qty": 1}]})
    assert bad.status_code == 400
    nope = client.post("/api/chemist/swap/plan", json={"chemist_id": "nope", "lines": [{"ref": 0, "sku_id": "SKU0001", "qty": 1}]})
    assert nope.status_code == 404


# ------------------------------------------------------------------ review fix (#12)


def test_swap_quantities_keep_the_same_tablets() -> None:
    assert swap_qty(10, "15 tablets", "10 tablets") == 15
    assert swap_qty(10, "5 tablets", "3 tablets") == 17  # 50 tablets need 17 strips of 3
    assert swap_qty(10, "10 tablets", "10 tablets") == 10
    assert swap_qty(10, "60 ml", "10 tablets") == 10  # different measures: the count stays as said


@needs_real_data
def test_a_swap_to_a_smaller_strip_orders_more_strips_and_checks_stock_for_them(real_catalogue: Catalogue) -> None:
    """#12: a swap used to copy the count, so 10 strips of 15 Dolo became 10 strips of 10 Pacimol."""
    ja = load_jan_aushadhi(REAL / "jan_aushadhi.csv")
    home = _home({"SKU0002": Offer(30, 0), "SKU0013": Offer(20, 100)})
    swap = plan_swaps([(0, "SKU0002", 10)], home, real_catalogue, ja, {}).swaps[0]
    assert swap.to_brand == "Pacimol 500" and swap.qty == 10 and swap.to_qty == 15
    assert "10 becomes 15" in swap.why
    short = _home({"SKU0002": Offer(30, 0), "SKU0013": Offer(20, 12)})  # 12 strips: enough for 10, not for 15
    assert plan_swaps([(0, "SKU0002", 10)], short, real_catalogue, ja, {}).swaps == []
