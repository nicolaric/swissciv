"""Federally licensed cable cars (BAV register ch.bav.seilbahnen-bundeskonzession) as a proxy for ski/mountain resorts.

One row per installation (Anlage) with valley and mountain station coordinates (LV95), operator, length and
height difference. Ski lifts with cantonal licences (most T-bar lifts, small chairlifts) are NOT included.
Output: data/processed/cableways.csv (+ meta)
"""
import json
import sys
from datetime import date
from pathlib import Path

import geopandas as gpd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/seilbahnen"
OUT = ROOT / "data/processed"
URL = ("https://data.geo.admin.ch/ch.bav.seilbahnen-bundeskonzession/seilbahnen-bundeskonzession/"
       "seilbahnen-bundeskonzession_2056_de.gpkg")


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    f = RAW / URL.rsplit("/", 1)[1]
    if not f.exists():
        r = requests.get(URL, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    an = gpd.read_file(f, layer="Anlage")
    st = gpd.read_file(f, layer="Station").to_crs(2056)
    sk = gpd.read_file(f, layer="Seilbahnstrecke")
    st["E"], st["N"] = st.geometry.x.round(0), st.geometry.y.round(0)
    df = an[["xtf_id", "AnlageNr", "AnlageName", "Bahntyp", "Fahrzeugtyp", "Betreiber_TUNummer", "Betreiber_TUAbkuerzung", "Stand"]].copy()
    for typ, pre in (("Talstation", "valley"), ("Bergstation", "mountain")):
        s = st[st["Stationstyp"] == typ].drop_duplicates("rAnlage").set_index("rAnlage")
        df[f"{pre}_station"] = df["xtf_id"].map(s["BP_Name"])
        df[f"{pre}_E"] = df["xtf_id"].map(s["E"])
        df[f"{pre}_N"] = df["xtf_id"].map(s["N"])
    s = sk.groupby("rAnlage")[["LaengeSchief", "Hoehendifferenz"]].sum()
    df["length_m"] = df["xtf_id"].map(s["LaengeSchief"])
    df["height_diff_m"] = df["xtf_id"].map(s["Hoehendifferenz"])
    df["E"], df["N"] = df["valley_E"], df["valley_N"]
    df = df.rename(columns={"AnlageNr": "anlage_nr", "AnlageName": "name", "Bahntyp": "type", "Fahrzeugtyp": "vehicle",
                            "Betreiber_TUNummer": "operator_tu_nr", "Betreiber_TUAbkuerzung": "operator", "Stand": "state"})
    df = df.drop(columns="xtf_id")
    df["state"] = df["state"].astype(str).str[:10]
    df.to_csv(OUT / "cableways.csv", index=False)
    meta = {
        "id": "cableways", "title": "Cable cars with federal licence (BAV register)",
        "publisher": "Federal Office of Transport (BAV/OFT)", "url": URL,
        "license": "OGD / open use, must cite source", "year": 2025, "retrieved": date.today().isoformat(),
        "unit_of_analysis": "point (valley station)",
        "notes": "Proxy for mountain/ski resorts: group by operator to form resorts. Cantonally licensed ski lifts are not in "
                 "this register. E,N = valley station. length_m/height_diff_m summed over the installation's line sections.",
        "columns": {c: c for c in df.columns},
    }
    (OUT / "cableways.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"cableways.csv: {len(df)} rows; with coords {int(df.E.notna().sum())}; operators {df.operator.nunique()}")
    print(df.type.value_counts().to_dict())


if __name__ == "__main__":
    sys.exit(main())
