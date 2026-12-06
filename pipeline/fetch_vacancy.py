"""BFS Leerwohnungszählung (empty dwellings count, 1 June) per municipality, latest year.

Source: BFS dataset DF_LWZ_1 on stats.swiss (SDMX API):
  https://disseminate.stats.swiss/rest/data/CH1.LWZ,DF_LWZ_1,1.1.0/...
  (BFS asset https://dam-api.bfs.admin.ch/hub/api/dam/assets/36836250)

Output: data/processed/vacancy_municipality.csv (+ .meta.json)
"""
import datetime as dt
import io
import json
import re
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "bfs_lwz"
OUT = ROOT / "data" / "processed"
BASE = "https://disseminate.stats.swiss/rest"
STRUCT = f"{BASE}/dataflow/CH1.LWZ/DF_LWZ_1/1.1.0?references=all"
YEAR = 2026
# all regions, all rooms = total, all dwelling types, all measures, annual
DATA = f"{BASE}/data/CH1.LWZ,DF_LWZ_1,1.1.0/._T...A?startPeriod={YEAR}&endPeriod={YEAR}"
TODAY = dt.date.today().isoformat()
TYP = {"_T": "vacant", "1": "vacant_single_family", "2": "vacant_multi_family", "3": "vacant_for_sale",
       "4": "vacant_for_rent", "5": "vacant_new_le2y", "6": "vacant_old_gt2y"}


def get(url, path, headers=None):
    if not path.exists():
        r = requests.get(url, headers=headers or {}, timeout=600)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    s = get(STRUCT, RAW / "lwz_structure.xml").read_text(encoding="utf-8")
    seg = s[s.find('id="CL_KT_BEZ_GDE_SNAP_2026__NUTS22021100"'):]
    seg = seg[:seg.find("</structure:Codelist>")]
    names = dict(re.findall(r'<structure:Code id="([^"]+)".*?<common:Name xml:lang="de">([^<]+)', seg, re.S))
    p = get(DATA, RAW / f"lwz_{YEAR}_all_types.csv", {"Accept": "application/vnd.sdmx.data+csv;version=1.0.0"})
    d = pd.read_csv(p, dtype=str)
    d = d[d.GR_KT_GDE.str.fullmatch(r"\d+") & (d.GR_KT_GDE != "8100")]
    d["OBS_VALUE"] = pd.to_numeric(d.OBS_VALUE, errors="coerce")
    cnt = d[d.MEASURE_DIMENSION == "OBS"].pivot(index="GR_KT_GDE", columns="LEERWOHN_TYP", values="OBS_VALUE")
    cnt = cnt.rename(columns=TYP)[list(TYP.values())]
    rate = d[(d.MEASURE_DIMENSION == "RATE") & (d.LEERWOHN_TYP == "_T")].set_index("GR_KT_GDE").OBS_VALUE
    cnt["vacancy_rate_pct"] = rate
    cnt = cnt.reset_index().rename(columns={"GR_KT_GDE": "bfs_nr"})
    cnt["bfs_nr"] = cnt.bfs_nr.astype(int)
    cnt.insert(1, "name", cnt.bfs_nr.astype(str).map(names))
    cnt.insert(2, "year", YEAR)
    cnt = cnt.sort_values("bfs_nr")
    cnt.to_csv(OUT / "vacancy_municipality.csv", index=False)
    (OUT / "vacancy_municipality.meta.json").write_text(json.dumps({
        "id": "vacancy_municipality", "title": f"Empty dwellings per municipality on 1 June {YEAR} (Leerwohnungszählung)",
        "publisher": "Federal Statistical Office (BFS/OFS)",
        "url": DATA + " ; dataset page https://dam-api.bfs.admin.ch/hub/api/dam/assets/36836250",
        "license": "OGD / open use, must cite source (BFS)", "year": YEAR, "retrieved": TODAY,
        "unit_of_analysis": "municipality",
        "municipality_state": "BFS municipality codelist CL_KT_BEZ_GDE_SNAP_2026 (state 2026)",
        "notes": "Reference date 1 June. vacancy_rate_pct = Leerwohnungsziffer (vacant dwellings in % of all "
                 "dwellings, from GWS of previous year), published by BFS; NaN where BFS gives no rate.",
        "columns": {"bfs_nr": "BFS municipality number", "name": "municipality name", "year": "year",
                    "vacant": "vacant dwellings, all types", "vacant_single_family": "in single-family houses",
                    "vacant_multi_family": "in multi-family houses", "vacant_for_sale": "for sale",
                    "vacant_for_rent": "for rent", "vacant_new_le2y": "new dwellings (<=2 years)",
                    "vacant_old_gt2y": "older dwellings (>2 years)", "vacancy_rate_pct": "vacancy rate %"},
    }, indent=2, ensure_ascii=False))
    print(f"LWZ {YEAR}: {len(cnt)} municipalities, {int(cnt.vacant.sum()):,} vacant dwellings, "
          f"rate missing for {int(cnt.vacancy_rate_pct.isna().sum())}")


if __name__ == "__main__":
    main()
