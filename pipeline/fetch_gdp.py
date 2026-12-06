"""BFS cantonal GDP (2011-latest) and gross value added by canton and activity group.

Sources (BFS, Volkswirtschaftliche Gesamtrechnung, kantonales BIP, release 26.10.2026):
  - BIP nach Grossregion und Kanton:           dam-api asset 36251918
  - Kantonales BIP pro Einwohner:              dam-api asset 36251933
  - Bruttowertschöpfung nach Kanton und Aktivitäten: dam-api asset 36251942

Outputs: data/processed/gdp_canton.csv, data/processed/gva_canton_branch.csv (+ .meta.json)
"""
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "bfs_gdp"
OUT = ROOT / "data" / "processed"
DAM = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/{}/master"
ASSETS = {"bip_kanton.xlsx": 36251918, "bip_pro_einwohner.xlsx": 36251933, "bws_kanton_aktivitaet.xlsx": 36251942}
TODAY = dt.date.today().isoformat()
NAME2AB = {
    "Zürich": "ZH", "Bern": "BE", "Luzern": "LU", "Uri": "UR", "Schwyz": "SZ", "Obwalden": "OW",
    "Nidwalden": "NW", "Glarus": "GL", "Zug": "ZG", "Freiburg": "FR", "Solothurn": "SO", "Basel-Stadt": "BS",
    "Basel-Landschaft": "BL", "Schaffhausen": "SH", "Appenzell A. Rh.": "AR", "Appenzell I. Rh.": "AI",
    "St. Gallen": "SG", "Graubünden": "GR", "Aargau": "AG", "Thurgau": "TG", "Tessin": "TI", "Waadt": "VD",
    "Wallis": "VS", "Neuenburg": "NE", "Genf": "GE", "Jura": "JU", "Schweiz": "CH",
}
BRANCH_EN = {
    "A": "Agriculture, forestry and fishing",
    "BCF": "Mining, manufacturing, construction",
    "DEPQ": "Energy, water, waste, education, health",
    "GHIJ": "Trade, transport, ICT, accommodation and food",
    "K": "Financial and insurance services",
    "LMNRS": "Real estate, professional, administrative and other services",
    "O": "Public administration",
    "T": "Households as producers",
}


def get(name):
    path = RAW / name
    if not path.exists():
        r = requests.get(DAM.format(ASSETS[name]), timeout=300)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def first_block(df):
    """Rows of the first data block (current prices) with canton names in col 0, years in row 2."""
    years = [str(y) for y in df.iloc[2, 1:]]
    rows = []
    for i in range(4, len(df)):
        name = df.iloc[i, 0]
        if pd.isna(name):
            break
        for j, y in enumerate(years, start=1):
            rows.append((NAME2AB[str(name).strip()], int(y[:4]), y.endswith("p"), df.iloc[i, j]))
    return pd.DataFrame(rows, columns=["canton", "year", "provisional", "value"])


def write_meta(name, meta):
    (OUT / f"{name}.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for n in ASSETS:
        get(n)

    gdp = first_block(pd.read_excel(RAW / "bip_kanton.xlsx", sheet_name="BIP pro Kanton", header=None))
    pc = first_block(pd.read_excel(RAW / "bip_pro_einwohner.xlsx", sheet_name=0, header=None))
    df = gdp.rename(columns={"value": "gdp_mchf"}).merge(
        pc.rename(columns={"value": "gdp_per_capita_chf"})[["canton", "year", "gdp_per_capita_chf"]],
        on=["canton", "year"], how="left")
    df["gdp_mchf"] = pd.to_numeric(df.gdp_mchf).round(1)
    df["gdp_per_capita_chf"] = pd.to_numeric(df.gdp_per_capita_chf).round(0)

    # gross value added by activity group (current prices, first block of each canton sheet)
    xl = pd.read_excel(RAW / "bws_kanton_aktivitaet.xlsx", sheet_name=None, header=None)
    rows = []
    for ab, s in xl.items():
        years = [str(y) for y in s.iloc[3, 2:]]
        for i in range(5, len(s)):
            code = s.iloc[i, 0]
            if pd.isna(code):
                break
            for j, y in enumerate(years, start=2):
                rows.append((ab, int(y[:4]), y.endswith("p"), str(code), s.iloc[i, j]))
    gva = pd.DataFrame(rows, columns=["canton", "year", "provisional", "branch", "gva_mchf"])
    gva["gva_mchf"] = pd.to_numeric(gva.gva_mchf, errors="coerce").round(1)
    gva["branch_label_en"] = gva.branch.map(BRANCH_EN).fillna("Total")
    lab_de = {}
    for s in xl.values():
        for i in range(5, 14):
            if pd.notna(s.iloc[i, 0]) and pd.notna(s.iloc[i, 1]):
                lab_de[str(s.iloc[i, 0])] = str(s.iloc[i, 1])
    gva["branch_label_de"] = gva.branch.map(lab_de).fillna("Total")

    # wide shares of the latest year added to gdp_canton for convenience
    latest = gva.year.max()
    lat = gva[(gva.year == latest) & (gva.branch != "Total")].pivot(index="canton", columns="branch", values="gva_mchf")
    lat = lat.div(lat.sum(axis=1), axis=0).round(4).add_prefix("gva_share_")
    lat["year"] = latest
    df = df.merge(lat.reset_index(), on=["canton", "year"], how="left")
    df.to_csv(OUT / "gdp_canton.csv", index=False)
    gva = gva[["canton", "year", "provisional", "branch", "branch_label_de", "branch_label_en", "gva_mchf"]]
    gva.to_csv(OUT / "gva_canton_branch.csv", index=False)

    common = {"publisher": "Federal Statistical Office (BFS/OFS), national accounts - cantonal GDP",
              "license": "OGD / open use, must cite source (BFS)", "retrieved": TODAY, "unit_of_analysis": "canton",
              "notes": "Release of 26.10.2026 (revised cantonal GDP). Years flagged 'p' by BFS are provisional; "
                       "all 2011-2024 values are flagged provisional in this release. canton 'CH' = Switzerland total."}
    write_meta("gdp_canton", {
        "id": "gdp_canton", "title": f"Cantonal GDP 2011-{df.year.max()} (current prices) and GDP per capita",
        "url": DAM.format(ASSETS["bip_kanton.xlsx"]) + " ; " + DAM.format(ASSETS["bip_pro_einwohner.xlsx"]) + " ; "
               + DAM.format(ASSETS["bws_kanton_aktivitaet.xlsx"]),
        "year": int(df.year.max()), **common,
        "columns": {"canton": "canton abbreviation (CH = Switzerland)", "year": "year",
                    "provisional": "BFS flag p (provisional)", "gdp_mchf": "GDP, million CHF, current prices",
                    "gdp_per_capita_chf": "GDP per inhabitant, CHF, current prices",
                    "gva_share_<branch>": f"share of gross value added by activity group (only in year {latest}); "
                                          "branch codes see gva_canton_branch.csv"},
    })
    write_meta("gva_canton_branch", {
        "id": "gva_canton_branch", "title": "Gross value added by canton and activity group (NOGA section groups)",
        "url": DAM.format(ASSETS["bws_kanton_aktivitaet.xlsx"]), "year": int(latest), **common,
        "columns": {"canton": "canton abbreviation", "year": "year", "provisional": "BFS flag p",
                    "branch": "NOGA section group (A, BCF, DEPQ, GHIJ, K, LMNRS, O, T, Total)",
                    "branch_label_de": "BFS label", "branch_label_en": "English short label (translation)",
                    "gva_mchf": "gross value added, million CHF, current prices"},
    })
    print(f"GDP: {len(df)} canton-years ({df.year.min()}-{df.year.max()}); GVA rows {len(gva)}")
    print(df[df.year == df.year.max()].nlargest(5, "gdp_per_capita_chf")[["canton", "gdp_mchf", "gdp_per_capita_chf"]].to_string())


if __name__ == "__main__":
    main()
