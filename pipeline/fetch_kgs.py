"""Swiss Inventory of Cultural Property (KGS / PBC) of national (A) and regional (B) significance.

Sources (BABS, Federal Office for Civil Protection):
- A objects with object-type codes: INTERLIS XTF on data.geo.admin.ch (layer ch.babs.kulturgueter).
- A + B objects: official canton lists (PDF, "Revision KGS-Inventar 2021: Kantonsliste", Stand 1.1.2026)
  from https://www.babs.admin.ch/de/kulturguterschutzinventar-mit-objekten-von-nationaler-und-regionaler-bedeutung
  The canton lists are the only official source of B objects (not on map.geo.admin.ch). They carry no
  object-type code, so B objects are classified by keywords in the object name (type_source=name_keywords).

Output: data/processed/kgs.csv (+ kgs.meta.json)
Requires the `pdftotext` binary (poppler-utils).
"""
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/kgs"
OUT = ROOT / "data/processed"
XTF_URL = "https://data.geo.admin.ch/ch.babs.kulturgueter/kulturgueter/kulturgueter_2056.xtf.zip"
LIST_PAGE = "https://www.babs.admin.ch/de/kulturguterschutzinventar-mit-objekten-von-nationaler-und-regionaler-bedeutung"
NS = "{http://www.interlis.ch/INTERLIS2.3}"
CANTONS = "AG AI AR BE BL BS FR GE GL GR JU LU NE NW OW SG SH SO SZ TG TI UR VD VS ZG ZH".split()


def download(url, dest):
    if not dest.exists():
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


# ---------- A objects from XTF ----------
def load_catalogue(path):
    cat = {}
    root = ET.parse(path).getroot()
    for o in root.iter(NS + "KGS_PBC_V2_2.KGS_Codelisten.Objektarten_Catalogue"):
        code = o.find(NS + "Objektcode").text
        texts = {}
        for lt in o.iter(NS + "LocalisationCH_V1.LocalisedText"):
            texts[lt.find(NS + "Language").text] = lt.find(NS + "Text").text
        cat[o.get("TID")] = (code, texts.get("de", ""), texts.get("en") or texts.get("fr", ""))
    return cat


def load_a_objects():
    z = download(XTF_URL, RAW / "kulturgueter_2056.xtf.zip")
    with zipfile.ZipFile(z) as zf:
        zf.extractall(RAW)
    xtf = sorted(RAW.glob("ID65*.xtf"))[-1]
    cat = load_catalogue(next(RAW.glob("KGS_PBC_Catalogues*.xml")))
    rows = []
    for o in ET.parse(xtf).getroot().iter(NS + "KGS_PBC_V2_2.KGS_Inventar.KGS_Objekt"):
        refs = [r.get("REF") for r in o.iter(NS + "Reference")]
        codes = [cat[r][0] for r in refs if r in cat]
        rows.append({
            "kgs_nr": int(o.find(NS + "Objekt_Nr").text),
            "E": float(o.find(f"{NS}Punktkoordinate/{NS}COORD/{NS}C1").text),
            "N": float(o.find(f"{NS}Punktkoordinate/{NS}COORD/{NS}C2").text),
            "type_codes": "|".join(codes),
            "object_type": "|".join(cat[r][1] for r in refs if r in cat),
        })
    return pd.DataFrame(rows), xtf.name


# ---------- A + B objects from canton PDF lists ----------
LINE = re.compile(r"^\s*(\d{3,5})\s+(.+?)\s+([AB])\s{2,}(.+?)\s{2,}(\d{7})\s+(\d{7})(?:\s+(.*))?$")
LINE_NOXY = re.compile(r"^\s*(\d{3,5})\s+(.+?)\s+([AB])\s{2,}(.+?)(?:\s{2,}(.*))?$")


def get_pdf_links():
    page = RAW / "kantonslisten.html"
    download(LIST_PAGE, page)
    html = page.read_text(encoding="utf-8", errors="replace")
    links = {}
    for href in re.findall(r'href="([^"]+/([A-Z]{2})\.pdf)"', html):
        if href[1] in CANTONS:
            links[href[1]] = href[0]
    return links


def parse_pdf(path, canton):
    txt = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True).stdout
    rows = []
    for line in txt.splitlines():
        m = LINE.match(line)
        if m:
            nr, muni, kat, name, x, y, addr = m.groups()
        else:
            m = LINE_NOXY.match(line)
            if not m:
                continue
            nr, muni, kat, name, addr = m.groups()
            x = y = None
        parts = re.split(r"\s{2,}", muni.strip())
        rows.append({
            "kgs_nr": int(nr), "municipality": parts[0],
            "former_municipality": parts[1] if len(parts) > 1 else "",
            "category": kat, "name": name.strip(),
            "E_list": float(x) if x else None, "N_list": float(y) if y else None,
            "address": (addr or "").strip(), "canton": canton,
        })
    return rows


# ---------- classification ----------
def classify_codes(codes):
    c = codes.split("|") if codes else []
    if any(x.startswith("8") for x in c) or "223" in c or "2231" in c:
        return "museum_collection"
    if any(x in ("521", "5211", "5212", "523", "411", "4111") for x in c):
        return "castle"
    if any(x.startswith("1") for x in c):
        return "faith"
    if any(x.startswith("6") for x in c):
        return "archaeology"
    return "other"


KW = [
    ("museum_collection", r"museum|musée|museo|sammlung|collection|collezione|archiv|archive|bibliothe|biblioteca|kirchenschatz|trésor|tesoro|fondation|stiftung"),
    ("castle", r"schloss|schlöss|manoir|burg|château|castello|castel|ruine|rovina|festung|forteresse|fortezza|wohnturm|tour |stadtbefestigung|stadtmauer|remparts|ringmauer"),
    ("faith", r"kirche|kapelle|kloster|stift|kathedrale|münster|église|eglise|chapelle|temple|abbaye|couvent|monastère|cathédrale|chiesa|cappella|oratorio|convento|monastero|cattedrale|basilica|basilique|synagoge|pfarrhaus|cure|beinhaus|ossuaire|friedhof|cimetière|cimitero|kartause|chartreuse|prieuré|propstei|collégiale|collegiata|santuario|wallfahrt"),
    ("archaeology", r"burgstelle|siedlung|römisch|romain|romano|gräberfeld|nécropole|necropoli|pfahlbau|palafitte|ufersiedlung|station littorale|refuge|höhle|grotte|abri|vicus|villa romana|villa gallo|gutshof|prähistor|préhistor|preistor|bronzezeit|âge du bronze|eisenzeit|neolith|néolith|tumulus|grabhügel|keltisch|celtique|oppidum|wallanlage|fundstelle|site archéologique|insediamento"),
]


def classify_name(name):
    n = name.lower()
    # medieval castle sites ("Burgstelle") are archaeology
    if "burgstelle" in n:
        return "archaeology"
    for cls, pat in KW:
        if re.search(pat, n):
            return cls
    return "other"


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    a, xtf_name = load_a_objects()
    links = get_pdf_links()
    rows, failed = [], []
    for c in CANTONS:
        if c not in links:
            failed.append(c)
            continue
        p = download(links[c], RAW / f"kantonsliste_{c}.pdf")
        r = parse_pdf(p, c)
        if not r:
            failed.append(c)
        rows += r
    lst = pd.DataFrame(rows).drop_duplicates("kgs_nr")
    df = lst.merge(a, on="kgs_nr", how="outer", indicator=True)
    # prefer XTF coordinates (A objects), fall back to list coordinates
    df["E"] = df["E"].fillna(df["E_list"])
    df["N"] = df["N"].fillna(df["N_list"])
    df.loc[df["category"].isna(), "category"] = "A"  # objects only present in the A-object XTF
    df["type_source"] = df["type_codes"].notna().map({True: "babs_code", False: "name_keywords"})
    df["game_category"] = [
        classify_codes(tc) if isinstance(tc, str) else classify_name(nm or "")
        for tc, nm in zip(df["type_codes"], df["name"].fillna(""))
    ]
    df["object_type"] = df["object_type"].fillna("")
    out = df[["kgs_nr", "name", "category", "game_category", "object_type", "type_source", "E", "N",
              "municipality", "former_municipality", "canton", "address"]].sort_values("kgs_nr")
    out.to_csv(OUT / "kgs.csv", index=False)
    meta = {
        "id": "kgs",
        "title": "Swiss Inventory of Cultural Property of National (A) and Regional (B) Significance (KGS-Inventar 2021, canton lists as of 1.1.2026)",
        "publisher": "Federal Office for Civil Protection (BABS/OFPP), Kulturgüterschutz",
        "url": LIST_PAGE,
        "url_a_objects_xtf": XTF_URL,
        "license": "OGD / open use, must cite source",
        "year": 2026,
        "retrieved": date.today().isoformat(),
        "unit_of_analysis": "point",
        "notes": ("A objects carry BABS object-type codes from the XTF (" + xtf_name + "). B objects are only published in the "
                  "per-canton PDF lists and have no type code; their game_category is derived from keywords in the name "
                  "(type_source=name_keywords). Names that wrap onto two lines in the PDF are truncated to the first line. "
                  "Coordinates are LV95 as given by BABS; collections may lack coordinates. No bfs_nr (source gives municipality names). "
                  f"Canton PDFs not parsed: {failed or 'none'}."),
        "columns": {
            "kgs_nr": "KGS inventory number", "name": "object name (Objektbezeichnung)",
            "category": "A = national, B = regional significance",
            "game_category": "faith | castle | museum_collection | archaeology | other (derived)",
            "object_type": "BABS object types (German, '|' separated; A objects only)",
            "type_source": "babs_code or name_keywords", "E": "LV95 easting (m)", "N": "LV95 northing (m)",
            "municipality": "municipality name (state 1.1.2026)", "former_municipality": "former municipality",
            "canton": "canton abbreviation", "address": "address",
        },
    }
    (OUT / "kgs.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"kgs.csv: {len(out)} rows; A={int((out.category=='A').sum())} B={int((out.category=='B').sum())}; "
          f"no coords={int(out.E.isna().sum())}; only in XTF={int((df._merge=='right_only').sum())}; failed={failed}")
    print(out.groupby(["category", "game_category"]).size().unstack(fill_value=0))
    print(out.canton.value_counts(dropna=False).to_dict())


if __name__ == "__main__":
    sys.exit(main())
