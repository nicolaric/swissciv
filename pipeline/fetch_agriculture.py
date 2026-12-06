"""BFS farm structure survey (Landwirtschaftliche Strukturerhebung) per municipality, latest year.

Source: BFS PxWeb px-x-0702000000_104 "Beschäftigte, Landwirtschaftliche Betriebe, Landwirtschaftliche
Nutzfläche (LN) und Nutztiere auf Klassifizierungsebene 1 nach ... Kanton / Bezirk / Gemeinde, Betriebssystem, Jahr".

Output: data/processed/agriculture_municipality.csv (+ .meta.json)
"""
import datetime as dt
import itertools
import json
import re
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "bfs_agriculture"
OUT = ROOT / "data" / "processed"
TABLE = "px-x-0702000000_104"
PX = f"https://www.pxweb.bfs.admin.ch/api/v1/de/{TABLE}/{TABLE}.px"
TODAY = dt.date.today().isoformat()
UNITS = {  # Beobachtungseinheit code -> column
    "0": "farms", "1": "employees", "2": "employees_fulltime", "3": "employees_parttime_50_75",
    "4": "employees_parttime_lt50", "5": "employees_men", "6": "employees_women",
    "9": "employees_family", "10": "agri_area_ha", "11": "arable_area_ha", "12": "grassland_ha",
    "13": "permanent_crops_ha", "14": "other_agri_area_ha", "15": "cattle", "16": "horses", "17": "sheep",
    "18": "goats", "19": "pigs", "20": "poultry", "21": "other_animals", "22": "farms_with_cattle",
    "24": "farms_with_sheep", "25": "farms_with_goats", "26": "farms_with_pigs", "27": "farms_with_poultry",
}


def px(method, body=None):
    for i in range(8):
        r = requests.request(method, PX, json=body, timeout=600)
        if r.status_code == 429:
            time.sleep(10 * (i + 1))
            continue
        r.raise_for_status()
        return r
    raise RuntimeError("PxWeb: too many 429")


def jsonstat_df(js):
    cats = []
    for d in js["id"]:
        idx = js["dimension"][d]["category"]["index"]
        cats.append(sorted(idx, key=idx.get) if isinstance(idx, dict) else idx)
    df = pd.DataFrame(list(itertools.product(*cats)), columns=js["id"])
    df["value"] = js["value"]
    return df


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    mp = RAW / f"{TABLE}_meta.json"
    if not mp.exists():
        mp.write_text(px("GET").text)
    m = json.loads(mp.read_text())
    var = {v["code"]: v for v in m["variables"]}
    geo_code = [c for c in var if c.startswith("Kanton")][0]
    years = dict(zip(var["Jahr"]["valueTexts"], var["Jahr"]["values"]))
    year = max(years, key=int)
    geo = var[geo_code]
    # municipalities are the entries prefixed with "......NNNN name"
    muni = {}
    for code, text in zip(geo["values"], geo["valueTexts"]):
        mm = re.match(r"^\.{6}(\d{4}) (.+)$", text)
        if mm:
            muni[code] = (int(mm.group(1)), mm.group(2))
    # PxWeb refuses large answers (403): one request per farming system, organic only farms + area
    parts = []
    for system, units in (("0", list(UNITS)), ("1", ["0", "10"])):
        dp = RAW / f"agri_gemeinde_{year}_system{system}.json"
        if not dp.exists():
            body = {"query": [
                {"code": "Beobachtungseinheit", "selection": {"filter": "item", "values": units}},
                {"code": geo_code, "selection": {"filter": "item", "values": list(muni)}},
                {"code": "Betriebssystem", "selection": {"filter": "item", "values": [system]}},
                {"code": "Jahr", "selection": {"filter": "item", "values": [years[year]]}},
            ], "response": {"format": "json-stat2"}}
            dp.write_text(px("POST", body).text)
            time.sleep(2)
        parts.append(jsonstat_df(json.loads(dp.read_text())))
    d = pd.concat(parts)
    tot = d[d.Betriebssystem == "0"].pivot(index=geo_code, columns="Beobachtungseinheit", values="value")
    tot = tot.rename(columns=UNITS)[list(UNITS.values())]
    org = d[d.Betriebssystem == "1"].pivot(index=geo_code, columns="Beobachtungseinheit", values="value")
    tot["organic_farms"] = org["0"]
    tot["organic_agri_area_ha"] = org["10"]
    tot = tot.reset_index()
    tot.insert(0, "bfs_nr", tot[geo_code].map(lambda c: muni[c][0]))
    tot.insert(1, "name", tot[geo_code].map(lambda c: muni[c][1]))
    tot.insert(2, "year", int(year))
    tot = tot.drop(columns=geo_code).sort_values("bfs_nr")
    tot.to_csv(OUT / "agriculture_municipality.csv", index=False)
    (OUT / "agriculture_municipality.meta.json").write_text(json.dumps({
        "id": "agriculture_municipality", "title": f"Farm structure survey per municipality {year}",
        "publisher": "Federal Statistical Office (BFS/OFS), Landwirtschaftliche Strukturerhebung",
        "url": PX, "license": "OGD / open use, must cite source (BFS)", "year": int(year), "retrieved": TODAY,
        "unit_of_analysis": "municipality",
        "municipality_state": f"municipality list of the PxWeb table ({len(tot)} municipalities)",
        "notes": "Farms recorded at the municipality of the farm headquarters (land may lie elsewhere). "
                 "Dairy cows are not broken out at municipality level in this table (only total cattle); "
                 "BFS gives cows only at canton level (px-x-0702000000_102). Organic = Betriebssystem 'Biologische Betriebe'.",
        "columns": {"bfs_nr": "BFS municipality number", "name": "municipality name", "year": "survey year",
                    **{v: v.replace("_", " ") for v in UNITS.values()},
                    "agri_area_ha": "utilised agricultural area (LN), ha",
                    "organic_farms": "organic farms", "organic_agri_area_ha": "LN of organic farms, ha"},
    }, indent=2, ensure_ascii=False))
    print(f"Agriculture {year}: {len(tot)} municipalities, {int(tot.farms.sum()):,} farms, "
          f"{tot.agri_area_ha.sum():,.0f} ha, {int(tot.cattle.sum()):,} cattle, {int(tot.organic_farms.sum()):,} organic")


if __name__ == "__main__":
    main()
