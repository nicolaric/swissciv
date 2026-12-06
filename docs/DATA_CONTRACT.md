# SwissCiv data contract

SwissCiv turns real Swiss open data into a Civilization-style hex map.
Every data source is fetched by a script in `pipeline/` and leaves a tidy file in `data/processed/`.
The grid builder (`pipeline/build_grid.py`) then puts everything onto one hex grid.

## Rules for every fetch script

- Location: `pipeline/fetch_<name>.py`. Run it with `cd ~/Projects/swissciv && uv run python -I pipeline/fetch_<name>.py`.
  It must be re-runnable (skip the download if the raw file already exists) and print a short summary.
- Raw downloads go in `data/raw/<name>/` (each source in its own folder). Never put scripts there.
- Outputs go in `data/processed/`:
  - Tables: CSV (UTF-8, comma-separated, header row). Large point sets may use Parquet.
  - Geometry: GeoPackage (`.gpkg`) or a CSV with `E`,`N` columns.
  - Raster: GeoTIFF.
- **Coordinates**: Swiss LV95 (EPSG:2056), columns `E` and `N` in metres. Convert WGS84 with pyproj if needed.
- **Municipality key**: `bfs_nr` (integer BFS Gemeindenummer). Use the most recent municipality state that
  the source has, and record that state date in the meta file. Keep `name` too.
- **Canton key**: `canton` = two-letter abbreviation (ZH, BE, LU, UR, SZ, OW, NW, GL, ZG, FR, SO, BS, BL, SH,
  AR, AI, SG, GR, AG, TG, TI, VD, VS, NE, GE, JU).
- Each output `X.csv` gets a sibling `X.meta.json`:

```json
{
  "id": "statpop_ha",
  "title": "STATPOP population per hectare 2023",
  "publisher": "Federal Statistical Office (BFS/OFS)",
  "url": "https://... (the page or the exact download link)",
  "license": "OGD / open use, must cite source",
  "year": 2023,
  "retrieved": "2026-12-06",
  "unit_of_analysis": "hectare | municipality | canton | point",
  "columns": {"E": "LV95 easting (m)", "pop": "permanent resident population"}
}
```

- Prefer official federal sources (BFS/OFS, swisstopo, BFE/SFOE, BAFU/FOEN, ARE, ASTRA, BAV, SBB, MeteoSwiss,
  ESTV, SECO, WSL/SLF, SED). Use Wikidata only to fill gaps (and say so in the meta file).
- Never invent numbers. If a source cannot be fetched, write that down in `docs/sources_status.md`
  (append a line) instead of fabricating data. A small hand-curated table is fine when it is copied from a
  cited official source (put the URL per row in a `source` column).
- Python packages available in the uv env: numpy, pandas, pyproj, shapely, geopandas, pyogrio, rasterio,
  requests, openpyxl, xlrd, pyarrow, scipy. Add more with `uv add <pkg>` only if really needed.
- Use `python -I` and pass paths as arguments; treat downloaded files as untrusted data.

## Useful endpoints (verified reachable)

- swisstopo STAC: `https://data.geo.admin.ch/api/stac/v0.9/collections` (items list the asset hrefs).
- geo.admin.ch API: `https://api3.geo.admin.ch/rest/services/api/MapServer` (layer search, identify, find).
- BFS asset API: `https://dam-api.bfs.admin.ch/hub/api/dam/assets?language=de` (searchable; assets have a
  `/master` download URL), BFS PxWeb: `https://www.pxweb.bfs.admin.ch/api/v1/de/`.
- opendata.swiss CKAN API returns 403 to curl; use the publisher's own download URLs instead.
