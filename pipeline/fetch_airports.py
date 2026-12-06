"""Airports and airfields with BFS/BAZL passenger statistics.

Output: data/processed/airports.csv
  - airport list: national + regional airports from BFS "Schweizerische Zivilluftfahrt 2025" table T1,
    plus military air bases (Swiss Air Force) and Locarno
  - passengers: BFS table T 5.1 (arriving + departing local and transfer passengers, scheduled + charter)
  - coordinates/ICAO/IATA: OurAirports (public domain) -- no federal point dataset with codes was found

Needs `pdftotext` (poppler) on PATH.
Run: cd ~/Projects/swissciv && uv run python -I pipeline/fetch_airports.py
"""
import io
import json
import re
import subprocess
from datetime import date
from pathlib import Path

import pandas as pd
import requests
from pyproj import Transformer

ROOT = Path.cwd()
RAW = ROOT / "data" / "raw" / "airports"
OUT = ROOT / "data" / "processed"
TODAY = date.today().isoformat()

URL_BFS = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/orderNr:409-2501/master"  # Zivilluftfahrt 2025
URL_OA = "https://davidmegginson.github.io/ourairports-data/airports.csv"

# BFS name -> ICAO, category. Military bases: Swiss Air Force (not in BFS civil tables).
AIRPORTS = {
    "Zürich": ("LSZH", "national airport"), "Genf": ("LSGG", "national airport"),
    "Basel-Mülhausen": ("LFSB", "national airport"),
    "Bern-Belp": ("LSZB", "regional airport"), "Lugano-Agno": ("LSZA", "regional airport"),
    "Sion": ("LSGS", "regional airport"), "St.Gallen-Altenrhein": ("LSZR", "regional airport"),
    "Birrfeld": ("LSZF", "regional airport"), "Bressaucourt": ("LSZQ", "regional airport"),
    "Écuvillens": ("LSGE", "regional airport"), "Grenchen": ("LSZG", "regional airport"),
    "La Chaux-de-Fonds-Les Éplatures": ("LSGC", "regional airport"),
    "Lausanne-La Blécherette": ("LSGL", "regional airport"), "Samedan": ("LSZS", "regional airport"),
    "Locarno": ("LSZL", "airfield (civil/military)"),
    "Payerne": ("LSMP", "military air base"), "Meiringen": ("LSMM", "military air base"),
    "Emmen": ("LSME", "military air base"), "Dübendorf": ("LSMD", "military airfield (inactive jets) / civil"),
    "Alpnach": ("LSMA", "military air base (helicopters)"),
}


def get(url, dest: Path) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        print(f"downloading {url}")
        r = requests.get(url, timeout=300)
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


def num(s: str) -> int:
    return int(s.replace(" ", "").replace(" ", ""))


def parse_bfs(pdf: Path):
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    # T1: opening year, longest runway
    t1 = txt[txt.index("Zivile Flugplätze: Übersicht"):]
    t1 = t1[:t1.index("Quelle")]
    t1 = re.sub(r"-\n\s+", "-", t1)  # join wrapped names (La Chaux-de-Fonds-\n Les Éplatures)
    infra = {}
    for m in re.finditer(r"^\s+([A-ZÉ][^\d\n]+?)\s{2,}(\d{4})\s+([\d ]+?)\s{2,}(\d+)\s+(ja|nein)", t1, re.M):
        infra[m.group(1).strip()] = dict(opened=int(m.group(2)), longest_runway_m=num(m.group(3)),
                                         paved_runways=int(m.group(4)), ifr=m.group(5) == "ja")
    # T 5.1: passengers; second block has columns 2019, prev year, year
    t5 = txt[txt.index("T 5.1"):]
    t5 = t5[:t5.index("Quelle")]
    blocks = re.split(r"\n\s+(\d{4})\s+(\d{4})\s+(\d{4})\s*\n", t5)
    years = [int(y) for y in blocks[-4:-1]]
    pax = {}
    for line in blocks[-1].splitlines():
        m = re.match(r"^\s+([A-Za-zÀ-ÿ.\- ]+?)(?:\s\d)?\s{2,}([\d ]+?)\s{2,}([\d ]+?)\s{2,}([\d ]+)$", line)
        if m:
            pax[m.group(1).strip()] = dict(zip(years, (num(m.group(i)) for i in (2, 3, 4))))
    return infra, pax, years


def main():
    pdf = get(URL_BFS, RAW / "bfs_409-2501.bin")
    infra, pax, years = parse_bfs(pdf)
    oa = pd.read_csv(io.BytesIO(get(URL_OA, RAW / "airports.csv").read_bytes()), keep_default_na=False)
    oa = oa.set_index("ident")
    tr = Transformer.from_crs(4326, 2056, always_xy=True)
    y = years[-1]
    rows = []
    for name, (icao, cat) in AIRPORTS.items():
        o = oa.loc[icao]
        e, n = tr.transform(float(o.longitude_deg), float(o.latitude_deg))
        p = pax.get(name, {})
        rows.append(dict(
            name=name, icao=icao, iata=o.iata_code or None, category=cat, E=round(e), N=round(n),
            elevation_m=round(float(o.elevation_ft) * 0.3048) if o.elevation_ft else None,
            in_switzerland=o.iso_country == "CH", country=o.iso_country,
            **{f"passengers_{yy}": p.get(yy) for yy in years},
            **infra.get(name, {}),
            source_passengers=URL_BFS if p else None, source_coords=URL_OA,
        ))
    df = pd.DataFrame(rows)
    for c in [c for c in df.columns if c.startswith("passengers_")] + ["opened", "longest_runway_m", "paved_runways"]:
        df[c] = df[c].astype("Int64")
    df.to_csv(OUT / "airports.csv", index=False)
    meta = {
        "id": "airports", "title": f"Airports and airfields with scheduled+charter passengers ({years[0]}, {years[1]}, {y})",
        "publisher": "Federal Statistical Office (BFS) / Federal Office of Civil Aviation (BAZL); coordinates OurAirports",
        "url": URL_BFS, "other_urls": [URL_OA], "license": "BFS: reproduction with source citation; OurAirports: public domain",
        "year": y, "retrieved": TODAY, "unit_of_analysis": "point",
        "columns": {"icao": "ICAO code", "iata": "IATA code", "category": "national airport / regional airport / military",
                    "E": "LV95 easting (m), from OurAirports WGS84", "N": "LV95 northing (m)",
                    "in_switzerland": "False for EuroAirport Basel-Mulhouse (on French territory)",
                    **{f"passengers_{yy}": f"arriving+departing local and transfer passengers, scheduled+charter, {yy} (BFS T 5.1)" for yy in years},
                    "opened": "year of opening (BFS T1)", "longest_runway_m": "longest runway (m, BFS T1)",
                    "paved_runways": "number of paved runways", "ifr": "instrument flight procedures"},
        "notes": "Passengers only reported by BFS for the 3 national and 4 main regional airports; empty elsewhere (not zero). "
                 "Basel-Mulhouse figures include Swiss and French traffic. Lugano-Agno has had no scheduled service since 2020/21 (0). "
                 "Military bases are not in the BFS civil statistics.",
    }
    (OUT / "airports.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"airports: {len(df)} rows, passengers parsed for {len(pax)} airports, years {years}")
    print(df[["name", "icao", f"passengers_{y}", "opened"]].to_string())


if __name__ == "__main__":
    main()
