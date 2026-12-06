"""BFS STATENT jobs and workplaces per hectare (latest year) -> data/processed/statent_ha.parquet

Source: swisstopo STAC collection ch.bfs.betriebszaehlungen (BFS GEOSTAT).
"""
import datetime as dt
import json
import pathlib

import pandas as pd
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/statent"
OUT = ROOT / "data/processed"
COLL = "https://data.geo.admin.ch/api/stac/v0.9/collections/ch.bfs.betriebszaehlungen/items?limit=100"
VARLIST = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36792967/master"

# NOGA 2008 sections -> 2-digit divisions
SECTIONS = {
    "A": ("agriculture_forestry_fishing", range(1, 4)),
    "B": ("mining_quarrying", range(5, 10)),
    "C": ("manufacturing", range(10, 34)),
    "D": ("energy_supply", range(35, 36)),
    "E": ("water_waste", range(36, 40)),
    "F": ("construction", range(41, 44)),
    "G": ("trade_motor_repair", range(45, 48)),
    "H": ("transport_storage", range(49, 54)),
    "I": ("accommodation_food", range(55, 57)),
    "J": ("information_communication", range(58, 64)),
    "K": ("finance_insurance", range(64, 67)),
    "L": ("real_estate", range(68, 69)),
    "M": ("professional_scientific_technical", range(69, 76)),
    "N": ("administrative_support", range(77, 83)),
    "O": ("public_admin_defence", range(84, 85)),
    "P": ("education", range(85, 86)),
    "Q": ("health_social", range(86, 89)),
    "R": ("arts_entertainment", range(90, 94)),
    "S": ("other_services", range(94, 97)),
}
# selected NOGA divisions kept individually (game-relevant)
DIVISIONS = {21: "pharma", 26: "electronics_watches", 55: "accommodation", 56: "gastronomy",
             64: "financial_services", 72: "research_development", 86: "health"}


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
    vl = RAW / "doc" / "statent_variablenliste.xlsx"
    if not vl.exists():
        vl.parent.mkdir(exist_ok=True)
        vl.write_bytes(requests.get(VARLIST, timeout=120).content)

    d = pd.read_parquet(raw).drop(columns=["geometry"], errors="ignore")
    out = pd.DataFrame({
        "E": d["E_KOORD"].astype("int32"),
        "N": d["N_KOORD"].astype("int32"),
        "reli": d["RELI"].astype("int64"),
        "noloc": d["NOLOC"].astype("int8"),
        "establishments": d["B08T"], "estab_s1": d["B08S1"], "estab_s2": d["B08S2"], "estab_s3": d["B08S3"],
        "jobs": d["B08EMPT"], "jobs_s1": d["B08EMPTS1"], "jobs_s2": d["B08EMPTS2"], "jobs_s3": d["B08EMPTS3"],
        "jobs_women": d["B08EMPFS1"] + d["B08EMPFS2"] + d["B08EMPFS3"],
        "fte": d["B08VZAT"], "fte_s1": d["B08VZATS1"], "fte_s2": d["B08VZATS2"], "fte_s3": d["B08VZATS3"],
        "jobs_public": d["B08EMPOFT"], "jobs_private": d["B08EMPPRT"],
    })
    cols = {
        "E": "LV95 easting (m) of the hectare's SOUTH-WEST (lower-left) corner; centre = E+50",
        "N": "LV95 northing (m) of the hectare's SOUTH-WEST (lower-left) corner; centre = N+50",
        "reli": "BFS hectare id (RELI)",
        "noloc": "1 = non-geocoded units placed at the municipality centre coordinate (BFS NOLOC flag)",
        "establishments": "workplaces/establishments total (B08T)",
        "estab_s1": "establishments sector 1 (B08S1)", "estab_s2": "sector 2 (B08S2)", "estab_s3": "sector 3 (B08S3)",
        "jobs": "employed persons total (B08EMPT)",
        "jobs_s1": "employed sector 1 primary (B08EMPTS1)", "jobs_s2": "sector 2 industry (B08EMPTS2)",
        "jobs_s3": "sector 3 services (B08EMPTS3)",
        "jobs_women": "employed women (B08EMPFS1+S2+S3)",
        "fte": "full-time equivalents total (B08VZAT)",
        "fte_s1": "FTE sector 1", "fte_s2": "FTE sector 2", "fte_s3": "FTE sector 3",
        "jobs_public": "employed in public sector (B08EMPOFT)", "jobs_private": "employed in private sector (B08EMPPRT)",
    }
    for sec, (name, divs) in SECTIONS.items():
        divs = [x for x in divs if f"B08{x:02d}EMP" in d.columns]
        out[f"jobs_{sec}_{name}"] = d[[f"B08{x:02d}EMP" for x in divs]].sum(axis=1)
        out[f"estab_{sec}_{name}"] = d[[f"B08{x:02d}AS" for x in divs]].sum(axis=1)
        cols[f"jobs_{sec}_{name}"] = f"employed, NOGA section {sec} (sum of divisions {divs[0]:02d}-{divs[-1]:02d}, B08xxEMP)"
        cols[f"estab_{sec}_{name}"] = f"establishments, NOGA section {sec} (sum of B08xxAS)"
    for div, name in DIVISIONS.items():
        out[f"jobs_n{div:02d}_{name}"] = d[f"B08{div:02d}EMP"]
        cols[f"jobs_n{div:02d}_{name}"] = f"employed, NOGA division {div:02d} (B08{div:02d}EMP)"
    for c in out.columns[4:]:
        if not c.startswith("fte"):
            out[c] = out[c].astype("int32")
        else:
            out[c] = out[c].astype("float32")
    out.to_parquet(OUT / "statent_ha.parquet", index=False)

    meta = {
        "id": "statent_ha",
        "title": f"STATENT establishments and employment per hectare {year}",
        "publisher": "Federal Statistical Office (BFS/OFS), GEOSTAT; distributed via data.geo.admin.ch",
        "url": url,
        "page": "https://data.geo.admin.ch/browser/index.html#/collections/ch.bfs.betriebszaehlungen",
        "variable_list": VARLIST,
        "license": "OGD / open use, must cite source (BFS)",
        "year": year,
        "retrieved": dt.date.today().isoformat(),
        "unit_of_analysis": "hectare",
        "crs": "EPSG:2056",
        "notes": ("Only hectares with at least one establishment are listed. BFS data protection: every cell value 1-2 is "
                  "published as 3, so small counts are inflated; NOGA section columns are sums of published (rounded) "
                  "division cells and can exceed the published totals. Sector 1 covers only part of agriculture "
                  "(STATENT farm coverage per BFS rules)."),
        "rows": int(len(out)),
        "columns": cols,
    }
    (OUT / "statent_ha.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"statent_ha {year}: {len(out)} hectares, jobs sum {out['jobs'].sum():,}, fte {out['fte'].sum():,.0f}")


if __name__ == "__main__":
    main()
