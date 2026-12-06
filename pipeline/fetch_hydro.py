"""Lakes and rivers from swisstopo swissTLMRegio 2026 (1:200k-scale topographic landscape model).

Outputs:
  data/processed/lakes.gpkg   lake polygons (>= 0.1 km2) with name, area_km2, surface elevation
  data/processed/rivers.gpkg  named rivers (TLMRegio size class 4-7), merged per watercourse
"""
import json
import zipfile
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import requests
import shapely
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/hydro"
URL = "https://data.geo.admin.ch/ch.swisstopo.swisstlmregio/swisstlmregio_2026/swisstlmregio_2026_2056.gpkg.zip"
PROC = ROOT / "data/processed"
# a bit wider than the game bounding box so border lakes/rivers stay whole near the edge
CLIP = box(2470000, 1060000, 2850000, 1310000)
MIN_LAKE_KM2 = 0.1
MAX_RIVER_CLASS = 7


def load():
    RAW.mkdir(parents=True, exist_ok=True)
    zp = RAW / "swisstlmregio_2026_2056.gpkg.zip"
    if not zp.exists():
        with requests.get(URL, stream=True, timeout=600) as r:
            r.raise_for_status()
            with open(zp, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
    gp = RAW / "x/swissTLMRegio_Product_LV95.gpkg"
    if not gp.exists():
        zipfile.ZipFile(zp).extractall(RAW / "x")
    return gp


def read(gp, layer):
    g = pyogrio.read_dataframe(gp, layer=layer, bbox=CLIP.bounds)
    g["geometry"] = shapely.force_2d(g.geometry.values)
    return g.set_crs(2056, allow_override=True)


def lakes(gp):
    lk = read(gp, "tlmregio_hydrography_lake")
    lk = lk[lk.geometry.intersects(CLIP)].copy()
    lk["area_km2"] = lk.geometry.area / 1e6
    lk = lk[lk.area_km2 >= MIN_LAKE_KM2].reset_index(drop=True)
    lk["lake_id"] = lk.index

    # names come from the named shoreline lines (stagnantwater 'Seeufer') lying on the polygon boundary
    sh = read(gp, "tlmregio_hydrography_stagnantwater")
    sh = sh[(sh.objval == "Seeufer") & sh.namn.notna() & (sh.namn != "N_P")].copy()
    sh["len"] = sh.geometry.length
    sh["geometry"] = sh.geometry.interpolate(0.5, normalized=True)
    j = gpd.sjoin_nearest(sh, lk[["lake_id", "geometry"]], max_distance=25, how="inner")
    agg = (j.groupby(["lake_id", "namn"]).agg(len=("len", "sum"), seesph=("seesph", "median"),
                                              gewissnr=("gewissnr", "first"))
           .reset_index().sort_values("len", ascending=False).drop_duplicates("lake_id")
           .set_index("lake_id"))
    lk["name"] = lk.lake_id.map(agg.namn)
    lk["surface_m"] = lk.lake_id.map(agg.seesph)
    lk["gewissnr"] = lk.lake_id.map(agg.gewissnr)
    lk["type"] = lk.objval.map({"See": "lake", "Stausee": "reservoir"})
    lk["geometry"] = lk.geometry.simplify(20, preserve_topology=True)
    lk["area_km2"] = lk.area_km2.round(3)
    out = lk[["name", "area_km2", "type", "surface_m", "gewissnr", "objorig", "geometry"]]
    out = out.sort_values("area_km2", ascending=False).reset_index(drop=True)
    pyogrio.write_dataframe(out, PROC / "lakes.gpkg", layer="lakes", driver="GPKG")
    big = out[out.area_km2 > 0.5]
    print(f"lakes.gpkg: {len(out)} lakes >= {MIN_LAKE_KM2} km2; {len(big)} > 0.5 km2, "
          f"{big.name.isna().sum()} of those unnamed")
    print(out.head(12)[["name", "area_km2", "type", "surface_m"]].to_string())
    meta = {
        "id": "lakes",
        "title": "Lakes and reservoirs (swissTLMRegio 2026 hydrography)",
        "publisher": "Federal Office of Topography (swisstopo)",
        "url": URL,
        "license": "Open Government Data (OGD) swisstopo, free use, must cite source",
        "year": 2026,
        "retrieved": date.today().isoformat(),
        "unit_of_analysis": "lake polygon",
        "processing": f"layer tlmregio_hydrography_lake, polygons >= {MIN_LAKE_KM2} km2 intersecting "
                      f"E 2470000-2850000 / N 1060000-1310000 (cross-border lakes kept whole, e.g. Bodensee, "
                      "Lac Léman, Lago Maggiore); names and surface elevation taken from the named shoreline "
                      "lines (tlmregio_hydrography_stagnantwater, Seeufer) on each polygon's boundary; "
                      "area computed from the unsimplified geometry; geometry simplified at 20 m",
        "columns": {
            "name": "lake name (local language; null if no named shoreline)",
            "area_km2": "polygon area (km2)", "type": "lake | reservoir (Stausee)",
            "surface_m": "lake surface elevation (m, seesph)", "gewissnr": "watercourse/lake id (GEWISS)",
            "objorig": "data origin (TLM = Swiss TLM3D, NMA_* = foreign mapping agency)",
        },
    }
    (PROC / "lakes.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


def rivers(gp):
    fw = read(gp, "tlmregio_hydrography_flowingwater")
    fw = fw[fw.namn.notna() & (fw.namn != "N_P") & (fw.klasse <= MAX_RIVER_CLASS)].copy()
    fw["geometry"] = fw.geometry.intersection(CLIP)
    fw = fw[~fw.geometry.is_empty]
    fw["in_lake"] = fw.objval == "Seeachse"
    fw["underground"] = fw.objval == "Fluss_U"
    fw["seg_len"] = fw.geometry.length
    # merge into one feature per watercourse (gewissnr + name), separately for lake axes
    rows = []
    for (gid, name, in_lake), g in fw.groupby(["gewissnr", "namn", "in_lake"], dropna=False):
        geom = shapely.line_merge(shapely.union_all(g.geometry.values))
        rows.append(dict(name=name, gewissnr=gid, klasse=int(g.klasse.min()),
                         in_lake=bool(in_lake), length_km=round(g.seg_len.sum() / 1000, 2),
                         navigable=bool((g.exs == "Navigable and operational").any()),
                         geometry=geom))
    rv = gpd.GeoDataFrame(rows, crs=2056)
    rv["geometry"] = rv.geometry.simplify(50, preserve_topology=False)
    rv = rv.sort_values(["klasse", "length_km"], ascending=[True, False]).reset_index(drop=True)
    pyogrio.write_dataframe(rv, PROC / "rivers.gpkg", layer="rivers", driver="GPKG")
    print(f"rivers.gpkg: {len(rv)} features ({(~rv.in_lake).sum()} river courses, {rv.in_lake.sum()} lake axes); "
          f"class counts {rv[~rv.in_lake].klasse.value_counts().sort_index().to_dict()}")
    print(rv[~rv.in_lake].head(15)[["name", "klasse", "length_km"]].to_string())
    meta = {
        "id": "rivers",
        "title": "Named rivers (swissTLMRegio 2026 hydrography, size classes 4-7)",
        "publisher": "Federal Office of Topography (swisstopo)",
        "url": URL,
        "license": "Open Government Data (OGD) swisstopo, free use, must cite source",
        "year": 2026,
        "retrieved": date.today().isoformat(),
        "unit_of_analysis": "watercourse (line)",
        "processing": f"layer tlmregio_hydrography_flowingwater, named segments with klasse <= {MAX_RIVER_CLASS}, "
                      "clipped to E 2470000-2850000 / N 1060000-1310000, merged per (gewissnr, name, in_lake), "
                      "simplified at 50 m. Names are in the local language (e.g. 'Le Rhône', 'La Sarine', 'En' for Inn "
                      "in Romansh areas, 'Le Doubs').",
        "columns": {
            "name": "watercourse name (local language)", "gewissnr": "GEWISS watercourse number",
            "klasse": "TLMRegio size class (4 = largest rivers ... 7 = smaller rivers; lower = bigger)",
            "in_lake": "true for the river axis through a lake (Seeachse)",
            "length_km": "length within clip box (km, before simplification)",
            "navigable": "true if any segment is marked navigable and operational",
        },
    }
    (PROC / "rivers.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    gp = load()
    lakes(gp)
    rivers(gp)


if __name__ == "__main__":
    main()
