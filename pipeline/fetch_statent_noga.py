"""STATENT 2024: employment (jobs, FTE) and workplaces per municipality x NOGA 2008 division.

Source: BFS STATENT geodata, municipality aggregation (betriebszaehlungen_2024_gmde_2056.parquet)
published on data.geo.admin.ch (collection ch.bfs.betriebszaehlungen). Variables B08<nn>EMP / VZA / AS.
Labels: German from the BFS STATENT variable list, English from the Eurostat NACE Rev. 2 codelist
(NOGA 2008 is identical to NACE Rev. 2 at division level).

Outputs: data/processed/statent_municipality_noga.csv, statent_municipality_total.csv, noga_labels.csv
"""
import datetime as dt
import io
import json
import re
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "statent"
OUT = ROOT / "data" / "processed"
YEAR = 2024
GMDE_URL = (f"https://data.geo.admin.ch/ch.bfs.betriebszaehlungen/betriebszaehlungen_{YEAR}/"
            f"betriebszaehlungen_{YEAR}_gmde_2056.parquet")
VARLIST_URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36792967/master"
NACE_URL = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/codelist/ESTAT/NACE_R2/latest?format=TSV&lang=en"
TODAY = dt.date.today().isoformat()
NAMES_URL = "https://www.pxweb.bfs.admin.ch/api/v1/de/px-x-0602010000_102/px-x-0602010000_102.px"


def municipality_names():
    """Municipality names from the BFS PxWeb STATENT table metadata (same municipality state)."""
    path = RAW / "px-x-0602010000_102_meta.json"
    get(NAMES_URL, path)
    var = json.loads(path.read_text())["variables"][1]
    out = {}
    for code, text in zip(var["values"], var["valueTexts"]):
        if code != "99999":
            out[int(code)] = text.split(" ", 1)[1]
    return out


def get(url, path):
    if not path.exists():
        r = requests.get(url, timeout=300)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def write_meta(name, meta):
    (OUT / f"{name}.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    pq = get(GMDE_URL, RAW / Path(GMDE_URL).name)
    vl = get(VARLIST_URL, RAW / "statent_variablenliste.xlsx")
    nace = get(NACE_URL, RAW / "nace_r2_en.tsv")

    d = pd.read_parquet(pq)
    d = d.drop(columns=[c for c in d.columns if c == "geometry"])
    assert int(d["ERHJAHR"].iloc[0]) == YEAR

    # --- labels -----------------------------------------------------------
    v = pd.read_excel(vl, header=None)
    de = {}
    for _, row in v.iterrows():
        m = re.fullmatch(r"B08(\d\d)EMP", str(row[0]))
        if m:
            de[int(m.group(1))] = str(row[2]).strip()
    fr = {}
    for _, row in v.iterrows():
        m = re.fullmatch(r"B08(\d\d)EMP", str(row[0]))
        if m:
            fr[int(m.group(1))] = str(row[5]).strip() if pd.notna(row[5]) else None
    en, sec = {}, {}
    for line in nace.read_text(encoding="utf-8").splitlines():
        code, _, label = line.partition("\t")
        m = re.fullmatch(r"([A-U])(\d\d)", code)
        if m:
            en[int(m.group(2))] = label.strip()
            sec[int(m.group(2))] = m.group(1)
    sec_en = {}
    for line in nace.read_text(encoding="utf-8").splitlines():
        code, _, label = line.partition("\t")
        if re.fullmatch(r"[A-U]", code):
            sec_en[code] = label.strip()
    labels = pd.DataFrame({"noga2": sorted(de)})
    labels["noga_section"] = labels.noga2.map(sec)
    labels["section_label_en"] = labels.noga_section.map(sec_en)
    labels["label_de"] = labels.noga2.map(de)
    labels["label_fr"] = labels.noga2.map(fr)
    labels["label_en"] = labels.noga2.map(en)
    labels.to_csv(OUT / "noga_labels.csv", index=False)
    write_meta("noga_labels", {
        "id": "noga_labels", "title": "NOGA 2008 divisions (2-digit) with German/French/English labels",
        "publisher": "Federal Statistical Office (BFS/OFS); English labels: Eurostat NACE Rev. 2 codelist",
        "url": VARLIST_URL + " ; " + NACE_URL, "license": "OGD / open use, must cite source",
        "year": 2008, "retrieved": TODAY, "unit_of_analysis": "classification",
        "columns": {"noga2": "NOGA 2008 division (2-digit, int)", "noga_section": "NOGA section letter",
                    "section_label_en": "section label (en)", "label_de": "division label (de, BFS)",
                    "label_fr": "division label (fr, BFS)", "label_en": "division label (en, Eurostat NACE Rev.2)"},
    })

    # --- long table -------------------------------------------------------
    rows = []
    for n in sorted(de):
        cols = {f"B08{n:02d}AS": "workplaces", f"B08{n:02d}EMP": "jobs", f"B08{n:02d}VZA": "fte"}
        part = d[["GDENR", *cols]].rename(columns={"GDENR": "bfs_nr", **cols})
        part.insert(1, "noga2", n)
        rows.append(part)
    long = pd.concat(rows, ignore_index=True)
    long = long[(long.jobs > 0) | (long.workplaces > 0)]
    long["bfs_nr"] = long.bfs_nr.astype(int)
    long["year"] = YEAR
    names = municipality_names()
    long["name"] = long.bfs_nr.map(names)
    long = long.sort_values(["bfs_nr", "noga2"])[["bfs_nr", "name", "noga2", "year", "workplaces", "jobs", "fte"]]
    long.to_csv(OUT / "statent_municipality_noga.csv", index=False)

    tot = d.rename(columns={"GDENR": "bfs_nr", "B08T": "workplaces", "B08EMPT": "jobs", "B08VZAT": "fte",
                            "B08EMPTS1": "jobs_s1", "B08EMPTS2": "jobs_s2", "B08EMPTS3": "jobs_s3",
                            "B08VZATS1": "fte_s1", "B08VZATS2": "fte_s2", "B08VZATS3": "fte_s3"})
    tot = tot[["bfs_nr", "workplaces", "jobs", "fte", "jobs_s1", "jobs_s2", "jobs_s3",
               "fte_s1", "fte_s2", "fte_s3"]].copy()
    tot.insert(1, "name", tot.bfs_nr.map(names))
    tot.insert(2, "year", YEAR)
    tot.to_csv(OUT / "statent_municipality_total.csv", index=False)

    common = {"publisher": "Federal Statistical Office (BFS/OFS), STATENT",
              "url": GMDE_URL + " (collection https://data.geo.admin.ch/browser/index.html#/collections/ch.bfs.betriebszaehlungen)",
              "license": "OGD / open use, must cite source (BFS STATENT)", "year": YEAR, "retrieved": TODAY,
              "unit_of_analysis": "municipality",
              "municipality_state": "BFS municipality numbers as delivered in STATENT 2024 geodata (published 2026, 2131 municipalities; GDENR column)",
              "notes": "STATENT counts jobs (Beschäftigte) at workplace location, incl. part-time; FTE = Vollzeitäquivalente. "
                       "Workplaces without geocode (NOLOC) are assigned to the municipality centre by BFS. "
                       "BFS data protection: cell values 1-3 are published as 4 (so small counts are inflated). Only rows with jobs>0 or workplaces>0 kept."}
    write_meta("statent_municipality_noga", {
        "id": "statent_municipality_noga",
        "title": f"STATENT {YEAR}: workplaces, jobs and FTE per municipality and NOGA 2008 division", **common,
        "columns": {"bfs_nr": "BFS municipality number", "name": "municipality name", "noga2": "NOGA 2008 division (see noga_labels.csv)",
                    "year": "reference year", "workplaces": "number of workplaces (Arbeitsstätten)",
                    "jobs": "employees (Beschäftigte)", "fte": "full-time equivalents"},
    })
    write_meta("statent_municipality_total", {
        "id": "statent_municipality_total", "title": f"STATENT {YEAR}: workplaces, jobs, FTE per municipality and sector",
        **common,
        "columns": {"bfs_nr": "BFS municipality number", "name": "municipality name", "workplaces": "workplaces", "jobs": "employees total",
                    "fte": "FTE total", "jobs_s1/s2/s3": "employees in sector 1 (primary) / 2 (industry) / 3 (services)",
                    "fte_s1/s2/s3": "FTE per sector"},
    })

    print("municipalities without name:", int(tot.name.isna().sum()))
    print(f"STATENT {YEAR}: {d.shape[0]} municipalities, {len(long)} municipality x division rows, "
          f"{len(labels)} divisions; total jobs {int(tot.jobs.sum()):,}, FTE {tot.fte.sum():,.0f}")
    # sanity: top municipalities for a few divisions
    for n in (21, 26, 64):
        top = long[long.noga2 == n].nlargest(3, "jobs")[["bfs_nr", "jobs"]].values.tolist()
        print(f"  top jobs NOGA {n}: {top}")


if __name__ == "__main__":
    main()
