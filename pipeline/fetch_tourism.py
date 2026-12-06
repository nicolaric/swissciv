"""BFS HESTA (accommodation statistics, hotels): supply and demand per municipality and canton.

Source: BFS PxWeb
  px-x-1003020000_201  Hotellerie: Angebot und Nachfrage der geöffneten Betriebe nach Jahr, Monat, Gemeinde, Indikator
  px-x-1003020000_202  ... nach Kanton
  px-x-1003020000_101  Ankünfte und Logiernächte nach Gemeinde und Herkunftsland (for domestic / foreign split)
  px-x-1003020000_102  ... nach Kanton und Herkunftsland
Only municipalities that BFS publishes (larger tourist municipalities) are included.

Outputs: data/processed/tourism_municipality.csv, tourism_canton.csv (+ .meta.json)
"""
import datetime as dt
import json
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "bfs_hesta"
OUT = ROOT / "data" / "processed"
PX = "https://www.pxweb.bfs.admin.ch/api/v1/de/{t}/{t}.px"
TODAY = dt.date.today().isoformat()
CANTONS = ["ZH", "BE", "LU", "UR", "SZ", "OW", "NW", "GL", "ZG", "FR", "SO", "BS", "BL", "SH", "AR", "AI",
           "SG", "GR", "AG", "TG", "TI", "VD", "VS", "NE", "GE", "JU"]
IND = {"1": "establishments", "2": "rooms", "3": "beds", "4": "arrivals", "5": "overnight_stays",
       "6": "room_nights", "7": "room_occupancy_pct", "8": "bed_occupancy_pct"}


def px_request(method, table, body=None, tries=8):
    for i in range(tries):
        r = requests.request(method, PX.format(t=table), json=body, timeout=300)
        if r.status_code == 429:
            time.sleep(10 * (i + 1))
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"PxWeb {table}: too many 429")


def px_csv(table, query, name):
    """Run a PxWeb query (list of selections) and cache the CSV answer in RAW/name."""
    path = RAW / name
    if not path.exists():
        body = {"query": [{"code": c, "selection": {"filter": "item", "values": v}} for c, v in query],
                "response": {"format": "json-stat2"}}
        path.write_text(px_request("POST", table, body).text)
    return json.loads(path.read_text())


def jsonstat_df(js):
    dims = js["id"]
    import itertools
    cats = []
    for d in dims:
        idx = js["dimension"][d]["category"]["index"]
        order = sorted(idx, key=idx.get) if isinstance(idx, dict) else idx
        cats.append(order)
    rows = list(itertools.product(*cats))
    df = pd.DataFrame(rows, columns=dims)
    df["value"] = js["value"]
    return df


def meta(table):
    path = RAW / f"{table}_meta.json"
    if not path.exists():
        path.write_text(px_request("GET", table).text)
    return json.loads(path.read_text())


def latest_full_year(m):
    years = [v for v in m["variables"][0]["values"]]
    return years


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    m201 = meta("px-x-1003020000_201")
    years = m201["variables"][0]["values"]
    # latest full year: the most recent year with a December value. Current year (2026) is partial.
    year = str(max(int(y) for y in years if int(y) < dt.date.today().year))
    gm = m201["variables"][2]
    names = dict(zip(gm["values"], gm["valueTexts"]))

    js = px_csv("px-x-1003020000_201", [("Jahr", [year]), ("Monat", ["YYYY"]), ("Gemeinde", gm["values"]),
                                        ("Indikator", list(IND))], f"hesta_gemeinde_{year}.json")
    d = jsonstat_df(js)
    w = d.pivot(index="Gemeinde", columns="Indikator", values="value").rename(columns=IND).reset_index()
    js = px_csv("px-x-1003020000_101", [("Jahr", [year]), ("Monat", ["YYYY"]), ("Gemeinde", gm["values"]),
                                        ("Herkunftsland", ["0", "1"]), ("Indikator", ["1", "2"])],
                f"hesta_gemeinde_herkunft_{year}.json")
    h = jsonstat_df(js)
    h = h[h.Herkunftsland == "1"].pivot(index="Gemeinde", columns="Indikator", values="value")
    h.columns = ["arrivals_domestic", "overnight_stays_domestic"]
    w = w.merge(h.reset_index(), on="Gemeinde", how="left")
    w["overnight_stays_foreign"] = w.overnight_stays - w.overnight_stays_domestic
    w.insert(0, "bfs_nr", w.pop("Gemeinde").astype(int))
    w.insert(1, "name", w.bfs_nr.astype(str).map(names))
    w.insert(2, "year", int(year))
    w = w.sort_values("bfs_nr")
    w.to_csv(OUT / "tourism_municipality.csv", index=False)

    m202 = meta("px-x-1003020000_202")
    kt = m202["variables"][2]["values"]
    js = px_csv("px-x-1003020000_202", [("Jahr", [year]), ("Monat", ["YYYY"]), ("Kanton", kt),
                                        ("Indikator", list(IND))], f"hesta_kanton_{year}.json")
    k = jsonstat_df(js).pivot(index="Kanton", columns="Indikator", values="value").rename(columns=IND).reset_index()
    js = px_csv("px-x-1003020000_102", [("Jahr", [year]), ("Monat", ["YYYY"]), ("Kanton", kt),
                                        ("Herkunftsland", ["1"]), ("Indikator", ["1", "2"])],
                f"hesta_kanton_herkunft_{year}.json")
    hk = jsonstat_df(js).pivot(index="Kanton", columns="Indikator", values="value")
    hk.columns = ["arrivals_domestic", "overnight_stays_domestic"]
    k = k.merge(hk.reset_index(), on="Kanton", how="left")
    k["overnight_stays_foreign"] = k.overnight_stays - k.overnight_stays_domestic
    k.insert(0, "canton", k.pop("Kanton").map(lambda c: "CH" if c == "8100" else CANTONS[int(c) - 1]))
    k.insert(1, "year", int(year))
    k.to_csv(OUT / "tourism_canton.csv", index=False)

    cols = {"establishments": "open hotel/health establishments (annual average of open establishments)",
            "rooms": "rooms available", "beds": "beds available", "arrivals": "guest arrivals",
            "overnight_stays": "overnight stays (Logiernächte)", "room_nights": "room nights sold",
            "room_occupancy_pct": "net room occupancy %", "bed_occupancy_pct": "net bed occupancy %",
            "arrivals_domestic": "arrivals of guests from Switzerland",
            "overnight_stays_domestic": "overnight stays of guests from Switzerland",
            "overnight_stays_foreign": "overnight stays of foreign guests (total - domestic)"}
    common = {"publisher": "Federal Statistical Office (BFS/OFS), HESTA accommodation statistics",
              "license": "OGD / open use, must cite source (BFS)", "year": int(year), "retrieved": TODAY,
              "notes": "Hotels and health establishments (Hotellerie) only, no holiday flats/campsites. Annual total "
                       "(Monat=Jahrestotal); stock indicators (establishments, rooms, beds) as given by BFS for the year."}
    (OUT / "tourism_municipality.meta.json").write_text(json.dumps({
        "id": "tourism_municipality", "title": f"HESTA hotel supply and demand per municipality {year}",
        "url": PX.format(t="px-x-1003020000_201") + " ; " + PX.format(t="px-x-1003020000_101"),
        "unit_of_analysis": "municipality",
        "municipality_state": f"municipalities as listed in the PxWeb table ({len(w)} published tourist municipalities)",
        **common, "columns": {"bfs_nr": "BFS municipality number", "name": "municipality name", "year": "year", **cols},
    }, indent=2, ensure_ascii=False))
    (OUT / "tourism_canton.meta.json").write_text(json.dumps({
        "id": "tourism_canton", "title": f"HESTA hotel supply and demand per canton {year}",
        "url": PX.format(t="px-x-1003020000_202") + " ; " + PX.format(t="px-x-1003020000_102"),
        "unit_of_analysis": "canton", **common,
        "columns": {"canton": "canton abbreviation (CH = Switzerland)", "year": "year", **cols},
    }, indent=2, ensure_ascii=False))
    print(f"HESTA {year}: {len(w)} municipalities, {int(w.overnight_stays.sum()):,} stays; "
          f"CH total {int(k[k.canton=='CH'].overnight_stays.iloc[0]):,}")
    print(w.nlargest(5, "overnight_stays")[["name", "overnight_stays", "beds"]].to_string())


if __name__ == "__main__":
    main()
