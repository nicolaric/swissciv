"""Natural-hazard losses.

The WSL Swiss flood and landslide damage database (Unwetterschadens-Datenbank) is not openly downloadable
(only maps/annual PDF reports; access on request), so no natural_hazard_damage.csv is produced.
What is open: WSL's national yearly natural-hazard fatality counts by process (EnviDat, ODbL).
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import RAW, PROC, download, write_meta  # noqa: E402

URL = ("https://www.envidat.ch/dataset/17732065-e90f-452d-838d-ba70bfd01a5e/resource/"
       "89432d4b-deaf-4707-a077-4f5d52df2723/download/envidat_nathaz_fat_wsl_1946-25.csv")
f = download(URL, RAW / "hazard_damage" / "envidat_nathaz_fat_wsl_1946-25.csv", allow_redirects=True)
df = pd.read_csv(f, sep=";")
df.columns = [c.strip().replace(" ", "_") for c in df.columns]
df = df.fillna(0)
df[df.columns] = df[df.columns].astype(int)
df.to_csv(PROC / "natural_hazard_fatalities_by_year.csv", index=False)
write_meta(
    "natural_hazard_fatalities_by_year",
    id="natural_hazard_fatalities_by_year",
    title="Natural hazard fatalities per year in Switzerland by process (excluding snow avalanches)",
    publisher="Swiss Federal Institute for Forest, Snow and Landscape Research WSL (EnviDat)",
    url="https://www.envidat.ch/dataset/number-of-natural-hazard-fatalities-per-year-in-switzerland-since-1946",
    license="ODbL, cite WSL / EnviDat",
    year=f"{df.year.min()}-{df.year.max()}",
    unit_of_analysis="country-year",
    notes="National totals only (no location). Empty cells in source = 0. Snow avalanches are in avalanche_accidents.csv.",
    columns={c: "number of fatalities" for c in df.columns if c != "year"} | {"year": "calendar year"},
)
print(f"natural_hazard_fatalities_by_year.csv: {len(df)} years {df.year.min()}-{df.year.max()}, total {df.total.sum()}")
