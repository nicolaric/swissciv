"""BFS average monthly net rent of occupied rental dwellings by canton and number of rooms (Strukturerhebung).

Source: BFS asset 36398431 "Durchschnittlicher Mietpreis in Franken nach Zimmerzahl und Kanton"
https://dam-api.bfs.admin.ch/hub/api/dam/assets/36398431/master

Output: data/processed/rents_canton.csv (+ .meta.json)
"""
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "bfs_rents"
OUT = ROOT / "data" / "processed"
URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36398431/master"
TODAY = dt.date.today().isoformat()
NAME2AB = {
    "Schweiz": "CH", "Zürich": "ZH", "Bern": "BE", "Luzern": "LU", "Uri": "UR", "Schwyz": "SZ", "Obwalden": "OW",
    "Nidwalden": "NW", "Glarus": "GL", "Zug": "ZG", "Freiburg": "FR", "Solothurn": "SO", "Basel-Stadt": "BS",
    "Basel-Landschaft": "BL", "Schaffhausen": "SH", "Appenzell A.Rh.": "AR", "Appenzell I.Rh.": "AI",
    "St.Gallen": "SG", "Graubünden": "GR", "Aargau": "AG", "Thurgau": "TG", "Tessin": "TI", "Waadt": "VD",
    "Wallis": "VS", "Neuenburg": "NE", "Genf": "GE", "Jura": "JU",
}


def num(v):
    return pd.to_numeric(str(v).strip("() "), errors="coerce")


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    p = RAW / "miete_zimmer_kanton.xlsx"
    if not p.exists():
        r = requests.get(URL, timeout=300)
        r.raise_for_status()
        p.write_bytes(r.content)
    xl = pd.read_excel(p, sheet_name=None, header=None)
    sheet = max(xl, key=lambda s: int(s) if str(s).isdigit() else 0)
    s = xl[sheet]
    rooms = [str(s.iloc[3, j]).strip() for j in range(1, s.shape[1], 2)]
    rows = []
    for i in range(5, len(s)):
        name = str(s.iloc[i, 0]).strip()
        if name not in NAME2AB:
            continue
        row = {"canton": NAME2AB[name], "year": int(sheet)}
        for k, j in enumerate(range(1, s.shape[1], 2)):
            key = "total" if rooms[k] == "Total" else f"{rooms[k].replace('+', 'plus')}rooms"
            row[f"rent_{key}_chf"] = num(s.iloc[i, j])
            row[f"ci_{key}_chf"] = num(s.iloc[i, j + 1]) if j + 1 < s.shape[1] else None
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "rents_canton.csv", index=False)
    (OUT / "rents_canton.meta.json").write_text(json.dumps({
        "id": "rents_canton", "title": f"Average monthly net rent by canton and number of rooms {sheet}",
        "publisher": "Federal Statistical Office (BFS/OFS), Strukturerhebung (SE) + GWS",
        "url": URL, "license": "OGD / open use, must cite source (BFS)", "year": int(sheet), "retrieved": TODAY,
        "unit_of_analysis": "canton",
        "notes": "Sample survey: rent_* is the average monthly net rent (CHF) of occupied rental dwellings, ci_* the "
                 "95% confidence interval (+/- CHF). Values in brackets in the source (few observations) are kept; "
                 "'X' (suppressed) -> NaN.",
        "columns": {"canton": "canton abbreviation (CH = Switzerland)", "year": "survey year",
                    "rent_total_chf": "average rent, all dwellings", "rent_<n>rooms_chf": "average rent, n rooms",
                    "ci_*": "confidence interval +/- CHF"},
    }, indent=2, ensure_ascii=False))
    print(f"Rents {sheet}: {len(df)} rows; columns {list(df.columns)}")


if __name__ == "__main__":
    main()
