"""The 13 Swiss UNESCO World Heritage properties.

- Name, type and inscription year(s): UNESCO World Heritage Centre state-party page
  https://whc.unesco.org/en/statesparties/ch (read 2026-12-06; whc.unesco.org blocks scripted downloads behind
  Cloudflare, so these 13 rows are hand-copied, with one WHC source URL per row).
- Perimeters (Swiss parts only) from the official federal geodata:
  ch.bak.schutzgebiete-unesco_weltkulturerbe (BAK, cultural) and ch.bafu.unesco-weltnaturerbe (BAFU, natural).
  E,N = representative point of the largest "World Heritage property" polygon; area_km2 = sum of the Swiss
  property polygons (buffer zones excluded).
Output: data/processed/unesco.csv (+ meta)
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
RAW = ROOT / "data/raw/unesco"
OUT = ROOT / "data/processed"
CULT_URL = ("https://data.geo.admin.ch/ch.bak.schutzgebiete-unesco_weltkulturerbe/schutzgebiete-unesco_weltkulturerbe/"
            "schutzgebiete-unesco_weltkulturerbe_2056.gpkg")
NAT_URL = "https://data.geo.admin.ch/ch.bafu.unesco-weltnaturerbe/unesco-weltnaturerbe/unesco-weltnaturerbe_2056.shp.zip"

# whc_id, name (WHC), type, inscription years (WHC), key in federal geodata (name_en prefix or ObjNummer prefix), note
SITES = [
    (268, "Abbey of St Gall", "cultural", "1983", "Abbey of St Gall", ""),
    (269, "Benedictine Convent of St John at Müstair", "cultural", "1983", "Benedictine Convent", ""),
    (1302, "La Chaux-de-Fonds / Le Locle, Watchmaking Town Planning", "cultural", "2009", "La Chaux-de-Fonds", ""),
    (1243, "Lavaux, Vineyard Terraces", "cultural", "2007", "Lavaux", ""),
    (267, "Old City of Berne", "cultural", "1983", "Old City of Berne", ""),
    (1363, "Prehistoric Pile Dwellings around the Alps", "cultural", "2011", "Prehistoric Pile", "transnational; Swiss components only"),
    (1276, "Rhaetian Railway in the Albula / Bernina Landscapes", "cultural", "2008", "Rhaetian Railway", "transnational (CH/IT); Swiss part"),
    (1321, "The Architectural Work of Le Corbusier, an Outstanding Contribution to the Modern Movement", "cultural",
     "2016", "The Architectural Work of Le Corbusier", "transnational; Swiss components (Villa Le Lac, Immeuble Clarté)"),
    (884, "Three Castles, Defensive Wall and Ramparts of the Market-Town of Bellinzona", "cultural", "2000", "Three Castles", ""),
    (1133, "Ancient and Primeval Beech Forests of the Carpathians and Other Regions of Europe", "natural",
     "2007;2011;2017;2021", "1133", "transnational; Swiss components Bettlachstock (SO) and Valli di Lodano, Busai e Soladino (TI), inscribed 2021"),
    (1090, "Monte San Giorgio", "natural", "2003;2010", "1090", "transnational (CH 2003, IT extension 2010); Swiss part"),
    (1037, "Swiss Alps Jungfrau-Aletsch", "natural", "2001;2007", "1037", ""),
    (1179, "Swiss Tectonic Arena Sardona", "natural", "2008", "1179", ""),
]


def get(url, dest):
    if not dest.exists():
        r = requests.get(url, timeout=300)
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    cult = gpd.read_file(get(CULT_URL, RAW / "schutzgebiete-unesco_weltkulturerbe_2056.gpkg")).to_crs(2056)
    cult = cult[cult["type_en"].str.lower() == "world heritage property"]
    nz = get(NAT_URL, RAW / "unesco-weltnaturerbe_2056.shp.zip")
    with zipfile.ZipFile(nz) as zf:
        zf.extractall(RAW / "natur")
    nat = gpd.read_file(next((RAW / "natur").rglob("*.shp"))).to_crs(2056)
    nat = nat[nat["Zone"] == "W"]
    rows = []
    for whc, name, typ, years, key, note in SITES:
        if typ == "cultural":
            sel = cult[cult["name_en"].str.startswith(key)]
        else:
            sel = nat[nat["ObjNummer"].astype(str).str.startswith(key)]
        geoms = sel.geometry.explode(index_parts=False)
        assert len(geoms), name
        largest = geoms.iloc[geoms.area.argmax()]
        p = largest.representative_point()
        rows.append({"whc_id": whc, "name": name, "type": typ, "inscription_year": int(years.split(";")[0]),
                     "inscription_years": years, "E": round(p.x), "N": round(p.y),
                     "area_km2_ch": round(sel.geometry.area.sum() / 1e6, 3), "n_parts_ch": len(sel),
                     "note": note, "source": f"https://whc.unesco.org/en/list/{whc}"})
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "unesco.csv", index=False)
    meta = {
        "id": "unesco", "title": "UNESCO World Heritage properties in Switzerland (13)",
        "publisher": "UNESCO World Heritage Centre (list); BAK and BAFU/FOEN (perimeters)",
        "url": "https://whc.unesco.org/en/statesparties/ch", "url_perimeters": [CULT_URL, NAT_URL],
        "license": "OGD / open use, must cite source", "year": 2026, "retrieved": date.today().isoformat(),
        "unit_of_analysis": "point",
        "notes": "Names/years hand-copied from WHC (Cloudflare blocks scripts). Coordinates and areas computed from the "
                 "official Swiss perimeters (property zone only, no buffer zones; Swiss parts of transnational sites).",
        "columns": {"whc_id": "WHC property id", "name": "WHC name", "type": "cultural | natural",
                    "inscription_year": "first inscription year", "inscription_years": "all inscription/extension years (WHC)",
                    "E": "LV95 easting (m), representative point of largest property polygon", "N": "LV95 northing (m)",
                    "area_km2_ch": "area of Swiss property polygons (km2)", "n_parts_ch": "number of Swiss property polygons",
                    "note": "remarks", "source": "WHC page"},
    }
    (OUT / "unesco.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(df[["whc_id", "name", "inscription_year", "E", "N", "area_km2_ch", "n_parts_ch"]].to_string())


if __name__ == "__main__":
    sys.exit(main())
