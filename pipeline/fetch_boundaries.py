"""Fetch swissBOUNDARIES3D (swisstopo) for several vintages.

Outputs (data/processed):
  municipalities.gpkg  current (2026-01) municipalities: bfs_nr, name, canton, district_nr, area_km2, pop (EINWOHNERZ)
  cantons.gpkg         cantons: canton, name, area_km2
  districts.gpkg       districts (Bezirke): district_nr, name, canton
  country.gpkg         national border (dissolved)
  bfs_lookup.csv       every bfs_nr seen in vintages 2016..2026 -> representative point E,N and current bfs_nr
"""
import json
import sys
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/boundaries"
OUT = ROOT / "data/processed"
RAW.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)

VINTAGES = ["2026-01", "2025-01", "2024-01", "2023-01", "2022-01", "2021-01", "2020-01", "2019-01", "2018-01", "2017-01", "2016-01"]
CURRENT = VINTAGES[0]
URL = "https://data.geo.admin.ch/ch.swisstopo.swissboundaries3d/swissboundaries3d_{v}/swissboundaries3d_{v}_2056_5728.gpkg.zip"

CANTON_ABBR = {1: "ZH", 2: "BE", 3: "LU", 4: "UR", 5: "SZ", 6: "OW", 7: "NW", 8: "GL", 9: "ZG", 10: "FR", 11: "SO", 12: "BS",
               13: "BL", 14: "SH", 15: "AR", 16: "AI", 17: "SG", 18: "GR", 19: "AG", 20: "TG", 21: "TI", 22: "VD", 23: "VS",
               24: "NE", 25: "GE", 26: "JU"}


def get_gpkg(v: str) -> Path:
    z = RAW / f"sb3d_{v}.gpkg.zip"
    if not z.exists():
        print("download", v)
        r = requests.get(URL.format(v=v), timeout=600)
        r.raise_for_status()
        z.write_bytes(r.content)
    d = RAW / f"sb3d_{v}"
    if not d.exists():
        with zipfile.ZipFile(z) as zf:
            zf.extractall(d)
    return next(d.rglob("*.gpkg"))


def layer(gpkg: Path, key: str) -> str:
    names = [l[0] for l in pyogrio.list_layers(gpkg)]
    for n in names:
        if key in n.lower():
            return n
    raise KeyError(f"{key} not in {names}")


def flat(gdf):
    gdf = gdf.copy()
    gdf.columns = [c.upper() if c != "geometry" else c for c in gdf.columns]
    gdf.geometry = gdf.geometry.force_2d()
    return gdf


def main():
    cur = get_gpkg(CURRENT)
    print(pyogrio.list_layers(cur))
    hg = flat(gpd.read_file(cur, layer=layer(cur, "hoheitsgebiet")))
    print(hg.columns.tolist())
    # Keep Swiss territory only (exclude Liechtenstein; lakes are separate objects with OBJEKTART 'Kantonsgebiet'?)
    hg = hg[hg["ICC"] == "CH"] if "ICC" in hg.columns else hg
    muni = hg[hg["OBJEKTART"].astype(str).str.contains("Gemeinde", case=False)].copy() if "OBJEKTART" in hg.columns else hg
    muni = muni.rename(columns={"BFS_NUMMER": "bfs_nr", "NAME": "name", "KANTONSNUMMER": "canton_nr", "BEZIRKSNUMMER": "district_nr",
                                "EINWOHNERZAHL": "pop_sb3d", "GEM_FLAECHE": "area_ha"})
    muni = muni.dissolve(by="bfs_nr", aggfunc="first").reset_index()
    muni["canton"] = muni["canton_nr"].map(CANTON_ABBR)
    muni["area_km2"] = muni.geometry.area / 1e6
    keep = ["bfs_nr", "name", "canton", "canton_nr", "district_nr", "pop_sb3d", "area_km2", "geometry"]
    muni = muni[[c for c in keep if c in muni.columns]]
    muni.to_file(OUT / "municipalities.gpkg", driver="GPKG")
    print("municipalities", len(muni), "pop", muni.get("pop_sb3d", pd.Series()).sum())

    ka = flat(gpd.read_file(cur, layer=layer(cur, "kantonsgebiet")))
    ka = ka[ka["ICC"] == "CH"] if "ICC" in ka.columns else ka
    ka = ka.dissolve(by="KANTONSNUMMER", aggfunc="first").reset_index()
    ka["canton"] = ka["KANTONSNUMMER"].map(CANTON_ABBR)
    ka = ka.rename(columns={"NAME": "name", "KANTONSNUMMER": "canton_nr", "EINWOHNERZAHL": "pop_sb3d"})
    ka["area_km2"] = ka.geometry.area / 1e6
    ka[["canton", "canton_nr", "name", "pop_sb3d", "area_km2", "geometry"]].to_file(OUT / "cantons.gpkg", driver="GPKG")

    try:
        be = flat(gpd.read_file(cur, layer=layer(cur, "bezirksgebiet")))
        be = be[be["ICC"] == "CH"] if "ICC" in be.columns else be
        be = be.rename(columns={"BEZIRKSNUMMER": "district_nr", "NAME": "name", "KANTONSNUMMER": "canton_nr"})
        be = be.dissolve(by="district_nr", aggfunc="first").reset_index()
        be["canton"] = be["canton_nr"].map(CANTON_ABBR)
        be[["district_nr", "name", "canton", "geometry"]].to_file(OUT / "districts.gpkg", driver="GPKG")
    except KeyError as e:
        print("no districts", e)

    country = ka.dissolve()[["geometry"]]
    country.to_file(OUT / "country.gpkg", driver="GPKG")

    # lookup of historical municipality numbers
    rows = []
    cur_muni = muni[["bfs_nr", "geometry"]].rename(columns={"bfs_nr": "bfs_nr_current"})
    for v in VINTAGES:
        g = get_gpkg(v)
        h = flat(gpd.read_file(g, layer=layer(g, "hoheitsgebiet")))
        if "ICC" in h.columns:
            h = h[h["ICC"] == "CH"]
        h = h.dissolve(by="BFS_NUMMER", aggfunc="first").reset_index()
        pts = h[["BFS_NUMMER", "NAME"]].copy()
        rp = h.geometry.representative_point()
        pts["E"], pts["N"] = rp.x.round(0), rp.y.round(0)
        pts["vintage"] = v
        pts["pop_vintage"] = h.get("EINWOHNERZAHL")
        rows.append(pts)
    lk = pd.concat(rows).rename(columns={"BFS_NUMMER": "bfs_nr", "NAME": "name"})
    lk = lk.drop_duplicates("bfs_nr", keep="first")  # most recent vintage wins
    lkg = gpd.GeoDataFrame(lk, geometry=gpd.points_from_xy(lk.E, lk.N), crs=2056)
    lkg = gpd.sjoin(lkg, cur_muni, how="left", predicate="within").drop(columns=["index_right", "geometry"])
    lkg.to_csv(OUT / "bfs_lookup.csv", index=False)
    print("lookup", len(lkg), "unmatched", lkg.bfs_nr_current.isna().sum())

    meta = {
        "id": "boundaries", "title": "swissBOUNDARIES3D administrative units (vintages 2016–2026)",
        "publisher": "Federal Office of Topography swisstopo", "url": "https://www.swisstopo.admin.ch/en/landscape-model-swissboundaries3d",
        "license": "Open Government Data (free use, source must be cited)", "year": 2026, "retrieved": "2026-12-06",
        "unit_of_analysis": "municipality / district / canton",
        "columns": {"bfs_nr": "BFS municipality number (state 2026-01-01)", "pop_sb3d": "resident population as carried by swissBOUNDARIES3D",
                    "bfs_lookup.csv": "every BFS number seen in vintages 2016..2026 mapped to its point and the current municipality"},
    }
    (OUT / "municipalities.meta.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    sys.exit(main())
