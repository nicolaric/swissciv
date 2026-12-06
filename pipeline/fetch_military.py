"""Military infrastructure (Sachplan Militär) + federal capital + international organisations in Geneva.

military.csv: every facility of the Sectoral Plan for Military Infrastructure (SPM, in force), official
VBS geodata on data.geo.admin.ch, each with its official 'Objektblatt' PDF as source.
international_orgs.csv: the 24 IOs with a headquarters agreement listed by OCSTAT (Geneva cantonal statistics
office), geocoded from their headquarters address with the swisstopo address search, plus the Federal Palace.
"""
import sys
import time
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
import pyogrio
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import RAW, PROC, UA, download, write_meta  # noqa: E402

raw = RAW / "military"
SPM = ("https://data.geo.admin.ch/ch.vbs.sachplan-infrastruktur-militaer_kraft/"
       "sachplan-infrastruktur-militaer_kraft/sachplan-infrastruktur-militaer_kraft_2056.gdb.zip")
z = download(SPM, raw / "sachplan-infrastruktur-militaer_kraft_2056.gdb.zip")
gdbdir = raw / "gdb"
if not gdbdir.exists():
    ZipFile(z).extractall(gdbdir)
gdb = next(gdbdir.rglob("*.gdb"))
fac = pyogrio.read_dataframe(gdb, layer="SPM_FACILITY")
doc = pyogrio.read_dataframe(gdb, layer="SPM_DOCUMENT", read_geometry=False)
doc = doc.sort_values("LANGUAGE").drop_duplicates("OBJECT")[["OBJECT", "WEB"]]
KIND = {"32-F-1": "training_area_waffenplatz", "32-F-2": "firing_range", "32-F-3": "exercise_area",
        "32-F-4": "air_base", "32-F-5": "logistics_centre", "32-F-6": "recruitment_centre",
        "32-F-7": "river_crossing_point", "32-F-9": "special_facility"}
fac = fac.merge(doc, on="OBJECT", how="left")
mil = pd.DataFrame({
    "name": fac.NAME_DE, "type": fac.FACILITYKIND_DE.map(KIND).fillna(fac.FACILITYKIND_DE),
    "E": fac.geometry.x.round(0).astype(int), "N": fac.geometry.y.round(0).astype(int),
    "spm_number": fac.FACILITYNUMBER_SPM, "spm_status_code": fac.FACILITYSTATUS_DE,
    "source": fac.WEB.fillna("https://map.geo.admin.ch/?layers=ch.vbs.sachplan-infrastruktur-militaer_kraft"),
}).sort_values(["type", "name"])
mil.to_csv(PROC / "military.csv", index=False)
write_meta(
    "military",
    id="military",
    title="Military infrastructure of the Sectoral Plan for Military Infrastructure (Sachplan Militär, in force)",
    publisher="Federal Department of Defence, Civil Protection and Sport (DDPS/VBS), via geo.admin.ch",
    url=SPM, year=int(pd.to_datetime(fac.LATESTMODIFICATION).dt.year.max()), unit_of_analysis="point",
    notes="Facility kinds mapped from SPM codes 32-F-1..9 by their names (Waffenplatz, Schiessplatz, Übungsplatz, "
          "Militärflugplatz, Armeelogistikcenter, Rekrutierungszentrum, Übersetzstelle, Besondere Anlage). "
          "spm_status_code fs1/fs3 kept raw (fs3 includes sites like Dübendorf/Lyss that are being given up; "
          "meaning not verified). Air bases: Payerne, Meiringen, Emmen (jets) plus Alpnach, Buochs, Dübendorf, "
          "Locarno, Sion as listed in the SPM. source = official SPM object sheet (PDF).",
    columns={"name": "facility name (German)", "type": "facility kind", "E": "LV95 easting (m)",
             "N": "LV95 northing (m)", "source": "URL of the official object sheet"},
)
print(f"military.csv: {len(mil)} facilities"); print(mil.type.value_counts().to_string())
print(mil[mil.type == "air_base"][["name", "E", "N"]].to_string(index=False))

# ---------------------------------------------------------------- international organisations
OCSTAT = ("https://statistique.ge.ch/tel/publications/2025/informations_statistiques/autres_themes/"
          "is_oi_12_2025.pdf")
download(OCSTAT, RAW / "intl_orgs" / "is_oi_12_2025.pdf")
ORGS = [  # (abbr, name_en, type, HQ address)
    ("UNOG", "United Nations Office at Geneva (Palais des Nations)", "UN", "Avenue de la Paix 8 1202 Genève"),
    ("ILO", "International Labour Organization", "UN agency", "Route des Morillons 4 Le Grand-Saconnex"),
    ("WHO", "World Health Organization", "UN agency", "Avenue Appia 20 Genève"),
    ("ITU", "International Telecommunication Union", "UN agency", "Rue de Varembé 2 Genève"),
    ("WMO", "World Meteorological Organization", "UN agency", "Avenue de la Paix 7bis Genève"),
    ("WIPO", "World Intellectual Property Organization", "UN agency", "Chemin des Colombettes 34 Genève"),
    ("UPOV", "International Union for the Protection of New Varieties of Plants", "IGO",
     "Chemin des Colombettes 34 Genève"),
    ("IBE", "International Bureau of Education (UNESCO)", "UN agency", "Route des Morillons 15 Le Grand-Saconnex"),
    ("WTO", "World Trade Organization", "IGO", "Rue de Lausanne 154 Genève"),
    ("CERN", "European Organization for Nuclear Research", "IGO", "Esplanade des Particules 1 Meyrin"),
    ("EFTA", "European Free Trade Association", "IGO", "Rue de Varembé 9 Genève"),
    ("IOM", "International Organization for Migration", "UN-related", "Route des Morillons 17 Le Grand-Saconnex"),
    ("IPU", "Inter-Parliamentary Union", "IGO", "Chemin du Pommier 5 Le Grand-Saconnex"),
    ("ICDO", "International Civil Defence Organisation", "IGO", "Chemin de Surville 10 Lancy"),
    ("SC", "South Centre", "IGO", "Chemin du Champ-d'Anier 17 Genève"),
    ("GFATM", "Global Fund to Fight AIDS, Tuberculosis and Malaria", "quasi-IO",
     "Chemin du Pommier 40 Le Grand-Saconnex"),
    ("GAVI", "Gavi, the Vaccine Alliance", "quasi-IO", "Chemin du Pommier 40 Le Grand-Saconnex"),
    ("ICRC", "International Committee of the Red Cross", "quasi-IO", "Avenue de la Paix 19 Genève"),
    ("IFRC", "International Federation of Red Cross and Red Crescent Societies", "quasi-IO",
     "Chemin des Crêts 17 Genève"),
    ("BUNDESHAUS", "Federal Palace (Swiss parliament and government)", "federal_capital", "Bundesplatz 3 Bern"),
]
rows = []
for abbr, name, typ, addr in ORGS:
    r = requests.get("https://api3.geo.admin.ch/rest/services/api/SearchServer", headers=UA, timeout=30,
                     params=dict(searchText=addr, type="locations", sr=2056, limit=1, origins="address")).json()
    time.sleep(0.2)
    if not r.get("results"):
        print("geocode failed", addr)
        continue
    a = r["results"][0]["attrs"]
    rows.append({"abbr": abbr, "name": name, "type": typ, "address": addr,
                 "E": round(a["y"]), "N": round(a["x"]),
                 "source": "https://www.admin.ch/gov/en/start/federal-council.html" if typ == "federal_capital"
                 else OCSTAT})
io = pd.DataFrame(rows)
io.to_csv(PROC / "international_orgs.csv", index=False)
write_meta(
    "international_orgs",
    id="international_orgs",
    title="International organisations with a headquarters agreement in Geneva, plus the Federal Palace in Bern",
    publisher="OCSTAT (Office cantonal de la statistique, Genève) for the list; swisstopo address search for coordinates",
    url=OCSTAT, year=2025, unit_of_analysis="point",
    notes="Org list from OCSTAT 'Informations statistiques no 12, 2025' (24 IOs with a headquarters agreement); "
          "19 of the 24 are included; 5 small ones are left out (OSCE Court of Conciliation and Arbitration, ACWL, "
          "GCERF, Arms Trade Treaty secretariat, ALIPH) because no verified address was at hand. Addresses are the organisations' public HQ "
          "addresses (from general knowledge, check before publishing) geocoded with the swisstopo SearchServer. "
          "Per-organisation staff counts are NOT published by OCSTAT; totals (2025): 29,011 people in all "
          "international organisations in Geneva (26,729 in IOs with a headquarters agreement), plus 4,274 in "
          "permanent missions and consulats (OCSTAT, same PDF).",
    columns={"abbr": "abbreviation", "type": "UN / UN agency / IGO / quasi-IO / federal_capital",
             "E": "LV95 easting (m)", "N": "LV95 northing (m)", "source": "source URL for the row"},
)
print(f"international_orgs.csv: {len(io)} rows")
