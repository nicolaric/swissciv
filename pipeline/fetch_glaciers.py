"""Swiss Glacier Inventory 2016 (GLAMOS, release 2020) -> data/processed/glaciers.gpkg"""
import json
import zipfile
from datetime import date
from pathlib import Path

import pyogrio
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/glaciers"
URL = "https://doi.glamos.ch/data/inventory/inventory_sgi2016_r2020.zip"
OUT = ROOT / "data/processed/glaciers.gpkg"


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    zp = RAW / "inventory_sgi2016_r2020.zip"
    if not zp.exists():
        r = requests.get(URL, timeout=300)
        r.raise_for_status()
        zp.write_bytes(r.content)
    shp = RAW / "x/SGI_2016_glaciers.shp"
    if not shp.exists():
        zipfile.ZipFile(zp).extractall(RAW / "x")
    g = pyogrio.read_dataframe(shp)
    g = g.rename(columns={"sgi-id": "sgi_id"})
    g = g[["sgi_id", "name", "area_km2", "length_km", "masl_min", "masl_med", "masl_max",
           "year_acq", "geometry"]].copy()
    g = g.set_crs(2056, allow_override=True)
    g["geometry"] = g.geometry.simplify(20, preserve_topology=True)
    g = g.sort_values("area_km2", ascending=False).reset_index(drop=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pyogrio.write_dataframe(g, OUT, layer="glaciers", driver="GPKG")
    print(f"glaciers.gpkg: {len(g)} glaciers, {g.name.notna().sum()} named, total "
          f"{g.area_km2.sum():.1f} km2; largest: {g.name.iloc[0]} {g.area_km2.iloc[0]:.1f} km2")
    meta = {
        "id": "glaciers",
        "title": "Swiss Glacier Inventory 2016 (SGI2016), glacier outlines",
        "publisher": "GLAMOS - Glacier Monitoring Switzerland (VAW-ETH, UZH, UniFR; based on swisstopo swissTLM3D)",
        "url": URL,
        "citation": "GLAMOS (2020). Swiss Glacier Inventory 2016, release 2020, Glacier Monitoring Switzerland, doi:10.18750/inventory.2016.r2020",
        "license": "free use with citation (see ReadMe in archive)",
        "year": 2016,
        "retrieved": date.today().isoformat(),
        "unit_of_analysis": "glacier polygon",
        "crs": "EPSG:2056",
        "processing": "geometry simplified with 20 m tolerance; area_km2 is the original inventory area",
        "columns": {
            "sgi_id": "SGI glacier id", "name": "glacier name (null if unnamed)",
            "area_km2": "glacier area (km2, inventory value)", "length_km": "glacier length (km)",
            "masl_min": "min elevation (m)", "masl_med": "median elevation (m)",
            "masl_max": "max elevation (m)", "year_acq": "year of aerial image (2013-2018)",
        },
    }
    (OUT.parent / "glaciers.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
