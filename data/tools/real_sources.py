"""Cut small, committed subsets out of three real open datasets (the full downloads stay out of the repo).

Usage (after shallow-cloning the three repos named below):
    python data/tools/real_sources.py --pincodes <pincodes-india>/pincode.csv \
        --medicines <Indian-Medicine-Dataset>/DATA/updated_indian_medicine_data.csv \
        --outbreaks <Final_data.csv from Zenodo record 14580510>

Writes data/real/:
  pincode_offices.csv   India Post offices for our 20 Mumbai pin codes, with coordinates (real).
  medicine_match.csv    Our catalogue brands matched to the A-Z Indian medicine list: maker, MRP, pack, composition.
  idsp_outbreaks_mh.csv IDSP weekly outbreak reports for Maharashtra, 2009-2022, as compiled in EpiClim.
Sources and licences are listed in data/real/SOURCES.md and data/sources.json.
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz

DATA = Path(__file__).resolve().parents[1]
OUT = DATA / "real"


def pincodes(path: Path) -> None:
    ours = pd.read_csv(DATA / "pincodes.csv", dtype=str)
    rows = pd.read_csv(path, dtype=str)
    keep = rows[rows["Pincode"].isin(ours["pin"])][
        ["Pincode", "OfficeName", "OfficeType", "District", "Latitude", "Longitude"]]
    keep = keep.rename(columns={"Pincode": "pin", "OfficeName": "office", "OfficeType": "office_type",
                                "District": "district", "Latitude": "lat", "Longitude": "lng"})
    keep = keep.sort_values(["pin", "office"])
    keep.to_csv(OUT / "pincode_offices.csv", index=False)
    print(f"pincode_offices.csv: {len(keep)} offices for {keep['pin'].nunique()} pins")


_FORM_WORDS = {"suspension", "syrup", "cream", "eye", "ear", "drops", "drop", "inhaler", "respules", "linctus", "cough",
               "tablet", "tablets", "capsule", "gel", "ointment", "injection", "sachet", "powder", "lotion", "generic",
               "ip", "oral", "solution", "tab", "cap"}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+(?:/[0-9]+)?", text.lower().replace("-", " ")))


_HARMLESS = {"strip", "of", "sugar", "free", "orange", "rf", "new", "skin", "duo"}


def _same_brand(brand: str, name: str) -> bool:
    """Every word of our brand (bar form words) is in the listed name, and the listed name adds nothing but form
    words, units and a few harmless words: 'Omez 20' is not 'Omez FF 20', 'Glycomet 500' is not 'Glycomet 500 SR'."""
    ours, theirs = _words(brand) - _FORM_WORDS, _words(name)
    units = {w for w in theirs if re.fullmatch(r"[0-9.]+(mg|ml|mcg|gm|g|iu)?", w)}
    return ours <= theirs and not (theirs - ours - _FORM_WORDS - units - _HARMLESS)


def _composition(m: object) -> str:
    salt = getattr(m, "salt_composition", None)
    if isinstance(salt, str) and salt.strip():
        return " ".join(salt.split())
    parts = [getattr(m, c, None) for c in ("short_composition1", "short_composition2")]
    return " + ".join(" ".join(p.split()) for p in parts if isinstance(p, str) and p.strip())


def medicines(path: Path) -> None:
    cat = pd.read_csv(DATA / "catalogue.csv", dtype=str)
    meds = pd.read_csv(path, dtype=str, usecols=["name", "price", "Is_discontinued", "manufacturer_name",
                                                 "pack_size_label", "salt_composition", "short_composition1",
                                                 "short_composition2"])
    meds = meds[meds["Is_discontinued"].str.upper() != "TRUE"].dropna(subset=["name"])
    meds["first"] = meds["name"].str.lower().str.split().str[0]
    out = []
    for row in cat.itertuples(index=False):
        brand = str(row.brand)
        if "generic" in brand.lower():
            continue  # a generic is sold by many makers; tying it to one listing would mislead
        pool = meds[meds["first"] == brand.lower().split()[0].replace("-", "")]
        if pool.empty:
            pool = meds[meds["first"] == brand.lower().split()[0]]
        best, score = None, 0.0
        nums = re.findall(r"\d+(?:\.\d+)?", str(row.strength))
        for m in pool.itertuples(index=False):
            if nums and nums[0] not in re.findall(r"\d+(?:\.\d+)?", f"{m.name} {_composition(m)}"):
                continue  # a different strength is a different product (Crocin 1000 is not Crocin 650)
            if not _same_brand(brand, str(m.name)):
                continue
            s = fuzz.token_set_ratio(f"{brand} {row.strength} {row.form}".lower(), str(m.name).lower())
            if s > score:
                best, score = m, s
        if best is not None and score >= 80:
            out.append({"sku_id": row.sku_id, "brand": brand, "matched_name": best.name, "score": round(score),
                        "manufacturer": best.manufacturer_name, "mrp_inr": best.price, "pack": best.pack_size_label,
                        "composition": _composition(best)})
    with (OUT / "medicine_match.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["sku_id", "brand", "matched_name", "score", "manufacturer", "mrp_inr",
                                           "pack", "composition"])
        w.writeheader()
        w.writerows(out)
    print(f"medicine_match.csv: {len(out)} of {len(cat)} catalogue brands found in the real list")


def outbreaks(path: Path) -> None:
    e = pd.read_csv(path)
    mh = e[e["state_ut"].str.strip().str.lower() == "maharashtra"].copy()
    mh = mh.rename(columns={"week_of_outbreak": "week", "state_ut": "state", "Disease": "disease", "Cases": "cases",
                            "Deaths": "deaths", "mon": "month", "Latitude": "lat", "Longitude": "lng"})
    cols = ["year", "month", "day", "week", "district", "disease", "cases", "deaths", "lat", "lng"]
    mh = mh[cols].sort_values(["year", "month", "day", "district"])
    mh.to_csv(OUT / "idsp_outbreaks_mh.csv", index=False)
    print(f"idsp_outbreaks_mh.csv: {len(mh)} outbreak reports, {mh['year'].min()}-{mh['year'].max()}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pincodes", type=Path)
    ap.add_argument("--medicines", type=Path)
    ap.add_argument("--outbreaks", type=Path)
    a = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    if a.pincodes:
        pincodes(a.pincodes)
    if a.medicines:
        medicines(a.medicines)
    if a.outbreaks:
        outbreaks(a.outbreaks)


if __name__ == "__main__":
    main()
