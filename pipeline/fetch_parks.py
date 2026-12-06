"""Protected areas: Swiss National Park + parks of national importance (BAFU) and BLN landscapes.

Sources (BAFU/FOEN via data.geo.admin.ch, LV95):
- ch.bafu.schutzgebiete-paerke_nationaler_bedeutung (layer ParkPerimeter, includes the Swiss National Park)
- ch.bafu.bundesinventare-bln (Federal Inventory of Landscapes and Natural Monuments)
Output: data/processed/parks.gpkg (layer "parks") + parks.meta.json
"""
import json
import sys
import zipfile
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/parks"
OUT = ROOT / "data/processed"
PARKS_URL = ("https://data.geo.admin.ch/ch.bafu.schutzgebiete-paerke_nationaler_bedeutung/"
             "schutzgebiete-paerke_nationaler_bedeutung/schutzgebiete-paerke_nationaler_bedeutung_2056.shp.zip")
BLN_URL = "https://data.geo.admin.ch/ch.bafu.bundesinventare-bln/bundesinventare-bln/bundesinventare-bln_2056.shp.zip"
SIMPLIFY_M = 50


def fetch(url):
    z = RAW / url.rsplit("/", 1)[1]
    if not z.exists():
        r = requests.get(url, timeout=300)
        r.raise_for_status()
        z.write_bytes(r.content)
    d = RAW / z.stem
    if not d.exists():
        with zipfile.ZipFile(z) as zf:
            zf.extractall(d)
    return d


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    pdir = fetch(PARKS_URL)
    per = gpd.read_file(next(pdir.rglob("*ParkPerimeter*.shp"))).to_crs(2056)
    typemap = {"SNP": "national_park", "RN": "regional_nature_park", "NE": "nature_discovery_park",
               "NP": "national_park_candidate"}
    parks = gpd.GeoDataFrame({
        "obj_nr": per["ObjNummer"].astype(int),
        "name": per["Name"].str.replace("d?Enhaut", "d'Enhaut", regex=False),
        "park_type": per["Kategorie"].map(typemap).fillna(per["Kategor_en"]),
        "status": per["Status_en"],
        "inventory": "parks_national_importance",
    }, geometry=per.geometry, crs=2056)

    bdir = fetch(BLN_URL)
    bln = gpd.read_file(next(bdir.rglob("*.shp"))).to_crs(2056)
    bln = bln.dissolve(by="ObjNummer", aggfunc={"Name": "first"}).reset_index()
    bln = gpd.GeoDataFrame({
        "obj_nr": bln["ObjNummer"].astype(int), "name": bln["Name"], "park_type": "bln_landscape",
        "status": "in force", "inventory": "BLN",
    }, geometry=bln.geometry, crs=2056)

    allp = pd.concat([parks, bln], ignore_index=True)
    allp["area_km2"] = (allp.geometry.area / 1e6).round(2)  # computed before simplification
    c = allp.geometry.representative_point()
    allp["E"], allp["N"] = c.x.round(0), c.y.round(0)
    allp["geometry"] = allp.geometry.simplify(SIMPLIFY_M, preserve_topology=True)
    out = OUT / "parks.gpkg"
    if out.exists():
        out.unlink()
    allp.to_file(out, layer="parks", driver="GPKG")
    meta = {
        "id": "parks",
        "title": "Swiss National Park, parks of national importance and BLN landscapes (BAFU)",
        "publisher": "Federal Office for the Environment (BAFU/FOEN)",
        "url": PARKS_URL, "url_bln": BLN_URL,
        "license": "OGD / open use, must cite source",
        "year": 2025, "retrieved": date.today().isoformat(), "unit_of_analysis": "polygon",
        "notes": (f"Parks: ParkPerimeter layer, revision 2025-04-30 (operating parks). BLN: revision 2017 (state 2022-11-10), "
                  f"part-objects dissolved per BLN number. area_km2 computed from unsimplified LV95 geometry; geometry "
                  f"simplified with {SIMPLIFY_M} m tolerance. E,N = representative point inside the polygon. "
                  "BLN overlaps parks (both inventories are kept)."),
        "columns": {"obj_nr": "BAFU object number", "name": "name", "park_type":
                    "national_park | regional_nature_park | nature_discovery_park | bln_landscape",
                    "status": "status", "inventory": "parks_national_importance | BLN",
                    "area_km2": "area (km2)", "E": "LV95 easting of representative point", "N": "LV95 northing"},
    }
    (OUT / "parks.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"parks.gpkg: {len(allp)} features")
    print(allp.groupby("park_type")["area_km2"].agg(["count", "sum"]))


if __name__ == "__main__":
    sys.exit(main())
