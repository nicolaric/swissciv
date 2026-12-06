"""Languages per municipality and district.

Outputs
- data/processed/languages_municipality.csv  (current municipalities)
    main_language: BFS statistical language region (Sprachgebiete 2020) from the BFS commune register.
    vz2000_*: main-language counts/shares from the 2000 federal census (full count, one main language per
              person), aggregated from 2000 municipalities to today's municipalities via
              municipality_mutations.csv (run fetch_mutations.py first).
    district_*_pct: structural survey 2022-2024 pooled shares of the municipality's district (several main
              languages per person allowed, so shares can sum to > 100).
- data/processed/languages_district.csv  (structural survey 2022-2024 pooled, by district)
"""
import datetime as dt
import json
import pathlib
import re

import pandas as pd
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/language"
OUT = ROOT / "data/processed"
DAM = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/{}/master"
SRC = {
    "district": (36491978, "su-d-40.02.01.08.09-2024.xlsx"),
    "vz2000": (147501, "vz2000_SPRA_HG_2000_1.xls"),
}
LEVELS = "https://www.agvchapp.bfs.admin.ch/api/communes/levels"
LANG = {1: "de", 2: "fr", 3: "it", 4: "rm"}


def fetch(key):
    aid, name = SRC[key]
    p = RAW / name
    if not p.exists():
        r = requests.get(DAM.format(aid), timeout=300)
        r.raise_for_status()
        p.write_bytes(r.content)
    return p


def levels(today):
    ref = today.strftime("%d-%m-%Y")
    p = RAW / f"agv_levels_{ref}.csv"
    if not p.exists():
        r = requests.get(LEVELS, params={"date": ref}, timeout=120)
        r.raise_for_status()
        p.write_bytes(r.content)
    return pd.read_csv(p)


def canton_abbr():
    return {1: "ZH", 2: "BE", 3: "LU", 4: "UR", 5: "SZ", 6: "OW", 7: "NW", 8: "GL", 9: "ZG", 10: "FR", 11: "SO",
            12: "BS", 13: "BL", 14: "SH", 15: "AR", 16: "AI", 17: "SG", 18: "GR", 19: "AG", 20: "TG", 21: "TI",
            22: "VD", 23: "VS", 24: "NE", 25: "GE", 26: "JU"}


def read_district_table(path, value_names):
    """BFS structural-survey district tables: col1 canton, col2 district, then (count, CI) pairs."""
    x = pd.read_excel(path, header=None)
    rows = x[x[1].astype(str).str.fullmatch(r"[A-Z]{2}") & x[2].notna()]
    out = pd.DataFrame({"canton": rows[1].values, "district": rows[2].values})
    for i, name in enumerate(value_names):
        out[name] = pd.to_numeric(rows[3 + 2 * i], errors="coerce").values        # 'X' -> NaN (suppressed)
        out[name + "_ci_pct"] = pd.to_numeric(rows[4 + 2 * i], errors="coerce").values
    return out


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    lv = levels(today)
    ca = canton_abbr()
    mun = pd.DataFrame({
        "bfs_nr": lv["BfsCode"].astype(int), "name": lv["Name"], "canton": lv["CantonId"].map(ca),
        "district_id": lv["DistrictId"], "district": lv["District"],
        "main_language": lv["SPRGEB2020"].map(LANG),
    })

    # --- district structural survey 2022-2024
    names = ["pop", "de", "fr", "it", "rm", "en", "other"]
    dist = read_district_table(fetch("district"), names)
    for n in names[1:]:
        dist[f"{n}_pct"] = (100 * dist[n] / dist["pop"]).round(2)
    norm = lambda t: "".join(str(t).split()).lower()  # BFS tables differ in spacing around '/'
    did = {(c, norm(d)): i for c, d, i in zip(mun["canton"], mun["district"], mun["district_id"])}
    dist.insert(2, "district_id", [did.get((c, norm(d))) for c, d in zip(dist["canton"], dist["district"])])
    dist.to_csv(OUT / "languages_district.csv", index=False)
    unmatched = dist[dist["district_id"].isna()][["canton", "district"]].values.tolist()

    # --- VZ 2000 per 2000-municipality, mapped to current municipalities
    vz = pd.read_excel(fetch("vz2000"), header=None)
    c0 = vz[0].astype(str).str.strip()
    m = c0.str.match(r"^\d{4} ")
    v = pd.DataFrame({"old_bfs_nr": c0[m].str[:4].astype(int)})
    for j, n in zip(range(1, 8), ["total", "national", "de", "fr", "it", "rm", "non_national"]):
        v[n] = pd.to_numeric(vz.loc[m, j].replace("-", 0), errors="coerce").fillna(0).astype(int).values
    cw = pd.read_csv(OUT / "municipality_mutations.csv")[["old_bfs_nr", "bfs_nr"]]
    v = v.merge(cw, on="old_bfs_nr", how="left")
    n_unmapped = int(v["bfs_nr"].isna().sum())
    v["bfs_nr"] = v["bfs_nr"].fillna(v["old_bfs_nr"]).astype(int)
    agg = v.groupby("bfs_nr")[["total", "de", "fr", "it", "rm", "non_national"]].sum()
    agg.columns = ["vz2000_pop", "vz2000_de", "vz2000_fr", "vz2000_it", "vz2000_rm", "vz2000_other"]
    for n in ["de", "fr", "it", "rm", "other"]:
        agg[f"vz2000_{n}_pct"] = (100 * agg[f"vz2000_{n}"] / agg["vz2000_pop"]).round(2)
    mun = mun.merge(agg, left_on="bfs_nr", right_index=True, how="left")

    dsh = dist.set_index("district_id")[[f"{n}_pct" for n in names[1:]]].add_prefix("district_")
    mun = mun.merge(dsh, left_on="district_id", right_index=True, how="left")
    mun = mun.sort_values("bfs_nr")
    mun.to_csv(OUT / "languages_municipality.csv", index=False)

    base = {
        "publisher": "Federal Statistical Office (BFS/OFS)",
        "license": "OGD / open use, must cite source (BFS)",
        "retrieved": today.isoformat(),
    }
    meta_m = dict(base, **{
        "id": "languages_municipality",
        "title": "Language region and main-language shares per municipality",
        "url": LEVELS + f"?date={today.strftime('%d-%m-%Y')}",
        "sources": {
            "main_language": "BFS Raumgliederungen, Sprachgebiete 2020 (SPRGEB2020) via agvchapp levels API",
            "vz2000_*": DAM.format(SRC["vz2000"][0]) + " (Eidg. Volkszählung 2000, Wohnbevölkerung nach Hauptsprache)",
            "district_*": DAM.format(SRC["district"][0]) + " (Strukturerhebung 2022-2024 kumuliert, Hauptsprachen nach Bezirk)",
        },
        "year": 2024,
        "municipality_state": today.isoformat(),
        "unit_of_analysis": "municipality",
        "rows": int(len(mun)),
        "notes": ("No current per-language shares are published for all municipalities (structural survey sample too "
                  "small); vz2000_* are full-census counts from 2000 summed to today's boundaries (merged communes "
                  f"summed; {n_unmapped} 2000-codes not found in the crosswalk kept their own number). District shares "
                  "allow up to 3 main languages per person (private-household population), so they can sum to > 100. "
                  "Cantons without districts use the canton row. Moutier (6831, moved BE->JU on 2026-01-01) has no district values because its new district does not exist in the 2022-2024 table."),
        "columns": {
            "bfs_nr": "BFS municipality number", "name": "municipality name", "canton": "canton abbreviation",
            "district_id": "BFS district id", "district": "district name",
            "main_language": "statistical language region of the municipality (de/fr/it/rm), BFS Sprachgebiete 2020",
            "vz2000_pop": "resident population 2000 (census)",
            "vz2000_de": "main language German 2000 (count)", "vz2000_fr": "French", "vz2000_it": "Italian",
            "vz2000_rm": "Romansh", "vz2000_other": "non-national languages",
            "vz2000_de_pct": "share German 2000 in %", "vz2000_fr_pct": "share French 2000 in %",
            "vz2000_it_pct": "share Italian 2000 in %", "vz2000_rm_pct": "share Romansh 2000 in %",
            "vz2000_other_pct": "share non-national languages 2000 in %",
            **{f"district_{n}_pct": f"district share naming {n} as a main language, structural survey 2022-2024 (%)"
               for n in names[1:]},
        },
    })
    meta_d = dict(base, **{
        "id": "languages_district",
        "title": "Main languages by district, structural survey 2022-2024 pooled",
        "url": DAM.format(SRC["district"][0]),
        "year": "2022-2024",
        "municipality_state": "district state per BFS table (2024)",
        "unit_of_analysis": "district",
        "rows": int(len(dist)),
        "notes": ("Counts are survey extrapolations (population in private households). Up to three main languages per "
                  "person. 'X' (suppressed) = empty. *_ci_pct = 95% confidence interval +/- in %. district_id joined "
                  f"by canton+name to the BFS commune register; unmatched: {unmatched}"),
        "columns": {"canton": "canton abbreviation", "district": "district name (BFS)", "district_id": "BFS district id",
                    "pop": "population (extrapolated)", **{n: f"persons naming {n} as main language" for n in names[1:]},
                    **{f"{n}_pct": f"share naming {n} in %" for n in names[1:]},
                    "*_ci_pct": "95% confidence interval (+/- %) of the preceding count"},
    })
    (OUT / "languages_municipality.meta.json").write_text(json.dumps(meta_m, indent=2, ensure_ascii=False))
    (OUT / "languages_district.meta.json").write_text(json.dumps(meta_d, indent=2, ensure_ascii=False))
    print(f"languages_municipality: {len(mun)} rows; main_language {mun['main_language'].value_counts().to_dict()}; "
          f"vz2000 missing {mun['vz2000_pop'].isna().sum()}, district shares missing {mun['district_de_pct'].isna().sum()}")
    print(f"languages_district: {len(dist)} rows; unmatched districts {unmatched}")


if __name__ == "__main__":
    main()
