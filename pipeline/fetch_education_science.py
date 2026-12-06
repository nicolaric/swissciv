"""Swiss higher education institutions (students, staff, costs) and research infrastructure.

Sources (BFS/OFS, Swiss Higher Education Information System SHIS):
- Universities (UH) students HS 2025/26: su-b-15.02.04-he-02 (dam asset 36877332), sheet "Total".
- Universities of applied sciences (FH) students 2025/26: su-d-15.02.04.04 Basistabellen (asset 36460667), T2.3.
- Universities of teacher education (PH) students: PxWeb px-x-1502040300_191 (latest year).
- UH expenditure (Aufwand): PxWeb px-x-1506030000_201 (latest year, all Fachbereiche/financing types).
- UH staff in FTE (VZÄ): PxWeb px-x-1504040100_105 (latest year).
- FH full costs (Vollkosten) 2025: su-d-15.06.03.02-2025 (asset 36777523), Tab 4.
Coordinates: seat/main-campus address (curated list below) geocoded with the swisstopo SearchServer.
Outputs: data/processed/universities.csv, research.csv (+ meta).
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/highered"
OUT = ROOT / "data/processed"
DAM = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/{}/master"
PX = "https://www.pxweb.bfs.admin.ch/api/v1/de/{0}/{0}.px"
GEO = "https://api3.geo.admin.ch/rest/services/api/SearchServer"

# key, name, type, federal, seat address, key in BFS tables (UH code / FH T2.3 label / PH PxWeb label), FH finance label
INST = [
    ("BS", "Universität Basel", "cantonal_university", False, "Petersplatz 1 4051 Basel", "BS", None),
    ("BE", "Universität Bern", "cantonal_university", False, "Hochschulstrasse 4 3012 Bern", "BE", None),
    ("FR", "Université de Fribourg", "cantonal_university", False, "Avenue de l'Europe 20 1700 Fribourg", "FR", None),
    ("GE", "Université de Genève", "cantonal_university", False, "Rue du Général-Dufour 24 1204 Genève", "GE", None),
    ("IHEID", "Geneva Graduate Institute (IHEID)", "university_institute", False, "Chemin Eugène-Rigot 2 1202 Genève", "IHEID", None),
    ("LS", "Université de Lausanne", "cantonal_university", False, "Route de la Sorge 1015 Lausanne", "LS", None),
    ("LU", "Universität Luzern", "cantonal_university", False, "Frohburgstrasse 3 6005 Luzern", "LU", None),
    ("NE", "Université de Neuchâtel", "cantonal_university", False, "Avenue du 1er-Mars 26 2000 Neuchâtel", "NE", None),
    ("SG", "Universität St. Gallen", "cantonal_university", False, "Dufourstrasse 50 9000 St. Gallen", "SG", None),
    ("UZH", "Universität Zürich", "cantonal_university", False, "Rämistrasse 71 8006 Zürich", "UZH", None),
    ("USI", "Università della Svizzera italiana", "cantonal_university", False, "Via Giuseppe Buffi 13 6900 Lugano", "USI", None),
    ("FS-CH", "Fernuni Schweiz", "university_institute", False, "Schinerstrasse 18 3900 Brig", "FS-CH", None),
    ("EPFL", "École polytechnique fédérale de Lausanne", "federal_institute_of_technology", True, "Route Cantonale 1015 Lausanne", "EPFL", None),
    ("ETHZ", "ETH Zürich", "federal_institute_of_technology", True, "Rämistrasse 101 8092 Zürich", "ETHZ", None),
    ("TH-Chur", "Theologische Hochschule Chur", "university_institute", False, "Alte Schanfiggerstrasse 7 7000 Chur", "TH-Chur", None),
    ("BFH", "Berner Fachhochschule", "university_of_applied_sciences", False, "Falkenplatz 24 3012 Bern", "Berner FH", "BFH"),
    ("HES-SO", "HES-SO Haute école spécialisée de Suisse occidentale", "university_of_applied_sciences", False, "Route de Moutier 14 2800 Delémont", "HES-SO", "HES-SO"),
    ("FHNW", "Fachhochschule Nordwestschweiz", "university_of_applied_sciences", False, "Bahnhofstrasse 6 5210 Windisch", "FH Nordwestschweiz", "FHNW"),
    ("HSLU", "Hochschule Luzern", "university_of_applied_sciences", False, "Werftestrasse 4 6005 Luzern", "Hochschule Luzern", "HSLU"),
    ("SUPSI", "SUPSI", "university_of_applied_sciences", False, "Via Pobiette 11 6928 Manno", "SUPSI", "SUPSI"),
    ("OST", "OST Ostschweizer Fachhochschule", "university_of_applied_sciences", False, "Oberseestrasse 10 8640 Rapperswil", "Ostschweizer FH", "OST"),
    ("FHGR", "Fachhochschule Graubünden", "university_of_applied_sciences", False, "Pulvermühlestrasse 57 7000 Chur", "FH Graubünden", "FH GR"),
    ("ZHAW", "ZHAW Zürcher Hochschule für Angewandte Wissenschaften", "university_of_applied_sciences", False, "Gertrudstrasse 15 8400 Winterthur", "ZHAW", "ZHAW"),
    ("ZHdK", "Zürcher Hochschule der Künste", "university_of_applied_sciences", False, "Pfingstweidstrasse 96 8005 Zürich", "ZHdK", "ZHdK"),
    ("KalFH", "Kalaidos Fachhochschule (private)", "university_of_applied_sciences", False, "Jungholzstrasse 43 8050 Zürich", "Kalaidos FH", None),
    ("EHSM", "Eidgenössische Hochschule für Sport Magglingen", "university_of_applied_sciences", True, "Hauptstrasse 247 2532 Magglingen", "EHSM", None),
    ("PHZH", "Pädagogische Hochschule Zürich", "university_of_teacher_education", False, "Lagerstrasse 2 8004 Zürich", "PH Zürich", None),
    ("PHBern", "PHBern", "university_of_teacher_education", False, "Fabrikstrasse 8 3012 Bern", "PHBern", None),
    ("PHLU", "Pädagogische Hochschule Luzern", "university_of_teacher_education", False, "Pfistergasse 20 6003 Luzern", "PHLU", None),
    ("PHSG", "Pädagogische Hochschule St. Gallen", "university_of_teacher_education", False, "Notkerstrasse 27 9000 St. Gallen", "PHSG", None),
    ("PHTG", "Pädagogische Hochschule Thurgau", "university_of_teacher_education", False, "Unterer Schulweg 3 8280 Kreuzlingen", "PHTG", None),
    ("PHSZ", "Pädagogische Hochschule Schwyz", "university_of_teacher_education", False, "Zaystrasse 42 6410 Goldau", "PHSZ", None),
    ("PHZG", "Pädagogische Hochschule Zug", "university_of_teacher_education", False, "Zugerbergstrasse 3 6300 Zug", "PHZG", None),
    ("PHSH", "Pädagogische Hochschule Schaffhausen", "university_of_teacher_education", False, "Ebnatstrasse 80 8200 Schaffhausen", "PHSH", None),
    ("PHGR", "Pädagogische Hochschule Graubünden", "university_of_teacher_education", False, "Scalärastrasse 17 7000 Chur", "PHGR", None),
    ("HEPVD", "HEP Vaud", "university_of_teacher_education", False, "Avenue de Cour 33 1007 Lausanne", "HEP Vaud", None),
    ("HEPVS", "HEP Valais / PH Wallis", "university_of_teacher_education", False, "Avenue du Simplon 13 1890 St-Maurice", "HEP VS", None),
    ("HEPFR", "HEP Fribourg / PH Freiburg", "university_of_teacher_education", False, "Rue de Morat 36 1700 Fribourg", "HEP FR", None),
    ("HEPBEJUNE", "HEP-BEJUNE", "university_of_teacher_education", False, "Chemin de la Ciblerie 45 2503 Biel/Bienne", "HEP-BEJUNE", None),
    ("HfH", "Interkantonale Hochschule für Heilpädagogik", "university_of_teacher_education", False, "Schaffhauserstrasse 239 8050 Zürich", "HfH", None),
    ("NMS", "PH NMS Bern", "university_of_teacher_education", False, "Waisenhausplatz 29 3011 Bern", "NMS", None),
    ("PHFHNW", "Pädagogische Hochschule FHNW", "university_of_teacher_education", False, "Hofackerstrasse 30 4132 Muttenz", "PH FHNW", None),
    ("EHB", "Eidgenössische Hochschule für Berufsbildung (EHB)", "university_of_teacher_education", True, "Kirchlindachstrasse 79 3052 Zollikofen", "EHB-HEFP-SUFFP", None),
]

# research infrastructure: name, address, flag, number, unit, year, source URL (numbers copied from the cited page)
RESEARCH_FILE = Path(__file__).with_name("research_sources.csv")


def dl(asset, name):
    p = RAW / name
    if not p.exists():
        r = requests.get(DAM.format(asset), timeout=120)
        r.raise_for_status()
        p.write_bytes(r.content)
    return p


def px_get(table, retries=8):
    for i in range(retries):
        r = requests.get(PX.format(table), timeout=60)
        if r.status_code == 200:
            return r.json()
        time.sleep(10 * (i + 1))
    raise RuntimeError(f"PxWeb metadata failed: {table}")


def px_query(table, select, cache):
    p = RAW / cache
    if p.exists():
        return json.loads(p.read_text())
    meta = px_get(table)
    q = []
    for v in meta["variables"]:
        vals = select.get(v["code"], "all")
        if vals == "last":
            vals = [v["values"][-1]]
        elif vals == "all":
            vals = v["values"]
        q.append({"code": v["code"], "selection": {"filter": "item", "values": vals}})
    for i in range(8):
        time.sleep(3)
        r = requests.post(PX.format(table), json={"query": q, "response": {"format": "json-stat"}}, timeout=120)
        if r.status_code == 200:
            p.write_text(r.text)
            return r.json()
        time.sleep(10 * (i + 1))
    raise RuntimeError(f"PxWeb query failed: {table} {r.status_code}")


def jsonstat_df(js):
    ds = js["dataset"]
    dims = ds["dimension"]["id"]
    import itertools
    cats = []
    for d in dims:
        c = ds["dimension"][d]["category"]
        idx = sorted(c["index"], key=lambda k: c["index"][k])
        cats.append([c["label"][k] for k in idx])
    rows = [dict(zip(dims, combo)) for combo in itertools.product(*cats)]
    df = pd.DataFrame(rows)
    df["value"] = ds["value"]
    return df


def geocode(addr):
    r = requests.get(GEO, params={"searchText": addr, "type": "locations", "sr": 2056, "limit": 1}, timeout=30)
    res = r.json().get("results", [])
    if not res:
        return None, None, ""
    a = res[0]["attrs"]
    return round(a["y"]), round(a["x"]), a["label"].replace("<b>", "").replace("</b>", "")


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    notes = []
    # --- students ---
    uh = pd.read_excel(dl(36877332, "su-b-15.02.04-he-02.xlsx"), "Total", header=None)
    hdr = uh.iloc[5]
    tot = uh[uh[1].astype(str).str.strip() == "TOTAL"].iloc[0]
    uh_students = {str(hdr[c]).strip(): int(tot[c]) for c in uh.columns if isinstance(hdr[c], str)}
    fh = pd.read_excel(dl(36460667, "fh_students.xlsx"), "T2.3", header=None)
    fh = fh[fh[0].notna() & fh[7].notna()]
    fh_students = {str(k).strip(): int(v) for k, v in zip(fh[0], fh[7])}
    ph_js = px_query("px-x-1502040300_191", {"Jahr": "last"}, "px_1502040300_191.json")
    ph = jsonstat_df(ph_js)
    ph_year = ph["Jahr"].iloc[0]
    ph_students = ph.groupby("Hochschule")["value"].sum().to_dict()
    # --- UH costs and staff ---
    fin_js = px_query("px-x-1506030000_201", {"Jahr": "last"}, "px_1506030000_201.json")
    fin = jsonstat_df(fin_js)
    fin_year = fin["Jahr"].iloc[0]
    uh_cost = fin.groupby("Hochschule")["value"].sum().to_dict()
    # UH staff FTE: BFS table px-x-1504040100_105 is listed in the BFS catalogue but not served by PxWeb (HTTP 400)
    # and its DAM master is "not yet available" (2026-12-06) -> gap, recorded in docs/sources_status.md
    uh_fte, st_year = {}, None
    notes.append("Staff FTE not available: BFS px-x-1504040100_105 not served by PxWeb/DAM on retrieval date.")
    # --- FH costs ---
    ff = pd.read_excel(dl(36777523, "fh_fin_2025.xlsx"), "Tab 4", header=None)
    blk = ff.iloc[18:29]
    fh_cost = {}
    for _, r in blk.iterrows():
        label = str(r[0]).strip() if isinstance(r[0], str) else None
        if label and pd.notna(r[4]):
            fh_cost[label] = float(r[4]) * 1000  # table is in thousand CHF
    rows = []
    for key, name, typ, fed, addr, bfs_key, fin_key in INST:
        e, n, lab = geocode(addr)
        time.sleep(0.2)
        if typ in ("cantonal_university", "university_institute", "federal_institute_of_technology") and bfs_key in uh_students:
            students, syear, src = uh_students[bfs_key], "2025/26", "BFS su-b-15.02.04-he-02"
            cost = uh_cost.get(bfs_key) or uh_cost.get(bfs_key.replace("-", " ").upper())
            cyear, csrc = fin_year, "BFS px-x-1506030000_201 (Aufwand, CHF)"
            fte = uh_fte.get(bfs_key) or uh_fte.get(bfs_key.replace("-", " ").upper())
        elif typ == "university_of_applied_sciences":
            students, syear, src = fh_students.get(bfs_key), "2025/26", "BFS su-d-15.02.04.04 T2.3"
            cost = fh_cost.get(fin_key) if fin_key else None
            cyear, csrc, fte = "2025", "BFS su-d-15.06.03.02-2025 Tab 4 (Vollkosten)", None
        else:
            v = ph_students.get(bfs_key)
            # 0 in the latest year means the institution is reported under another label -> treat as missing
            students, syear, src = (int(v) if v else None), ph_year, "BFS px-x-1502040300_191"
            cost, cyear, csrc, fte = None, None, None, None
        rows.append({"key": key, "name": name, "type": typ, "federal": fed, "E": e, "N": n, "geocoded_address": lab,
                     "students": students, "students_year": syear, "students_source": src,
                     "staff_fte": round(fte, 1) if fte else None, "staff_year": st_year if fte else None,
                     "expenditure_chf": round(cost) if cost else None, "expenditure_year": cyear if cost else None,
                     "expenditure_source": csrc if cost else None})
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "universities.csv", index=False)
    meta = {
        "id": "universities", "title": "Swiss higher education institutions: students, staff (FTE) and expenditure",
        "publisher": "Federal Statistical Office (BFS/OFS), SHIS; geocoding swisstopo",
        "url": "https://www.bfs.admin.ch/bfs/de/home/statistiken/bildung-wissenschaft/personen-ausbildung/tertiaerstufe-hochschulen.html",
        "sources": {"uh_students": DAM.format(36877332), "fh_students": DAM.format(36460667),
                    "ph_students": PX.format("px-x-1502040300_191"), "uh_expenditure": PX.format("px-x-1506030000_201"),
                    "uh_staff": PX.format("px-x-1504040100_105"), "fh_costs": DAM.format(36777523)},
        "license": "OGD / open use, must cite source", "year": 2025, "retrieved": date.today().isoformat(),
        "unit_of_analysis": "point (institution seat)",
        "notes": ("Students = headcount in autumn semester. UH expenditure = sum of Personal-, Sach- und Gebäudeaufwand over all "
                  "financing types (Hochschulrechnung, SNF, Drittmittel). FH = full costs (Vollkosten) incl. imputed "
                  "infrastructure costs; not directly comparable with UH Aufwand. PH/small FH expenditure and FH/PH staff "
                  "FTE not included (gap). Coordinates: curated seat/main-campus address geocoded via swisstopo SearchServer; "
                  "multi-site FH/PH are represented by their seat. " + " ".join(notes)),
        "columns": {"key": "short code", "name": "institution", "type": "institution type", "federal": "federal institution (ETH domain / federal)",
                    "E": "LV95 easting (m)", "N": "LV95 northing (m)", "geocoded_address": "address matched by geocoder",
                    "students": "students (headcount)", "students_year": "academic year", "staff_fte": "staff full-time equivalents",
                    "staff_year": "year", "expenditure_chf": "expenditure / full costs (CHF)", "expenditure_year": "year",
                    "expenditure_source": "BFS table"},
    }
    (OUT / "universities.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(df[["key", "students", "staff_fte", "expenditure_chf", "E", "N"]].to_string())
    print("uh cost keys:", list(uh_cost)[:20], "| fte keys:", list(uh_fte)[:20], "| ph keys:", list(ph_students)[:30])

    # --- research infrastructure ---
    if RESEARCH_FILE.exists():
        rs = pd.read_csv(RESEARCH_FILE)
        coords = [geocode(a) for a in rs["address"]]
        rs["E"] = [c[0] for c in coords]
        rs["N"] = [c[1] for c in coords]
        rs.to_csv(OUT / "research.csv", index=False)
        rmeta = {"id": "research", "title": "Notable research infrastructure in/near Switzerland",
                 "publisher": "institution annual reports / websites (per-row source)", "url": "see source column",
                 "license": "facts copied from cited pages", "year": 2025, "retrieved": date.today().isoformat(),
                 "unit_of_analysis": "point",
                 "notes": "Coordinates geocoded from the address via swisstopo SearchServer; CERN Meyrin site is on the CH/FR border (flag outside_ch=False for the Meyrin site, main campus is in Switzerland).",
                 "columns": {c: c for c in rs.columns}}
        (OUT / "research.meta.json").write_text(json.dumps(rmeta, ensure_ascii=False, indent=2))
        print(rs.to_string())


if __name__ == "__main__":
    sys.exit(main())
