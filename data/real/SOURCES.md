# Real open data in EarlyRx

Small subsets cut by `data/tools/real_sources.py` from three public datasets, plus one list copied by hand (`jan_aushadhi.csv`). The full downloads are not committed.

| File | From | Licence | What we use it for |
| --- | --- | --- | --- |
| `pincode_offices.csv` | India Post All India Pincode Directory, as packaged in github.com/dropdevrahul/pincodes-india | Repo MIT; the directory is Government of India open data (GODL) | Checks that every demo pin code is real and that our centroids sit within a few km of its post offices |
| `medicine_match.csv` | A-Z Indian Medicine Dataset, github.com/junioralive/Indian-Medicine-Dataset | MIT | 72 of our 160 catalogue brands matched exactly (same brand words and strength) to a real listing: maker, MRP, pack, composition |
| `idsp_outbreaks_mh.csv` | IDSP weekly outbreak reports (MoHFW), compiled as EpiClim (Final_data.csv, 2009-2022) by its authors (arXiv 2501.18602), published on Zenodo, DOI 10.5281/zenodo.14580510 | CC BY 4.0 (the Zenodo record also lists MIT). Attribution: EpiClim authors, Zenodo DOI above; underlying reports by IDSP, MoHFW, Government of India | Season context on alerts: how many diarrhoea or fever outbreaks Maharashtra reported in each month |
| `jan_aushadhi.csv` | Pradhan Mantri Bhartiya Janaushadhi Pariyojana (PMBI) product portfolio list, as republished in April 2025 (gpvdspharma.com, a supplier's copy; janaushadhi.gov.in was not reachable from our build machine). Drug codes cross-checked against PMBI's own Oct 2015 price list on pmbi.co.in | Government of India price list, public information | The government generic for 48 of our salts, with its MRP, shown beside the brand when a chemist or patient asks for the same salt for less |

Matching rule for medicines: every word of our brand name must appear in the listed name, the listed name may add only
form words, units and a few harmless words, and our strength's first number must appear. Unmatched brands stay
unverified rather than guessed.

Known data issues: two India Post offices (Wadala Truck Terminal 400037, Shivaji Nagar 400043) carry coordinates far
from their pin; they are dropped as outliers (over 5 km from the pin's median office).

IDSP copy: our subset was cut from a GitHub mirror of EpiClim's Final_data.csv (github.com/arcyadav/-epiclim_analysis-). It matches the Zenodo record's file: 8,985 rows, about 1.0 MB. For a fresh cut, download Final_data.csv from the Zenodo record instead.

Jan Aushadhi list: rows were copied by hand for the salts in our catalogue, with the catalogue's own molecule, strength and form beside each so the join is exact. `match=near` marks a capsule standing in for a tablet, and the WHO low-osmolarity ORS (20.5 g a litre) against the 21.8 g brands. Generics we could not find in the list (zinc 20 mg dispersible, racecadotril, fluconazole 150, the gliptins) are left out rather than guessed. MRPs change; the list carries no date of its own.
