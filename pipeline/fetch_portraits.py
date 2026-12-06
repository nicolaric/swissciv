"""BFS Regionalporträts 2021: Gemeinden - Kennzahlen -> data/processed/gemeinden_portraits.csv

The 2021 edition (municipality state 2021-01-01) is the last one: BFS discontinued the
Regionalporträts afterwards (2012-2021 archive). Canton is added from the BFS commune register
snapshot for 2021-01-01 (agvchapp API), and a current bfs_nr is added via the mutations crosswalk
if pipeline/fetch_mutations.py has been run.
"""
import datetime as dt
import json
import pathlib

import pandas as pd
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/portraits"
OUT = ROOT / "data/processed"
URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/15864450/master"
PAGE = "https://www.bfs.admin.ch/asset/de/15864450"
STATE = "01-01-2021"

# (english column, expected German label, unit/explanation) in sheet order
COLS = [
    ("pop", "Einwohner", "permanent resident population"),
    ("pop_change_pct", "Veränderung in %", "population change in %"),
    ("pop_density_km2", "Bevölkerungs-dichte pro km²", "inhabitants per km2"),
    ("foreigners_pct", "Ausländer in %", "foreign nationals in % of population"),
    ("age_0_19_pct", "0-19 Jahre", "share aged 0-19 in %"),
    ("age_20_64_pct", "20-64 Jahre", "share aged 20-64 in %"),
    ("age_65p_pct", "65 Jahre und mehr", "share aged 65+ in %"),
    ("marriage_rate_permille", "Rohe Heiratssziffer", "crude marriage rate per 1000 inhabitants"),
    ("divorce_rate_permille", "Rohe Scheidungsziffer", "crude divorce rate per 1000"),
    ("birth_rate_permille", "Rohe Geburtenziffer", "crude birth rate per 1000"),
    ("death_rate_permille", "Rohe Sterbeziffer", "crude death rate per 1000"),
    ("households", "Anzahl Privathaushalte", "number of private households"),
    ("household_size", "Durchschnittliche Haushaltsgrösse in Personen", "average household size (persons)"),
    ("area_km2", "Gesamtfläche in km² 1)", "total area km2 (polygon area excl. lakes > 5 km2, boundaries 2016)"),
    ("settlement_area_pct", "Siedlungsfläche in %", "settlement and urban area in % (Arealstatistik)"),
    ("settlement_area_change_ha", "Veränderung in ha", "change in settlement area in ha"),
    ("agricultural_area_pct", "Landwirtschafts-fläche in %", "agricultural area in %"),
    ("agricultural_area_change_ha", "Veränderung in ha", "change in agricultural area in ha"),
    ("forest_pct", "Wald und Gehölze in %", "wooded area in %"),
    ("unproductive_area_pct", "Unproduktive Fläche in %", "unproductive area in %"),
    ("jobs", "Beschäftigte total", "employed persons total (STATENT)"),
    ("jobs_s1", "im 1. Sektor", "employed, primary sector"),
    ("jobs_s2", "im 2. Sektor", "employed, secondary sector"),
    ("jobs_s3", "im 3. Sektor", "employed, tertiary sector"),
    ("establishments", "Arbeitsstätten total", "establishments total"),
    ("establishments_s1", "im 1. Sektor", "establishments, primary sector"),
    ("establishments_s2", "im 2. Sektor", "establishments, secondary sector"),
    ("establishments_s3", "im 3. Sektor", "establishments, tertiary sector"),
    ("vacancy_rate_pct", "Leerwohnungs-ziffer", "vacant dwellings in % of dwelling stock"),
    ("new_dwellings_per_1000", "Neu gebaute Wohnungen pro 1000 Einwohner", "newly built dwellings per 1000 inhabitants"),
    ("social_assistance_rate_pct", "Sozialhilfequote", "social assistance rate in %"),
    ("vote_fdp_pct", "FDP 2)", "National Council election vote share FDP in %"),
    ("vote_cvp_pct", "CVP", "vote share CVP (now part of Die Mitte) in %"),
    ("vote_sp_pct", "SP", "vote share SP in %"),
    ("vote_svp_pct", "SVP", "vote share SVP in %"),
    ("vote_evp_csp_pct", "EVP/CSP", "vote share EVP/CSP in %"),
    ("vote_glp_pct", "GLP", "vote share GLP in %"),
    ("vote_bdp_pct", "BDP", "vote share BDP (now part of Die Mitte) in %"),
    ("vote_pda_sol_pct", "PdA/Sol.", "vote share PdA/solidaritéS in %"),
    ("vote_gps_pct", "GPS", "vote share Greens (GPS) in %"),
    ("vote_small_right_pct", "Kleine Rechtsparteien", "vote share small right-wing parties in %"),
]


def canton_lookup():
    p = RAW / f"agv_snapshot_{STATE}.csv"
    if not p.exists():
        r = requests.get("https://www.agvchapp.bfs.admin.ch/api/communes/snapshot", params={"date": STATE}, timeout=120)
        r.raise_for_status()
        p.write_bytes(r.content)
    s = pd.read_csv(p, dtype=str)
    up = s[s["Level"].isin(["1", "2"])].set_index("HistoricalCode")
    res = {}
    for _, r in s[s["Level"] == "3"].iterrows():
        h = r["Parent"]
        while up.loc[h, "Level"] != "1":
            h = up.loc[h, "Parent"]
        res[int(r["BfsCode"])] = up.loc[h, "ShortName"]
    return res


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    raw = RAW / "je-d-21.03.01.xlsx"
    if not raw.exists():
        raw.write_bytes(requests.get(URL, timeout=120).content)
    x = pd.read_excel(raw, header=None)
    labels = x.iloc[5, 2:2 + len(COLS)].tolist()
    years = x.iloc[6, 2:2 + len(COLS)].tolist()
    for (en, de, _), lab in zip(COLS, labels):
        assert str(lab).strip() == de, (en, de, lab)
    body = x.iloc[9:].copy()
    body = body[pd.to_numeric(body[0], errors="coerce").notna() & body[1].notna()]
    df = pd.DataFrame({"bfs_nr": body[0].astype(int), "name": body[1].astype(str)})
    for i, (en, _, _) in enumerate(COLS):
        # '*' = no candidature / no own polling station, 'X' = suppressed -> empty
        df[en] = pd.to_numeric(body[2 + i], errors="coerce").values
    cant = canton_lookup()
    df.insert(2, "canton", df["bfs_nr"].map(cant))
    cw = OUT / "municipality_mutations.csv"
    if cw.exists():
        m = pd.read_csv(cw).drop_duplicates("old_bfs_nr")
        df.insert(3, "bfs_nr_current", df["bfs_nr"].map(m.set_index("old_bfs_nr")["bfs_nr"]).astype("Int64"))
    df = df.round(4)
    df.to_csv(OUT / "gemeinden_portraits.csv", index=False)

    columns = {"bfs_nr": "BFS municipality number (state 2021-01-01)", "name": "municipality name",
               "canton": "canton abbreviation (BFS commune register, 2021-01-01)"}
    if "bfs_nr_current" in df:
        columns["bfs_nr_current"] = "successor municipality number today (from municipality_mutations.csv)"
    for (en, de, desc), yr in zip(COLS, years):
        columns[en] = f"{desc}; reference {yr}; original label '{de}'"
    meta = {
        "id": "gemeinden_portraits",
        "title": "Regionalporträts 2021: Gemeinden - Kennzahlen (all municipalities)",
        "publisher": "Federal Statistical Office (BFS/OFS)",
        "url": URL,
        "page": PAGE,
        "license": "OGD / open use, must cite source (BFS)",
        "year": 2021,
        "municipality_state": "2021-01-01",
        "retrieved": dt.date.today().isoformat(),
        "unit_of_analysis": "municipality",
        "rows": int(len(df)),
        "notes": ("Last edition: BFS discontinued the Regionalporträts after 2021 (archive 2012-2021). Indicator "
                  "reference years differ per column (see columns). '*' (no candidature / no own polling station) and "
                  "'X' (suppressed) in the source are empty here. Area use refers to Arealstatistik 2004/09. "
                  "Election shares are National Council 2019. Ticino Verzasca/Lavertezzo/Cugnasco-Gerra values "
                  "are affected by the Oct 2020 boundary change (source footnote 3)."),
        "columns": columns,
    }
    (OUT / "gemeinden_portraits.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"gemeinden_portraits: {len(df)} municipalities, {df['canton'].isna().sum()} without canton, "
          f"pop sum {df['pop'].sum():,.0f}")


if __name__ == "__main__":
    main()
