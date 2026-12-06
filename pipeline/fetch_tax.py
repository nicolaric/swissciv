"""ESTV direct federal tax statistics (natural persons) per municipality, latest tax year.

Source: ESTV "Statistiken: Natürliche Personen - Gemeinden - 1983 bis heute"
https://www.estv.admin.ch/de/statistiken-natuerliche-personen-gemeinden-1983-bis-heute
Files: statistik-dbst-np-gemeinden-<YEAR>-500.xlsx (Normalfälle, with and without tax due)
       statistik-dbst-np-gemeinden-<YEAR>-600.xlsx (übrige Sonderfälle)

Output: data/processed/taxable_income_municipality.csv (+ .meta.json)
"""
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "estv_dbst"
OUT = ROOT / "data" / "processed"
YEAR = 2023
PAGE = "https://www.estv.admin.ch/de/statistiken-natuerliche-personen-gemeinden-1983-bis-heute"
URLS = {
    "500": "https://www.estv.admin.ch/dam/de/sd-web/krlJTZvG3JLA/statistik-dbst-np-gemeinden-2023-500.xlsx",
    "600": "https://www.estv.admin.ch/dam/de/sd-web/RSqufeLpp-sK/statistik-dbst-np-gemeinden-2023-600.xlsx",
}
CLASSES = ["0", "1-30k", "30-40k", "40-50k", "50-75k", "75-100k", "100-200k", "200-500k", "500k-1m", "1m+"]
CANTONS = ["ZH", "BE", "LU", "UR", "SZ", "OW", "NW", "GL", "ZG", "FR", "SO", "BS", "BL", "SH", "AR", "AI",
           "SG", "GR", "AG", "TG", "TI", "VD", "VS", "NE", "GE", "JU"]
TODAY = dt.date.today().isoformat()


def get(url, path):
    if not path.exists():
        r = requests.get(url, timeout=300)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def parse_sheet(df):
    """Rows: municipalities; columns 4..13 = income classes, 14 = total. '-' = suppressed."""
    body = df.iloc[3:].copy()
    body[0] = pd.to_numeric(body[0], errors="coerce").ffill()
    body = body[body[3].astype(str).str.strip() != "Total / Totale"]
    body = body[pd.to_numeric(body[2], errors="coerce").notna()]
    out = pd.DataFrame({
        "canton_id": body[0].astype(int).values,
        "bfs_nr": pd.to_numeric(body[2]).astype(int).values,
        "name": body[3].astype(str).str.strip().values,
    })
    vals = body.iloc[:, 4:15].apply(pd.to_numeric, errors="coerce")
    vals.columns = CLASSES + ["total"]
    return pd.concat([out, vals.reset_index(drop=True)], axis=1)


def median_class(counts):
    c = counts[CLASSES].fillna(0).to_numpy()
    tot = c.sum()
    if tot == 0:
        return None
    cum = c.cumsum()
    return CLASSES[int((cum >= tot / 2).argmax())]


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    files = {k: get(u, RAW / Path(u).name) for k, u in URLS.items()}

    x5 = pd.read_excel(files["500"], sheet_name=None, header=None)
    x6 = pd.read_excel(files["600"], sheet_name=None, header=None)
    # sheet x11: taxpayers by net-income class; x22: net income; x23: taxable income; x24: tax yield
    n_cnt = parse_sheet(x5["511"])
    n_net = parse_sheet(x5["522"])
    n_tax = parse_sheet(x5["523"])
    n_yld = parse_sheet(x5["524"])
    s_cnt = parse_sheet(x6["611"])
    s_net = parse_sheet(x6["622"])
    s_tax = parse_sheet(x6["623"])
    s_yld = parse_sheet(x6["624"])

    df = n_cnt[["bfs_nr", "name", "canton_id"]].copy()
    df["canton"] = df.canton_id.map(lambda i: CANTONS[i - 1])
    df["year"] = YEAR
    key = "bfs_nr"

    def col(src, name):
        return df[key].map(src.set_index(key)["total"]).rename(name)

    df["taxpayers"] = col(n_cnt, "taxpayers")
    df["net_income_chf"] = col(n_net, "net_income_chf")
    df["taxable_income_chf"] = col(n_tax, "taxable_income_chf")
    df["tax_yield_chf"] = col(n_yld, "tax_yield_chf")
    df["net_income_per_taxpayer"] = (df.net_income_chf / df.taxpayers).round(0)
    df["taxable_income_per_taxpayer"] = (df.taxable_income_chf / df.taxpayers).round(0)
    df["tax_yield_per_taxpayer"] = (df.tax_yield_chf / df.taxpayers).round(1)
    cls = n_cnt.set_index(key)[CLASSES]
    df["median_net_income_class"] = df[key].map(cls.apply(median_class, axis=1))
    for c in CLASSES:
        df[f"n_netinc_{c}"] = df[key].map(cls[c])
    df["special_taxpayers"] = col(s_cnt, "special_taxpayers")
    df["special_net_income_chf"] = col(s_net, "x")
    df["special_taxable_income_chf"] = col(s_tax, "x")
    df["special_tax_yield_chf"] = col(s_yld, "x")
    df["all_taxpayers"] = df.taxpayers + df.special_taxpayers.fillna(0)
    df["all_tax_yield_chf"] = df.tax_yield_chf + df.special_tax_yield_chf.fillna(0)
    df = df.drop(columns="canton_id")
    df.to_csv(OUT / "taxable_income_municipality.csv", index=False)

    meta = {
        "id": "taxable_income_municipality",
        "title": f"Direct federal tax, natural persons, per municipality, tax year {YEAR}",
        "publisher": "Federal Tax Administration (ESTV/AFC)",
        "url": PAGE + " ; " + " ; ".join(URLS.values()),
        "license": "Open use, must cite source (ESTV)",
        "year": YEAR, "retrieved": TODAY, "unit_of_analysis": "municipality",
        "municipality_state": f"municipalities as published by ESTV for tax year {YEAR} ({len(df)} municipalities)",
        "notes": "Normalfälle (normal cases: full-year taxpayers, the ESTV basis for per-taxpayer comparisons) "
                 "include taxpayers with and without tax due. Sonderfälle (partial-year, special cases) are reported "
                 "separately in special_* columns. ESTV suppresses cells ('-') for data protection -> NaN. "
                 "A taxpayer is a tax unit (married couples count once). No exact mean/median published: mean is "
                 "total/taxpayers; median_net_income_class is the net-income class containing the median, derived "
                 "from the published class counts.",
        "columns": {
            "bfs_nr": "BFS municipality number", "name": "municipality name", "canton": "canton abbreviation",
            "year": "tax year", "taxpayers": "number of taxpayers (normal cases)",
            "net_income_chf": "total net income (reines Einkommen), CHF",
            "taxable_income_chf": "total taxable income (steuerbares Einkommen), CHF",
            "tax_yield_chf": "direct federal tax yield (Steuerertrag), CHF",
            "net_income_per_taxpayer": "mean net income per taxpayer, CHF",
            "taxable_income_per_taxpayer": "mean taxable income per taxpayer, CHF",
            "tax_yield_per_taxpayer": "mean federal tax per taxpayer, CHF",
            "median_net_income_class": "net income class (CHF) containing the median taxpayer",
            "n_netinc_<class>": "taxpayers per net income class (CHF)",
            "special_*": "same measures for special cases (Sonderfälle)",
            "all_taxpayers": "normal + special taxpayers", "all_tax_yield_chf": "normal + special tax yield, CHF",
        },
    }
    (OUT / "taxable_income_municipality.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"ESTV DBST {YEAR}: {len(df)} municipalities, {int(df.taxpayers.sum()):,} taxpayers (normal), "
          f"tax yield {df.all_tax_yield_chf.sum()/1e6:,.0f} MCHF (all cases)")
    print(df.nlargest(5, "taxable_income_per_taxpayer")[["bfs_nr", "name", "taxable_income_per_taxpayer"]].to_string())


if __name__ == "__main__":
    main()
