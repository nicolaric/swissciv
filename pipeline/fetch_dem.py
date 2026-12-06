"""Fetch a 100 m DEM of Switzerland from swisstopo swissALTIregio (10 m COG, read via its overviews).

Output: data/processed/dem.tif (LV95, 100 m, float32, nodata -9999) + dem.meta.json
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed/dem.tif"
URL = "https://data.geo.admin.ch/ch.swisstopo.swissaltiregio/swissaltiregio/swissaltiregio_2056_5728.tif"
E0, E1, N0, N1 = 2480000, 2840000, 1070000, 1300000
RES = 100
NODATA = -9999.0


def main():
    force = "--force" in sys.argv
    if not OUT.exists() or force:
        w, h = (E1 - E0) // RES, (N1 - N0) // RES
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="5"):
            with rasterio.open("/vsicurl/" + URL) as src:
                win = from_bounds(E0, N0, E1, N1, src.transform)
                arr = src.read(1, window=win, out_shape=(h, w), resampling=Resampling.average,
                               masked=True)
                crs = src.crs
        data = np.where(arr.mask | (arr.data > 1e30), NODATA, arr.data).astype("float32")
        prof = dict(driver="GTiff", dtype="float32", width=w, height=h, count=1, crs=crs,
                    transform=from_origin(E0, N1, RES, RES), nodata=NODATA, compress="deflate",
                    predictor=3, tiled=True, blockxsize=256, blockysize=256)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        with rasterio.open(OUT, "w", **prof) as dst:
            dst.write(data, 1)
    with rasterio.open(OUT) as s:
        a = s.read(1, masked=True)
        print(f"dem.tif {s.width}x{s.height} @ {s.res[0]} m, min {a.min():.0f} max {a.max():.0f} m, "
              f"valid {a.count()} px, {OUT.stat().st_size / 1e6:.1f} MB")
    meta = {
        "id": "dem",
        "title": "Digital elevation model of Switzerland, 100 m (resampled from swissALTIregio 10 m)",
        "publisher": "Federal Office of Topography (swisstopo)",
        "url": URL,
        "source_page": "https://www.swisstopo.admin.ch/de/hoehenmodell-swissaltiregio",
        "license": "Open Government Data (OGD) swisstopo, free use, must cite source",
        "year": 2026,  # STAC item datetime 2026-05-28
        "retrieved": date.today().isoformat(),
        "unit_of_analysis": "raster cell 100 m",
        "crs": "EPSG:2056 (LV95), heights LN02",
        "bounds": {"E_min": E0, "E_max": E1, "N_min": N0, "N_max": N1},
        "processing": "read via COG overview, area-average resampling to 100 m; nodata -9999 outside source coverage",
        "columns": {"band1": "elevation above sea level (m), float32"},
    }
    OUT.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
