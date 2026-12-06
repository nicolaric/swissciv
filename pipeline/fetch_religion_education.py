"""Religion (canton) and education (district + canton) from the BFS structural survey.

Outputs
- data/processed/religion_canton.csv     religious affiliation, population 15+, latest single year (canton table)
- data/processed/education_district.csv  highest completed education, population 25+, 2022-2024 pooled
- data/processed/education_canton.csv    same, district counts summed to cantons
No municipality-level tables exist for these topics (survey sample too small).
"""
import datetime as dt
import json
import pathlib

import pandas as pd
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed"
DAM = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/{}/master"
REL = (36347568, ROOT / "data/raw/religion/je-d-01.08.02.02.xlsx")
EDU = (36492410, ROOT / "data/raw/education/su-d-40.02.15.08.05-2024.xlsx")
LEVELS = "https://www.agvchapp.bfs.admin.ch/api/communes/levels"

CANTON_NAMES = {  # labels used in BFS table -> abbreviation
    "Zürich": "ZH", "Bern / Berne": "BE", "Luzern": "LU", "Uri": "UR", "Schwyz": "SZ", "Obwalden": "OW",
    "Nidwalden": "NW", "Glarus": "GL", "Zug": "ZG", "Fribourg / Freiburg": "FR", "Solothurn": "SO",
    "Basel-Stadt": "BS", "Basel-Landschaft": "BL", "Schaffhausen": "SH", "Appenzell A. Rh.": "AR",
    "Appenzell I. Rh.": "AI", "St. Gallen": "SG", "Graubünden / Grigioni / Grischun": "GR", "Aargau": "AG",
    "Thurgau": "TG", "Ticino": "TI", "Vaud": "VD", "Valais / Wallis": "VS", "Neuchâtel": "NE", "Genève": "GE",
    "Jura": "JU",
}


def fetch(spec):
    aid, p = spec
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(DAM.format(aid), timeout=300)
        r.raise_for_status()
        p.write_bytes(r.content)
    return p


def religion(today):
    p = fetch(REL)
    sheets = pd.ExcelFile(p).sheet_names
    year = max(int(s) for s in sheets if s.isdigit())
    x = pd.read_excel(p, sheet_name=str(year), header=None)
    names = ["reformed", "catholic", "other_christian", "jewish", "muslim", "other_religion", "none", "unknown"]
    expect = ["Evangelisch-reformiert", "Römisch-katholisch", "Andere christliche", "Jüdische", "Islamische",
              "Andere Religionsgemeinschaften", "Ohne Religionszugehörigkeit", "Religionszugehörigkeit unbekannt"]
    for i, e in enumerate(expect):
        assert str(x.iloc[2, 2 + 2 * i]).startswith(e), (e, x.iloc[2, 2 + 2 * i])
    lab = x[0].astype(str).str.strip()
    rows = x[lab.isin(CANTON_NAMES) | (lab == "Total")]
    out = pd.DataFrame({"canton": [CANTON_NAMES.get(l, "CH") for l in rows[0].astype(str).str.strip()],
                        "pop15": pd.to_numeric(rows[1], errors="coerce").round(0).values})
    for i, n in enumerate(names):
        out[n] = pd.to_numeric(rows[2 + 2 * i], errors="coerce").round(0).values
        out[f"{n}_pct"] = (100 * out[n] / out["pop15"]).round(2)
        out[f"{n}_ci_pct"] = pd.to_numeric(rows[3 + 2 * i], errors="coerce").round(2).values
    out.to_csv(OUT / "religion_canton.csv", index=False)
    cols = {"canton": "canton abbreviation (CH = Switzerland total)",
            "pop15": "permanent resident population aged 15+ in private households (extrapolated)"}
    for n, e in zip(names, expect):
        cols[n] = f"persons, affiliation '{e}' (extrapolated count)"
        cols[f"{n}_pct"] = f"share '{e}' in %"
        cols[f"{n}_ci_pct"] = "95% confidence interval (+/- %) of the count"
    meta = {
        "id": "religion_canton", "title": f"Religious affiliation by canton {year} (structural survey)",
        "publisher": "Federal Statistical Office (BFS/OFS), Strukturerhebung",
        "url": DAM.format(REL[0]), "license": "OGD / open use, must cite source (BFS)",
        "year": year, "retrieved": today.isoformat(), "unit_of_analysis": "canton", "rows": int(len(out)),
        "notes": ("Single survey year (latest sheet of table je-d-01.08.02.02); the pooled 2022-2024 data are only "
                  "published as a map/JSON without canton breakdown. Muslim includes other Islam-derived communities. "
                  "Jewish counts are suppressed ('X' -> empty) in small cantons. No municipality-level data published."),
        "columns": cols,
    }
    (OUT / "religion_canton.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"religion_canton {year}: {len(out)} rows")


def education(today):
    p = fetch(EDU)
    x = pd.read_excel(p, header=None)
    assert "ab 25" in str(x.iloc[3, 3])
    rows = x[x[1].astype(str).str.fullmatch(r"[A-Z]{2}") & x[2].notna()]
    names = ["pop25", "compulsory_only", "upper_secondary", "tertiary"]
    out = pd.DataFrame({"canton": rows[1].values, "district": rows[2].values})
    for i, n in enumerate(names):
        out[n] = pd.to_numeric(rows[3 + 2 * i], errors="coerce").round(0).values
        out[f"{n}_ci_pct"] = pd.to_numeric(rows[4 + 2 * i], errors="coerce").round(2).values
    for n in names[1:]:
        out[f"{n}_pct"] = (100 * out[n] / out["pop25"]).round(2)
    ref = today.strftime("%d-%m-%Y")
    lvp = ROOT / "data/raw/education" / f"agv_levels_{ref}.csv"
    if not lvp.exists():
        r = requests.get(LEVELS, params={"date": ref}, timeout=120)
        r.raise_for_status()
        lvp.write_bytes(r.content)
    lv = pd.read_csv(lvp)
    abbr = dict(zip(range(1, 27), CANTON_NAMES.values()))
    lv["canton"] = lv["CantonId"].map(abbr)
    norm = lambda t: "".join(str(t).split()).lower()  # BFS tables differ in spacing around '/'
    did = {(c, norm(d)): i for c, d, i in zip(lv["canton"], lv["District"], lv["DistrictId"])}
    out.insert(2, "district_id", [did.get((c, norm(d))) for c, d in zip(out["canton"], out["district"])])
    out["district_id"] = out["district_id"].astype("Int64")
    out.to_csv(OUT / "education_district.csv", index=False)

    can = out.groupby("canton")[names].sum().reset_index()
    for n in names[1:]:
        can[f"{n}_pct"] = (100 * can[n] / can["pop25"]).round(2)
    can.to_csv(OUT / "education_canton.csv", index=False)

    desc = {"pop25": "permanent resident population aged 25+ (extrapolated)",
            "compulsory_only": "no post-compulsory education (compulsory school only)",
            "upper_secondary": "upper secondary (vocational training / baccalaureate)",
            "tertiary": "tertiary (university, UAS, higher vocational education)"}
    cols = {"canton": "canton abbreviation", "district": "district name (BFS)", "district_id": "BFS district id"}
    for n in names:
        cols[n] = desc[n] + " (persons)"
        cols[f"{n}_ci_pct"] = "95% confidence interval (+/- %) of the count"
    for n in names[1:]:
        cols[f"{n}_pct"] = f"share {n} in % of pop25"
    base = {"publisher": "Federal Statistical Office (BFS/OFS), Strukturerhebung", "url": DAM.format(EDU[0]),
            "license": "OGD / open use, must cite source (BFS)", "year": "2022-2024",
            "retrieved": today.isoformat()}
    unmatched = out[out["district_id"].isna()][["canton", "district"]].values.tolist()
    meta = dict(base, id="education_district",
                title="Highest completed education, population 25+, by district, 2022-2024 pooled",
                unit_of_analysis="district", rows=int(len(out)), columns=cols,
                notes=("Age base is 25+ (BFS publishes 25-64 only for labour-market regions/cantons as maps). "
                       "Population in private households. Shares exclude no category: the three levels sum to "
                       "about 100 (rounding / not-classifiable cases). 'X' suppressed values are empty. "
                       f"district_id joined by canton+name to BFS commune register ({today}); unmatched: {unmatched}"))
    (OUT / "education_district.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    meta_c = dict(base, id="education_canton",
                  title="Highest completed education, population 25+, by canton, 2022-2024 pooled",
                  unit_of_analysis="canton", rows=int(len(can)),
                  columns={"canton": "canton abbreviation", **{n: desc[n] + " (persons)" for n in names},
                           **{f"{n}_pct": f"share {n} in % of pop25" for n in names[1:]}},
                  notes="Derived: sum of the district counts of education_district.csv (BFS table su-d-40.02.15.08.05-2024).")
    (OUT / "education_canton.meta.json").write_text(json.dumps(meta_c, indent=2, ensure_ascii=False))
    print(f"education_district: {len(out)} rows (unmatched {unmatched}); education_canton: {len(can)} rows")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    religion(today)
    education(today)


if __name__ == "__main__":
    main()
