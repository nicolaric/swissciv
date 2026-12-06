"""SECO registered unemployment rate by canton (monthly series distributed by BFS) -> annual average.

Source: BFS asset 36650432 "Arbeitslosenquote nach Kanton. Monatswerte" (data: SECO, AMSTAT)
https://dam-api.bfs.admin.ch/hub/api/dam/assets/36650432/master

Output: data/processed/unemployment.csv (+ .meta.json)
"""
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "seco_alq"
OUT = ROOT / "data" / "processed"
URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36650432/master"
TODAY = dt.date.today().isoformat()
CANTONS = ["ZH", "BE", "LU", "UR", "SZ", "OW", "NW", "GL", "ZG", "FR", "SO", "BS", "BL", "SH", "AR", "AI",
           "SG", "GR", "AG", "TG", "TI", "VD", "VS", "NE", "GE", "JU"]


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    p = RAW / "alq_kanton_monat.csv"
    if not p.exists():
        r = requests.get(URL, timeout=300)
        r.raise_for_status()
        p.write_bytes(r.content)
    d = pd.read_csv(p, encoding="utf-8-sig", dtype=str)
    d["VALUE"] = pd.to_numeric(d.VALUE, errors="coerce")
    d["year"] = d.PERIOD.str[:4].astype(int)
    d = d[d.CANTON != "Total"].copy()
    d["canton"] = d.CANTON.astype(int).map(lambda i: CANTONS[i - 1])
    tot = pd.read_csv(p, encoding="utf-8-sig", dtype=str)
    tot = tot[(tot.REGION == "Total") & (tot.CANTON == "Total")].copy()
    tot["VALUE"] = pd.to_numeric(tot.VALUE)
    tot["year"] = tot.PERIOD.str[:4].astype(int)
    tot["canton"] = "CH"
    d = pd.concat([d, tot])
    months = d.groupby("year").PERIOD.nunique()
    full_years = months[months == 12].index
    year = int(max(full_years))
    a = d[d.year == year].groupby("canton").VALUE.agg(["mean", "count"]).reset_index()
    a = a.rename(columns={"mean": "unemployment_rate_pct", "count": "n_months"})
    a["unemployment_rate_pct"] = a.unemployment_rate_pct.round(2)
    last = d.PERIOD.max()
    lm = d[d.PERIOD == last].set_index("canton").VALUE.round(2)
    a["year"] = year
    a["latest_month"] = last
    a["unemployment_rate_latest_month_pct"] = a.canton.map(lm)
    prev = d[d.year == year - 1].groupby("canton").VALUE.mean().round(2)
    a["unemployment_rate_prev_year_pct"] = a.canton.map(prev)
    a = a[["canton", "year", "unemployment_rate_pct", "n_months", "unemployment_rate_prev_year_pct",
           "latest_month", "unemployment_rate_latest_month_pct"]]
    order = {c: i for i, c in enumerate(CANTONS + ["CH"])}
    a = a.sort_values("canton", key=lambda s: s.map(order))
    a.to_csv(OUT / "unemployment.csv", index=False)
    (OUT / "unemployment.meta.json").write_text(json.dumps({
        "id": "unemployment", "title": f"Registered unemployment rate by canton, annual average {year}",
        "publisher": "State Secretariat for Economic Affairs (SECO), AMSTAT; distributed by BFS",
        "url": URL + " ; https://www.seco.admin.ch/de/arbeitsmarktstatistik-berichte-rechtsgrundlagen",
        "license": "Open use, must cite source (SECO/BFS)", "year": year, "retrieved": TODAY,
        "unit_of_analysis": "canton",
        "notes": "Annual average = mean of the 12 monthly SECO rates (registered unemployed / labour force; "
                 "the denominator is fixed within a year so this equals the SECO annual average up to rounding). "
                 "Municipality-level rates are not published as open data (only via the AMSTAT portal); not included.",
        "columns": {"canton": "canton abbreviation (CH = Switzerland)", "year": "year",
                    "unemployment_rate_pct": "registered unemployment rate, annual average, %",
                    "n_months": "months averaged", "unemployment_rate_prev_year_pct": "same for previous year",
                    "latest_month": "latest month available",
                    "unemployment_rate_latest_month_pct": "rate in the latest month, %"},
    }, indent=2, ensure_ascii=False))
    print(f"Unemployment {year}: {len(a)} rows; CH {a[a.canton=='CH'].unemployment_rate_pct.iloc[0]}%, latest {last}")
    print(a.nlargest(3, "unemployment_rate_pct")[["canton", "unemployment_rate_pct"]].to_string())


if __name__ == "__main__":
    main()
