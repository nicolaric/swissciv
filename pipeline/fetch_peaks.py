"""Named summits from swisstopo swissNAMES3D (2026) -> data/processed/peaks.csv

Keeps point objects of type Hauptgipfel, Gipfel, Alpiner Gipfel. One row per summit (name group);
the official name is preferred, other language variants go to name_alt.
"""
import json
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/peaks"
URL = "https://data.geo.admin.ch/ch.swisstopo.swissnames3d/swissnames3d_2026/swissnames3d_2026_2056.csv.zip"
OUT = ROOT / "data/processed/peaks.csv"
TYPES = {"Hauptgipfel", "Gipfel", "Alpiner Gipfel"}


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    zp = RAW / "swissnames3d_2026_2056.csv.zip"
    if not zp.exists():
        r = requests.get(URL, timeout=600)
        r.raise_for_status()
        zp.write_bytes(r.content)
    csv = RAW / "x/swissNAMES3D_PKT.csv"
    if not csv.exists():
        zipfile.ZipFile(zp).extractall(RAW / "x")
    p = pd.read_csv(csv, sep=";", low_memory=False, encoding="utf-8-sig")
    p = p[p.OBJEKTART.isin(TYPES)].copy()
    # one feature (UUID) may carry several names (languages); prefer 'offiziell'
    p["pref"] = (p.STATUS != "offiziell").astype(int)
    p = p.sort_values(["UUID", "pref"])
    alt = p.groupby("UUID").NAME.apply(lambda s: "; ".join(s.iloc[1:]) if len(s) > 1 else "")
    first = p.drop_duplicates("UUID").set_index("UUID")
    first["name_alt"] = alt
    elev = first.HOEHE.where(first.HOEHE.notna() & (first.HOEHE > 0), first.Z)
    out = pd.DataFrame({
        "name": first.NAME, "name_alt": first.name_alt, "E": first.E.astype(int),
        "N": first.N.astype(int), "elevation_m": elev.round(0).astype(int),
        "type": first.OBJEKTART, "uuid": first.index,
    }).sort_values("elevation_m", ascending=False).reset_index(drop=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT, index=False)
    print(f"peaks.csv: {len(out)} summits; >=4000 m: {(out.elevation_m >= 4000).sum()}; "
          f"types {out.type.value_counts().to_dict()}")
    print(out.head(5).to_string())
    meta = {
        "id": "peaks",
        "title": "Named summits (swissNAMES3D 2026: Hauptgipfel, Gipfel, Alpiner Gipfel)",
        "publisher": "Federal Office of Topography (swisstopo)",
        "url": URL,
        "license": "Open Government Data (OGD) swisstopo, free use, must cite source",
        "year": 2026,
        "retrieved": date.today().isoformat(),
        "unit_of_analysis": "point",
        "notes": "All summits of the three types are kept (no prominence attribute in source). "
                 "Includes some summits just across the national border.",
        "columns": {
            "name": "summit name (official name preferred)",
            "name_alt": "other name variants (other languages), ';'-separated",
            "E": "LV95 easting (m)", "N": "LV95 northing (m)",
            "elevation_m": "summit elevation (m, HOEHE attribute, else point Z)",
            "type": "swissNAMES3D OBJEKTART (Alpiner Gipfel > Hauptgipfel > Gipfel in importance)",
            "uuid": "swissNAMES3D object UUID",
        },
    }
    OUT.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
