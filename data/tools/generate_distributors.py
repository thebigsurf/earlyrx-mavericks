"""Generate the SIMULATED other-distributor data for EarlyRx's order split into data/extended/.

A chemist in Mumbai usually buys from two or three distributors and phones around for price and stock. These files give
the demo two more fictional distributors beside Sai Krupa (DIST01), each with its own price, stock and the chemist's
credit with it. Deterministic (fixed seed), reads the base files only.

Usage:  python data/tools/generate_distributors.py

- distributors.json         the three distributors (DIST01 is the demo's own, from data/distributor.json)
- distributor_offers.csv    distributor_id, sku_id, ptr_rs, available_qty, delivers   (one row per item it carries)
- distributor_credit.csv    distributor_id, chemist_id, credit_limit_rs, outstanding_rs, credit_days (accounts held)

Sai Krupa's prices are sku_prices.ptr_rs and its stock comes from distributor_stock.csv on 2026-11-19: an item under a
day of cover is rationed to a tenth of what is left per order, as distributors do in a shortage.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 20261129
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "extended"
rng = np.random.default_rng(SEED)

OTHERS = [
    {"distributor_id": "DIST02", "name": "Mehta Medical Agencies", "short_name": "Mehta",
     "address": "Kurla West, Mumbai (fictional demo distributor)", "delivers": "today, by 6 pm", "simulated": True},
    {"distributor_id": "DIST03", "name": "Shree Ganesh Pharma", "short_name": "Shree Ganesh",
     "address": "Ghatkopar East, Mumbai (fictional demo distributor)", "delivers": "tomorrow morning", "simulated": True},
]


def main() -> None:
    home = json.loads((ROOT / "distributor.json").read_text())
    prices = pd.read_csv(OUT / "sku_prices.csv", dtype={"sku_id": str})
    stock = pd.read_csv(OUT / "distributor_stock.csv", dtype={"sku_id": str})
    chemists = pd.read_csv(ROOT / "chemists.csv", dtype={"chemist_id": str, "pin": str})
    catalogue = pd.read_csv(ROOT / "catalogue.csv", dtype=str)
    last = stock[stock["date"] == stock["date"].max()].set_index("sku_id")

    dists = [{"distributor_id": "DIST01", "name": home["name"], "short_name": home["name"].split(" ")[0] + " " +
              home["name"].split(" ")[1], "address": home["address"], "delivers": "today, by 4 pm", "simulated": True},
             *OTHERS]
    (OUT / "distributors.json").write_text(json.dumps(dists, indent=2) + "\n")

    rows = []
    for sku, ptr in zip(prices["sku_id"], prices["ptr_rs"]):
        s = last.loc[sku] if sku in last.index else None
        closing = int(s["closing"]) if s is not None else 0
        cover = float(s["days_of_cover"]) if s is not None else 0.0
        available = closing if cover >= 1 else closing // 10
        rows.append(("DIST01", sku, round(float(ptr), 2), available, dists[0]["delivers"]))
        group = catalogue.loc[catalogue["sku_id"] == sku, "group"].iloc[0]
        for d in OTHERS:
            if rng.random() < 0.12 and group != "diarrhoea":
                continue  # doesn't carry it
            # Trade prices differ a few percent between distributors (schemes, cash discount, buying power).
            delta = float(np.clip(rng.normal(-0.005 if d["distributor_id"] == "DIST02" else 0.01, 0.03), -0.07, 0.07))
            out_of_stock = rng.random() < 0.08 and group != "diarrhoea"
            qty = 0 if out_of_stock else int(rng.integers(40, 900))
            rows.append((d["distributor_id"], sku, round(float(ptr) * (1 + delta), 2), qty, d["delivers"]))
    pd.DataFrame(rows, columns=["distributor_id", "sku_id", "ptr_rs", "available_qty", "delivers"]).to_csv(
        OUT / "distributor_offers.csv", index=False)

    credit = []
    for cid in chemists["chemist_id"]:
        limit = int(rng.choice([40000, 60000, 80000, 100000, 150000]))
        credit.append(("DIST01", cid, limit, int(limit * rng.uniform(0.2, 0.85)), 30))
        for d in OTHERS:
            if rng.random() < (0.85 if d["distributor_id"] == "DIST02" else 0.55):
                lim = int(rng.choice([15000, 25000, 40000]))
                credit.append((d["distributor_id"], cid, lim, int(lim * rng.uniform(0.0, 0.9)), int(rng.choice([15, 21, 30]))))
    pd.DataFrame(credit, columns=["distributor_id", "chemist_id", "credit_limit_rs", "outstanding_rs", "credit_days"]).to_csv(
        OUT / "distributor_credit.csv", index=False)
    print(f"distributors.json 3, distributor_offers.csv {len(rows)}, distributor_credit.csv {len(credit)}")


if __name__ == "__main__":
    main()
