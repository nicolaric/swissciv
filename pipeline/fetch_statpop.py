"""BFS STATPOP population per hectare (latest year) -> data/processed/statpop_ha.parquet

Source: swisstopo STAC collection ch.bfs.statistik-bevoelkerung_haushalte (BFS GEOSTAT).
"""
import datetime as dt
import json
import pathlib

import pandas as pd
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/statpop"
OUT = ROOT / "data/processed"
COLL = "https://data.geo.admin.ch/api/stac/v0.9/collections/ch.bfs.statistik-bevoelkerung_haushalte/items?limit=100"
VARLIST = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36755793/master"


def latest_asset():
    items = requests.get(COLL, timeout=60).json()["features"]
    best = None
    for it in items:
        for a in it["assets"].values():
            h = a["href"]
            if h.endswith("_ha_2056.parquet"):
                yr = int(h.split("_ha_2056")[0].rsplit("_", 1)[1])
                if best is None or yr > best[0]:
                    best = (yr, h)
    return best


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    year, url = latest_asset()
    raw = RAW / url.rsplit("/", 1)[1]
    if not raw.exists():
        print("downloading", url)
        raw.write_bytes(requests.get(url, timeout=600).content)
    vl = RAW / "doc" / "statpop_variablenliste.xlsx"
    if not vl.exists():
        vl.parent.mkdir(exist_ok=True)
        vl.write_bytes(requests.get(VARLIST, timeout=120).content)

    d = pd.read_parquet(raw).drop(columns=["geometry"], errors="ignore")
    m = lambda pre, a, b: d[[f"{pre}{i:02d}" for i in range(a, b + 1)]].sum(axis=1)
    out = pd.DataFrame({
        "E": d["E_KOORD"].astype("int32"),
        "N": d["N_KOORD"].astype("int32"),
        "reli": d["RELI"].astype("int64"),
        "noloc": d["NOLOC"].astype("int8"),
        "pop": d["BBTOT"],
        "men": d["BBMTOT"],
        "women": d["BBWTOT"],
        "age_0_19": m("BBM", 1, 4) + m("BBW", 1, 4),
        "age_20_64": m("BBM", 5, 13) + m("BBW", 5, 13),
        "age_65p": m("BBM", 14, 19) + m("BBW", 14, 19),
        "swiss": d["BB11"],
        "foreign": d["BB12"],
        "foreign_eu_efta": d["BB13"],
        "foreign_other_europe": d["BB14"],
        "foreign_non_europe": d["BB15"],
        "born_abroad": d["BB26"],
        "moved_in_last_year_from_abroad": d["BB54"],
        "households": d["HPTOT"],
        "hh_1p": d["HP01"],
        "hh_2p": d["HP02"],
        "hh_3p": d["HP03"],
        "hh_4p": d["HP04"],
        "hh_5p": d["HP05"],
        "hh_6p_plus": d["HP06"],
    })
    for c in out.columns[4:]:
        out[c] = out[c].astype("int32")
    out.to_parquet(OUT / "statpop_ha.parquet", index=False)

    cols = {
        "E": "LV95 easting (m) of the hectare's SOUTH-WEST (lower-left) corner; centre = E+50",
        "N": "LV95 northing (m) of the hectare's SOUTH-WEST (lower-left) corner; centre = N+50",
        "reli": "BFS hectare id (RELI)",
        "noloc": "1 = non-geocoded persons placed at the municipality centre coordinate (BFS NOLOC flag)",
        "pop": "permanent resident population total (BBTOT)",
        "men": "male residents (BBMTOT)",
        "women": "female residents (BBWTOT)",
        "age_0_19": "residents aged 0-19 (sum of BBM01-04 + BBW01-04)",
        "age_20_64": "residents aged 20-64 (sum of BBM05-13 + BBW05-13)",
        "age_65p": "residents aged 65+ (sum of BBM14-19 + BBW14-19)",
        "swiss": "Swiss citizens (BB11)",
        "foreign": "foreign nationals total (BB12)",
        "foreign_eu_efta": "EU/EFTA nationals (BB13)",
        "foreign_other_europe": "other European nationals (BB14)",
        "foreign_non_europe": "non-European nationals (BB15)",
        "born_abroad": "born abroad (BB26)",
        "moved_in_last_year_from_abroad": "lived abroad one year earlier (BB54)",
        "households": "private households total (HPTOT)",
        "hh_1p": "households with 1 person (HP01)", "hh_2p": "with 2 persons (HP02)",
        "hh_3p": "with 3 persons (HP03)", "hh_4p": "with 4 persons (HP04)",
        "hh_5p": "with 5 persons (HP05)", "hh_6p_plus": "with 6+ persons (HP06)",
    }
    meta = {
        "id": "statpop_ha",
        "title": f"STATPOP population and households per hectare {year}",
        "publisher": "Federal Statistical Office (BFS/OFS), GEOSTAT; distributed via data.geo.admin.ch",
        "url": url,
        "page": "https://data.geo.admin.ch/browser/index.html#/collections/ch.bfs.statistik-bevoelkerung_haushalte",
        "variable_list": VARLIST,
        "license": "OGD / open use, must cite source (BFS)",
        "year": year,
        "reference_date": f"{year}-12-31",
        "retrieved": dt.date.today().isoformat(),
        "unit_of_analysis": "hectare",
        "crs": "EPSG:2056",
        "notes": ("Only inhabited hectares are listed. BFS data protection: every cell value 1-2 is published as 3, "
                  "so small counts are inflated and sub-totals (age groups summed from 5-year classes) can exceed "
                  "pop in sparse hectares. Totals per hectare are as published."),
        "rows": int(len(out)),
        "columns": cols,
    }
    (OUT / "statpop_ha.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"statpop_ha {year}: {len(out)} hectares, pop sum {out['pop'].sum():,}")


if __name__ == "__main__":
    main()
