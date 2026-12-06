"""BFS Arealstatistik (land use / land cover, 100 m sample grid), latest survey per point.

Outputs:
  data/processed/arealstatistik.parquet       one row per hectare sample point
  data/processed/arealstatistik_classes.csv   code -> German/English label (AS_72 and LC_27)
"""
import json
import time
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/arealstatistik"
URL = "https://data.geo.admin.ch/ch.bfs.arealstatistik/arealstatistik/arealstatistik_2056.csv.zip"
FIND = "https://api3.geo.admin.ch/rest/services/api/MapServer/find"
OUT = ROOT / "data/processed/arealstatistik.parquet"
OUT_CLS = ROOT / "data/processed/arealstatistik_classes.csv"
CODE_COLS = ["AS_72", "AS_27", "AS_17", "AS_4", "LC_27", "LC_6", "LU_46", "LU_10", "LU_4"]

# (scheme, geo.admin layer, code field, label field prefix)
LABEL_SOURCES = [
    ("AS_72", "ch.bfs.arealstatistik", "as_72", "desc_as_72"),
    ("LC_27", "ch.bfs.arealstatistik-bodenbedeckung", "lc09r_27", "desc_lc09r_27"),
]


def fetch_labels(codes_by_scheme):
    rows = []
    for scheme, layer, field, desc in LABEL_SOURCES:
        for code in sorted(codes_by_scheme[scheme]):
            params = dict(layer=layer, searchText=str(code), searchField=field,
                          returnGeometry="false", contains="false")
            for attempt in range(3):
                try:
                    r = requests.get(FIND, params=params, timeout=60)
                    r.raise_for_status()
                    res = r.json()["results"]
                    break
                except Exception:
                    time.sleep(2)
            else:
                res = []
            res = [x for x in res if x["attributes"].get(field) == code]
            if not res:
                rows.append(dict(scheme=scheme, code=code, label_de=None, label_en=None,
                                 source=f"{FIND}?layer={layer} (no match)"))
                continue
            a = res[0]["attributes"]
            rows.append(dict(scheme=scheme, code=code, label_de=a.get(f"{desc}_de"),
                             label_fr=a.get(f"{desc}_fr"), label_en=a.get(f"{desc}_en"),
                             source=f"{FIND}?layer={layer}&searchField={field}&searchText={code}"))
    return pd.DataFrame(rows)


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    zp = RAW / "arealstatistik_2056.csv.zip"
    if not zp.exists():
        r = requests.get(URL, timeout=600)
        r.raise_for_status()
        zp.write_bytes(r.content)
    with zipfile.ZipFile(zp) as z:
        name = [n for n in z.namelist() if n.endswith(".csv")][0]
        with z.open(name) as f:
            d = pd.read_csv(f, sep=";")
    out = pd.DataFrame({"E": d.E_COORD.astype("int32"), "N": d.N_COORD.astype("int32"),
                        "bfs_nr": d.GMDE_ID.astype("int32"), "year": d.FJ.astype("int16"),
                        "reli": d.RELI.astype("int64")})
    for c in CODE_COLS:
        out[c] = d[c].astype("int16")
    out.to_parquet(OUT, index=False)
    print(f"arealstatistik.parquet: {len(out)} points, survey years {out.year.min()}-{out.year.max()}, "
          f"{OUT.stat().st_size / 1e6:.1f} MB")

    cls = fetch_labels({s: out[s].unique().tolist() for s, *_ in LABEL_SOURCES})
    cls.to_csv(OUT_CLS, index=False)
    print(f"arealstatistik_classes.csv: {len(cls)} rows, missing labels: {cls.label_de.isna().sum()}")

    meta = {
        "id": "arealstatistik",
        "title": "Arealstatistik Schweiz (land use statistics), latest survey per 100 m sample point (NOAS04)",
        "publisher": "Federal Statistical Office (BFS/OFS)",
        "url": URL,
        "source_page": "https://www.bfs.admin.ch/bfs/en/home/services/geostat/swiss-federal-statistics-geodata/land-use-cover-suitability/swiss-land-use-statistics.html",
        "license": "OGD, free use, must cite source (BFS GEOSTAT)",
        "year": int(out.year.max()),
        "survey_years": f"{int(out.year.min())}-{int(out.year.max())} (aerial photo year per point; latest available survey per point, 'arealstatistik_current' in source)",
        "retrieved": date.today().isoformat(),
        "unit_of_analysis": "hectare (sample point at hectare corner coordinates)",
        "municipality_state": "GMDE_ID as delivered in the source file (municipality state of the survey)",
        "columns": {
            "E": "LV95 easting (m)", "N": "LV95 northing (m)",
            "bfs_nr": "BFS municipality number (GMDE_ID)", "year": "year of aerial photo (FJ)",
            "reli": "BFS hectare id (RELI)",
            "AS_72": "standard nomenclature NOAS04, 72 basic categories",
            "AS_27": "NOAS04 27 classes", "AS_17": "NOAS04 17 classes", "AS_4": "NOAS04 4 main domains",
            "LC_27": "land cover, 27 basic categories", "LC_6": "land cover, 6 main domains",
            "LU_46": "land use, 46 basic categories", "LU_10": "land use, 10 classes",
            "LU_4": "land use, 4 main domains",
        },
    }
    (OUT.parent / "arealstatistik.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    meta_c = {
        "id": "arealstatistik_classes",
        "title": "Arealstatistik class labels (AS_72 and LC_27)",
        "publisher": "Federal Statistical Office (BFS/OFS), via geo.admin.ch API layer attributes",
        "url": FIND,
        "license": "OGD, free use, must cite source",
        "year": int(out.year.max()),
        "retrieved": date.today().isoformat(),
        "unit_of_analysis": "class code",
        "notes": "Labels for AS_27/AS_17/AS_4, LC_6 and LU_* are not exposed by the API and are not included.",
        "columns": {"scheme": "AS_72 or LC_27", "code": "class code", "label_de": "German label",
                    "label_fr": "French label", "label_en": "English label", "source": "API query"},
    }
    (OUT.parent / "arealstatistik_classes.meta.json").write_text(json.dumps(meta_c, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
