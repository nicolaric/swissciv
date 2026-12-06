"""Candidate natural (and landscape) wonders: a join of existing outputs + swisstopo gazetteer/height lookups.

No invented numbers: every rank attribute is either
- area_km2 from unesco.csv / parks.gpkg (BAFU/BAK perimeters), or
- elevation_m = swissALTI3D terrain height at the swisstopo gazetteer point (api3.geo.admin.ch height service).
Run after fetch_unesco.py and fetch_parks.py. Output: data/processed/wonders_candidates.csv (+ meta)
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed"
SEARCH = "https://api3.geo.admin.ch/rest/services/api/SearchServer"
HEIGHT = "https://api3.geo.admin.ch/rest/services/height"

PEAKS = ["Dufourspitze", "Matterhorn", "Dom", "Weisshorn", "Finsteraarhorn", "Jungfrau", "Mönch", "Eiger",
         "Piz Bernina", "Titlis", "Säntis"]
BLN = {  # BLN number -> wonder label
    1412: "Rheinfall", 1004: "Creux du Van", 1707: "Dent Blanche – Matterhorn – Monte Rosa", 1605: "Pilatus",
    1612: "Säntisgebiet", 1807: "Val Verzasca", 1908: "Oberengadiner Seenlandschaft und Berninagruppe",
    1606: "Vierwaldstättersee mit Rigi", 1512: "Aareschlucht",
}


def peak(name):
    r = requests.get(SEARCH, params={"searchText": name, "type": "locations", "sr": 2056, "origins": "gazetteer",
                                     "limit": 15}, timeout=30).json()["results"]
    for x in r:
        lab = x["attrs"]["label"]
        if "Gipfel" in lab and f"<b>{name}" in lab:
            e, n = x["attrs"]["y"], x["attrs"]["x"]
            h = requests.get(HEIGHT, params={"easting": e, "northing": n, "sr": 2056}, timeout=30).json()["height"]
            return round(e), round(n), float(h), lab.replace("<b>", "").replace("</b>", "").replace("<i>", "").replace("</i>", "")
    return None


def main():
    rows = []
    u = pd.read_csv(OUT / "unesco.csv")
    for _, r in u.iterrows():
        rows.append({"name": r["name"], "kind": f"unesco_{r['type']}", "E": r["E"], "N": r["N"],
                     "rank_attribute": "area_km2", "value": r["area_km2_ch"],
                     "source": "unesco.csv (WHC list, BAK/BAFU perimeters)", "ref": r["source"]})
    p = gpd.read_file(OUT / "parks.gpkg")
    for _, r in p[p["park_type"] == "national_park"].iterrows():
        rows.append({"name": r["name"], "kind": "national_park", "E": r["E"], "N": r["N"], "rank_attribute": "area_km2",
                     "value": r["area_km2"], "source": "parks.gpkg (BAFU)", "ref": "ch.bafu.schutzgebiete-paerke_nationaler_bedeutung"})
    for nr, label in BLN.items():
        b = p[(p["park_type"] == "bln_landscape") & (p["obj_nr"] == nr)]
        if len(b):
            r = b.iloc[0]
            rows.append({"name": label, "kind": "bln_landscape", "E": r["E"], "N": r["N"], "rank_attribute": "area_km2",
                         "value": r["area_km2"], "source": "parks.gpkg (BAFU BLN)", "ref": f"BLN {nr}: {r['name']}"})
    for name in PEAKS:
        res = peak(name)
        time.sleep(0.3)
        if res:
            e, n, h, lab = res
            rows.append({"name": name, "kind": "peak", "E": e, "N": n, "rank_attribute": "elevation_m", "value": h,
                         "source": "swisstopo gazetteer point + swissALTI3D height service", "ref": lab})
        else:
            print("peak not found:", name)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "wonders_candidates.csv", index=False)
    meta = {
        "id": "wonders_candidates", "title": "Candidate natural wonders (join of UNESCO, parks, BLN and swisstopo peaks)",
        "publisher": "derived: UNESCO/BAK/BAFU/swisstopo", "url": "https://api3.geo.admin.ch/rest/services/height",
        "license": "OGD / open use, must cite source", "year": 2026, "retrieved": date.today().isoformat(),
        "unit_of_analysis": "point",
        "notes": "Rank within a kind only (area vs elevation are not comparable). Peak elevation is the terrain model height "
                 "at the gazetteer point and can differ by a few metres from the official summit height. Lakes (e.g. Lake Geneva) "
                 "not included: no lake-area source fetched in this domain.",
        "columns": {"name": "candidate", "kind": "unesco_natural|unesco_cultural|national_park|bln_landscape|peak",
                    "E": "LV95 easting", "N": "LV95 northing", "rank_attribute": "attribute used to rank",
                    "value": "attribute value", "source": "where the value comes from", "ref": "reference / matched feature"},
    }
    (OUT / "wonders_candidates.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(df[["name", "kind", "rank_attribute", "value"]].to_string())


if __name__ == "__main__":
    sys.exit(main())
