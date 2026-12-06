"""BAG/FOPH "Kennzahlen der Schweizer Spitäler" (KZP) -> data/processed/hospitals.csv

Source: opendata.swiss dataset kennzahlen-der-schweizer-spitaler-2024 (resource "Daten «Kennzahlen der Schweizer
Spitäler 2024»"), hosted on opendata.bagnet.ch. On 2026-12-06 the host returned HTTP 503 (maintenance), so this
script could not be validated against the file; it downloads, prints the columns and maps the documented KZP
variable names (Inst, Ort, KT, Typ, Betten*, Aust*). Re-run when the server is back.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/hospitals"
OUT = ROOT / "data/processed"
YEAR = 2024
URL = "https://opendata.bagnet.ch/?r=/download&path=L0taUC9renAyNC9renAyNF9kYXRhLnhsc3g%3D"  # /KZP/kzp24/kzp24_data.xlsx
PAGE = "https://opendata.swiss/de/dataset/kennzahlen-der-schweizer-spitaler-2024"


def pick(cols, *patterns):
    for p in patterns:
        for c in cols:
            if re.fullmatch(p, str(c), flags=re.I):
                return c
    return None


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    f = RAW / f"kzp{YEAR % 100}_data.xlsx"
    if not f.exists() or f.read_bytes()[:2] != b"PK":
        r = requests.get(URL, timeout=300)
        if r.status_code != 200 or r.content[:2] != b"PK":
            print(f"download failed: HTTP {r.status_code} ({URL}); see docs/sources_status.md")
            return 1
        f.write_bytes(r.content)
    xl = pd.ExcelFile(f)
    sheet = next((s for s in xl.sheet_names if re.search(r"kzp|data|daten", s, re.I)), xl.sheet_names[0])
    d = pd.read_excel(xl, sheet)
    print("sheet", sheet, "columns:", list(d.columns))
    cols = d.columns
    m = {"name": pick(cols, "Inst", "Institution"), "address": pick(cols, "Adr", "Adresse"),
         "place": pick(cols, "Ort"), "canton": pick(cols, "KT", "Kanton"), "type": pick(cols, "Typ"),
         "beds": pick(cols, "Betten", "BettenStat", r"Bett\w*"),
         "inpatient_cases": pick(cols, "AustStatT", r"Aust\w*Stat\w*T", r"Aust\w*")}
    missing = [k for k, v in m.items() if v is None]
    if missing:
        print("could not map columns:", missing)
    out = pd.DataFrame({k: d[v] for k, v in m.items() if v is not None})
    out.to_csv(OUT / "hospitals.csv", index=False)
    meta = {"id": "hospitals", "title": f"Key figures of Swiss hospitals {YEAR} (KZP)",
            "publisher": "Federal Office of Public Health (BAG/OFSP)", "url": PAGE, "download": URL,
            "license": "OGD / open use, must cite source", "year": YEAR, "retrieved": date.today().isoformat(),
            "unit_of_analysis": "hospital (enterprise; multi-site hospitals are one row)",
            "notes": "No coordinates in the source; join via place/address (geocode) or municipality. Column mapping: "
                     + json.dumps({k: str(v) for k, v in m.items()}),
            "columns": {k: str(v) for k, v in m.items()}}
    (OUT / "hospitals.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"hospitals.csv: {len(out)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
