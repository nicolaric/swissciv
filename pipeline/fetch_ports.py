"""Swiss Rhine ports: annual ship-side cargo tonnage per port facility.

Source: Schweizerische Rheinhäfen (SRH, port-of-switzerland.ch), Jahresstatistik
"Rheinhafenverkehr nach Hafenanlagen" 2024 and 2025 (PDF). Coordinates: geo.admin.ch SearchServer
(address / stop gazetteer, approximate centre of each port; query recorded per row).

Needs `pdftotext` (poppler). Run: cd ~/Projects/swissciv && uv run python -I pipeline/fetch_ports.py
"""
import json
import re
import subprocess
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path.cwd()
RAW = ROOT / "data" / "raw" / "ports"
OUT = ROOT / "data" / "processed"
TODAY = date.today().isoformat()

PDFS = {
    2024: "https://port-of-switzerland.ch/wp-content/uploads/2025/11/02_Rheinhafenverkehr-nach-Hafenanlagen.pdf",
    2025: "https://port-of-switzerland.ch/wp-content/uploads/2026/03/02_Rheinhafenverkehr-nach-Hafenanlagen-2025.pdf",
}
SEARCH = "https://api3.geo.admin.ch/rest/services/api/SearchServer"
# port -> (canton, municipality, gazetteer query used for coordinates)
PORTS = {
    "Kleinhüningen": ("BS", "Basel", "Basel Kleinhüningen Hafen"),
    "Birsfelden": ("BL", "Birsfelden", "Hafenstrasse 14a 4127 Birsfelden"),
    "Auhafen": ("BL", "Muttenz", "Auhafenstrasse 2 4127 Birsfelden"),
    "Übrige": ("BS/AG", "Basel (St. Johann) / Kaiseraugst", "Basel St. Johann Hafen"),
}


def num(s):
    return int(s.replace("’", "").replace("'", ""))


def parse(pdf: Path) -> dict:
    txt = subprocess.run(["pdftotext", "-layout", "-f", "2", "-l", "2", str(pdf), "-"], capture_output=True, text=True).stdout
    # Two port blocks side by side per row: header line with names, then TOTAL line with 6 numbers
    res = {}
    lines = txt.splitlines()
    header = None
    for line in lines:
        tokens = line.replace("*", "").split()
        if tokens and all(t in ("Auhafen", "Birsfelden", "Kleinhüningen", "Übrige", "Total") for t in tokens):
            header = tokens
        if line.startswith("TOTAL") and header:
            vals = [num(v) for v in re.findall(r"[\d’']+", line)]
            for i, name in enumerate(header):
                res[name] = dict(inbound_t=vals[3 * i], outbound_t=vals[3 * i + 1], total_t=vals[3 * i + 2])
            header = None
    return res


def geocode(q):
    r = requests.get(SEARCH, params=dict(searchText=q, type="locations", sr=2056, limit=1), timeout=30).json()
    a = r["results"][0]["attrs"]
    return round(a["y"]), round(a["x"])  # SearchServer returns y=E, x=N in LV95


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    data = {}
    for year, url in PDFS.items():
        p = RAW / f"hafenanlagen_{year}.pdf"
        if not p.exists():
            p.write_bytes(requests.get(url, timeout=120).content)
        data[year] = parse(p)
    rows = []
    for port, (canton, muni, q) in PORTS.items():
        e, n = geocode(q)
        row = dict(port=port, canton=canton, municipality=muni, E=e, N=n, coord_query=q)
        for year in PDFS:
            d = data[year].get(port, {})
            for k, v in d.items():
                row[f"{k.replace('_t', '')}_t_{year}"] = v
        row["source"] = " ; ".join(PDFS.values())
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "ports.csv", index=False)
    tot = {y: data[y].get("Total", {}).get("total_t") for y in PDFS}
    meta = {
        "id": "ports", "title": "Swiss Rhine ports: ship-side cargo handled per port (2024, 2025)",
        "publisher": "Schweizerische Rheinhäfen (Port of Switzerland), Jahresstatistik",
        "url": PDFS[2025], "other_urls": [PDFS[2024], SEARCH], "license": "publisher statistics, cite source",
        "year": 2025, "retrieved": TODAY, "unit_of_analysis": "point",
        "columns": {"inbound_t_<year>": "ship-side inbound cargo (Zufuhr), tonnes",
                    "outbound_t_<year>": "ship-side outbound cargo (Abfuhr), tonnes",
                    "total_t_<year>": "total ship-side cargo handled, tonnes",
                    "E": "LV95 easting (m), approx. port location from geo.admin.ch gazetteer (coord_query)",
                    "N": "LV95 northing (m)"},
        "notes": f"'Übrige' = St. Johann (+ Steiger IWB, occasional) and Kaiseraugst; located at St. Johann. "
                 f"Auhafen lies in Muttenz BL (coordinates from Auhafenstrasse address point). Totals all ports: {tot}.",
    }
    (OUT / "ports.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"ports: {len(df)} rows; totals {tot}")
    print(df.drop(columns=["source"]).to_string())


if __name__ == "__main__":
    main()
