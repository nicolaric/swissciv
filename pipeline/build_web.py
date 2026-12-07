"""SwissCiv: reconcile every processed dataset onto the hex grid and write the web data (web/data/*.json).

Run: uv run python -I pipeline/build_web.py
All conversions from statistics into "Civ" concepts are rule-based and documented in RULES below.
"""
import json
import warnings
warnings.filterwarnings('ignore')
import math
import re
from datetime import date
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "data/processed"
OUT = ROOT / "web/data"
OUT.mkdir(parents=True, exist_ok=True)
R = 1500.0
E0, N0 = 2480000.0, 1070000.0
HEX_KM2 = 1.5 * math.sqrt(3) * (R / 1000) ** 2

CANTONS = ["ZH", "BE", "LU", "UR", "SZ", "OW", "NW", "GL", "ZG", "FR", "SO", "BS", "BL", "SH", "AR", "AI", "SG", "GR", "AG", "TG", "TI", "VD", "VS", "NE", "GE", "JU"]
# Border colour and banner text colour, loosely after each canton's coat of arms but kept distinguishable on the map.
CIV_COL = {
    "ZH": ("#2a6fc9", "#ffffff"), "BE": ("#c62828", "#ffd54f"), "LU": ("#64b5f6", "#ffffff"), "UR": ("#fbc02d", "#111111"),
    "SZ": ("#b71c1c", "#ffffff"), "OW": ("#ff7043", "#ffffff"), "NW": ("#8e0000", "#ffffff"), "GL": ("#d81b60", "#111111"),
    "ZG": ("#4dd0e1", "#0b3a66"), "FR": ("#212121", "#ffffff"), "SO": ("#ff8a80", "#ffffff"), "BS": ("#5d5d5d", "#ffffff"),
    "BL": ("#ad1457", "#ffffff"), "SH": ("#c0ca33", "#111111"), "AR": ("#90a4ae", "#111111"), "AI": ("#455a64", "#ffffff"),
    "SG": ("#2e7d32", "#ffffff"), "GR": ("#78909c", "#0d47a1"), "AG": ("#3949ab", "#ffffff"), "TG": ("#7cb342", "#ffffff"),
    "TI": ("#e57373", "#0d47a1"), "VD": ("#00897b", "#ffffff"), "VS": ("#ff5252", "#ffffff"), "NE": ("#66bb6a", "#c62828"),
    "GE": ("#ffb300", "#c62828"), "JU": ("#8d6e63", "#ffffff")}
CAPITALS = {"ZH": "Zürich", "BE": "Bern", "LU": "Luzern", "UR": "Altdorf (UR)", "SZ": "Schwyz", "OW": "Sarnen", "NW": "Stans",
            "GL": "Glarus", "ZG": "Zug", "FR": "Fribourg", "SO": "Solothurn", "BS": "Basel", "BL": "Liestal", "SH": "Schaffhausen",
            "AR": "Herisau", "AI": "Appenzell", "SG": "St. Gallen", "GR": "Chur", "AG": "Aarau", "TG": "Frauenfeld", "TI": "Bellinzona",
            "VD": "Lausanne", "VS": "Sion", "NE": "Neuchâtel", "GE": "Genève", "JU": "Delémont"}
LANG_LABEL = {"de": "Deutschsprachig", "fr": "Französischsprachig", "it": "Italienischsprachig", "rm": "Rätoromanischsprachig"}
LANG_NAME = {"de": "Deutsch", "fr": "Französisch", "it": "Italienisch", "rm": "Rätoromanisch"}
# All display text is German (Swiss Standard German: "ss", never "ß"); see docs/GLOSSAR_DE.md.
PARTY_DE = {"GPS": "Grüne", "other": "Übrige"}
# Short German titles for the lens list; the full official title (votes_index.title_de) goes into the description.
VOTE_SHORT_DE = {
    5470: "«Gegen den Bau von Minaretten»", 5800: "«Gegen Masseneinwanderung»", 6010: "«Für ein bedingungsloses Grundeinkommen»",
    6120: "Energiegesetz (EnG)", 6310: "Begrenzungsinitiative", 6350: "Beschaffung neuer Kampfflugzeuge", 6440: "CO2-Gesetz",
    6500: "Covid-19-Gesetz (Änderung)", 6600: "AHV 21", 6650: "13. AHV-Rente", 6360: "Konzernverantwortungsinitiative",
}
UNI_TYPE_DE = {"cantonal_university": "Kantonale Universität", "federal_institute_of_technology": "Eidgenössische Technische Hochschule",
               "university_of_applied_sciences": "Fachhochschule", "university_of_teacher_education": "Pädagogische Hochschule",
               "university_institute": "Universitäres Institut"}
AIRPORT_CAT_DE = {"national airport": "Landesflughafen", "regional airport": "Regionalflugplatz", "military air base": "Militärflugplatz",
                  "airfield (civil/military)": "Flugplatz (zivil/militärisch)", "military airfield (inactive jets) / civil": "Militärflugplatz (ohne Jetbetrieb) / zivil",
                  "military air base (helicopters)": "Militärflugplatz (Helikopter)"}
MIL_TYPE_DE = {"firing_range": "Schiessplatz", "river_crossing_point": "Übersetzstelle", "exercise_area": "Übungsplatz",
               "training_area_waffenplatz": "Waffenplatz", "training_area": "Waffenplatz", "logistics_centre": "Logistikcenter", "air_base": "Militärflugplatz",
               "recruitment_centre": "Rekrutierungszentrum", "special_facility": "Spezialanlage"}
IO_TYPE_DE = {"IGO": "Zwischenstaatliche Organisation", "UN agency": "UNO-Sonderorganisation", "quasi-IO": "Quasi-internationale Organisation",
              "UN": "UNO", "UN-related": "UNO-nahe Organisation", "federal_capital": "Bundessitz"}
IO_NAME_DE = {
    "United Nations Office at Geneva (Palais des Nations)": "Büro der Vereinten Nationen in Genf (Palais des Nations)",
    "International Labour Organization": "Internationale Arbeitsorganisation", "World Health Organization": "Weltgesundheitsorganisation",
    "International Telecommunication Union": "Internationale Fernmeldeunion", "World Meteorological Organization": "Weltorganisation für Meteorologie",
    "World Intellectual Property Organization": "Weltorganisation für geistiges Eigentum",
    "International Union for the Protection of New Varieties of Plants": "Internationaler Verband zum Schutz von Pflanzenzüchtungen",
    "International Bureau of Education (UNESCO)": "Internationales Erziehungsbüro (UNESCO)", "World Trade Organization": "Welthandelsorganisation",
    "European Organization for Nuclear Research": "Europäische Organisation für Kernforschung", "European Free Trade Association": "Europäische Freihandelsassoziation",
    "International Organization for Migration": "Internationale Organisation für Migration", "Inter-Parliamentary Union": "Interparlamentarische Union",
    "International Civil Defence Organisation": "Internationale Zivilschutzorganisation", "South Centre": "Südzentrum (South Centre)",
    "Global Fund to Fight AIDS, Tuberculosis and Malaria": "Globaler Fonds zur Bekämpfung von Aids, Tuberkulose und Malaria",
    "Gavi, the Vaccine Alliance": "Gavi, die Impfallianz", "International Committee of the Red Cross": "Internationales Komitee vom Roten Kreuz",
    "International Federation of Red Cross and Red Crescent Societies": "Internationale Föderation der Rotkreuz- und Rothalbmondgesellschaften",
    "Federal Palace (Swiss parliament and government)": "Bundeshaus (Parlament und Regierung)",
}
HYD_TYPE_DE = {"run-of-river": "Laufkraftwerk", "storage": "Speicherkraftwerk", "pumped storage (mixed)": "Pumpspeicherkraftwerk (gemischt)",
               "pure pumped storage": "reines Pumpspeicherkraftwerk"}
UNESCO_TYPE_DE = {"cultural": "Kulturerbe", "natural": "Naturerbe"}
UNESCO_NAME_DE = {  # official German names (BAK / UNESCO-Kommission)
    "Abbey of St Gall": "Stiftsbezirk St. Gallen", "Benedictine Convent of St John at Müstair": "Benediktinerinnenkloster St. Johann in Müstair",
    "La Chaux-de-Fonds / Le Locle, Watchmaking Town Planning": "La Chaux-de-Fonds / Le Locle, Stadtlandschaft Uhrenindustrie",
    "Lavaux, Vineyard Terraces": "Lavaux, Weinbergterrassen", "Old City of Berne": "Altstadt von Bern",
    "Prehistoric Pile Dwellings around the Alps": "Prähistorische Pfahlbauten um die Alpen",
    "Rhaetian Railway in the Albula / Bernina Landscapes": "Rhätische Bahn in der Landschaft Albula/Bernina",
    "The Architectural Work of Le Corbusier, an Outstanding Contribution to the Modern Movement": "Das architektonische Werk von Le Corbusier",
    "Three Castles, Defensive Wall and Ramparts of the Market-Town of Bellinzona": "Drei Burgen sowie Wehrmauern und Befestigungen von Bellinzona",
    "Ancient and Primeval Beech Forests of the Carpathians and Other Regions of Europe": "Alte Buchenwälder und Buchenurwälder der Karpaten und anderer Regionen Europas",
    "Monte San Giorgio": "Monte San Giorgio", "Swiss Alps Jungfrau-Aletsch": "Schweizer Alpen Jungfrau-Aletsch",
    "Swiss Tectonic Arena Sardona": "Tektonikarena Sardona",
}
TUNNEL_NAME_DE = {
    "Gotthard Base Tunnel": "Gotthard-Basistunnel", "Lötschberg Base Tunnel": "Lötschberg-Basistunnel", "Ceneri Base Tunnel": "Ceneri-Basistunnel",
    "Gotthard Rail Tunnel (summit)": "Gotthard-Scheiteltunnel (Bahn)", "Simplon Tunnel": "Simplontunnel", "Lötschberg Tunnel (summit)": "Lötschberg-Scheiteltunnel",
    "Furka Base Tunnel": "Furka-Basistunnel", "Vereina Tunnel": "Vereinatunnel", "Albula Tunnel": "Albulatunnel",
    "Gotthard Road Tunnel": "Gotthard-Strassentunnel", "San Bernardino Tunnel": "San-Bernardino-Tunnel", "Great St Bernard Tunnel": "Grosser-St.-Bernhard-Tunnel",
}
KGS_CAT_DE = {"other": "Übrige", "faith": "Sakralbauten", "castle": "Burgen & Schlösser", "archaeology": "Archäologie", "museum_collection": "Museen & Sammlungen"}
POWER_CAT_DE = {"hydro": "Wasserkraft", "other_renewable": "Übrige erneuerbare", "fossil": "Fossil", "nuclear": "Kernenergie"}
AC_COL_DE = {"crossing": "Übergang", "mode": "Verkehrsträger", "location": "Standort", "heavy_goods_vehicles_2024": "Lastwagen 2024",
             "heavy_goods_vehicles_2025": "Lastwagen 2025", "rail_net_tonnes_2024": "Bahn Netto-t 2024", "rail_wagonload_tonnes_2024": "Wagenladungsverkehr t 2024",
             "rail_combined_tonnes_2024": "Kombinierter Verkehr t 2024", "rail_rolling_highway_tonnes_2024": "Rollende Landstrasse t 2024",
             "rail_net_tonnes_2025": "Bahn Netto-t 2025"}
AC_NAME_DE = {"Gotthard (road)": "Gotthard (Strasse)", "San Bernardino (road)": "San Bernardino (Strasse)", "Simplon (road)": "Simplon (Strasse)",
              "Great St Bernard (road)": "Grosser St. Bernhard (Strasse)", "Gotthard axis (rail)": "Gotthardachse (Bahn)",
              "Lötschberg-Simplon axis (rail)": "Lötschberg-Simplon-Achse (Bahn)"}
AC_MODE_DE = {"road": "Strasse", "rail": "Bahn"}


LAKE_NAME_DE = {"Lac Léman": "Genfersee", "Lac de Neuchâtel": "Neuenburgersee", "Lago di Lugano": "Luganersee", "Lac de la Gruyère": "Greyerzersee",
                "Lac de Morat": "Murtensee", "Lac de Bienne": "Bielersee"}


def ord_de(n, adj):
    """German ordinal adjective: ord_de(1, 'höchster') -> 'Höchster', ord_de(3, 'höchster') -> 'Dritthöchster'."""
    pre = {1: "", 2: "Zweit", 3: "Dritt", 4: "Viert", 5: "Fünft", 6: "Sechst", 7: "Siebt", 8: "Acht", 9: "Neunt", 10: "Zehnt"}.get(n)
    return adj[:1].upper() + adj[1:] if pre == "" else (pre + adj if pre else f"{n}.-{adj}")


def nf(x, d=0):
    """Swiss number format: 1’234’567.8 (apostrophe U+2019 as thousands separator)."""
    return f"{x:,.{d}f}".replace(",", "’")


def log(*a):
    print(*a, flush=True)


def rd(x, n=2):
    if x is None:
        return None
    try:
        if isinstance(x, (float, np.floating)) and not np.isfinite(x):
            return None
    except TypeError:
        return x
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        v = round(float(x), n)
        return int(v) if v == int(v) and abs(v) < 1e15 else v
    return x


def col_list(a, n=2):
    return [rd(v, n) for v in (a.tolist() if hasattr(a, "tolist") else a)]


def read_meta(stem):
    f = P / f"{stem}.meta.json"
    return json.loads(f.read_text()) if f.exists() else {}


# ---------------------------------------------------------------- grid & hex lookup
grid = pd.read_parquet(P / "grid.parquet")
NH = len(grid)
tree = cKDTree(np.c_[grid.E.values, grid.N.values])


def to_hex(E, N, maxd=R * 1.05):
    """Index of the hex containing each point (Voronoi of hex centres == the hexes). -1 if off the map."""
    E = np.asarray(E, float)
    N = np.asarray(N, float)
    ok = np.isfinite(E) & np.isfinite(N)
    out = np.full(len(E), -1, int)
    if ok.any():
        d, i = tree.query(np.c_[E[ok], N[ok]])
        i[d > maxd] = -1
        out[ok] = i
    return out


def hex_sum(idx, vals):
    m = idx >= 0
    return np.bincount(idx[m], weights=np.asarray(vals, float)[m], minlength=NH)


canton_codes = CANTONS
grid["canton_i"] = grid.canton.map({c: i for i, c in enumerate(CANTONS)})

# ---------------------------------------------------------------- municipalities & number reconciliation
munis = gpd.read_file(P / "municipalities.gpkg")
munis["bfs_nr"] = munis.bfs_nr.astype(int)
CUR = set(munis.bfs_nr)
mut = pd.read_csv(P / "municipality_mutations.csv")
old2new = dict(zip(mut.old_bfs_nr, mut.bfs_nr))
lk = pd.read_csv(P / "bfs_lookup.csv").dropna(subset=["bfs_nr_current"])
for a, b in zip(lk.bfs_nr, lk.bfs_nr_current):
    old2new.setdefault(int(a), int(b))
for b in CUR:
    old2new[b] = b


def cur_nr(s):
    return s.map(lambda x: old2new.get(int(x)) if pd.notna(x) else None)


def to_current(df, sums=(), means=(), weight=None, key="bfs_nr"):
    """Aggregate a municipality table keyed by (possibly old) BFS numbers to today's municipalities."""
    d = df.copy()
    if "bfs_nr_current" in d.columns:
        d["_c"] = d.bfs_nr_current.where(d.bfs_nr_current.notna(), cur_nr(d[key]))
    else:
        d["_c"] = cur_nr(d[key])
    d = d[d._c.notna()]
    d["_c"] = d._c.astype(int)
    out = pd.DataFrame(index=sorted(d._c.unique()))
    g = d.groupby("_c")
    for c in sums:
        if c in d.columns:
            out[c] = g[c].sum(min_count=1)
    for c in means:
        if c not in d.columns:
            continue
        if weight is not None and weight in d.columns:
            w = d[weight].fillna(0).clip(lower=0) + 1e-9
            num = (d[c] * w).groupby(d._c).sum(min_count=1)
            den = w.where(d[c].notna()).groupby(d._c).sum()
            out[c] = num / den.replace(0, np.nan)
        else:
            out[c] = g[c].mean()
    out.index.name = "bfs_nr"
    return out


M = munis[["bfs_nr", "name", "canton", "district_nr", "pop_sb3d", "area_km2"]].set_index("bfs_nr").copy()
rp = munis.set_index("bfs_nr").geometry.representative_point()
cent = munis.set_index("bfs_nr").geometry.centroid
M["E"], M["N"] = rp.x.round(0), rp.y.round(0)
districts = gpd.read_file(P / "districts.gpkg")
M["district_name"] = M.district_nr.map(dict(zip(districts.district_nr, districts.name)))
M = M.rename(columns={"pop_sb3d": "pop"})
log("municipalities", len(M), "pop", M["pop"].sum())

# ---------------------------------------------------------------- hectare data
gi = grid  # alias
log("statpop…")
sp = pd.read_parquet(P / "statpop_ha.parquet")
ix = to_hex(sp.E + 50, sp.N + 50)
H = pd.DataFrame(index=range(NH))
for c in ["pop", "age_0_19", "age_20_64", "age_65p", "swiss", "foreign", "born_abroad", "households", "hh_1p"]:
    H[c] = hex_sum(ix, sp[c].fillna(0))
log("statent…")
st = pd.read_parquet(P / "statent_ha.parquet")
ix = to_hex(st.E + 50, st.N + 50)
jobcols = [c for c in st.columns if c.startswith("jobs") or c.startswith("fte")] + ["establishments"]
for c in jobcols:
    H[c] = hex_sum(ix, st[c].fillna(0))
del st, sp

# ---------------------------------------------------------------- land cover (Arealstatistik, 100 m sample points)
log("arealstatistik…")
ar = pd.read_parquet(P / "arealstatistik.parquet", columns=["E", "N", "AS_72"])
ix = to_hex(ar.E + 50, ar.N + 50)
LC_GROUPS = [
    ("Gebäude & Strassen", "#b8a99a", list(range(1, 24)) + [26, 27, 29, 30, 34, 35, 36]),
    ("Ackerland", "#d9c36a", [40, 41]),
    ("Wiesen & Weiden", "#86b95b", [42, 43, 44]),
    ("Alpweiden", "#a7a86e", [45, 46, 47, 48, 49]),
    ("Obstanlagen & Reben", "#9c4a8a", [37, 38, 39]),
    ("Wald", "#2f6a2a", list(range(50, 61))),
    ("Gewässer", "#3f86c4", [61, 62, 63]),
    ("Feuchtgebiete", "#4e9a8a", [67]),
    ("Fels & Geröll", "#8a8580", [64, 65, 66, 68, 69, 70, 71]),
    ("Gletscher & Firn", "#dbeef7", [72]),
    ("Parks, Sport, Abbau", "#7aa07a", [24, 25, 28, 31, 32, 33]),
]
code2grp = {}
for k, (_, _, codes) in enumerate(LC_GROUPS):
    for c in codes:
        code2grp[c] = k
grp = ar.AS_72.map(code2grp).fillna(len(LC_GROUPS) - 1).astype(int).values
m = ix >= 0
cnt = np.zeros((NH, len(LC_GROUPS)))
np.add.at(cnt, (ix[m], grp[m]), 1)
npts = cnt.sum(1)
share = cnt / np.maximum(npts[:, None], 1)
# individual classes we need
def cls_share(codes):
    sel = m & ar.AS_72.isin(codes).values
    return np.bincount(ix[sel], minlength=NH) / np.maximum(npts, 1)

S_vine = cls_share([39]); S_orch = cls_share([37, 38]); S_quarry = cls_share([28]); S_arable = cls_share([41])
S_ind = cls_share([1, 2]); S_res = cls_share([3, 4, 5, 6, 7, 8]); S_wet = cls_share([67]); S_lake = cls_share([61])
S_alp = share[:, 3]; S_forest = share[:, 5]; S_water = share[:, 6]; S_rock = share[:, 8]; S_glac = share[:, 9]
S_urban = share[:, 0]; S_meadow = share[:, 2]; S_agri = share[:, 1] + share[:, 2] + share[:, 3] + share[:, 4]
# lake-only hexes outside sampled area: treat as water
nosample = npts < 5
del ar

# ---------------------------------------------------------------- elevation
log("dem…")
with rasterio.open(P / "dem.tif") as ds:
    z = ds.read(1).astype("float32")
    tr = ds.transform
    nod = ds.nodata
rows, cols = np.indices(z.shape)
xs = tr.c + (cols + 0.5) * tr.a
ys = tr.f + (rows + 0.5) * tr.e
zv = z.ravel()
ok = zv != nod
ixz = to_hex(xs.ravel()[ok], ys.ravel()[ok])
zz = zv[ok]
mm = ixz >= 0
n_c = np.bincount(ixz[mm], minlength=NH)
s1 = np.bincount(ixz[mm], weights=zz[mm], minlength=NH)
s2 = np.bincount(ixz[mm], weights=zz[mm].astype("float64") ** 2, minlength=NH)
elev = s1 / np.maximum(n_c, 1)
elev_sd = np.sqrt(np.maximum(s2 / np.maximum(n_c, 1) - elev ** 2, 0))
elev_max = np.full(NH, -1e9)
np.maximum.at(elev_max, ixz[mm], zz[mm])
del z, rows, cols, xs, ys, zv
log("elev range", elev.min(), elev.max())

# ---------------------------------------------------------------- terrain classification
t = np.zeros(NH, int)  # 0 grassland
t[(S_arable >= 0.22) & (elev < 1000)] = 1  # plains = arable farmland
t[(elev >= 1600)] = 2  # tundra = alpine pasture belt
mount = ((elev >= 2350) | ((elev >= 1700) & (S_rock + S_glac >= 0.45)) | ((elev_sd >= 330) & (elev >= 1400)))
t[mount] = 6
t[(S_glac >= 0.45)] = 5
t[(S_water >= 0.5) | (nosample & (S_water >= 0.3))] = 4
t[(t == 6) & (elev >= 3000) & (S_glac >= 0.25)] = 5
hill = ((elev_sd >= 75) | (elev >= 1000)) & (t != 4) & (t != 6)
feat = np.zeros(NH, int)
feat[(S_forest >= 0.45) & (t != 4) & (t != 5) & (t != 6)] = 1
feat[(S_wet >= 0.08) & (feat == 0) & (t != 4)] = 2
log("terrain counts", np.bincount(t, minlength=7), "hills", hill.sum(), "woods", (feat == 1).sum())

# ---------------------------------------------------------------- rivers
rivers = gpd.read_file(P / "rivers.gpkg")
rv = rivers[(rivers.klasse <= 5) & (~rivers.in_lake.astype(bool))] if "klasse" in rivers else rivers
river_flag = np.zeros(NH, int)
river_name = [""] * NH
for _, rr in rv.sort_values("klasse", ascending=False).iterrows():
    geom = rr.geometry
    L = geom.length
    pts = [geom.interpolate(d) for d in np.arange(0, L, 500)]
    if not pts:
        continue
    hx = to_hex([p.x for p in pts], [p.y for p in pts])
    for h in set(hx[hx >= 0].tolist()):
        river_flag[h] = 1
        river_name[h] = rr["name"] or river_name[h]

# ---------------------------------------------------------------- municipality tables → current numbers
log("municipality tables…")
tot = pd.read_csv(P / "statent_municipality_total.csv")
TOT = to_current(tot, sums=["workplaces", "jobs", "fte", "jobs_s1", "jobs_s2", "jobs_s3", "fte_s1", "fte_s2", "fte_s3"])
M = M.join(TOT)

tax = pd.read_csv(P / "taxable_income_municipality.csv")
TAX = to_current(tax, sums=["taxpayers", "net_income_chf", "taxable_income_chf", "tax_yield_chf", "n_netinc_200-500k", "n_netinc_500k-1m", "n_netinc_1m+", "all_tax_yield_chf"])
TAX["net_income_per_taxpayer"] = TAX.net_income_chf / TAX.taxpayers
TAX["taxable_income_per_taxpayer"] = TAX.taxable_income_chf / TAX.taxpayers
TAX["tax_yield_per_capita_fedtax"] = TAX.all_tax_yield_chf
TAX["millionaire_share_pct"] = 100 * TAX["n_netinc_1m+"] / TAX.taxpayers
TAX["high_income_share_pct"] = 100 * (TAX["n_netinc_200-500k"] + TAX["n_netinc_500k-1m"] + TAX["n_netinc_1m+"]) / TAX.taxpayers
M = M.join(TAX[["taxpayers", "net_income_per_taxpayer", "taxable_income_per_taxpayer", "all_tax_yield_chf", "millionaire_share_pct", "high_income_share_pct"]])
M["fed_tax_per_capita"] = M.all_tax_yield_chf / M["pop"]

por = pd.read_csv(P / "gemeinden_portraits.csv")
pmeans = ["pop_change_pct", "foreigners_pct", "age_0_19_pct", "age_20_64_pct", "age_65p_pct", "birth_rate_permille", "death_rate_permille",
          "marriage_rate_permille", "divorce_rate_permille", "household_size", "settlement_area_pct", "agricultural_area_pct", "forest_pct",
          "unproductive_area_pct", "new_dwellings_per_1000", "social_assistance_rate_pct"]
POR = to_current(por, means=pmeans, weight="pop")
M = M.join(POR)

agri = pd.read_csv(P / "agriculture_municipality.csv")
AG = to_current(agri, sums=["farms", "employees", "agri_area_ha", "arable_area_ha", "grassland_ha", "permanent_crops_ha", "cattle", "horses", "sheep", "goats", "pigs", "poultry", "organic_farms", "organic_agri_area_ha"])
AG["organic_share_pct"] = 100 * AG.organic_agri_area_ha / AG.agri_area_ha
M = M.join(AG.rename(columns={"employees": "farm_workers"}))

vac = pd.read_csv(P / "vacancy_municipality.csv")
M = M.join(to_current(vac, sums=["vacant"], means=["vacancy_rate_pct"]))

tour = pd.read_csv(P / "tourism_municipality.csv")
M = M.join(to_current(tour, sums=["establishments", "beds", "arrivals", "overnight_stays", "overnight_stays_foreign"], means=["bed_occupancy_pct"]).add_prefix("hotel_"))

pw = pd.read_csv(P / "power_by_municipality.csv")
pcols = [c for c in pw.columns if c.endswith("_kw")] + ["n_plants", "n_solar"]
M = M.join(to_current(pw, sums=pcols).add_prefix("power_"))

lang = pd.read_csv(P / "languages_municipality.csv").set_index("bfs_nr")
M = M.join(lang[["main_language", "vz2000_de_pct", "vz2000_fr_pct", "vz2000_it_pct", "vz2000_rm_pct", "vz2000_other_pct", "district_en_pct"]])
M["lang"] = M.main_language
el = pd.read_csv(P / "elections_nr2023_municipality.csv")
PARTIES = ["SVP", "SP", "FDP", "Mitte", "GPS", "GLP", "EVP", "EDU", "Lega", "MCR", "other"]
EL = to_current(el, means=PARTIES + ["turnout"], weight="electorate")
M = M.join(EL.add_prefix("nr23_"))
votes = pd.read_csv(P / "votes_municipality.csv")
vidx = pd.read_csv(P / "votes_index.csv")
VOTES = {}
for vid, g in votes.groupby("vote_id"):
    VOTES[vid] = to_current(g, means=["yes_pct", "turnout_pct"], weight="electorate")
edu = pd.read_csv(P / "education_district.csv")
M = M.join(edu.set_index("district_id")[["tertiary_pct", "compulsory_only_pct"]], on="district_nr")
M = M.rename(columns={"tertiary_pct": "tertiary_pct_district", "compulsory_only_pct": "compulsory_only_pct_district"})

# hectare aggregates by municipality (via hex → municipality is too coarse; use point-in-polygon on hectare centres)
log("hectare → municipality…")
def ha_to_muni(path, cols):
    d = pd.read_parquet(path, columns=["E", "N"] + cols)
    g = gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d.E + 50, d.N + 50), crs=2056)
    j = gpd.sjoin(g, munis[["bfs_nr", "geometry"]], how="inner", predicate="within")
    return j.groupby("bfs_nr")[cols].sum()

SPM = ha_to_muni(P / "statpop_ha.parquet", ["pop", "age_65p", "age_0_19", "foreign", "born_abroad", "hh_1p", "households"])
M["statpop_pop"] = SPM["pop"]
M["age_65p_pct_2025"] = 100 * SPM.age_65p / SPM["pop"]
M["age_0_19_pct_2025"] = 100 * SPM.age_0_19 / SPM["pop"]
M["foreign_pct_2025"] = 100 * SPM.foreign / SPM["pop"]
M["born_abroad_pct"] = 100 * SPM.born_abroad / SPM["pop"]
M["single_households_pct"] = 100 * SPM.hh_1p / SPM.households

# NOGA divisions per municipality
noga = pd.read_csv(P / "statent_municipality_noga.csv")
noga["_c"] = cur_nr(noga.bfs_nr)
noga = noga.dropna(subset=["_c"])
noga["_c"] = noga._c.astype(int)
NG = noga.pivot_table(index="_c", columns="noga2", values="jobs", aggfunc="sum").fillna(0)
NG.index.name = "bfs_nr"
labels = pd.read_csv(P / "noga_labels.csv")
noga_sec = dict(zip(labels.noga2, labels.noga_section))
noga_lab = dict(zip(labels.noga2, labels.label_de))

# derived
M["pop_density"] = M["pop"] / M.area_km2
M["jobs_per_resident"] = M.jobs / M["pop"]
M["jobs_density"] = M.jobs / M.area_km2

# GDP: canton GDP split by full-time equivalents
gdp = pd.read_csv(P / "gdp_canton.csv")
gl = gdp[gdp.year == gdp.year.max()].set_index("canton")
GDP_YEAR = int(gdp.year.max())
fte_canton = M.groupby("canton").fte.sum()
gdp_per_fte = (gl.gdp_mchf.reindex(CANTONS) / fte_canton.reindex(CANTONS))
M["gdp_mchf"] = M.fte * M.canton.map(gdp_per_fte)
M["gdp_per_capita"] = M.gdp_mchf * 1e6 / M["pop"]

unemp = pd.read_csv(P / "unemployment.csv").set_index("canton")
M["unemployment_canton_pct"] = M.canton.map(unemp.unemployment_rate_pct)
rel = pd.read_csv(P / "religion_canton.csv").set_index("canton")
for c in ["catholic", "reformed", "muslim", "none"]:
    M[f"{c}_canton_pct"] = M.canton.map(rel[f"{c}_pct"])

# ---------------------------------------------------------------- point datasets
log("points…")
kgs = pd.read_csv(P / "kgs.csv")
kgs = kgs.dropna(subset=["E", "N"])
kgs["hex"] = to_hex(kgs.E, kgs.N)
kg = gpd.sjoin(gpd.GeoDataFrame(kgs, geometry=gpd.points_from_xy(kgs.E, kgs.N), crs=2056), munis[["bfs_nr", "geometry"]], how="left", predicate="within")
kgs["bfs_nr"] = kg.bfs_nr.values
def kcount(cat=None, catg=None):
    d = kgs
    if cat:
        d = d[d.category == cat]
    if catg:
        d = d[d.game_category.isin(catg)]
    return d
for name, cat, catg in [("kgs_a", "A", None), ("kgs_b", "B", None), ("kgs_faith_a", "A", ["faith"]), ("kgs_faith", None, ["faith"]),
                        ("kgs_castles", None, ["castle"]), ("kgs_museums", None, ["museum_collection"]), ("kgs_archaeology", None, ["archaeology"])]:
    d = kcount(cat, catg)
    H[name] = np.bincount(d.hex[d.hex >= 0], minlength=NH)
    M[name] = d.groupby("bfs_nr").size()

uni = pd.read_csv(P / "universities.csv")
uni["hex"] = to_hex(uni.E, uni.N)
uni["bfs_nr"] = gpd.sjoin(gpd.GeoDataFrame(uni, geometry=gpd.points_from_xy(uni.E, uni.N), crs=2056), munis[["bfs_nr", "geometry"]], how="left", predicate="within").bfs_nr.values
H["students"] = hex_sum(uni.hex.values, uni.students.fillna(0))
M["students"] = uni.groupby("bfs_nr").students.sum()

pp = pd.read_csv(P / "power_plants.csv")
pp["hex"] = to_hex(pp.E, pp.N)
H["power_mw"] = hex_sum(pp.hex.values, pp.capacity_kw.fillna(0) / 1000)
hyd = pd.read_csv(P / "hydropower.csv")
hyd["hex"] = to_hex(hyd.E, hyd.N)
H["hydro_gwh"] = hex_sum(hyd.hex.values, hyd.production_gwh.fillna(0))
nuc = pd.read_csv(P / "nuclear.csv")
dams = pd.read_csv(P / "dams.csv")
stations = pd.read_csv(P / "stations.csv")
stations["hex"] = to_hex(stations.E, stations.N)
H["rail_pax"] = hex_sum(stations.hex.values, stations.pax_daily_avg.fillna(0))
H["rail_stations"] = np.bincount(stations[(stations.is_rail == True) & (stations.hex >= 0)].hex, minlength=NH)  # noqa: E712
M["rail_pax_daily"] = stations.groupby("bfs_nr").pax_daily_avg.sum(min_count=1)
M["pt_stops"] = stations.groupby("bfs_nr").size()
airports = pd.read_csv(P / "airports.csv")
ports = pd.read_csv(P / "ports.csv")
mil = pd.read_csv(P / "military.csv")
mil["hex"] = to_hex(mil.E, mil.N)
H["military_sites"] = np.bincount(mil.hex[mil.hex >= 0], minlength=NH)
io = pd.read_csv(P / "international_orgs.csv")
unesco = pd.read_csv(P / "unesco.csv")
peaks = pd.read_csv(P / "peaks.csv")
glaciers = gpd.read_file(P / "glaciers.gpkg")
lakes = gpd.read_file(P / "lakes.gpkg")
parks = gpd.read_file(P / "parks.gpkg")
cable = pd.read_csv(P / "cableways.csv")
cable["hex"] = to_hex(cable.E, cable.N)
H["cableways"] = np.bincount(cable.hex[cable.hex >= 0], minlength=NH)

eq = pd.read_csv(P / "earthquakes.csv")
eq_i = eq[(eq.magnitude >= 2.0) & (eq.time >= "1975")]
eq_tree = cKDTree(np.c_[eq_i.E, eq_i.N])
H["quakes_15km"] = [len(x) for x in eq_tree.query_ball_point(np.c_[grid.E, grid.N], 15000)]
big = eq[eq.magnitude >= 4.0]
bt = cKDTree(np.c_[big.E, big.N])
mx = np.zeros(NH)
for h, lst in enumerate(bt.query_ball_point(np.c_[grid.E, grid.N], 25000)):
    if lst:
        mx[h] = big.magnitude.values[lst].max()
H["max_quake_25km"] = np.where(mx > 0, mx, np.nan)
av = pd.read_csv(P / "avalanche_accidents.csv").dropna(subset=["E", "N"])
av["hex"] = to_hex(av.E, av.N)
H["avalanche_dead"] = hex_sum(av.hex.values, av.dead.fillna(0))
H["avalanche_accidents"] = np.bincount(av.hex[av.hex >= 0], minlength=NH)

clim = pd.read_csv(P / "climate_normals.csv")
def idw(df, col, lapse=None, k=6):
    d = df.dropna(subset=[col, "E", "N"])
    v = d[col].values.astype(float)
    if lapse is not None:
        v = v + lapse * d.elevation_m.values  # reduce to sea level
    tr = cKDTree(np.c_[d.E, d.N])
    dist, ii = tr.query(np.c_[grid.E, grid.N], k=min(k, len(d)))
    w = 1 / np.maximum(dist, 500) ** 2
    out = (v[ii] * w).sum(1) / w.sum(1)
    if lapse is not None:
        out = out - lapse * elev
    return out
H["temp_c"] = idw(clim, "temp_mean_c", lapse=0.0055)
H["precip_mm"] = idw(clim, "precip_mm")
H["sunshine_h"] = idw(clim, "sunshine_h")
H["frost_days"] = idw(clim, "frost_days")

# per-hex municipality-level joins
hm = grid.bfs_nr.values
def by_muni(series):
    return pd.Series(hm).map(series).values

# ---------------------------------------------------------------- GDP per hex & yields
hex_canton = grid.canton.values
H["gdp_mchf"] = H.fte * pd.Series(hex_canton).map(gdp_per_fte).values
nat_share = {}

def clip_int(x, lo=0, hi=12):
    return np.clip(np.round(np.nan_to_num(x)), lo, hi).astype(int)

base_food = np.array([2, 1, 1, 0, 1, 0, 0])[t]
base_prod = np.array([0, 1, 0, 0, 0, 0, 1])[t]
food = base_food + (S_agri >= 0.5) + (S_arable >= 0.3) + ((S_vine + S_orch) >= 0.08)
prod = base_prod + hill.astype(int) + (feat == 1) + clip_int(np.log2(1 + H.jobs_s2 / 250), 0, 5) + (H.power_mw >= 10) + (H.power_mw >= 300)
gold = clip_int(np.log2(1 + H.gdp_mchf / 25), 0, 10) + river_flag * (t != 6)
sci_raw = H.jobs_n72_research_development + 0.25 * H.jobs_P_education + 0.2 * H.students
sci = clip_int(np.log2(1 + sci_raw / 60), 0, 10)
cult_raw = 3 * H.kgs_a + 0.7 * H.kgs_b + H.jobs_R_arts_entertainment / 60
cult = clip_int(np.log2(1 + cult_raw), 0, 8)
faith_raw = 3 * H.kgs_faith_a + (H.kgs_faith - H.kgs_faith_a)
faith = clip_int(np.log2(1 + faith_raw), 0, 6)
YIELDS = dict(food=food.astype(int), prod=np.asarray(prod, int), gold=gold, sci=sci, cult=cult, faith=faith)

# improvements & resources
imp = np.zeros(NH, int)
imp[(S_meadow >= 0.35)] = 2
imp[(S_arable >= 0.3)] = 1
imp[(S_alp >= 0.3)] = 6
imp[(S_orch >= 0.08)] = 4
imp[(S_vine >= 0.06)] = 3
imp[(S_quarry >= 0.03)] = 5
urb = S_urban >= 0.3
imp[urb] = np.where(S_ind[urb] > 0.25 * S_res[urb] + 0.04, 8, 7)
imp[t == 4] = 0

# cattle density estimate per hex = municipal cattle spread over its grassland sample points
grass_pts = (share[:, 2] + share[:, 3]) * npts
muni_grass = pd.Series(grass_pts).groupby(hm).sum()
cattle_hex = by_muni(M.cattle) * grass_pts / np.maximum(pd.Series(hm).map(muni_grass).values, 1)
H["cattle_est"] = np.nan_to_num(cattle_hex)
res = np.full(NH, -1)
land = (t != 4)
cheese = land & (S_alp >= 0.4) & (elev >= 1200) & (elev <= 2300)
cattle_r = land & (H.cattle_est >= np.nanpercentile(H.cattle_est[H.cattle_est > 0], 90))
wheat = land & (S_arable >= 0.45)
timber = land & (S_forest >= 0.75)
shore = np.array([any(0 <= j < NH for j in []) for _ in range(0)])  # placeholder (computed below)
# shoreline lake tiles: lake hex with a land neighbour
key = {(q, r): i for i, (q, r) in enumerate(zip(grid.q, grid.r))}
DIRS = [(1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)]
fish = np.zeros(NH, bool)
for i in np.where(t == 4)[0]:
    q, r = grid.q[i], grid.r[i]
    if any((j := key.get((q + dq, r + dr))) is not None and t[j] != 4 for dq, dr in DIRS):
        fish[i] = True
for code, mask in [(7, timber), (5, fish), (0, wheat), (1, cattle_r), (3, cheese), (6, land & (S_orch >= 0.08)), (4, land & (S_quarry >= 0.03)), (2, land & (S_vine >= 0.06))]:
    res[mask] = code
RES_NAMES = ["Weizen", "Rinder", "Wein", "Alpkäse", "Stein", "Fisch", "Obst", "Holz"]
log("resources", {RES_NAMES[k]: int((res == k).sum()) for k in range(8)})

# why-text for each tile (short)
why = []
for i in range(NH):
    parts = []
    if t[i] == 6:
        parts.append(f"Gebirge: mittlere Höhe {nf(elev[i])} m, Fels+Eis {100*(S_rock[i]+S_glac[i]):.0f}%")
    if res[i] == 2:
        parts.append(f"Wein: Reben auf {100*S_vine[i]:.0f}% der Stichprobenpunkte")
    if res[i] == 3:
        parts.append(f"Alpkäse: {100*S_alp[i]:.0f}% Alpweiden auf {nf(elev[i])} m")
    if res[i] == 1:
        parts.append(f"Rinder: geschätzt ~{nf(H.cattle_est[i])} Rinder auf diesem Feld (oberste 10%)")
    if gold[i] >= 6:
        parts.append(f"Gold: ≈{nf(H.gdp_mchf[i])} Mio. CHF BIP werden hier erwirtschaftet")
    if sci[i] >= 5:
        parts.append(f"Wissenschaft: {nf(H.jobs_n72_research_development[i])} F&E-Arbeitsplätze, {nf(H.students[i])} Studierende")
    if river_flag[i] and river_name[i]:
        parts.append(f"Fluss: {river_name[i]}")
    why.append("; ".join(parts))

# ---------------------------------------------------------------- lenses
def nz(a):
    a = np.asarray(a, float)
    return np.where(np.isfinite(a), a, np.nan)

pop = H["pop"].values
lens_cols = {}
LENSES = []
def add_lens(key, name, group, values, unit="", palette="viridis", log_=False, desc="", source="", floor=None, icon="", tile=True, mn=None, mx_=None, zero=None):
    lens_cols[key] = col_list(nz(values), 2)
    L = dict(key=key, name=name, group=group, type="num", unit=unit, palette=palette, log=log_, desc=desc, source=source, icon=icon)
    if floor is not None: L["floor"] = floor
    if mn is not None: L["min"] = mn
    if mx_ is not None: L["max"] = mx_
    if zero: L["zero"] = zero
    if not tile: L["tile"] = False
    LENSES.append(L)

def add_cat(key, name, group, values, cats, desc="", source="", icon=""):
    lens_cols[key] = [None if v is None or (isinstance(v, float) and np.isnan(v)) else v for v in values]
    LENSES.append(dict(key=key, name=name, group=group, type="cat", cats=cats, desc=desc, source=source, icon=icon))

civ_cats = [dict(v=i, label=f"{c} · {CAPITALS[c].replace(' (UR)','')}", color=CIV_COL[c][0]) for i, c in enumerate(CANTONS)]
add_cat("canton", "Zivilisationen", "Politik", grid.canton_i.tolist(), civ_cats, "Die 26 Kantone als Zivilisationen (Farbe nach dem Wappen).", "swisstopo swissBOUNDARIES3D", "🏳")
lang_h = by_muni(M.main_language)
add_cat("lang", "Sprache", "Politik", list(lang_h), [dict(v=k, label=LANG_LABEL[k], color=c) for k, c in [("de", "#e0a040"), ("fr", "#4f8fe0"), ("it", "#4caf50"), ("rm", "#c0392b")]],
        "Amtliche Sprachregion der Gemeinde (BFS 2020).", "BFS Sprachgebiete", "🗣")
pc = {"SVP": "#2e7d32", "SP": "#e53935", "FDP": "#1e88e5", "Mitte": "#fb8c00", "GPS": "#7cb342", "GLP": "#c0ca33", "EVP": "#fdd835", "EDU": "#8d6e63", "Lega": "#5e35b1", "MCR": "#ffeb3b", "other": "#9e9e9e"}
_pt = M[[f"nr23_{p}" for p in PARTIES[:-1]]]
win = _pt.fillna(-1).idxmax(axis=1).str.replace("nr23_", "").where(_pt.notna().any(axis=1))
add_cat("party", "Stärkste Partei", "Politik", list(by_muni(win)), [dict(v=k, label=PARTY_DE.get(k, k), color=c) for k, c in pc.items() if k != "other"],
        "Partei mit dem grössten Wähleranteil bei den Nationalratswahlen 2023, pro Gemeinde.", "BFS / voteinfo NRW 2023", "🗳")
add_lens("svp", "SVP-Anteil 2023", "Politik", by_muni(M.nr23_SVP), "%", "greens", desc="Wähleranteil der Schweizerischen Volkspartei, Nationalrat 2023.", source="BFS / voteinfo")
add_lens("sp", "SP-Anteil 2023", "Politik", by_muni(M.nr23_SP), "%", "reds", desc="Wähleranteil der Sozialdemokratischen Partei, Nationalrat 2023.", source="BFS / voteinfo")
add_lens("turnout", "Stimmbeteiligung 2023", "Politik", by_muni(M.nr23_turnout), "%", "blues", desc="Wahlbeteiligung bei den Nationalratswahlen 2023.", source="BFS / voteinfo")


def vote_short(v):
    return VOTE_SHORT_DE.get(int(v.vote_id), v.title_de)


for _, v in vidx.iterrows():
    V = VOTES.get(v.vote_id)
    if V is None:
        continue
    add_lens(f"vote_{v.vote_id}", f"Abstimmung: {vote_short(v)} ({str(v.date)[:4]})", "Volksabstimmungen", by_muni(V.yes_pct), "%", "diverge",
             desc=f"{v.title_de}. Ja-Anteil pro Gemeinde. Schweiz: {v.yes_pct:.1f}% Ja ({'angenommen' if v.accepted else 'abgelehnt'}).", source="Bundeskanzlei / BFS voteinfo OGD", mn=20, mx_=80)

add_lens("pop_density", "Bevölkerung", "Bevölkerung", pop / HEX_KM2, "/km²", "magma", True, "Einwohner pro km² (STATPOP-2025-Hektardaten pro Feld summiert).", "BFS STATPOP 2025", floor=1, icon="👥", zero="skip")
add_lens("foreign_pct", "Ausländer", "Bevölkerung", 100 * H.foreign / np.where(pop >= 30, pop, np.nan), "%", "purples", desc="Anteil der Einwohner ohne Schweizer Bürgerrecht (Felder mit ≥30 Einwohnern).", source="BFS STATPOP 2025")
add_lens("age65", "Senioren (65+)", "Bevölkerung", 100 * H.age_65p / np.where(pop >= 30, pop, np.nan), "%", "gold", desc="Anteil der Einwohner ab 65 Jahren.", source="BFS STATPOP 2025")
add_lens("youth", "Jugend (0–19)", "Bevölkerung", 100 * H.age_0_19 / np.where(pop >= 30, pop, np.nan), "%", "greens", desc="Anteil der Einwohner im Alter von 0–19 Jahren.", source="BFS STATPOP 2025")
add_lens("degrees", "Tertiärabschlüsse", "Bevölkerung", by_muni(M.tertiary_pct_district), "%", "blues", desc="Anteil der Bevölkerung ab 25 Jahren mit Tertiärabschluss, nach Verwaltungsbezirk (Strukturerhebung 2022–2024 kumuliert).", source="BFS Strukturerhebung", icon="🎓")
add_lens("income", "Einkommen", "Wirtschaft", by_muni(M.net_income_per_taxpayer), "CHF", "gold", True, "Mittleres Reineinkommen pro steuerpflichtige Person, direkte Bundessteuer 2023 (Gemeinde).", "ESTV Statistik der direkten Bundessteuer 2023", icon="💵")
add_lens("millionaires", "Millionäre", "Wirtschaft", by_muni(M.millionaire_share_pct), "%", "gold", desc="Anteil der Steuerpflichtigen mit über 1 Mio. CHF Reineinkommen (ESTV 2023).", source="ESTV")
add_lens("gdp", "Gold (BIP)", "Erträge", H.gdp_mchf, "Mio. CHF", "gold", True, f"Auf dem Feld erwirtschaftetes BIP: kantonales BIP {GDP_YEAR}, aufgeteilt nach Vollzeitäquivalenten (STATENT 2024).", "BFS kantonales BIP + STATENT", floor=0.5, icon="💰", zero="skip")
add_lens("jobs", "Arbeitsplätze", "Wirtschaft", H.jobs / HEX_KM2, "/km²", "magma", True, "Arbeitsplätze pro km² (STATENT-2024-Hektardaten).", "BFS STATENT 2024", floor=1, icon="💼", zero="skip")
add_lens("industry", "Industrieanteil", "Wirtschaft", 100 * H.jobs_s2 / np.where(H.jobs >= 50, H.jobs, np.nan), "%", "reds", desc="Anteil der Arbeitsplätze im sekundären Sektor (Industrie, Energie, Bau).", source="BFS STATENT 2024", icon="🏭")
add_lens("pharma", "Pharma-Arbeitsplätze", "Wirtschaft", H.jobs_n21_pharma, "Arbeitsplätze", "purples", True, "Arbeitsplätze in NOGA 21 (Herstellung von pharmazeutischen Erzeugnissen) pro Feld.", "BFS STATENT 2024", floor=1, icon="💊", zero="skip")
add_lens("watches", "Uhren & Elektronik", "Wirtschaft", H.jobs_n26_electronics_watches, "Arbeitsplätze", "gold", True, "Arbeitsplätze in NOGA 26 (Datenverarbeitungsgeräte, elektronische und optische Erzeugnisse; inkl. Uhrenindustrie 26.52).", "BFS STATENT 2024", floor=1, icon="⌚", zero="skip")
add_lens("finance", "Banken", "Wirtschaft", H.jobs_K_finance_insurance, "Arbeitsplätze", "greens", True, "Arbeitsplätze bei Finanz- und Versicherungsdienstleistungen (NOGA K).", "BFS STATENT 2024", floor=1, icon="🏦", zero="skip")
add_lens("vacancy", "Leerwohnungen", "Wirtschaft", by_muni(M.vacancy_rate_pct), "%", "reds", desc="Leerwohnungsziffer am 1. Juni 2026 (Gemeinde).", source="BFS Leerwohnungszählung 2026", mx_=4)
add_lens("unemployment", "Arbeitslosigkeit", "Wirtschaft", by_muni(M.unemployment_canton_pct), "%", "reds", desc="Registrierte Arbeitslosenquote 2025, Kantonsdurchschnitt (SECO).", source="SECO via BFS")
add_lens("tourism", "Tourismus (Hotelnächte)", "Wirtschaft", by_muni(M.hotel_overnight_stays / M.area_km2) * np.where(pop > 0, 1, 1), "/km²", "purples", True, "Hotelübernachtungen pro km² Gemeindefläche, 2025 (publiziert für 186 Tourismusgemeinden).", "BFS HESTA 2025", floor=1, icon="🏨", zero="skip")
add_lens("food_y", "Nahrung", "Erträge", YIELDS["food"], "", "greens", desc="Nahrungsertrag: Geländebasis + Bonus für Landwirtschaftsfläche und Reben (Arealstatistik).", icon="🌾", tile=False)
add_lens("prod_y", "Produktion", "Erträge", YIELDS["prod"], "", "reds", desc="Produktion: Gelände + Industriearbeitsplätze (log. Skala) + Kraftwerke ≥10/≥300 MW.", icon="⚙️", tile=False)
add_lens("science", "Wissenschaft", "Erträge", sci_raw, "Pkt.", "blues", True, "F&E-Arbeitsplätze + ¼ der Bildungsarbeitsplätze + ⅕ der Hochschulstudierenden auf dem Feld.", "STATENT 2024, BFS SHIS 2025/26", floor=1, icon="🧪", zero="skip")
add_lens("culture", "Kultur", "Erträge", cult_raw, "Pkt.", "purples", True, "3× nationale (A) + 0.7× regionale (B) Kulturgüter + Kultur-Arbeitsplätze/60.", "BABS KGS-Inventar 2026, STATENT", floor=0.5, icon="🎭", zero="skip")
add_lens("faith_pts", "Glaube", "Erträge", faith_raw, "Pkt.", "gold", True, "Kirchen, Klöster und Kapellen im Kulturgüterinventar (A-Objekte zählen 3×).", "BABS KGS-Inventar 2026", floor=0.5, icon="🙏", zero="skip")
add_lens("catholic", "Katholikenanteil", "Bevölkerung", by_muni(M.catholic_canton_pct), "%", "purples", desc="Römisch-katholischer Anteil der Bevölkerung ab 15 Jahren, nach Kanton (Strukturerhebung 2024).", source="BFS")
add_lens("energy", "Kraftwerke", "Energie", H.power_mw, "MW", "gold", True, "Installierte elektrische Leistung auf dem Feld (alle Anlagen ≥1 MW und alle Nicht-Solaranlagen), BFE-Register.", "BFE Kraftwerksregister", floor=0.5, icon="⚡", zero="skip")
add_lens("solar", "Solarleistung pro Kopf", "Energie", by_muni(M.power_solar_kw / M["pop"] * 1000), "W/Einw.", "gold", True, "Installierte Photovoltaikleistung pro Einwohner (Gemeinde).", "BFE Kraftwerksregister", floor=10)
add_lens("hydro", "Wasserkraft", "Energie", H.hydro_gwh, "GWh/Jahr", "blues", True, "Erwartete Jahresproduktion der Wasserkraftanlagen >300 kW (WASTA).", "BFE WASTA 2025", floor=1, zero="skip")
add_lens("rail", "Bahnpassagiere", "Energie", H.rail_pax, "/Tag", "magma", True, "Durchschnittliche Ein- und Aussteigende pro Tag an SBB-Bahnhöfen auf dem Feld.", "SBB Passagierfrequenzen", floor=10, icon="🚆", zero="skip")
add_lens("elev", "Höhe", "Land", elev, "m", "terrain", desc="Mittlere Höhe (swissALTIregio, 100-m-Zellen).", source="swisstopo swissALTIregio", icon="⛰")
add_lens("rugged", "Zerklüftung", "Land", elev_sd, "m", "magma", desc="Standardabweichung der Höhe innerhalb des Feldes.", source="swisstopo")
add_lens("forest", "Waldanteil", "Land", 100 * S_forest, "%", "greens", desc="Waldanteil der Stichprobenpunkte der Arealstatistik.", source="BFS Arealstatistik")
add_lens("glacier", "Gletscher", "Land", 100 * S_glac, "%", "blues", desc="Anteil Gletscher und Firn an den Stichprobenpunkten.", source="BFS Arealstatistik")
add_lens("farmland", "Landwirtschaftsfläche", "Land", 100 * S_agri, "%", "greens", desc="Ackerland, Wiesen, Obstanlagen, Reben und Alpweiden.", source="BFS Arealstatistik")
add_lens("cattle", "Rinder", "Land", H.cattle_est / HEX_KM2, "/km²", "greens", True, "Rinderbestand der Gemeinde (Landwirtschaftliche Strukturerhebung 2025), verteilt auf ihre Wiesen- und Weidepunkte.", "BFS Landwirtschaftliche Strukturerhebung 2025", floor=1, icon="🐄", zero="skip")
add_lens("temp", "Temperatur", "Klima", H.temp_c, "°C", "temp", desc="Mittlere Jahrestemperatur 1991–2020: Stationsmittel auf Meereshöhe reduziert, interpoliert, dann mit dem Temperaturgradienten −0.55 °C/100 m angepasst.", source="MeteoSchweiz SwissMetNet (berechnet)", icon="🌡")
add_lens("precip", "Niederschlag", "Klima", H.precip_mm, "mm", "blues", desc="Jahresniederschlag 1991–2020, zwischen Stationen interpoliert.", source="MeteoSchweiz SwissMetNet (berechnet)", icon="🌧")
add_lens("sunshine", "Sonnenschein", "Klima", H.sunshine_h, "h", "gold", desc="Jährliche Sonnenscheindauer 1991–2020, zwischen Stationen interpoliert.", source="MeteoSchweiz SwissMetNet (berechnet)", icon="☀")
add_lens("quakes", "Erdbeben", "Katastrophen", H.quakes_15km, "Ereignisse", "reds", True, "Erdbeben M≥2 seit 1975 im Umkreis von 15 km.", "Schweizerischer Erdbebendienst (SED)", floor=1, icon="🌋", zero="skip")
add_lens("maxquake", "Stärkstes Erdbeben", "Katastrophen", H.max_quake_25km, "M", "reds", desc="Stärkstes bekanntes Erdbeben im Umkreis von 25 km (inkl. historischer Katalog ECOS-09, z. B. Basel 1356).", source="SED ECOS-09 + instrumenteller Katalog")
add_lens("avalanche", "Lawinentote", "Katastrophen", H.avalanche_dead, "Tote", "reds", True, "Lawinentote seit 1970/71 auf dem Feld.", "SLF Lawinenunfälle (EnviDat)", floor=1, icon="🏔", zero="skip")
add_lens("cable", "Seilbahnen & Skilifte", "Wirtschaft", H.cableways, "Anlagen", "blues", desc="Seilbahnen und Sesselbahnen mit Bundeskonzession (Talstationen) auf dem Feld.", source="BAV Seilbahnregister 2025", icon="🚡", zero="skip")
add_lens("castles", "Burgen", "Kultur", H.kgs_castles, "Objekte", "reds", desc="Burgen, Festungen und Ruinen im Kulturgüterinventar.", source="BABS KGS-Inventar 2026", icon="🏰", zero="skip")
add_lens("heritage", "Kulturerbe (national)", "Kultur", H.kgs_a, "Objekte", "purples", desc="Kulturgüter von nationaler Bedeutung (A-Objekte) auf dem Feld.", source="BABS KGS-Inventar 2026", zero="skip")
add_lens("military", "Militärstandorte", "Politik", H.military_sites, "Standorte", "reds", desc="Anlagen im Sachplan Militär (Militärflugplätze, Waffenplätze, Schiessplätze…).", source="VBS Sachplan Militär", zero="skip")

# ---------------------------------------------------------------- national reference values
NAT = {}
nat_noga = NG.sum()
nat_jobs = nat_noga.sum()

# ---------------------------------------------------------------- districts & citizens per municipality
DISTRICT_RULES = [
    # name, icon, noga divisions, civ flavour
    ("Pharma-Campus", "💊", [21], "Arbeitsplätze in der Pharmaindustrie"),
    ("Uhrmacher-Atelier", "⌚", [26], "Arbeitsplätze in Uhren, Elektronik und Präzisionsinstrumenten (NOGA 26)"),
    ("Chemiewerk", "⚗️", [20], "Arbeitsplätze in der chemischen Industrie"),
    ("Maschinenfabrik", "⚙️", [25, 27, 28, 29, 30, 33], "Arbeitsplätze in Maschinen-, Metall- und Fahrzeugbau"),
    ("Lebensmittel- & Schokoladenfabrik", "🍫", [10, 11, 12], "Arbeitsplätze in Nahrungsmitteln, Getränken und Tabak"),
    ("Textilfabrik", "🧵", [13, 14, 15], "Arbeitsplätze in Textil und Bekleidung"),
    ("Holz- & Papierwerk", "🪵", [16, 17, 31], "Arbeitsplätze in Holz, Papier und Möbeln"),
    ("Druckerei & Medienhaus", "📰", [18, 58, 59, 60], "Arbeitsplätze in Druck, Verlagswesen und Rundfunk"),
    ("Handelszentrum (Banken)", "🏦", [64, 66], "Arbeitsplätze in Banken und Finanzdienstleistungen"),
    ("Versicherungsviertel", "🛡", [65], "Arbeitsplätze in Versicherungen"),
    ("Handelshaus", "📦", [46], "Arbeitsplätze in Gross- und Rohstoffhandel"),
    ("Tech-Hub", "💻", [61, 62, 63], "Arbeitsplätze in IT und Telekommunikation"),
    ("Forschungscampus", "🔬", [72], "Arbeitsplätze in Forschung und Entwicklung"),
    ("Beratungs- & Kanzleiviertel", "💼", [69, 70, 71, 73, 74], "Arbeitsplätze in Recht, Beratung, Ingenieurwesen und Werbung"),
    ("Ferienresort", "🏨", [55], "Arbeitsplätze in Hotellerie und Beherbergung"),
    ("Spitalbezirk", "🏥", [86, 87, 88], "Arbeitsplätze in Gesundheit und Sozialwesen"),
    ("Regierungsplatz", "🏛", [84], "Arbeitsplätze in öffentlicher Verwaltung und Verteidigung"),
    ("Diplomatenviertel", "🕊", [99], "Arbeitsplätze in internationalen (exterritorialen) Organisationen"),
    ("Logistikzentrum", "🚚", [49, 50, 51, 52, 53], "Arbeitsplätze in Verkehr, Logistik und Post"),
    ("Energiewerk", "⚡", [35], "Arbeitsplätze in der Strom- und Gasversorgung"),
    ("Theaterplatz", "🎭", [90, 91, 92, 93], "Arbeitsplätze in Kunst, Kultur, Sport und Freizeit"),
    ("Universitätsviertel", "🎓", [85], "Arbeitsplätze im Bildungswesen"),
    ("Bauernhöfe", "🚜", [1, 2, 3], "Arbeitsplätze in Land- und Forstwirtschaft"),
    ("Steinbruch & Bergwerk", "⛏", [5, 6, 7, 8, 9], "Arbeitsplätze im Bergbau und in der Gewinnung von Steinen und Erden"),
    ("Werkhof", "🏗", [41, 42, 43], "Arbeitsplätze im Baugewerbe"),
]
CITIZENS = [
    ("Bauern", "🧑‍🌾", "#7cb342", ["A"]), ("Industriearbeiter", "🏭", "#d98c3a", ["B", "C", "D", "E"]), ("Bauleute", "🧱", "#a1887f", ["F"]),
    ("Händler", "🛒", "#f2c94c", ["G"]), ("Transporteure", "🚂", "#90a4ae", ["H"]), ("Gastgeber & Köche", "🍽", "#ff8a65", ["I"]),
    ("Ingenieure & Wissenschaftler", "🔬", "#4fa8e8", ["J", "M"]), ("Banker", "🏦", "#2e7d32", ["K"]), ("Angestellte & Dienstleister", "📋", "#b0bec5", ["L", "N", "S"]),
    ("Beamte", "🏛", "#7e57c2", ["O"]), ("Lehrpersonen", "📚", "#26a69a", ["P"]), ("Heiler & Pflegende", "⚕", "#ef5350", ["Q"]),
    ("Künstler & Sportler", "🎭", "#c77ddb", ["R"]),
]
sec_of = pd.Series({c: noga_sec.get(c, "S") for c in NG.columns})
SECJ = NG.T.groupby(sec_of).sum().T  # municipality × section
cit_jobs = pd.DataFrame({name: SECJ[[s for s in secs if s in SECJ.columns]].sum(1) for name, _, _, secs in CITIZENS})
cit_nat = cit_jobs.sum() / cit_jobs.sum().sum()

uni_by_muni = uni.groupby("bfs_nr")
def one_in(x):
    return f"1 von {nf(max(1, round(1/x)))}" if x > 0 else "keiner"

def districts_for(b):
    out = []
    if b not in NG.index:
        return out
    row = NG.loc[b]
    total = row.sum()
    if total < 50:
        return out
    for name, icon, codes, what in DISTRICT_RULES:
        j = row.reindex(codes).fillna(0).sum()
        nat = nat_noga.reindex(codes).fillna(0).sum() / nat_jobs
        if nat <= 0:
            continue
        lq = (j / total) / nat
        if (lq >= 2.0 and j >= 100) or (lq >= 1.4 and j >= 3000) or (j >= 15000 and lq >= 1.1):
            level = "Legendär" if (lq >= 6 and j >= 1000) or j >= 30000 else "Bedeutend" if lq >= 3 or j >= 8000 else "Beachtlich"
            out.append(dict(name=name, icon=icon, lq=round(lq, 1), jobs=int(j), level=level,
                            why=f"{nf(j)} {what}: {one_in(j/total)} Arbeitsplätzen vor Ort gegenüber {one_in(nat)} landesweit (das {lq:.1f}-Fache des Schweizer Anteils)."))
    out.sort(key=lambda d: -d["lq"] * math.log10(10 + d["jobs"]))
    return out[:7]

# institution-based buildings and districts
airport_by_muni = {}
for _, a in airports.iterrows():
    h = to_hex([a.E], [a.N])[0]
    if h >= 0:
        airport_by_muni.setdefault(int(grid.bfs_nr[h]), []).append(a)
def muni_of(E, N):
    h = to_hex([E], [N])[0]
    return int(grid.bfs_nr[h]) if h >= 0 else None

def point_muni(df):
    g = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.E, df.N), crs=2056)
    return gpd.sjoin(g, munis[["bfs_nr", "geometry"]], how="left", predicate="within").bfs_nr.values

for d in (airports, ports, mil, io, dams, nuc, hyd, unesco, peaks, cable):
    d["bfs_nr"] = point_muni(d) if "bfs_nr" not in d.columns or d["bfs_nr"].isna().all() else d["bfs_nr"]

def buildings_for(b):
    out = []
    for _, u in uni[uni.bfs_nr == b].sort_values("students", ascending=False).iterrows():
        out.append(dict(icon="🎓", name=u["name"], why=f"{UNI_TYPE_DE.get(u.type, u.type)}: {nf(u.students)} Studierende ({u.students_year})" + (f", Aufwand {nf(u.expenditure_chf/1e6)} Mio. CHF ({int(u.expenditure_year)})" if pd.notna(u.expenditure_chf) else "")))
    for _, a in airports[(airports.bfs_nr == b)].iterrows():
        pax = a.passengers_2025 if pd.notna(a.passengers_2025) else None
        out.append(dict(icon="✈️", name=f"Flugplatz: {a['name']}", why=f"{AIRPORT_CAT_DE.get(a.category, a.category)}" + (f", {nf(pax)} Passagiere 2025" if pax else "")))
    for _, p in ports[ports.bfs_nr == b].iterrows():
        out.append(dict(icon="⚓", name=f"Hafen: {p.port}", why=f"Rheinhafen, {p.total_t_2025/1e6:.2f} Mio. t Güterumschlag 2025" if "total_t_2025" in p and pd.notna(p.get("total_t_2025")) else "Rheinhafen"))
    for _, n in nuc[nuc.bfs_nr == b].iterrows():
        out.append(dict(icon="☢️", name=f"Kernkraftwerk: {n['name']}", why=f"{n.net_capacity_mw:.0f} MW netto" + (f", {nf(n.net_production_gwh_2025)} GWh 2025" if pd.notna(n.get('net_production_gwh_2025')) else "")))
    for _, h in hyd[(hyd.bfs_nr == b) & (hyd.capacity_mw >= 50)].sort_values("capacity_mw", ascending=False).head(3).iterrows():
        out.append(dict(icon="💧", name=f"Wasserkraftwerk: {h['name']}", why=f"{HYD_TYPE_DE.get(h.type, h.type)}, {h.capacity_mw:.0f} MW, {nf(h.production_gwh)} GWh/Jahr"))
    for _, m_ in mil[(mil.bfs_nr == b) & (mil.type.isin(["air_base", "training_area", "training_area_waffenplatz"]))].iterrows():
        out.append(dict(icon="🛡", name=f"Militärlager: {m_['name']}", why=MIL_TYPE_DE.get(m_.type, m_.type.replace("_", " ")) + " (VBS Sachplan Militär)"))
    for _, o in io[io.bfs_nr == b].iterrows():
        out.append(dict(icon="🕊", name=IO_NAME_DE.get(o["name"], o["name"]), why=IO_TYPE_DE.get(o.type, o.type)))
    st_ = stations[(stations.bfs_nr == b) & stations.pax_daily_avg.notna()].sort_values("pax_daily_avg", ascending=False).head(2)
    for _, s in st_.iterrows():
        if s.pax_daily_avg >= 5000:
            out.append(dict(icon="🚉", name=f"Bahnhof {s['name']}", why=f"{nf(s.pax_daily_avg)} Passagiere pro Tag (SBB)"))
    return out

# ---------------------------------------------------------------- per-municipality yields
yld = pd.DataFrame({k: v for k, v in YIELDS.items()})
yld["bfs_nr"] = hm
MY = yld.groupby("bfs_nr").sum()
# municipalities without own hex: credit them the yields of their point's hex share is unknown → small municipality yields from their own stats
M["capital"] = None
for c, nm in CAPITALS.items():
    nm_ = nm.replace(" (UR)", "")
    hit = M[(M.canton == c) & ((M.name == nm) | (M.name == nm_))]
    if len(hit):
        M.loc[hit.index[0], "capital"] = "federal" if c == "BE" else "canton"

# ---------------------------------------------------------------- muni fields (Explorer / City View)
FIELDS = [
    # key, label, group, unit, source-ish desc
    ("pop", "Bevölkerung", "Bevölkerung", "", "swissBOUNDARIES3D 2026 (BFS-Bevölkerung)"),
    ("pop_density", "Bevölkerungsdichte", "Bevölkerung", "/km²", ""),
    ("pop_change_pct", "Bevölkerungsentwicklung", "Bevölkerung", "%", "Regionalporträt 2021 (Veränderung 2010–2019)"),
    ("foreign_pct_2025", "Ausländer", "Bevölkerung", "%", "STATPOP 2025"),
    ("born_abroad_pct", "Im Ausland geboren", "Bevölkerung", "%", "STATPOP 2025"),
    ("age_0_19_pct_2025", "Alter 0–19", "Bevölkerung", "%", "STATPOP 2025"),
    ("age_65p_pct_2025", "Alter 65+", "Bevölkerung", "%", "STATPOP 2025"),
    ("single_households_pct", "Einpersonenhaushalte", "Bevölkerung", "%", "STATPOP 2025"),
    ("birth_rate_permille", "Geburtenrate", "Bevölkerung", "‰", "Regionalporträt 2021"),
    ("social_assistance_rate_pct", "Sozialhilfequote", "Bevölkerung", "%", "Regionalporträt 2021"),
    ("tertiary_pct_district", "Tertiärabschluss (Verwaltungsbezirk)", "Bevölkerung", "%", "Strukturerhebung 2022–24"),
    ("jobs", "Arbeitsplätze", "Wirtschaft", "", "STATENT 2024"),
    ("fte", "Vollzeitäquivalente", "Wirtschaft", "", "STATENT 2024"),
    ("jobs_per_resident", "Arbeitsplätze pro Einwohner", "Wirtschaft", "", "STATENT/STATPOP"),
    ("gdp_mchf", "BIP (geschätzt)", "Wirtschaft", "Mio. CHF", "Kantonales BIP nach VZÄ aufgeteilt"),
    ("gdp_per_capita", "BIP pro Einwohner (geschätzt)", "Wirtschaft", "CHF", "Kantonales BIP nach VZÄ aufgeteilt"),
    ("net_income_per_taxpayer", "Reineinkommen pro Steuerpflichtigen", "Wirtschaft", "CHF", "ESTV 2023"),
    ("taxable_income_per_taxpayer", "Steuerbares Einkommen pro Steuerpflichtigen", "Wirtschaft", "CHF", "ESTV 2023"),
    ("fed_tax_per_capita", "Direkte Bundessteuer pro Einwohner", "Wirtschaft", "CHF", "ESTV 2023"),
    ("millionaire_share_pct", "Steuerpflichtige mit > 1 Mio. CHF Einkommen", "Wirtschaft", "%", "ESTV 2023"),
    ("high_income_share_pct", "Steuerpflichtige mit > 200’000 CHF Einkommen", "Wirtschaft", "%", "ESTV 2023"),
    ("vacancy_rate_pct", "Leerwohnungsziffer", "Wirtschaft", "%", "Leerwohnungszählung 2026"),
    ("unemployment_canton_pct", "Arbeitslosigkeit (Kanton)", "Wirtschaft", "%", "SECO 2025"),
    ("hotel_overnight_stays", "Hotelübernachtungen", "Tourismus", "", "HESTA 2025"),
    ("hotel_beds", "Hotelbetten", "Tourismus", "", "HESTA 2025"),
    ("hotel_bed_occupancy_pct", "Bettenauslastung", "Tourismus", "%", "HESTA 2025"),
    ("farms", "Landwirtschaftsbetriebe", "Landwirtschaft", "", "Landwirtschaftliche Strukturerhebung 2025"),
    ("agri_area_ha", "Landwirtschaftliche Nutzfläche", "Landwirtschaft", "ha", "Landwirtschaftliche Strukturerhebung 2025"),
    ("cattle", "Rinder", "Landwirtschaft", "", "Landwirtschaftliche Strukturerhebung 2025"),
    ("pigs", "Schweine", "Landwirtschaft", "", "Landwirtschaftliche Strukturerhebung 2025"),
    ("sheep", "Schafe", "Landwirtschaft", "", "Landwirtschaftliche Strukturerhebung 2025"),
    ("goats", "Ziegen", "Landwirtschaft", "", "Landwirtschaftliche Strukturerhebung 2025"),
    ("organic_share_pct", "Bio-Anteil der Nutzfläche", "Landwirtschaft", "%", "Landwirtschaftliche Strukturerhebung 2025"),
    ("power_total_kw", "Installierte Leistung", "Energie", "kW", "BFE-Register"),
    ("power_hydro_kw", "Wasserkraftleistung", "Energie", "kW", "BFE-Register"),
    ("power_solar_kw", "Solarleistung", "Energie", "kW", "BFE-Register"),
    ("power_n_solar", "Solaranlagen", "Energie", "", "BFE-Register"),
    ("rail_pax_daily", "Bahnpassagiere pro Tag", "Verkehr", "", "SBB"),
    ("pt_stops", "ÖV-Haltestellen", "Verkehr", "", "BAV"),
    ("kgs_a", "Kulturgüter (national)", "Kultur", "", "BABS KGS 2026"),
    ("kgs_b", "Kulturgüter (regional)", "Kultur", "", "BABS KGS 2026"),
    ("kgs_faith", "Kirchen & Klöster (KGS)", "Kultur", "", "BABS KGS 2026"),
    ("kgs_castles", "Burgen (KGS)", "Kultur", "", "BABS KGS 2026"),
    ("kgs_museums", "Museen & Sammlungen (KGS)", "Kultur", "", "BABS KGS 2026"),
    ("students", "Hochschulstudierende", "Wissenschaft", "", "BFS SHIS 2025/26"),
    ("settlement_area_pct", "Siedlungsfläche", "Land", "%", "Regionalporträt 2021"),
    ("forest_pct", "Wald", "Land", "%", "Regionalporträt 2021"),
    ("area_km2", "Fläche", "Land", "km²", "swissBOUNDARIES3D"),
    ("nr23_SVP", "SVP", "Politik", "%", "NR 2023"), ("nr23_SP", "SP", "Politik", "%", "NR 2023"), ("nr23_FDP", "FDP", "Politik", "%", "NR 2023"),
    ("nr23_Mitte", "Mitte", "Politik", "%", "NR 2023"), ("nr23_GPS", "Grüne", "Politik", "%", "NR 2023"), ("nr23_GLP", "GLP", "Politik", "%", "NR 2023"),
    ("nr23_turnout", "Stimmbeteiligung NR 2023", "Politik", "%", "NR 2023"),
]
for _, v in vidx.iterrows():
    V = VOTES.get(v.vote_id)
    if V is not None:
        M[f"vote_{v.vote_id}"] = V.yes_pct
        FIELDS.append((f"vote_{v.vote_id}", f"Ja: {vote_short(v)} ({str(v.date)[:4]})", "Abstimmungen", "%", "voteinfo OGD"))
# national values (population-weighted where sensible)
def natval(k, unit):
    s = M[k]
    if unit in ("%", "‰", "CHF") or k in ("jobs_per_resident", "household_size"):
        w = M["pop"].where(s.notna())
        return float((s * w).sum() / w.sum()) if w.sum() else None
    if unit in ("/km²",):
        return None
    return None
fields_json = []
for k, lab, g, u, src in FIELDS:
    if k not in M.columns:
        continue
    fields_json.append(dict(key=k, label=lab, group=g, unit=u, desc=src, num=True, nat=rd(natval(k, u), 2)))

# ---------------------------------------------------------------- wonders (rule-based)
WONDERS = []
def add_w(name, kind, E, N, icon, rule, desc="", stats=None, source="", url="", effect=""):
    b = muni_of(E, N)
    WONDERS.append(dict(name=name, kind=kind, E=rd(E, 0), N=rd(N, 0), icon=icon, rule=rule, desc=desc, stats=stats or {}, source=source, url=url, bfs_nr=b, effect=effect))

# Natural wonders
top_peaks = peaks[peaks.type.isin(["Hauptgipfel", "Gipfel", "Alpiner Gipfel"])].sort_values("elevation_m", ascending=False)
seen = []
for _, p in top_peaks.iterrows():
    if any(math.hypot(p.E - a, p.N - b_) < 6000 for a, b_ in seen):
        continue
    seen.append((p.E, p.N))
    rank = len(seen)
    add_w(p["name"], "natural", p.E, p.N, "🏔", f"{ord_de(rank, 'höchster')} Gipfel mit mindestens 6 km Abstand zu einem höheren ({nf(p.elevation_m)} m).",
          stats={"Höhe": f"{nf(p.elevation_m)} m"}, source="swisstopo swissNAMES3D 2026", url="https://www.swisstopo.admin.ch/de/landschaftsmodell-swissnames3d",
          effect="+2 Kultur, +1 Glaube auf benachbarten Feldern; unpassierbar.")
    if rank >= 8:
        break
# Matterhorn special-case only if in peaks (it is the most famous; ranked by elevation already likely)
mh = peaks[peaks.name.str.startswith("Matterhorn")]
if len(mh) and not any(w["name"].startswith("Matterhorn") for w in WONDERS):
    p = mh.iloc[0]
    add_w("Matterhorn", "natural", p.E, p.N, "🗻", f"Gipfel {nf(p.elevation_m)} m; zudem BLN-Landschaft «Dent Blanche – Matterhorn – Monte Rosa».", stats={"Höhe": f"{nf(p.elevation_m)} m"}, source="swisstopo swissNAMES3D")
for _, g in glaciers.sort_values("area_km2", ascending=False).head(4).iterrows():
    c = g.geometry.representative_point()
    add_w(g["name"] or "Gletscher", "natural", c.x, c.y, "🧊", f"Einer der 4 flächengrössten Gletscher ({g.area_km2:.1f} km², SGI 2016).",
          stats={"Fläche": f"{g.area_km2:.1f} km²", "Länge": f"{g.length_km:.1f} km" if pd.notna(g.length_km) else "—", "Höchster Punkt": f"{nf(g.masl_max)} m"},
          source="GLAMOS Schweizerisches Gletscherinventar 2016", url="https://doi.glamos.ch/data/inventory/inventory_sgi2016_r2020.zip", effect="+2 Wissenschaft (Glaziologie), Süsswasser für die Wasserkraft flussabwärts.")
lk_ch = lakes[lakes.name.notna()].copy()
lk_ch["cent"] = lk_ch.geometry.representative_point()
lk_ch = lk_ch[[to_hex([c.x], [c.y])[0] >= 0 for c in lk_ch.cent]]
for _, l in lk_ch.sort_values("area_km2", ascending=False).head(5).iterrows():
    # place the icon on a lake tile that lies in Switzerland
    inside = [i for i in np.where(t == 4)[0] if l.geometry.contains(gpd.points_from_xy([grid.E[i]], [grid.N[i]])[0])]
    if inside:
        i = inside[len(inside) // 2]; E_, N_ = grid.E[i], grid.N[i]
    else:
        E_, N_ = l.cent.x, l.cent.y
    add_w(LAKE_NAME_DE.get(l["name"], l["name"]), "natural", E_, N_, "🌊", f"Einer der 5 grössten Seen mit Schweizer Anteil ({l.area_km2:.0f} km² insgesamt).",
          stats={"Fläche": f"{l.area_km2:.0f} km²", "Seespiegel": f"{nf(l.surface_m)} m ü. M." if pd.notna(l.surface_m) else "—"}, source="swisstopo swissTLMRegio 2026", effect="+1 Nahrung, +1 Gold auf angrenzenden Seefeldern.")
np_ = parks[parks.park_type.str.contains("National", case=False, na=False)]
for _, p in np_.iterrows():
    add_w(p["name"], "natural", p.E, p.N, "🦌", f"Der einzige Nationalpark der Schweiz ({p.area_km2:.0f} km², gegründet 1914).", stats={"Fläche": f"{p.area_km2:.0f} km²"},
          source="BAFU Pärke von nationaler Bedeutung", url="https://www.bafu.admin.ch", effect="+2 Wissenschaft, +2 Kultur; Felder können nicht modernisiert werden.")
wc = pd.read_csv(P / "wonders_candidates.csv")
for _, w in wc[wc.kind.str.contains("bln|landscape", case=False, na=False)].head(0).iterrows():
    pass
rf = wc[wc.name.str.contains("Rheinfall", case=False, na=False)]
for _, w in rf.iterrows():
    add_w("Rheinfall", "natural", w.E, w.N, "💦", "Wasserreichster Flachlandwasserfall Europas; BLN-Landschaft (Bundesinventar).", source=w.source, url=w.ref if isinstance(w.ref, str) and w.ref.startswith("http") else "")
# World wonders: UNESCO
for _, u in unesco.iterrows():
    add_w(UNESCO_NAME_DE.get(u["name"], u["name"]), "world", u.E, u.N, "🏛" if u.type.lower().startswith("cult") else "🌿", f"UNESCO-Welterbe ({UNESCO_TYPE_DE.get(u.type, u.type)}, eingetragen {u.inscription_year}).",
          stats={"Fläche in der Schweiz": f"{u.area_km2_ch:.1f} km²" if pd.notna(u.area_km2_ch) else "—", "Teile in der Schweiz": str(u.n_parts_ch)}, source="UNESCO / BAK / BAFU", url=u.source,
          effect="+3 Kultur, +2 Tourismus")
# Engineering wonders from data
tp = pd.read_csv(P / "tunnels_passes.csv")
tun = tp[tp.kind.str.contains("tunnel")].sort_values("length_m", ascending=False)
for k, (_, tt) in enumerate(tun.head(3).iterrows()):
    add_w(TUNNEL_NAME_DE.get(tt["name"], tt["name"]), "world", tt.E, tt.N, "🚇", f"{ord_de(k + 1, 'längster')} Tunnel ({tt.length_m/1000:.1f} km, eröffnet {tt.opened}).", stats={"Länge": f"{tt.length_m/1000:.1f} km", "Eröffnet": str(tt.opened)},
          source=tt.source if "source" in tt else "", effect="+2 Handelswege durch die Alpen")
d0 = dams.sort_values("height_m", ascending=False).iloc[0]
add_w(f"Staumauer {d0['name']}", "world", d0.E, d0.N, "🧱", f"Höchste Talsperre unter Bundesaufsicht ({d0.height_m:.0f} m, {d0.year}).", stats={"Höhe": f"{d0.height_m:.0f} m", "Stausee": str(d0.reservoir), "Volumen": f"{d0.volume_mio_m3:.0f} Mio. m³" if pd.notna(d0.volume_mio_m3) else "—"}, source="BFE Talsperren unter Bundesaufsicht", effect="+4 Produktion (Wasserkraft)")
h0 = hyd.sort_values("production_gwh", ascending=False).iloc[0]
add_w(f"Kraftwerk {h0['name']}", "world", h0.E, h0.N, "⚡", f"Grösstes Wasserkraftwerk nach erwarteter Produktion ({nf(h0.production_gwh)} GWh/Jahr, {nf(h0.capacity_mw)} MW).", source="BFE WASTA 2025")
n0 = nuc.sort_values("net_capacity_mw", ascending=False).iloc[0]
add_w(f"Kernkraftwerk {n0['name']}", "world", n0.E, n0.N, "☢️", f"Grösstes Kernkraftwerk ({nf(n0.net_capacity_mw)} MW netto).", source="ENSI / BFE")
s0 = stations.sort_values("pax_daily_avg", ascending=False).iloc[0]
add_w(f"Bahnhof {s0['name']}", "world", s0.E, s0.N, "🚉", f"Meistfrequentierter Bahnhof ({nf(s0.pax_daily_avg)} Passagiere pro Tag).", source="SBB Passagierfrequenzen")
a0 = airports.sort_values("passengers_2025", ascending=False).iloc[0]
add_w(f"Flughafen {a0['name']}", "world", a0.E, a0.N, "✈️", f"Grösster Flughafen ({a0.passengers_2025/1e6:.1f} Mio. Passagiere 2025).", source="BFS Zivilluftfahrt 2025")
u0 = uni.sort_values("students", ascending=False)
for k, (_, u) in enumerate(u0.head(3).iterrows()):
    add_w(u["name"], "world", u.E, u.N, "🎓", f"{ord_de(k + 1, 'grösste')} Hochschule nach Studierenden ({nf(u.students)}, {u.students_year}).", source="BFS SHIS", effect="+4 Wissenschaft")
if "expenditure_chf" in uni:
    ue = uni.dropna(subset=["expenditure_chf"]).sort_values("expenditure_chf", ascending=False).iloc[0]
    if not any(w["name"] == ue["name"] for w in WONDERS):
        add_w(ue["name"], "world", ue.E, ue.N, "🔭", f"Höchster Hochschulaufwand ({ue.expenditure_chf/1e9:.2f} Mrd. CHF).", source="BFS Finanzen der Hochschulen")
for _, o in io[io.abbr.isin(["UNOG", "UN", "ICRC", "WHO", "WTO"])].iterrows():
    add_w(IO_NAME_DE.get(o["name"], o["name"]), "world", o.E, o.N, "🕊", "Internationale Organisation mit Sitzabkommen mit der Schweiz (Genf).", source="OCSTAT 2025")
bh = io[io.name.str.contains("Bundeshaus|Federal Palace", case=False, na=False)]
for _, o in bh.iterrows():
    add_w("Bundeshaus", "world", o.E, o.N, "🏛", "Sitz der Bundesversammlung und des Bundesrats.", source="admin.ch")
p0 = ports.sort_values(ports.columns[ports.columns.str.contains("total")][-1], ascending=False).iloc[0]
add_w(f"Rheinhafen {p0.port}", "world", p0.E, p0.N, "⚓", "Umschlagstärkster Schweizer Rheinhafen.", source="Schweizerische Rheinhäfen")
# rank for LOD: order of addition but natural top peaks + UNESCO first
for k, w in enumerate(WONDERS):
    w["rank"] = k + 1
log("wonders", len(WONDERS))
wond_by_muni = pd.Series([w["bfs_nr"] for w in WONDERS]).value_counts()

# ---------------------------------------------------------------- municipality rows
log("municipality rows…")
party_nat = {p: float((M[f"nr23_{p}"] * M["pop"]).sum() / M["pop"].where(M[f"nr23_{p}"].notna()).sum()) for p in PARTIES}
vote_nat = dict(zip(vidx.vote_id, vidx.yes_pct))
vote_title = dict(zip(vidx.vote_id, vidx.title_en))
nat_sci_per = None
rows = []
for b, m in M.iterrows():
    r = dict(bfs_nr=int(b), name=m["name"], canton=m.canton, E=rd(m.E, 0), N=rd(m.N, 0), district_name=m.district_name,
             lang=m.lang if isinstance(m.lang, str) else None, lang_label=LANG_LABEL.get(m.lang, ""), capital=m.capital)
    for f in fields_json:
        r[f["key"]] = rd(m.get(f["key"]), 2)
    r["pop"] = int(m["pop"]) if pd.notna(m["pop"]) else 0
    yy = MY.loc[b].to_dict() if b in MY.index else {}
    r["yields"] = {k: int(v) for k, v in yy.items()}
    r["districts"] = districts_for(b)
    r["buildings"] = buildings_for(b)
    # citizens
    if b in cit_jobs.index and cit_jobs.loc[b].sum() > 0:
        cj = cit_jobs.loc[b]
        tot_j = cj.sum()
        per = max(1, tot_j / 30)  # ~30 icons
        r["cit_per"] = round(per)
        r["cit"] = [round(cj[nm] / tot_j, 4) for nm, _, _, _ in CITIZENS]
        # highlight: most over-represented citizen class
        ratio = (cj / tot_j) / cit_nat
        top = ratio[cj >= 30].sort_values(ascending=False)
        hl = []
        if len(top) and top.iloc[0] >= 1.8:
            nm = top.index[0]
            hl.append(f"{nm}: {one_in(cj[nm]/tot_j)} Erwerbstätigen hier, gegenüber {one_in(cit_nat[nm])} landesweit.")
        r["highlights"] = hl
    else:
        r["cit"] = []
        r["highlights"] = []
    if r["districts"]:
        d0_ = r["districts"][0]
        r["highlights"].insert(0, f"Prägender Bezirk: {d0_['icon']} {d0_['name']} – {d0_['why']}")
    r["gdp_mchf"] = rd(m.gdp_mchf, 1)
    rows.append(r)

# ---------------------------------------------------------------- cantons
can_g = gpd.read_file(P / "cantons.gpkg").set_index("canton")
CIVS = []
for c in CANTONS:
    sub = M[M.canton == c]
    cap = sub[sub.capital.notna()]
    lang_c = sub.groupby("lang")["pop"].sum().sort_values(ascending=False)
    langs = [LANG_NAME[k] for k in lang_c.index[:2] if lang_c[k] > 0.1 * lang_c.sum()] if len(lang_c) else []
    # strongest district by LQ at canton level
    cj = NG.loc[NG.index.intersection(sub.index)].sum()
    best, bestlq = "", 0
    for name, icon, codes, what in DISTRICT_RULES:
        j = cj.reindex(codes).fillna(0).sum()
        nat = nat_noga.reindex(codes).fillna(0).sum() / nat_jobs
        lq = (j / cj.sum()) / nat if nat > 0 and cj.sum() else 0
        if lq > bestlq and j > 500:
            best, bestlq = f"{icon} {name} ({lq:.1f}×)", lq
    g = gl.loc[c] if c in gl.index else None
    cg = can_g.loc[c]
    rp_ = cg.geometry.representative_point()
    nwon = sum(1 for w in WONDERS if w["bfs_nr"] in set(sub.index))
    top_city = sub.sort_values("pop", ascending=False).iloc[0]
    agenda = (f"Grösste Stadt {top_city['name']} ({nf(top_city['pop'])}). " +
              (f"BIP pro Kopf {nf(g.gdp_per_capita_chf)} CHF " if g is not None else "") +
              f"(CH {nf(gl.loc['CH'].gdp_per_capita_chf)}). " if 'CH' in gl.index else "") + (f"Agenda: {best} ausbauen." if best else "")
    CIVS.append(dict(canton=c, name=cg["name"], color=CIV_COL[c][0], color2=CIV_COL[c][1], capital_name=cap.iloc[0]["name"] if len(cap) else CAPITALS[c],
                     lang=" / ".join(langs), pop=int(sub["pop"].sum()), area_km2=rd(cg.area_km2, 0), gdp_mchf=rd(g.gdp_mchf, 0) if g is not None else None,
                     gdp_pc=rd(g.gdp_per_capita_chf, 0) if g is not None else None, top_district=best, n_wonders=nwon, E=rd(rp_.x, 0), N=rd(rp_.y, 0),
                     agenda=agenda, unemployment=rd(unemp.unemployment_rate_pct.get(c), 2), catholic=rd(rel.catholic_pct.get(c), 1), reformed=rd(rel.reformed_pct.get(c), 1)))

# ---------------------------------------------------------------- features (for search & markers)
FEAT = []
for _, p in peaks.head(400).iterrows():
    FEAT.append(dict(n=p["name"], cat=f"Gipfel · {nf(p.elevation_m)} m", E=rd(p.E, 0), N=rd(p.N, 0), search=True, w=p.elevation_m))
for _, s in stations.dropna(subset=["pax_daily_avg"]).sort_values("pax_daily_avg", ascending=False).head(300).iterrows():
    FEAT.append(dict(n=f"{s['name']} (Bahnhof)", cat=f"Bahnhof · {nf(s.pax_daily_avg)}/Tag", E=rd(s.E, 0), N=rd(s.N, 0), search=True, w=s.pax_daily_avg))
for _, u in uni.iterrows():
    FEAT.append(dict(n=u["name"], cat=f"{UNI_TYPE_DE.get(u.type, u.type)} · {nf(u.students)} Studierende" if pd.notna(u.students) else UNI_TYPE_DE.get(u.type, u.type), E=rd(u.E, 0), N=rd(u.N, 0), search=True, w=u.students if pd.notna(u.students) else 0))
for _, g in glaciers.sort_values("area_km2", ascending=False).head(100).iterrows():
    c = g.geometry.representative_point()
    if g["name"]:
        FEAT.append(dict(n=g["name"], cat=f"Gletscher · {g.area_km2:.1f} km²", E=rd(c.x, 0), N=rd(c.y, 0), search=True, w=g.area_km2))
for _, k in kgs[kgs.category == "A"].iterrows():
    FEAT.append(dict(n=k["name"], cat=f"Kulturgut (A) · {KGS_CAT_DE.get(k.game_category, k.game_category)} · {k.municipality}", E=rd(k.E, 0), N=rd(k.N, 0), search=True, w=1))
for _, h in hyd.sort_values("capacity_mw", ascending=False).head(80).iterrows():
    FEAT.append(dict(n=f"{h['name']} (Wasserkraft)", cat=f"Wasserkraft · {nf(h.capacity_mw)} MW", E=rd(h.E, 0), N=rd(h.N, 0), search=True, w=h.capacity_mw))

# ---------------------------------------------------------------- lines
def lines_of(gdf, wcol=None, wmap=None, tol=None):
    out = []
    for _, r in gdf.iterrows():
        g = r.geometry
        if g is None:
            continue
        if tol:
            g = g.simplify(tol)
        parts = list(g.geoms) if g.geom_type.startswith("Multi") else [g]
        for p in parts:
            cs = np.asarray(p.coords)[:, :2]
            if len(cs) < 2:
                continue
            flat = np.round(cs / 10).astype(int).ravel() * 10
            b = [int(cs[:, 0].min()), int(cs[:, 1].min()), int(cs[:, 0].max()), int(cs[:, 1].max())]
            d = dict(p=flat.tolist(), b=b)
            if wcol:
                d["w"] = wmap(r[wcol])
            out.append(d)
    return out
ch_buf = gpd.read_file(P / "country.gpkg").geometry.union_all().buffer(2000)
riv_ch = rivers[(rivers.klasse <= 6) & (~rivers.in_lake.astype(bool))].copy()
riv_ch["geometry"] = riv_ch.geometry.intersection(ch_buf)
riv_ch = riv_ch[~riv_ch.geometry.is_empty]
LINES = {
    "rivers": lines_of(riv_ch, "klasse", lambda k: {4: 3, 5: 2, 6: 1}.get(int(k), 1), 80),
    "rail": lines_of(gpd.read_file(P / "rail_lines.gpkg"), tol=80),
    "roads": lines_of(gpd.read_file(P / "roads.gpkg"), tol=80),
}

# ---------------------------------------------------------------- advisors
log("advisors…")
def top_table(df, cols, labels, n=12, go="bfs_nr"):
    rows_ = []
    for b, r in df.head(n).iterrows():
        rows_.append(dict(c=[(r[c] if not isinstance(r[c], (float, np.floating)) else (round(float(r[c]), 1) if pd.notna(r[c]) else "—")) for c in cols], go=str(b) if go else None))
    return dict(cols=labels, rows=rows_)
Mx = M.copy()
Mx["name_c"] = np.where(Mx.name.str.endswith(")"), Mx.name, Mx.name + " (" + Mx.canton + ")")
canton_df = pd.DataFrame(CIVS).set_index("canton")
ADV = []
nat_gdp = gl.loc["CH"].gdp_mchf if "CH" in gl.index else canton_df.gdp_mchf.sum()
ADV.append(dict(id="economic", name="Wirtschaftsberater", icon="💰", color="#f2c94c", lens="gdp", lens_name="Gold",
    quote=f"Unsere Schatzkammer: {nf(nat_gdp/1000)} Mrd. CHF BIP im Jahr {GDP_YEAR}. Basel-Stadt und Zug prägen mehr Gold pro Bürger als alle anderen.",
    sections=[
        dict(title="BIP pro Kopf nach Zivilisation", bars=[dict(label=r.name, v=r.gdp_pc, color=r.color, txt=nf(r.gdp_pc)) for _, r in canton_df.sort_values("gdp_pc", ascending=False).iterrows() if r.gdp_pc], source=f"BFS kantonales BIP {GDP_YEAR}"),
        dict(title="Reichste Gemeinden (Reineinkommen pro Steuerpflichtigen)", table=top_table(Mx[Mx.taxpayers >= 500].sort_values("net_income_per_taxpayer", ascending=False), ["name_c", "net_income_per_taxpayer", "millionaire_share_pct"], ["Gemeinde", "CHF / Steuerpflichtigen", "% >1 Mio."], 15), source="ESTV 2023"),
        dict(title="Grösste Arbeitsplatzzentren", table=top_table(Mx.sort_values("jobs", ascending=False), ["name_c", "jobs", "jobs_per_resident"], ["Gemeinde", "Arbeitsplätze", "Arbeitsplätze/Einw."], 15), source="STATENT 2024"),
        dict(title="Arbeitslosigkeit nach Kanton (2025)", bars=[dict(label=c, v=float(v), txt=f"{v:.1f}%") for c, v in unemp.unemployment_rate_pct.drop("CH", errors="ignore").sort_values(ascending=False).items()], source="SECO"),
    ]))
def lq_table(codes, title, icon, src="STATENT 2024", n=12):
    j = NG.reindex(columns=codes).fillna(0).sum(1)
    tot_ = NG.sum(1)
    nat = nat_noga.reindex(codes).fillna(0).sum() / nat_jobs
    df = pd.DataFrame({"jobs": j, "share": 100 * j / tot_, "lq": (j / tot_) / nat}).join(Mx[["name_c"]])
    df = df[df.jobs >= 200].sort_values("jobs", ascending=False)
    return dict(title=f"{icon} {title}", table=top_table(df, ["name_c", "jobs", "share", "lq"], ["Gemeinde", "Arbeitsplätze", "% der lokalen Arbeitsplätze", "× Schweizer Anteil"], n), source=src)
ADV.append(dict(id="industry", name="Industrieberater", icon="⚙️", color="#d98c3a", lens="industry", lens_name="Industrieanteil",
    quote="Pharma am Rhein, Uhren im Jurabogen, Maschinen überall dazwischen.",
    sections=[lq_table([21], f"{noga_lab[21]} (NOGA 21)", "💊"), lq_table([26], "Uhren & Elektronik (NOGA 26)", "⌚"), lq_table([28, 25, 27, 29, 30], "Maschinen & Metall", "⚙️"),
              lq_table([10, 11], "Nahrungsmittel & Schokolade", "🍫"), lq_table([64, 66], "Banken", "🏦"), lq_table([46], "Grosshandel & Rohstoffhandel", "📦")]))
sci_df = uni.sort_values("students", ascending=False)
ADV.append(dict(id="science", name="Wissenschaftsberater", icon="🧪", color="#4fa8e8", lens="science", lens_name="Wissenschaft",
    quote=f"{nf(uni.students.sum())} Studierende an {len(uni)} Hochschulen. ETH und EPFL sind unsere Grossen Bibliotheken.",
    sections=[dict(title="Hochschulen nach Studierenden", table=dict(cols=["Hochschule", "Typ", "Studierende", "Aufwand (Mio. CHF)"], rows=[dict(c=[u["name"], UNI_TYPE_DE.get(u.type, u.type), int(u.students) if pd.notna(u.students) else "—", round(u.expenditure_chf / 1e6) if pd.notna(u.expenditure_chf) else "—"], go=str(int(u.bfs_nr)) if pd.notna(u.bfs_nr) else None) for _, u in sci_df.iterrows()]), source="BFS SHIS 2025/26, BFS Finanzen der Hochschulen"),
              lq_table([72], f"{noga_lab[72]} (NOGA 72)", "🔬"), lq_table([62, 63], "IT-Dienstleistungen", "💻"),
              dict(title="Tertiärabschlüsse nach Verwaltungsbezirk (25+)", table=top_table(edu.set_index("district").sort_values("tertiary_pct", ascending=False).assign(name_c=lambda d: d.index), ["name_c", "tertiary_pct"], ["Verwaltungsbezirk", "% tertiär"], 15, go=None), source="BFS Strukturerhebung 2022–2024")]))
cult_df = kgs.groupby("bfs_nr").size().rename("objects").to_frame().join(Mx[["name_c", "pop"]]).join(kgs[kgs.category == "A"].groupby("bfs_nr").size().rename("a"))
ADV.append(dict(id="culture", name="Kulturberater", icon="🎭", color="#c77ddb", lens="culture", lens_name="Kultur",
    quote=f"{nf(len(kgs))} Kulturgüter, davon {nf(int((kgs.category=='A').sum()))} von nationaler Bedeutung, und {len(unesco)} UNESCO-Welterbestätten.",
    sections=[dict(title="Meiste Kulturgüter von nationaler Bedeutung (A)", table=top_table(cult_df.sort_values("a", ascending=False), ["name_c", "a", "objects"], ["Gemeinde", "A-Objekte", "Alle Objekte"], 15), source="BABS KGS-Inventar 2026"),
              dict(title="Kulturgüter nach Art", bars=[dict(label=KGS_CAT_DE.get(k, k), v=int(v), txt=nf(v)) for k, v in kgs.game_category.value_counts().items()], source="BABS KGS-Inventar 2026"),
              dict(title="UNESCO-Welterbe", table=dict(cols=["Stätte", "Art", "Jahr"], rows=[dict(c=[UNESCO_NAME_DE.get(u["name"], u["name"]), UNESCO_TYPE_DE.get(u.type, u.type), int(u.inscription_year)]) for _, u in unesco.sort_values("inscription_year").iterrows()]), source="UNESCO"),
              dict(title="Hotelübernachtungen 2025", table=top_table(Mx.sort_values("hotel_overnight_stays", ascending=False), ["name_c", "hotel_overnight_stays", "hotel_bed_occupancy_pct"], ["Gemeinde", "Übernachtungen", "Bettenauslastung %"], 15), source="BFS HESTA 2025")]))
ADV.append(dict(id="faith", name="Religionsberater", icon="🙏", color="#e8e3c4", lens="faith_pts", lens_name="Glaube",
    quote="Eine katholische und eine reformierte Hälfte, ein wachsender Anteil Konfessionsloser – und über 2’600 Kirchen, Kapellen und Klöster im Kulturgüterinventar.",
    sections=[dict(title="Religionszugehörigkeit nach Zivilisation (15+, 2024)", table=dict(cols=["Kanton", "Katholisch %", "Reformiert %", "Muslimisch %", "Konfessionslos %"], rows=[dict(c=[c, round(r.catholic_pct, 1), round(r.reformed_pct, 1), round(r.muslim_pct, 1), round(r.none_pct, 1)]) for c, r in rel.sort_values("none_pct", ascending=False).iterrows()]), source="BFS Strukturerhebung 2024"),
              dict(title="Meiste sakrale Kulturgüter (KGS: Kirchen, Klöster, Kapellen)", table=top_table(kgs[kgs.game_category == "faith"].groupby("bfs_nr").size().rename("n").to_frame().join(Mx[["name_c"]]).sort_values("n", ascending=False), ["name_c", "n"], ["Gemeinde", "Objekte"], 15), source="BABS KGS-Inventar 2026")]))
gdp_e = pw.copy()
cap_cat = pp.groupby("main_category").capacity_kw.sum().sort_values(ascending=False) / 1000 if "main_category" in pp else pp.groupby("category").capacity_kw.sum() / 1000
ADV.append(dict(id="energy", name="Energieberater", icon="⚡", color="#f2c94c", lens="energy", lens_name="Kraftwerke",
    quote="Wasser ist unser Öl: die Staumauern der Alpen, vier Reaktoren an Aare und Rhein und ein Solardach auf jeder zweiten Scheune.",
    sections=[dict(title="Installierte Leistung nach Technologie (erfasste Anlagen, MW)", bars=[dict(label=POWER_CAT_DE.get(str(k), str(k)), v=float(v), txt=nf(v)) for k, v in cap_cat.items()], source="BFE-Register (Anlagen ≥1 MW + alle Nicht-Solaranlagen)"),
              dict(title="Grösste Wasserkraftwerke", table=dict(cols=["Kraftwerk", "Typ", "MW", "GWh/Jahr"], rows=[dict(c=[h["name"], HYD_TYPE_DE.get(h.type, h.type), round(h.capacity_mw), round(h.production_gwh)]) for _, h in hyd.sort_values("production_gwh", ascending=False).head(15).iterrows()]), source="BFE WASTA 2025"),
              dict(title="Kernkraftwerke", table=dict(cols=["Kraftwerk", "MW netto", "GWh 2025"], rows=[dict(c=[n["name"], n.net_capacity_mw, n.net_production_gwh_2025 if pd.notna(n.net_production_gwh_2025) else "—"]) for _, n in nuc.iterrows()]), source="ENSI"),
              dict(title="Solar-Spitzenreiter (W pro Einwohner)", table=top_table(Mx[Mx["pop"] >= 1000].assign(solar_w=lambda d: d.power_solar_kw / d["pop"] * 1000).sort_values("solar_w", ascending=False), ["name_c", "solar_w", "power_n_solar"], ["Gemeinde", "W/Einw.", "Anlagen"], 15), source="BFE-Register")]))
ac = pd.read_csv(P / "alpine_crossings.csv")
ac_cols = [c for c in ["crossing", "mode", "heavy_goods_vehicles_2024", "heavy_goods_vehicles_2025", "rail_net_tonnes_2024", "rail_net_tonnes_2025"] if c in ac.columns]
ac_val = {"crossing": lambda v: AC_NAME_DE.get(v, v), "mode": lambda v: AC_MODE_DE.get(v, v)}
ADV.append(dict(id="trade", name="Handels- & Verkehrsberater", icon="🚆", color="#90a4ae", lens="rail", lens_name="Bahnpassagiere",
    quote=f"Allein Zürich HB zählt {nf(stations.pax_daily_avg.max())} Passagiere pro Tag. Der Güterverkehr quert die Alpen auf der Schiene durch die Basistunnel.",
    sections=[dict(title="Meistfrequentierte Bahnhöfe (pro Tag)", table=dict(cols=["Bahnhof", "Passagiere/Tag"], rows=[dict(c=[s["name"], int(s.pax_daily_avg)], go=str(int(s.bfs_nr)) if pd.notna(s.bfs_nr) else None) for _, s in stations.dropna(subset=["pax_daily_avg"]).sort_values("pax_daily_avg", ascending=False).head(15).iterrows()]), source="SBB"),
              dict(title="Flughäfen (Passagiere 2025)", table=dict(cols=["Flughafen", "IATA", "Passagiere 2025"], rows=[dict(c=[a["name"], a.iata if isinstance(a.iata, str) else "", int(a.passengers_2025) if pd.notna(a.passengers_2025) else "—"]) for _, a in airports.sort_values("passengers_2025", ascending=False).iterrows()]), source="BFS Zivilluftfahrt 2025"),
              dict(title="Rheinhäfen (Tonnen)", table=dict(cols=["Hafen"] + [f"Total t {c[-4:]}" for c in ports.columns if c.startswith("total")], rows=[dict(c=[r_[ports.columns[0]]] + [int(r_[c]) if pd.notna(r_[c]) else "—" for c in ports.columns if c.startswith("total")]) for _, r_ in ports.iterrows()]), source="Schweizerische Rheinhäfen"),
              dict(title="Alpenquerender Güterverkehr", table=dict(cols=[AC_COL_DE.get(c, c) for c in ac_cols], rows=[dict(c=[(ac_val[c](v) if c in ac_val else v) if not isinstance(v, float) else (round(v) if pd.notna(v) else "—") for c, v in zip(ac_cols, r_[ac_cols].tolist())]) for _, r_ in ac.iterrows()]), source="BAV Verlagerungsbericht / Alpinfo 2025")]))
ADV.append(dict(id="military", name="Militärberater", icon="🛡", color="#c0392b", lens="military", lens_name="Militärstandorte",
    quote=f"Bewaffnete Neutralität: {len(mil)} Anlagen im Sachplan Militär, davon {int((mil.type=='air_base').sum())} Militärflugplätze.",
    sections=[dict(title="Anlagen nach Typ", bars=[dict(label=MIL_TYPE_DE.get(k, k.replace("_", " ")), v=int(v), txt=str(v)) for k, v in mil.type.value_counts().items()], source="VBS Sachplan Militär"),
              dict(title="Militärflugplätze", table=dict(cols=["Flugplatz"], rows=[dict(c=[r_["name"]]) for _, r_ in mil[mil.type == "air_base"].iterrows()]), source="VBS"),
              dict(title="Waffenplätze", table=dict(cols=["Anlage"], rows=[dict(c=[r_["name"]]) for _, r_ in mil[mil.type.str.startswith("training_area")].iterrows()]), source="VBS")]))
ADV.append(dict(id="foreign", name="Aussenberater", icon="🕊", color="#4fa8e8", lens="foreign_pct", lens_name="Ausländer",
    quote="Genf beherbergt die Welt: rund 29’000 Menschen arbeiten dort für internationale Organisationen (OCSTAT 2025).",
    sections=[dict(title="Internationale Organisationen (Genf)", table=dict(cols=["Abk.", "Organisation", "Typ"], rows=[dict(c=[o.abbr, IO_NAME_DE.get(o["name"], o["name"]), IO_TYPE_DE.get(o.type, o.type)]) for _, o in io.iterrows()]), source="OCSTAT 2025 (Koordinaten aus Adressen geokodiert)"),
              dict(title="Höchster Ausländeranteil (2025)", table=top_table(Mx[Mx["pop"] >= 2000].sort_values("foreign_pct_2025", ascending=False), ["name_c", "foreign_pct_2025"], ["Gemeinde", "% Ausländer"], 15), source="STATPOP 2025"),
              dict(title="Volksabstimmungen: Ergebnis Schweiz", bars=[dict(label=f"{vote_short(r_)} ({str(r_.date)[:4]})", v=float(r_.yes_pct), color="#4caf50" if r_.accepted else "#c0392b", txt=f"{r_.yes_pct:.1f}%") for _, r_ in vidx.iterrows()], source="Bundeskanzlei")]))
ADV.append(dict(id="domestic", name="Innenberater", icon="🏠", color="#7cc455", lens="pop_density", lens_name="Bevölkerung",
    quote=f"{nf(M['pop'].sum())} Bürger in {nf(len(M))} Gemeinden, vier Sprachen und in den Städten kaum leere Wohnungen.",
    sections=[dict(title="Grösste Städte", table=top_table(Mx.sort_values("pop", ascending=False), ["name_c", "pop", "foreign_pct_2025", "age_65p_pct_2025"], ["Stadt", "Einwohner", "% Ausländer", "% 65+"], 20), source="swissBOUNDARIES3D / STATPOP 2025"),
              dict(title="Sprachen (Amtssprache der Gemeinden)", bars=[dict(label=LANG_LABEL[k], v=float(v), txt=nf(v)) for k, v in M.groupby("lang")["pop"].sum().sort_values(ascending=False).items()], source="BFS Sprachgebiete"),
              dict(title="Knappster Wohnraum (tiefste Leerwohnungsziffer, ≥10’000 Einwohner)", table=top_table(Mx[Mx["pop"] >= 10000].sort_values("vacancy_rate_pct"), ["name_c", "vacancy_rate_pct", "pop"], ["Gemeinde", "Leerwohnungen %", "Einwohner"], 15), source="BFS 2026"),
              dict(title="Älteste Gemeinden (≥1’000 Einwohner)", table=top_table(Mx[Mx["pop"] >= 1000].sort_values("age_65p_pct_2025", ascending=False), ["name_c", "age_65p_pct_2025"], ["Gemeinde", "% 65+"], 15), source="STATPOP 2025")]))
ADV.append(dict(id="disaster", name="Katastrophenberater", icon="🌋", color="#e8643a", lens="quakes", lens_name="Erdbeben",
    quote=f"Basel 1356 (Mw 6.6) ist unser schwerstes überliefertes Erdbeben; Lawinen haben seit 1970 {nf(int(av.dead.sum()))} Menschen getötet.",
    sections=[dict(title="Stärkste Erdbeben im Katalog", table=dict(cols=["Datum", "Magnitude", "Ort"], rows=[dict(c=[str(e.time)[:10], round(e.magnitude, 1), e.place if isinstance(e.place, str) else ""]) for _, e in eq.sort_values("magnitude", ascending=False).head(15).iterrows()]), source="SED ECOS-09 + instrumenteller Katalog"),
              dict(title="Lawinentote nach Kanton (seit 1970/71)", bars=[dict(label=str(k), v=float(v), txt=str(int(v))) for k, v in av.groupby("canton").dead.sum().sort_values(ascending=False).head(12).items()], source="SLF"),
              dict(title="Todesopfer durch Naturgefahren nach Jahrzehnt", bars=[dict(label=f"{int(d)}er", v=float(v), txt=str(int(v))) for d, v in pd.read_csv(P / "natural_hazard_fatalities_by_year.csv").assign(dec=lambda d: d.year // 10 * 10).groupby("dec").total.sum().items()], source="WSL-Datenbank der Todesfälle durch Naturgefahren")]))
ADV.append(dict(id="land", name="Land- & Ernährungsberater", icon="🌾", color="#7cc455", lens="farmland", lens_name="Landwirtschaftsfläche",
    quote=f"{nf(int(M.farms.sum()))} Landwirtschaftsbetriebe und {nf(int(M.cattle.sum()))} Rinder. Die Alpweiden geben uns Käse, das Lavaux und das Wallis Wein.",
    sections=[dict(title="Bodenbedeckung der Schweiz", bars=[dict(label=LC_GROUPS[k][0], v=float(cnt[:, k].sum() / cnt.sum() * 100), color=LC_GROUPS[k][1], txt=f"{cnt[:, k].sum() / cnt.sum() * 100:.1f}%") for k in range(len(LC_GROUPS))], source="BFS Arealstatistik"),
              dict(title="Meiste Rinder", table=top_table(Mx.sort_values("cattle", ascending=False), ["name_c", "cattle", "farms"], ["Gemeinde", "Rinder", "Betriebe"], 15), source="BFS Landwirtschaftliche Strukturerhebung 2025"),
              dict(title="Höchster Bio-Anteil (≥ 20 Betriebe)", table=top_table(Mx[Mx.farms >= 20].sort_values("organic_share_pct", ascending=False), ["name_c", "organic_share_pct", "farms"], ["Gemeinde", "% Bio-Fläche", "Betriebe"], 15), source="BFS Landwirtschaftliche Strukturerhebung 2025"),
              dict(title="Ressourcen auf der Karte", bars=[dict(label=RES_NAMES[k], v=int((res == k).sum()), txt=str(int((res == k).sum()))) for k in range(8)], source="SwissCiv-Regeln (siehe ?)")]))

# ---------------------------------------------------------------- guided tour (all captions from the data above)
def wfind(part):
    return next((w for w in WONDERS if part in w["name"]), None)
TOUR = []
def stop(E, N, scale, title, text, lens="terrain", city=None):
    TOUR.append(dict(E=rd(E, 0), N=rd(N, 0), scale=scale, title=title, text=text, lens=lens, city=city))
stop(2660000, 1185000, None, "SwissCiv", f"{nf(NH)} Felder, {nf(len(M))} Gemeinden, 26 Zivilisationen, {M['pop'].sum()/1e6:.2f} Mio. Bürger. Jedes Feld beruht auf echten Daten.")
z = M.loc[261]
stop(z.E, z.N, 0.02, "Zürich", f"{nf(z.jobs)} Arbeitsplätze. " + "; ".join(r["highlights"][0] for r in rows if r["bfs_nr"] == 261 and r["highlights"])[:220], "gdp", 261)
b_ = M.loc[2701]
stop(b_.E, b_.N, 0.02, "Basel: Pharma-Campus", next((d_["why"] for d_ in districts_for(2701) if "Pharma" in d_["name"]), ""), "pharma", 2701)
jura = M[M.name == "La Chaux-de-Fonds"]
if len(jura):
    j_ = jura.iloc[0]
    stop(j_.E, j_.N, 0.012, "Das Watch Valley", next((d_["why"] for d_ in districts_for(int(jura.index[0])) if "Uhrmacher" in d_["name"]), ""), "watches", int(jura.index[0]))
gv = M[M.name == "Genève"]
if len(gv):
    g_ = gv.iloc[0]
    stop(g_.E, g_.N, 0.02, "Genf: Diplomatenviertel", "Sitz des UNO-Büros, des IKRK, der WHO und der WTO; rund 29’000 Menschen arbeiten für internationale Organisationen (OCSTAT 2025).", "foreign_pct", int(gv.index[0]))
for pref, lens_ in [("Dufourspitze", "elev"), ("Grosser Aletschgletscher", "glacier"), ("Grande Dixence", "hydro")]:
    w = wfind(pref)
    if w:
        stop(w["E"], w["N"], 0.012, w["name"], w["rule"], lens_)
w = wfind("Gotthard")
if w:
    stop(w["E"], w["N"], 0.008, w["name"], w["rule"] + " Die Bahn trägt den Grossteil des alpenquerenden Güterverkehrs.", "rail")
stop(2611000, 1267000, 0.008, "Basel 1356", "Das stärkste Erdbeben im Katalog nördlich der Alpen (Mw 6.6). Die Ansichten unter «Katastrophen» zeigen, wo die Erde noch bebt.", "maxquake")
zg = M[M.name == "Zug"]
if len(zg):
    z_ = zg.iloc[0]
    stop(z_.E, z_.N, 0.014, "Zug: Handelshaus", next((d_["why"] for d_ in districts_for(int(zg.index[0])) if "Handelshaus" in d_["name"]), "") or "Höchstes BIP pro Kopf aller Kantone.", "income", int(zg.index[0]))
stop(2660000, 1185000, None, "Röstigraben", "Die Abstimmung über die Masseneinwanderungsinitiative 2014 spaltete das Land entlang der Sprachgrenzen. Die Ansichten unter «Volksabstimmungen» laden zum Erkunden ein.", "vote_" + str(vidx[vidx.title_en.str.contains("immigration", case=False)].vote_id.iloc[0]) if vidx.title_en.str.contains("immigration", case=False).any() else "lang")

# ---------------------------------------------------------------- sources
# German display text for the source list (titles, publishers, units, licences come in English from the fetch scripts' meta files).
SRC_TITLE_DE = {
    "agriculture_municipality": "Landwirtschaftliche Strukturerhebung pro Gemeinde 2025",
    "airports": "Flughäfen und Flugplätze mit Linien- und Charterpassagieren (2019, 2024, 2025)",
    "alpine_crossings": "Alpenquerender Güterverkehr durch die Schweiz pro Übergang, 2024 und 2025",
    "arealstatistik": "Arealstatistik Schweiz, letzte Erhebung pro 100-m-Stichprobenpunkt (NOAS04)",
    "arealstatistik_classes": "Klassenbezeichnungen der Arealstatistik (AS_72 und LC_27)",
    "avalanche_accidents": "Lawinenunfälle in der Schweiz seit 1970/71 (Unfälle mit erfassten Personen oder Sachschaden)",
    "cableways": "Seilbahnen mit Bundeskonzession (BAV-Register)",
    "climate_normals": "Klimamittel 1991–2020 pro SwissMetNet-Station (berechnet aus Jahreswerten von MeteoSchweiz)",
    "dams": "Talsperren unter Bundesaufsicht",
    "dem": "Digitales Höhenmodell der Schweiz, 100 m (aus swissALTIregio 10 m umgerechnet)",
    "earthquakes": "Erdbeben in und um die Schweiz: SED-Katalog (M≥2.0 seit 1975) + historischer Katalog ECOS-09 (M≥4.0)",
    "education_canton": "Höchste abgeschlossene Ausbildung, Bevölkerung ab 25 Jahren, nach Kanton, 2022–2024 kumuliert",
    "education_district": "Höchste abgeschlossene Ausbildung, Bevölkerung ab 25 Jahren, nach Verwaltungsbezirk, 2022–2024 kumuliert",
    "elections_nr2023_municipality": "Nationalratswahlen 2023: Parteistärken (%) und Wahlbeteiligung pro Gemeinde",
    "gdp_canton": "Kantonales BIP 2011–2024 (zu laufenden Preisen) und BIP pro Kopf",
    "gemeinden_portraits": "Regionalporträts 2021: Gemeinden – Kennzahlen (alle Gemeinden)",
    "glaciers": "Schweizerisches Gletscherinventar 2016 (SGI2016), Gletscherumrisse",
    "gva_canton_branch": "Bruttowertschöpfung nach Kanton und Wirtschaftszweig (NOGA-Abschnittsgruppen)",
    "hydropower": "Statistik der Wasserkraftanlagen der Schweiz (WASTA) > 300 kW, Stand 2025",
    "international_orgs": "Internationale Organisationen mit Sitzabkommen in Genf, dazu das Bundeshaus in Bern",
    "kgs": "Schweizerisches Inventar der Kulturgüter von nationaler (A) und regionaler (B) Bedeutung (KGS-Inventar 2021, kantonale Listen Stand 1.1.2026)",
    "lakes": "Seen und Stauseen (Hydrografie swissTLMRegio 2026)",
    "languages_district": "Hauptsprachen nach Verwaltungsbezirk, Strukturerhebung 2022–2024 kumuliert",
    "languages_municipality": "Sprachgebiet und Anteile der Hauptsprachen pro Gemeinde",
    "military": "Militärische Infrastruktur gemäss Sachplan Militär (in Kraft)",
    "boundaries": "swissBOUNDARIES3D Verwaltungseinheiten (Stände 2016–2026)",
    "municipality_mutations": "Zuordnung der Gemeindenummern 1.1.2000 → 6.12.2026 (Amtliches Gemeindeverzeichnis)",
    "municipality_mutations_events": "Gemeindemutationen seit 2000 (BFS)",
    "natural_hazard_fatalities_by_year": "Todesopfer durch Naturgefahren pro Jahr in der Schweiz nach Prozess (ohne Lawinen)",
    "noga_labels": "NOGA-2008-Abteilungen (2-stellig) mit deutschen, französischen und englischen Bezeichnungen",
    "nuclear": "Schweizer Kernkraftwerke: Nettoleistung und Nettoproduktion 2024/2025",
    "parks": "Schweizerischer Nationalpark, Pärke von nationaler Bedeutung und BLN-Landschaften (BAFU)",
    "peaks": "Benannte Gipfel (swissNAMES3D 2026: Hauptgipfel, Gipfel, Alpiner Gipfel)",
    "ports": "Schweizerische Rheinhäfen: wasserseitiger Güterumschlag pro Hafen (2024, 2025)",
    "power_by_municipality": "Installierte elektrische Leistung pro Gemeinde und Technologie (BFE-Register)",
    "power_plants": "Stromproduktionsanlagen ≥ 1 MW und alle Nicht-PV-Anlagen (BFE-Register)",
    "power_plants_all": "Alle registrierten Stromproduktionsanlagen (BFE-Register)",
    "rail_lines": "Schienennetz der Schweiz (BAV Schienennetz), auf 50 m vereinfacht",
    "religion_canton": "Religionszugehörigkeit nach Kanton 2024 (Strukturerhebung)",
    "rents_canton": "Durchschnittliche Netto-Monatsmiete nach Kanton und Zimmerzahl 2024",
    "rivers": "Benannte Fliessgewässer (Hydrografie swissTLMRegio 2026, Grössenklassen 4–7)",
    "roads": "Achsen der Nationalstrassen, auf 50 m vereinfacht",
    "statent_ha": "STATENT Arbeitsstätten und Beschäftigte pro Hektare 2024",
    "statent_municipality_noga": "STATENT 2024: Arbeitsstätten, Beschäftigte und VZÄ pro Gemeinde und NOGA-2008-Abteilung",
    "statent_municipality_total": "STATENT 2024: Arbeitsstätten, Beschäftigte und VZÄ pro Gemeinde und Sektor",
    "stations": "Haltestellen des öffentlichen Verkehrs (BAV/DiDok) mit SBB-Passagierfrequenzen",
    "statpop_ha": "STATPOP Bevölkerung und Haushalte pro Hektare 2025",
    "taxable_income_municipality": "Direkte Bundessteuer, natürliche Personen, pro Gemeinde, Steuerjahr 2023",
    "tourism_canton": "HESTA Hotelangebot und -nachfrage pro Kanton 2025",
    "tourism_municipality": "HESTA Hotelangebot und -nachfrage pro Gemeinde 2025",
    "tunnels_passes": "Wichtige Alpenpässe und Tunnel (kuratiert)",
    "unemployment": "Registrierte Arbeitslosenquote nach Kanton, Jahresdurchschnitt 2025",
    "unesco": "UNESCO-Welterbestätten in der Schweiz (13)",
    "universities": "Schweizer Hochschulen: Studierende, Personal (VZÄ) und Aufwand",
    "vacancy_municipality": "Leerwohnungen pro Gemeinde am 1. Juni 2026 (Leerwohnungszählung)",
    "votes_index": "Verzeichnis ausgewählter eidgenössischer Volksabstimmungen mit Ergebnis Schweiz",
    "votes_municipality": "Ergebnisse von 11 bedeutenden eidgenössischen Volksabstimmungen (2009–2024) pro Gemeinde",
    "wonders_candidates": "Kandidaten für Naturwunder (Verknüpfung von UNESCO, Pärken, BLN und swisstopo-Gipfeln)",
}
SRC_PUBLISHER_DE = [  # phrase replacements, applied in order
    ("Federal Statistical Office (BFS/OFS)", "Bundesamt für Statistik (BFS)"), ("Federal Statistical Office (BFS)", "Bundesamt für Statistik (BFS)"),
    ("Federal Office of Civil Aviation (BAZL)", "Bundesamt für Zivilluftfahrt (BAZL)"), ("coordinates OurAirports", "Koordinaten OurAirports"),
    ("Federal Office of Transport (BAV/FOT)", "Bundesamt für Verkehr (BAV)"), ("Federal Office of Transport (BAV/OFT)", "Bundesamt für Verkehr (BAV)"),
    ("via geo.admin.ch API layer attributes", "über Layer-Attribute der geo.admin.ch-API"),
    ("WSL Institute for Snow and Avalanche Research SLF", "WSL-Institut für Schnee- und Lawinenforschung SLF"),
    ("Federal Office of Meteorology and Climatology MeteoSwiss (open data, ogd-smn)", "Bundesamt für Meteorologie und Klimatologie MeteoSchweiz (Open Data, ogd-smn)"),
    ("Swiss Federal Office of Energy (SFOE/BFE)", "Bundesamt für Energie (BFE)"), ("SFOE/BFE plant register", "BFE-Anlagenregister"),
    ("Federal Office of Topography (swisstopo)", "Bundesamt für Landestopografie (swisstopo)"), ("Federal Office of Topography swisstopo", "Bundesamt für Landestopografie swisstopo"),
    ("Swiss Seismological Service (SED) at ETH Zurich", "Schweizerischer Erdbebendienst (SED) an der ETH Zürich"),
    ("national accounts - cantonal GDP", "Volkswirtschaftliche Gesamtrechnung – kantonales BIP"), ("via voteinfo OGD", "über voteinfo OGD"),
    ("GLAMOS - Glacier Monitoring Switzerland (VAW-ETH, UZH, UniFR; based on swisstopo swissTLM3D)", "GLAMOS – Glacier Monitoring Switzerland (VAW-ETH, UZH, UniFR; basierend auf swisstopo swissTLM3D)"),
    ("for the list; swisstopo address search for coordinates", "für die Liste; swisstopo-Adresssuche für die Koordinaten"),
    ("Federal Office for Civil Protection (BABS/OFPP)", "Bundesamt für Bevölkerungsschutz (BABS)"),
    ("Federal Department of Defence, Civil Protection and Sport (DDPS/VBS), via geo.admin.ch", "Eidgenössisches Departement für Verteidigung, Bevölkerungsschutz und Sport (VBS), über geo.admin.ch"),
    ("Swiss Federal Institute for Forest, Snow and Landscape Research WSL (EnviDat)", "Eidgenössische Forschungsanstalt für Wald, Schnee und Landschaft WSL (EnviDat)"),
    ("English labels: Eurostat NACE Rev. 2 codelist", "englische Bezeichnungen: Eurostat-Codeliste NACE Rev. 2"),
    ("Swiss Federal Nuclear Safety Inspectorate (ENSI)", "Eidgenössisches Nuklearsicherheitsinspektorat (ENSI)"),
    ("Federal Office for the Environment (BAFU/FOEN)", "Bundesamt für Umwelt (BAFU)"), ("Pronovo register", "Pronovo-Register"),
    ("Federal Roads Office (ASTRA/FEDRO)", "Bundesamt für Strassen (ASTRA)"), ("distributed via data.geo.admin.ch", "bereitgestellt über data.geo.admin.ch"),
    ("SBB AG (passenger frequencies)", "SBB AG (Passagierfrequenzen)"), ("Federal Tax Administration (ESTV/AFC)", "Eidgenössische Steuerverwaltung (ESTV)"),
    ("HESTA accommodation statistics", "Beherbergungsstatistik HESTA"), ("Wikidata (gap fill)", "Wikidata (Lückenfüllung)"), ("swissALTI3D via geo.admin.ch", "swissALTI3D über geo.admin.ch"),
    ("State Secretariat for Economic Affairs (SECO), AMSTAT; distributed by BFS", "Staatssekretariat für Wirtschaft (SECO), AMSTAT; publiziert vom BFS"),
    ("UNESCO World Heritage Centre (list); BAK and BAFU/FOEN (perimeters)", "UNESCO-Welterbezentrum (Liste); BAK und BAFU (Perimeter)"),
    ("SHIS; geocoding swisstopo", "SHIS; Geokodierung swisstopo"), ("derived: ", "abgeleitet: "), ("(Port of Switzerland)", "(Port of Switzerland)"),
]
SRC_UNIT_DE = {
    "hectare": "Hektare", "mutation event": "Mutationsereignis", "point (crossing)": "Punkt (Übergang)", "point (weather station)": "Punkt (Wetterstation)",
    "watercourse (line)": "Gewässer (Linie)", "municipality": "Gemeinde", "classification": "Klassifikation", "glacier polygon": "Gletscherpolygon",
    "hectare (sample point at hectare corner coordinates)": "Hektare (Stichprobenpunkt an der Hektar-Eckkoordinate)", "line segment": "Liniensegment",
    "point (avalanche start zone)": "Punkt (Anrissgebiet)", "polygon": "Polygon", "district": "Verwaltungsbezirk", "point": "Punkt", "lake polygon": "Seepolygon",
    "point (institution seat)": "Punkt (Sitz der Institution)", "vote": "Abstimmung", "canton": "Kanton", "municipality / district / canton": "Gemeinde / Verwaltungsbezirk / Kanton",
    "class code": "Klassencode", "point (valley station)": "Punkt (Talstation)", "raster cell 100 m": "Rasterzelle 100 m", "country-year": "Land-Jahr",
}
SRC_LICENSE_DE = {
    "BFS: reproduction with source citation; OurAirports: public domain": "BFS: Wiedergabe mit Quellenangabe; OurAirports: gemeinfrei",
    "OGD, free use, must cite source": "OGD, freie Nutzung, Quellenangabe erforderlich",
    "CC BY 4.0, cite SLF / EnviDat dataset": "CC BY 4.0, Quellenangabe SLF / EnviDat-Datensatz",
    "publisher statistics, cite source": "Statistik des Herausgebers, Quellenangabe erforderlich",
    "per-row source; swisstopo OGD, Wikidata CC0": "Quelle pro Zeile; swisstopo OGD, Wikidata CC0",
    "Open Government Data (OGD) swisstopo, free use, must cite source": "Open Government Data (OGD) swisstopo, freie Nutzung, Quellenangabe erforderlich",
    "Federal publication, cite source": "Publikation des Bundes, Quellenangabe erforderlich",
    "OGD, free use, must cite source (BFS GEOSTAT)": "OGD, freie Nutzung, Quellenangabe erforderlich (BFS GEOSTAT)",
    "OGD / open use, must cite source (BFS STATENT)": "OGD / offene Nutzung, Quellenangabe erforderlich (BFS STATENT)",
    "SED open data, cite 'Swiss Seismological Service (SED) at ETH Zurich'": "SED Open Data, Quellenangabe «Schweizerischer Erdbebendienst (SED) an der ETH Zürich»",
    "Open use, must cite source (SECO/BFS)": "Offene Nutzung, Quellenangabe erforderlich (SECO/BFS)",
    "Open Government Data (free use, source must be cited)": "Open Government Data (freie Nutzung, Quellenangabe erforderlich)",
    "CC BY 4.0, source: MeteoSwiss": "CC BY 4.0, Quelle: MeteoSchweiz",
    "Open use, must cite source (ESTV)": "Offene Nutzung, Quellenangabe erforderlich (ESTV)",
    "OGD / open use, must cite source (opendata.swiss terms)": "OGD / offene Nutzung, Quellenangabe erforderlich (Nutzungsbedingungen opendata.swiss)",
    "OGD / open use, must cite source": "OGD / offene Nutzung, Quellenangabe erforderlich",
    "OGD / open use, must cite source (BFS)": "OGD / offene Nutzung, Quellenangabe erforderlich (BFS)",
    "free use with citation (see ReadMe in archive)": "freie Nutzung mit Quellenangabe (siehe ReadMe im Archiv)",
    "ODbL, cite WSL / EnviDat": "ODbL, Quellenangabe WSL / EnviDat",
}


def publisher_de(s):
    for a, b in SRC_PUBLISHER_DE:
        s = s.replace(a, b)
    return s


SOURCES = []
seen_ids = set()
for f in sorted(P.glob("*.meta.json")):
    try:
        mm = json.loads(f.read_text())
    except Exception:
        continue
    sid = mm.get("id", f.stem.replace(".meta", ""))
    if sid in seen_ids:
        continue
    seen_ids.add(sid)
    unit, lic = mm.get("unit_of_analysis", ""), mm.get("license", "")
    SOURCES.append(dict(id=sid, title=SRC_TITLE_DE.get(sid, mm.get("title", sid)), publisher=publisher_de(mm.get("publisher", "")), url=mm.get("url", ""), year=mm.get("year"),
                        unit=SRC_UNIT_DE.get(unit, unit), license=SRC_LICENSE_DE.get(lic, lic)))
log("sources", len(SOURCES))

# ---------------------------------------------------------------- write
hex_cols = dict(q=grid.q.tolist(), r=grid.r.tolist(), t=t.tolist(), feat=feat.tolist(), hill=hill.astype(int).tolist(), river=river_flag.tolist(),
                elev=np.round(elev).astype(int).tolist(), canton=grid.canton_i.astype(int).tolist(), muni=grid.bfs_nr.astype(int).tolist(),
                res=res.tolist(), imp=imp.tolist(), urban=col_list(S_urban, 2), pop=np.round(H["pop"]).astype(int).tolist(), jobs=np.round(H.jobs).astype(int).tolist(),
                lcmix=[[round(float(x), 2) for x in row] for row in share], **{k: v.tolist() for k, v in YIELDS.items()})
hex_cols.update(lens_cols)
hexes = dict(cols=hex_cols, canton_codes=CANTONS, why=why, lc_names=[g[0] for g in LC_GROUPS], lc_colors=[g[1] for g in LC_GROUPS])

nat = dict(pop=int(M["pop"].sum()), jobs=int(M.jobs.sum()), gdp_mchf=float(nat_gdp), **{k: int(v.sum()) for k, v in YIELDS.items()})
RULES = [
    dict(key="map", title="Karte & Felder", text=f"{nf(NH)} Hexfelder (Spitze oben) zu je {HEX_KM2:.2f} km² in Schweizer LV95-Koordinaten. Jede Statistik auf Hektarebene (Bevölkerung, Arbeitsplätze, 4.1 Mio. Stichprobenpunkte der Bodenbedeckung, 100-m-Höhenzellen) wird in das Feld summiert, das sie enthält."),
    dict(key="terrain", title="Gelände", text="See: ≥50% Wasserpunkte. Gletscher: ≥45% Gletscher/Firn. Gebirge: mittlere Höhe ≥2350 m, oder ≥1700 m mit ≥45% Fels+Eis, oder sehr zerklüftet (σ ≥330 m). Tundra: ≥1600 m (alpine Stufe). Ebene: ≥22% Ackerland unter 1000 m. Sonst Grasland. Hügel: σ der Höhe ≥75 m oder Mittel ≥1000 m. Wald: ≥45% Wald. Sumpf: ≥8% Feuchtgebiet."),
    dict(key="food", title="Nahrung", text="Grasland 2, Ebene/Tundra/See 1; +1 bei ≥50% Landwirtschaftsfläche, +1 bei ≥30% Ackerland, +1 bei ≥8% Obstanlagen oder Reben."),
    dict(key="prod", title="Produktion", text="Ebene/Gebirge 1, +1 Hügel, +1 Wald, +log2(1 + Industriearbeitsplätze/250) (max. 5), +1 ab 10 MW installierter Leistung, +1 weiteres ab 300 MW."),
    dict(key="gold", title="Gold", text=f"Auf dem Feld erwirtschaftetes BIP: kantonales BIP {GDP_YEAR}, aufgeteilt nach Vollzeitäquivalenten, dann log2(1 + BIP/25 Mio. CHF). +1 auf Flussfeldern (Handel)."),
    dict(key="sci", title="Wissenschaft", text="log2(1 + (F&E-Arbeitsplätze + ¼ der Bildungsarbeitsplätze + ⅕ der Hochschulstudierenden)/60)."),
    dict(key="cult", title="Kultur & Glaube", text="Kultur: log2(1 + 3·nationale + 0.7·regionale Kulturgüter + Kultur-Arbeitsplätze/60). Glaube: log2(1 + Kirchen, Kapellen und Klöster im Kulturgüterinventar, nationale zählen 3×)."),
    dict(key="resources", title="Ressourcen", text="Wein: ≥6% Reben. Stein: ≥3% Abbaugebiete. Obst: ≥8% Obstanlagen. Alpkäse: ≥40% Alpweiden auf 1200–2300 m. Rinder: oberste 10% der Felder nach geschätztem Rinderbestand (Gemeindezählung auf die Weiden verteilt). Weizen: ≥45% Ackerland. Fisch: Seefelder am Ufer. Holz: ≥75% Wald."),
    dict(key="districts", title="Bezirke", text="Eine Stadt erhält einen Bezirk, wenn der Anteil ihrer Arbeitsplätze in einer Branche (NOGA-Abteilungen, STATENT 2024) mindestens das 2-Fache des Schweizer Anteils bei ≥100 Arbeitsplätzen beträgt, das 1.4-Fache bei ≥3’000 Arbeitsplätzen, oder bei ≥15’000 Arbeitsplätzen. Legendär: ≥6× und ≥1’000 Arbeitsplätze, oder ≥30’000 Arbeitsplätze."),
    dict(key="citizens", title="Bürger", text="Die Erwerbstätigen jeder Gemeinde werden nach NOGA-Abschnitt in 13 Civ-Bürgerklassen gruppiert; jedes Symbol steht für ~1/30 der Arbeitsplätze. Stadtgrösse = 3·log10(Einwohner/100)."),
    dict(key="wonders", title="Weltwunder", text="Naturwunder: die 8 höchsten Gipfel mit mindestens 6 km Abstand, die 4 grössten Gletscher, die 5 grössten Seen, der Nationalpark, der Rheinfall. Weltwunder: alle 13 UNESCO-Stätten, die 3 längsten Tunnel, die höchste Staumauer, das grösste Wasser- und Kernkraftwerk, der meistfrequentierte Bahnhof, Flughafen und Hafen, die 3 grössten Hochschulen, das Bundeshaus und wichtige Genfer Organisationen."),
    dict(key="civs", title="Zivilisationen", text="Die 26 Kantone. Die Farben folgen den Wappen, soweit sie unterscheidbar bleiben. BIP, Religion und Arbeitslosigkeit sind kantonale Statistiken."),
]
CAVEATS = [
    "Hektardaten unterliegen der Geheimhaltungsrundung des BFS (Zellen mit 1–2 Personen werden als 3 publiziert), daher liegen die Feldsummen leicht über den offiziellen Totalen.",
    "Ein Gemeinde-BIP wird in der Schweiz nicht publiziert; Feld- und Stadt-BIP sind Schätzungen aus dem kantonalen BIP, aufgeteilt nach Vollzeitäquivalenten.",
    "Religion ist nur nach Kanton und Bildung nur nach Verwaltungsbezirk verfügbar; diese Ansichten wiederholen den Wert auf jedem Feld.",
    "Das letzte BFS-Regionalporträt stammt von 2021 (Indikatoren 2018–2020); wo vorhanden, werden neuere Quellen verwendet (STATPOP 2025, STATENT 2024, ESTV 2023).",
    "Die Klimawerte sind aus Stationsjahren 1991–2020 von MeteoSchweiz berechnet (nicht die offiziellen Normwerte, deren Datensatz noch nicht publiziert ist) und interpoliert.",
    "Spitäler fehlen: Der Server mit den Kennzahlen der Schweizer Spitäler (BAG) war beim Datenabruf nicht erreichbar.",
    "Die Koordinaten der internationalen Organisationen stammen aus der Geokodierung ihrer Adressen mit der swisstopo-Suche.",
]
meta = dict(R=R, E0=E0, N0=N0, hex_km2=HEX_KM2, generated=str(date.today()), national=nat, rules=RULES, caveats=CAVEATS,
            citizens=[dict(name=nm, icon=ic, color=col, nat=round(float(cit_nat[nm]), 4)) for nm, ic, col, _ in CITIZENS],
            parties=[dict(key=f"nr23_{p}", name=PARTY_DE.get(p, p), color=pc.get(p, "#999"), nat=round(party_nat[p], 1)) for p in PARTIES],
            votes=[dict(key=f"vote_{r_.vote_id}", title=f"{vote_short(r_)} ({str(r_.date)[:4]})", nat=float(r_.yes_pct)) for _, r_ in vidx.iterrows()],
            tour=TOUR,
            yield_rule="siehe Regeln im ?-Fenster",
            # keyed by the yield codes app.js uses (food, prod, gold, sci, cult, faith)
            yield_desc={k: next(r["text"] for r in RULES if r["key"] == ("cult" if k == "faith" else k)) for k in YIELDS})

def dump(name, obj):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=lambda o: rd(o) if isinstance(o, (np.generic,)) else str(o))
    (OUT / name).write_text(s)
    log(f"  {name}: {len(s)/1e6:.2f} MB")

def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return None if not np.isfinite(o) else float(o)
    if o is pd.NA or o is pd.NaT:
        return None
    return o

dump("meta.json", clean(meta))
dump("hexes.json", clean(hexes))
dump("lenses.json", clean(LENSES))
dump("munis.json", clean(dict(fields=fields_json, rows=rows)))
dump("cantons.json", clean(CIVS))
dump("features.json", clean(FEAT))
dump("wonders.json", clean(WONDERS))
dump("lines.json", clean(LINES))
dump("sources.json", clean(SOURCES))
dump("advisors.json", clean(ADV))
log("done")
