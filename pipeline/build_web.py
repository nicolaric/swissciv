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
LANG_LABEL = {"de": "German-speaking", "fr": "French-speaking", "it": "Italian-speaking", "rm": "Romansh-speaking"}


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
    ("Buildings & roads", "#b8a99a", list(range(1, 24)) + [26, 27, 29, 30, 34, 35, 36]),
    ("Arable land", "#d9c36a", [40, 41]),
    ("Meadows & pastures", "#86b95b", [42, 43, 44]),
    ("Alpine pastures", "#a7a86e", [45, 46, 47, 48, 49]),
    ("Orchards & vines", "#9c4a8a", [37, 38, 39]),
    ("Forest", "#2f6a2a", list(range(50, 61))),
    ("Water", "#3f86c4", [61, 62, 63]),
    ("Wetland", "#4e9a8a", [67]),
    ("Rock & scree", "#8a8580", [64, 65, 66, 68, 69, 70, 71]),
    ("Glacier & firn", "#dbeef7", [72]),
    ("Parks, sport, quarries", "#7aa07a", [24, 25, 28, 31, 32, 33]),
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
noga_lab = dict(zip(labels.noga2, labels.label_en))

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
RES_NAMES = ["Wheat", "Cattle", "Wine", "Alpine Cheese", "Stone", "Fish", "Fruit", "Timber"]
log("resources", {RES_NAMES[k]: int((res == k).sum()) for k in range(8)})

# why-text for each tile (short)
why = []
for i in range(NH):
    parts = []
    if t[i] == 6:
        parts.append(f"Mountains: mean {elev[i]:.0f} m, rock+ice {100*(S_rock[i]+S_glac[i]):.0f}%")
    if res[i] == 2:
        parts.append(f"Wine: vineyards cover {100*S_vine[i]:.0f}% of sample points")
    if res[i] == 3:
        parts.append(f"Alpine Cheese: {100*S_alp[i]:.0f}% alpine pastures at {elev[i]:.0f} m")
    if res[i] == 1:
        parts.append(f"Cattle: ~{H.cattle_est[i]:.0f} cattle estimated on this tile (top 10%)")
    if gold[i] >= 6:
        parts.append(f"Gold: ≈{H.gdp_mchf[i]:,.0f} M CHF of GDP produced here")
    if sci[i] >= 5:
        parts.append(f"Science: {H.jobs_n72_research_development[i]:.0f} R&D jobs, {H.students[i]:.0f} students")
    if river_flag[i] and river_name[i]:
        parts.append(f"River: {river_name[i]}")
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
add_cat("canton", "Civilizations", "Political", grid.canton_i.tolist(), civ_cats, "The 26 cantons as civilizations (colour after the coat of arms).", "swisstopo swissBOUNDARIES3D", "🏳")
lang_h = by_muni(M.main_language)
add_cat("lang", "Language", "Political", list(lang_h), [dict(v=k, label=LANG_LABEL[k], color=c) for k, c in [("de", "#e0a040"), ("fr", "#4f8fe0"), ("it", "#4caf50"), ("rm", "#c0392b")]],
        "Official language region of the municipality (BFS 2020).", "BFS language regions", "🗣")
pc = {"SVP": "#2e7d32", "SP": "#e53935", "FDP": "#1e88e5", "Mitte": "#fb8c00", "GPS": "#7cb342", "GLP": "#c0ca33", "EVP": "#fdd835", "EDU": "#8d6e63", "Lega": "#5e35b1", "MCR": "#ffeb3b", "other": "#9e9e9e"}
_pt = M[[f"nr23_{p}" for p in PARTIES[:-1]]]
win = _pt.fillna(-1).idxmax(axis=1).str.replace("nr23_", "").where(_pt.notna().any(axis=1))
add_cat("party", "Strongest party", "Political", list(by_muni(win)), [dict(v=k, label=k, color=c) for k, c in pc.items() if k != "other"],
        "Party with the largest vote share in the 2023 National Council election, per municipality.", "BFS / voteinfo NRW 2023", "🗳")
add_lens("svp", "SVP share 2023", "Political", by_muni(M.nr23_SVP), "%", "greens", desc="Swiss People's Party vote share, National Council 2023.", source="BFS / voteinfo")
add_lens("sp", "SP share 2023", "Political", by_muni(M.nr23_SP), "%", "reds", desc="Social Democratic Party vote share, National Council 2023.", source="BFS / voteinfo")
add_lens("turnout", "Turnout 2023", "Political", by_muni(M.nr23_turnout), "%", "blues", desc="National Council election turnout 2023.", source="BFS / voteinfo")
for _, v in vidx.iterrows():
    V = VOTES.get(v.vote_id)
    if V is None:
        continue
    add_lens(f"vote_{v.vote_id}", f"Vote: {v.title_en} ({str(v.date)[:4]})", "Popular votes", by_muni(V.yes_pct), "%", "diverge", desc=f"Yes share per municipality. Switzerland: {v.yes_pct:.1f}% yes ({'accepted' if v.accepted else 'rejected'}).", source="Federal Chancellery / BFS voteinfo OGD", mn=20, mx_=80)

add_lens("pop_density", "Population", "People", pop / HEX_KM2, "/km²", "magma", True, "Residents per km² (STATPOP 2025 hectare data summed per tile).", "BFS STATPOP 2025", floor=1, icon="👥", zero="skip")
add_lens("foreign_pct", "Foreign nationals", "People", 100 * H.foreign / np.where(pop >= 30, pop, np.nan), "%", "purples", desc="Share of residents without Swiss citizenship (tiles with ≥30 residents).", source="BFS STATPOP 2025")
add_lens("age65", "Seniors (65+)", "People", 100 * H.age_65p / np.where(pop >= 30, pop, np.nan), "%", "gold", desc="Share of residents aged 65 and over.", source="BFS STATPOP 2025")
add_lens("youth", "Youth (0–19)", "People", 100 * H.age_0_19 / np.where(pop >= 30, pop, np.nan), "%", "greens", desc="Share of residents aged 0–19.", source="BFS STATPOP 2025")
add_lens("degrees", "Degrees (tertiary)", "People", by_muni(M.tertiary_pct_district), "%", "blues", desc="Share of the 25+ population with a tertiary degree, by district (structural survey 2022–2024 pooled).", source="BFS structural survey", icon="🎓")
add_lens("income", "Income", "Economy", by_muni(M.net_income_per_taxpayer), "CHF", "gold", True, "Mean net income per taxpayer, direct federal tax 2023 (municipality).", "ESTV direct federal tax statistics 2023", icon="💵")
add_lens("millionaires", "Millionaires", "Economy", by_muni(M.millionaire_share_pct), "%", "gold", desc="Share of taxpayers with net income over 1 M CHF (ESTV 2023).", source="ESTV")
add_lens("gdp", "Gold (GDP)", "Yields", H.gdp_mchf, "M CHF", "gold", True, f"GDP produced on the tile: cantonal GDP {GDP_YEAR} split by full-time-equivalent jobs (STATENT 2024).", "BFS cantonal GDP + STATENT", floor=0.5, icon="💰", zero="skip")
add_lens("jobs", "Jobs", "Economy", H.jobs / HEX_KM2, "/km²", "magma", True, "Jobs per km² (STATENT 2024 hectare data).", "BFS STATENT 2024", floor=1, icon="💼", zero="skip")
add_lens("industry", "Industry share", "Economy", 100 * H.jobs_s2 / np.where(H.jobs >= 50, H.jobs, np.nan), "%", "reds", desc="Share of jobs in the secondary sector (manufacturing, energy, construction).", source="BFS STATENT 2024", icon="🏭")
add_lens("pharma", "Pharma jobs", "Economy", H.jobs_n21_pharma, "jobs", "purples", True, "Jobs in NOGA 21 (pharmaceuticals) per tile.", "BFS STATENT 2024", floor=1, icon="💊", zero="skip")
add_lens("watches", "Watches & electronics", "Economy", H.jobs_n26_electronics_watches, "jobs", "gold", True, "Jobs in NOGA 26 (computer, electronic and optical products; includes watchmaking 26.52).", "BFS STATENT 2024", floor=1, icon="⌚", zero="skip")
add_lens("finance", "Banking", "Economy", H.jobs_K_finance_insurance, "jobs", "greens", True, "Jobs in finance and insurance (NOGA K).", "BFS STATENT 2024", floor=1, icon="🏦", zero="skip")
add_lens("vacancy", "Empty homes", "Economy", by_muni(M.vacancy_rate_pct), "%", "reds", desc="Vacant dwellings rate, 1 June 2026 (municipality).", source="BFS Leerwohnungszählung 2026", mx_=4)
add_lens("unemployment", "Unemployment", "Economy", by_muni(M.unemployment_canton_pct), "%", "reds", desc="Registered unemployment rate 2025, canton average (SECO).", source="SECO via BFS")
add_lens("tourism", "Tourism (hotel nights)", "Economy", by_muni(M.hotel_overnight_stays / M.area_km2) * np.where(pop > 0, 1, 1), "/km²", "purples", True, "Hotel overnight stays per km² of the municipality, 2025 (published for 186 tourist municipalities).", "BFS HESTA 2025", floor=1, icon="🏨", zero="skip")
add_lens("food_y", "Food", "Yields", YIELDS["food"], "", "greens", desc="Food yield: terrain base + farmland/vine bonus (Arealstatistik).", icon="🌾", tile=False)
add_lens("prod_y", "Production", "Yields", YIELDS["prod"], "", "reds", desc="Production: terrain + industrial jobs (log scale) + power plants ≥10/≥300 MW.", icon="⚙️", tile=False)
add_lens("science", "Science", "Yields", sci_raw, "pts", "blues", True, "R&D jobs + ¼ education jobs + ⅕ of university students on the tile.", "STATENT 2024, BFS SHIS 2025/26", floor=1, icon="🧪", zero="skip")
add_lens("culture", "Culture", "Yields", cult_raw, "pts", "purples", True, "3× national (A) + 0.7× regional (B) cultural property objects + arts jobs/60.", "BABS KGS inventory 2026, STATENT", floor=0.5, icon="🎭", zero="skip")
add_lens("faith_pts", "Faith", "Yields", faith_raw, "pts", "gold", True, "Churches, monasteries and chapels in the cultural property inventory (A objects count 3×).", "BABS KGS inventory 2026", floor=0.5, icon="🙏", zero="skip")
add_lens("catholic", "Catholic share", "People", by_muni(M.catholic_canton_pct), "%", "purples", desc="Roman Catholic share of the population 15+, by canton (structural survey 2024).", source="BFS")
add_lens("energy", "Power plants", "Energy", H.power_mw, "MW", "gold", True, "Installed electrical capacity on the tile (all plants ≥1 MW and every non-solar plant), BFE register.", "BFE/SFOE power plant register", floor=0.5, icon="⚡", zero="skip")
add_lens("solar", "Solar per resident", "Energy", by_muni(M.power_solar_kw / M["pop"] * 1000), "W/res.", "gold", True, "Installed photovoltaic capacity per resident (municipality).", "BFE/SFOE power plant register", floor=10)
add_lens("hydro", "Hydropower", "Energy", H.hydro_gwh, "GWh/yr", "blues", True, "Expected annual production of hydropower plants >300 kW (WASTA).", "BFE WASTA 2025", floor=1, zero="skip")
add_lens("rail", "Rail passengers", "Energy", H.rail_pax, "/day", "magma", True, "Average daily boarding+alighting passengers at SBB stations on the tile.", "SBB passenger frequency", floor=10, icon="🚆", zero="skip")
add_lens("elev", "Elevation", "Land", elev, "m", "terrain", desc="Mean elevation (swissALTIregio, 100 m cells).", source="swisstopo swissALTIregio", icon="⛰")
add_lens("rugged", "Ruggedness", "Land", elev_sd, "m", "magma", desc="Standard deviation of elevation within the tile.", source="swisstopo")
add_lens("forest", "Forest cover", "Land", 100 * S_forest, "%", "greens", desc="Forest share of Arealstatistik sample points.", source="BFS Arealstatistik")
add_lens("glacier", "Glaciers", "Land", 100 * S_glac, "%", "blues", desc="Glacier and firn share of sample points.", source="BFS Arealstatistik")
add_lens("farmland", "Farmland", "Land", 100 * S_agri, "%", "greens", desc="Arable land, meadows, orchards, vineyards and alpine pastures.", source="BFS Arealstatistik")
add_lens("cattle", "Cattle", "Land", H.cattle_est / HEX_KM2, "/km²", "greens", True, "Municipal cattle count (2025 farm census) spread over its meadow and pasture points.", "BFS farm structure survey 2025", floor=1, icon="🐄", zero="skip")
add_lens("temp", "Temperature", "Climate", H.temp_c, "°C", "temp", desc="Mean annual temperature 1991–2020: station means reduced to sea level, interpolated, then lapse rate −0.55 °C/100 m applied.", source="MeteoSwiss SwissMetNet (computed)", icon="🌡")
add_lens("precip", "Precipitation", "Climate", H.precip_mm, "mm", "blues", desc="Annual precipitation 1991–2020, interpolated between stations.", source="MeteoSwiss SwissMetNet (computed)", icon="🌧")
add_lens("sunshine", "Sunshine", "Climate", H.sunshine_h, "h", "gold", desc="Annual sunshine hours 1991–2020, interpolated between stations.", source="MeteoSwiss SwissMetNet (computed)", icon="☀")
add_lens("quakes", "Earthquakes", "Disasters", H.quakes_15km, "events", "reds", True, "Earthquakes M≥2 since 1975 within 15 km.", "Swiss Seismological Service (SED)", floor=1, icon="🌋", zero="skip")
add_lens("maxquake", "Largest quake", "Disasters", H.max_quake_25km, "M", "reds", desc="Largest known earthquake within 25 km (incl. historical ECOS-09, e.g. Basel 1356).", source="SED ECOS-09 + instrumental")
add_lens("avalanche", "Avalanche deaths", "Disasters", H.avalanche_dead, "dead", "reds", True, "Avalanche fatalities since 1970/71 on the tile.", "SLF avalanche accidents (EnviDat)", floor=1, icon="🏔", zero="skip")
add_lens("cable", "Cable cars & ski lifts", "Economy", H.cableways, "lines", "blues", desc="Federally licensed cable cars and chairlifts (valley stations) on the tile.", source="BAV cable car register 2025", icon="🚡", zero="skip")
add_lens("castles", "Castles", "Culture", H.kgs_castles, "objects", "reds", desc="Castles, fortresses and ruins in the cultural property inventory.", source="BABS KGS inventory 2026", icon="🏰", zero="skip")
add_lens("heritage", "Heritage (national)", "Culture", H.kgs_a, "objects", "purples", desc="Cultural property of national significance (A objects) on the tile.", source="BABS KGS inventory 2026", zero="skip")
add_lens("military", "Military sites", "Political", H.military_sites, "sites", "reds", desc="Facilities in the Sectoral Plan for Military Infrastructure (air bases, training areas, firing ranges…).", source="VBS Sachplan Militär", zero="skip")

# ---------------------------------------------------------------- national reference values
NAT = {}
nat_noga = NG.sum()
nat_jobs = nat_noga.sum()

# ---------------------------------------------------------------- districts & citizens per municipality
DISTRICT_RULES = [
    # name, icon, noga divisions, civ flavour
    ("Pharma Campus", "💊", [21], "pharmaceutical jobs"),
    ("Watchmaking Atelier", "⌚", [26], "watch, electronics and precision-instrument jobs (NOGA 26)"),
    ("Chemical Works", "⚗️", [20], "chemical industry jobs"),
    ("Machine Works", "⚙️", [25, 27, 28, 29, 30, 33], "machinery, metal and vehicle jobs"),
    ("Food & Chocolate Factory", "🍫", [10, 11, 12], "food, beverage and tobacco jobs"),
    ("Textile Mill", "🧵", [13, 14, 15], "textile and clothing jobs"),
    ("Woodworks & Paper", "🪵", [16, 17, 31], "wood, paper and furniture jobs"),
    ("Printing & Media House", "📰", [18, 58, 59, 60], "printing, publishing and broadcasting jobs"),
    ("Commercial Hub (Banking)", "🏦", [64, 66], "banking and financial-services jobs"),
    ("Insurance Quarter", "🛡", [65], "insurance jobs"),
    ("Trading House", "📦", [46], "wholesale and commodity-trading jobs"),
    ("Tech Hub", "💻", [61, 62, 63], "IT and telecom jobs"),
    ("Research Campus", "🔬", [72], "research & development jobs"),
    ("Consulting & Law Offices", "💼", [69, 70, 71, 73, 74], "legal, consulting, engineering and advertising jobs"),
    ("Holiday Resort", "🏨", [55], "hotel and accommodation jobs"),
    ("Hospital District", "🏥", [86, 87, 88], "health and social-care jobs"),
    ("Government Plaza", "🏛", [84], "public administration and defence jobs"),
    ("Diplomatic Quarter", "🕊", [99], "jobs in international (extraterritorial) organisations"),
    ("Logistics Hub", "🚚", [49, 50, 51, 52, 53], "transport, logistics and postal jobs"),
    ("Energy Utility", "⚡", [35], "electricity and gas utility jobs"),
    ("Theatre Square", "🎭", [90, 91, 92, 93], "arts, culture, sports and recreation jobs"),
    ("University Quarter", "🎓", [85], "education jobs"),
    ("Farmsteads", "🚜", [1, 2, 3], "agriculture and forestry jobs"),
    ("Quarry & Mines", "⛏", [5, 6, 7, 8, 9], "mining and quarrying jobs"),
    ("Builders' Yard", "🏗", [41, 42, 43], "construction jobs"),
]
CITIZENS = [
    ("Farmers", "🧑‍🌾", "#7cb342", ["A"]), ("Industrial workers", "🏭", "#d98c3a", ["B", "C", "D", "E"]), ("Builders", "🧱", "#a1887f", ["F"]),
    ("Merchants", "🛒", "#f2c94c", ["G"]), ("Transporters", "🚂", "#90a4ae", ["H"]), ("Hosts & cooks", "🍽", "#ff8a65", ["I"]),
    ("Engineers & scientists", "🔬", "#4fa8e8", ["J", "M"]), ("Bankers", "🏦", "#2e7d32", ["K"]), ("Clerks & services", "📋", "#b0bec5", ["L", "N", "S"]),
    ("Civil servants", "🏛", "#7e57c2", ["O"]), ("Teachers", "📚", "#26a69a", ["P"]), ("Healers & carers", "⚕", "#ef5350", ["Q"]),
    ("Artists & athletes", "🎭", "#c77ddb", ["R"]),
]
sec_of = pd.Series({c: noga_sec.get(c, "S") for c in NG.columns})
SECJ = NG.T.groupby(sec_of).sum().T  # municipality × section
cit_jobs = pd.DataFrame({name: SECJ[[s for s in secs if s in SECJ.columns]].sum(1) for name, _, _, secs in CITIZENS})
cit_nat = cit_jobs.sum() / cit_jobs.sum().sum()

uni_by_muni = uni.groupby("bfs_nr")
def one_in(x):
    return f"1 in {max(1, round(1/x))}" if x > 0 else "none"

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
            level = "Legendary" if (lq >= 6 and j >= 1000) or j >= 30000 else "Major" if lq >= 3 or j >= 8000 else "Notable"
            out.append(dict(name=name, icon=icon, lq=round(lq, 1), jobs=int(j), level=level,
                            why=f"{j:,.0f} {what}: {one_in(j/total)} local jobs vs {one_in(nat)} nationally ({lq:.1f}× the Swiss share)."))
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
        out.append(dict(icon="🎓", name=u["name"], why=f"{u.type}: {u.students:,.0f} students ({u.students_year})" + (f", spending {u.expenditure_chf/1e6:,.0f} M CHF ({u.expenditure_year})" if pd.notna(u.expenditure_chf) else "")))
    for _, a in airports[(airports.bfs_nr == b)].iterrows():
        pax = a.passengers_2025 if pd.notna(a.passengers_2025) else None
        out.append(dict(icon="✈️", name=f"Aerodrome: {a['name']}", why=f"{a.category}" + (f", {pax:,.0f} passengers in 2025" if pax else "")))
    for _, p in ports[ports.bfs_nr == b].iterrows():
        out.append(dict(icon="⚓", name=f"Harbor: {p.port}", why=f"Rhine port, {p.total_t_2025/1e6:.2f} Mt cargo in 2025" if "total_t_2025" in p and pd.notna(p.get("total_t_2025")) else "Rhine port"))
    for _, n in nuc[nuc.bfs_nr == b].iterrows():
        out.append(dict(icon="☢️", name=f"Nuclear plant: {n['name']}", why=f"{n.net_capacity_mw:.0f} MW net" + (f", {n.net_production_gwh_2025:,.0f} GWh in 2025" if pd.notna(n.get('net_production_gwh_2025')) else "")))
    for _, h in hyd[(hyd.bfs_nr == b) & (hyd.capacity_mw >= 50)].sort_values("capacity_mw", ascending=False).head(3).iterrows():
        out.append(dict(icon="💧", name=f"Hydro plant: {h['name']}", why=f"{h.type}, {h.capacity_mw:.0f} MW, {h.production_gwh:,.0f} GWh/yr"))
    for _, m_ in mil[(mil.bfs_nr == b) & (mil.type.isin(["air_base", "training_area"]))].iterrows():
        out.append(dict(icon="🛡", name=f"Encampment: {m_['name']}", why=m_.type.replace("_", " ") + " (VBS Sachplan Militär)"))
    for _, o in io[io.bfs_nr == b].iterrows():
        out.append(dict(icon="🕊", name=o["name"], why=f"{o.type}"))
    st_ = stations[(stations.bfs_nr == b) & stations.pax_daily_avg.notna()].sort_values("pax_daily_avg", ascending=False).head(2)
    for _, s in st_.iterrows():
        if s.pax_daily_avg >= 5000:
            out.append(dict(icon="🚉", name=f"Station {s['name']}", why=f"{s.pax_daily_avg:,.0f} passengers per day (SBB)"))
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
    ("pop", "Population", "People", "", "swissBOUNDARIES3D 2026 (BFS population)"),
    ("pop_density", "Population density", "People", "/km²", ""),
    ("pop_change_pct", "Population change", "People", "%", "Regionalporträt 2021 (2010–2019 change)"),
    ("foreign_pct_2025", "Foreign nationals", "People", "%", "STATPOP 2025"),
    ("born_abroad_pct", "Born abroad", "People", "%", "STATPOP 2025"),
    ("age_0_19_pct_2025", "Age 0–19", "People", "%", "STATPOP 2025"),
    ("age_65p_pct_2025", "Age 65+", "People", "%", "STATPOP 2025"),
    ("single_households_pct", "Single-person households", "People", "%", "STATPOP 2025"),
    ("birth_rate_permille", "Birth rate", "People", "‰", "Regionalporträt 2021"),
    ("social_assistance_rate_pct", "Social assistance rate", "People", "%", "Regionalporträt 2021"),
    ("tertiary_pct_district", "Tertiary degree (district)", "People", "%", "Structural survey 2022–24"),
    ("jobs", "Jobs", "Economy", "", "STATENT 2024"),
    ("fte", "Full-time equivalents", "Economy", "", "STATENT 2024"),
    ("jobs_per_resident", "Jobs per resident", "Economy", "", "STATENT/STATPOP"),
    ("gdp_mchf", "GDP (estimated)", "Economy", "M CHF", "Canton GDP split by FTE"),
    ("gdp_per_capita", "GDP per resident (est.)", "Economy", "CHF", "Canton GDP split by FTE"),
    ("net_income_per_taxpayer", "Net income per taxpayer", "Economy", "CHF", "ESTV 2023"),
    ("taxable_income_per_taxpayer", "Taxable income per taxpayer", "Economy", "CHF", "ESTV 2023"),
    ("fed_tax_per_capita", "Federal income tax per resident", "Economy", "CHF", "ESTV 2023"),
    ("millionaire_share_pct", "Taxpayers > 1 M CHF income", "Economy", "%", "ESTV 2023"),
    ("high_income_share_pct", "Taxpayers > 200k CHF income", "Economy", "%", "ESTV 2023"),
    ("vacancy_rate_pct", "Vacancy rate", "Economy", "%", "Leerwohnungszählung 2026"),
    ("unemployment_canton_pct", "Unemployment (canton)", "Economy", "%", "SECO 2025"),
    ("hotel_overnight_stays", "Hotel overnight stays", "Tourism", "", "HESTA 2025"),
    ("hotel_beds", "Hotel beds", "Tourism", "", "HESTA 2025"),
    ("hotel_bed_occupancy_pct", "Bed occupancy", "Tourism", "%", "HESTA 2025"),
    ("farms", "Farms", "Agriculture", "", "Farm structure survey 2025"),
    ("agri_area_ha", "Agricultural area", "Agriculture", "ha", "Farm structure survey 2025"),
    ("cattle", "Cattle", "Agriculture", "", "Farm structure survey 2025"),
    ("pigs", "Pigs", "Agriculture", "", "Farm structure survey 2025"),
    ("sheep", "Sheep", "Agriculture", "", "Farm structure survey 2025"),
    ("goats", "Goats", "Agriculture", "", "Farm structure survey 2025"),
    ("organic_share_pct", "Organic share of farmland", "Agriculture", "%", "Farm structure survey 2025"),
    ("power_total_kw", "Installed power", "Energy", "kW", "BFE register"),
    ("power_hydro_kw", "Hydropower capacity", "Energy", "kW", "BFE register"),
    ("power_solar_kw", "Solar capacity", "Energy", "kW", "BFE register"),
    ("power_n_solar", "Solar installations", "Energy", "", "BFE register"),
    ("rail_pax_daily", "Rail passengers per day", "Transport", "", "SBB"),
    ("pt_stops", "Public-transport stops", "Transport", "", "BAV"),
    ("kgs_a", "Cultural property (national)", "Culture", "", "BABS KGS 2026"),
    ("kgs_b", "Cultural property (regional)", "Culture", "", "BABS KGS 2026"),
    ("kgs_faith", "Churches & monasteries (KGS)", "Culture", "", "BABS KGS 2026"),
    ("kgs_castles", "Castles (KGS)", "Culture", "", "BABS KGS 2026"),
    ("kgs_museums", "Museums & collections (KGS)", "Culture", "", "BABS KGS 2026"),
    ("students", "University students", "Science", "", "BFS SHIS 2025/26"),
    ("settlement_area_pct", "Settlement area", "Land", "%", "Regionalporträt 2021"),
    ("forest_pct", "Forest", "Land", "%", "Regionalporträt 2021"),
    ("area_km2", "Area", "Land", "km²", "swissBOUNDARIES3D"),
    ("nr23_SVP", "SVP", "Politics", "%", "NR 2023"), ("nr23_SP", "SP", "Politics", "%", "NR 2023"), ("nr23_FDP", "FDP", "Politics", "%", "NR 2023"),
    ("nr23_Mitte", "Mitte", "Politics", "%", "NR 2023"), ("nr23_GPS", "Greens", "Politics", "%", "NR 2023"), ("nr23_GLP", "GLP", "Politics", "%", "NR 2023"),
    ("nr23_turnout", "Turnout NR 2023", "Politics", "%", "NR 2023"),
]
for _, v in vidx.iterrows():
    V = VOTES.get(v.vote_id)
    if V is not None:
        M[f"vote_{v.vote_id}"] = V.yes_pct
        FIELDS.append((f"vote_{v.vote_id}", f"Yes: {v.title_en} ({str(v.date)[:4]})", "Votes", "%", "voteinfo OGD"))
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
    add_w(p["name"], "natural", p.E, p.N, "🏔", f"#{rank} highest summit at least 6 km from a higher one ({p.elevation_m:.0f} m).",
          stats={"Elevation": f"{p.elevation_m:.0f} m"}, source="swisstopo swissNAMES3D 2026", url="https://www.swisstopo.admin.ch/en/landscape-model-swissnames3d",
          effect="+2 Culture, +1 Faith to adjacent tiles; impassable.")
    if rank >= 8:
        break
# Matterhorn special-case only if in peaks (it is the most famous; ranked by elevation already likely)
mh = peaks[peaks.name.str.startswith("Matterhorn")]
if len(mh) and not any(w["name"].startswith("Matterhorn") for w in WONDERS):
    p = mh.iloc[0]
    add_w("Matterhorn", "natural", p.E, p.N, "🗻", f"Summit {p.elevation_m:.0f} m; also the BLN landscape 'Matterhorn–Monte Rosa'.", stats={"Elevation": f"{p.elevation_m:.0f} m"}, source="swisstopo swissNAMES3D")
for _, g in glaciers.sort_values("area_km2", ascending=False).head(4).iterrows():
    c = g.geometry.representative_point()
    add_w(g["name"] or "Glacier", "natural", c.x, c.y, "🧊", f"One of the 4 largest glaciers by area ({g.area_km2:.1f} km², SGI 2016).",
          stats={"Area": f"{g.area_km2:.1f} km²", "Length": f"{g.length_km:.1f} km" if pd.notna(g.length_km) else "—", "Top": f"{g.masl_max:.0f} m"},
          source="GLAMOS Swiss Glacier Inventory 2016", url="https://doi.glamos.ch/data/inventory/inventory_sgi2016_r2020.zip", effect="+2 Science (glaciology), fresh water for downstream hydro.")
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
    add_w(l["name"], "natural", E_, N_, "🌊", f"One of the 5 largest lakes touching Switzerland ({l.area_km2:.0f} km² in total).",
          stats={"Area": f"{l.area_km2:.0f} km²", "Surface": f"{l.surface_m:.0f} m a.s.l." if pd.notna(l.surface_m) else "—"}, source="swisstopo swissTLMRegio 2026", effect="+1 Food, +1 Gold on adjacent lake tiles.")
np_ = parks[parks.park_type.str.contains("National", case=False, na=False)]
for _, p in np_.iterrows():
    add_w(p["name"], "natural", p.E, p.N, "🦌", f"Switzerland's only national park ({p.area_km2:.0f} km², founded 1914).", stats={"Area": f"{p.area_km2:.0f} km²"},
          source="BAFU parks of national importance", url="https://www.bafu.admin.ch", effect="+2 Science, +2 Culture; tiles cannot be improved.")
wc = pd.read_csv(P / "wonders_candidates.csv")
for _, w in wc[wc.kind.str.contains("bln|landscape", case=False, na=False)].head(0).iterrows():
    pass
rf = wc[wc.name.str.contains("Rheinfall", case=False, na=False)]
for _, w in rf.iterrows():
    add_w("Rhine Falls", "natural", w.E, w.N, "💦", "Largest plain waterfall in Europe by flow; BLN landscape (Federal Inventory).", source=w.source, url=w.ref if isinstance(w.ref, str) and w.ref.startswith("http") else "")
# World wonders: UNESCO
for _, u in unesco.iterrows():
    add_w(u["name"], "world", u.E, u.N, "🏛" if u.type.lower().startswith("cult") else "🌿", f"UNESCO World Heritage ({u.type}, inscribed {u.inscription_year}).",
          stats={"Swiss area": f"{u.area_km2_ch:.1f} km²" if pd.notna(u.area_km2_ch) else "—", "Parts in CH": str(u.n_parts_ch)}, source="UNESCO / BAK / BAFU", url=u.source,
          effect="+3 Culture, +2 Tourism")
# Engineering wonders from data
tp = pd.read_csv(P / "tunnels_passes.csv")
tun = tp[tp.kind == "tunnel"].sort_values("length_m", ascending=False)
for k, (_, tt) in enumerate(tun.head(3).iterrows()):
    add_w(tt["name"], "world", tt.E, tt.N, "🚇", f"#{k+1} longest tunnel ({tt.length_m/1000:.1f} km, opened {tt.opened}).", stats={"Length": f"{tt.length_m/1000:.1f} km", "Opened": str(tt.opened)},
          source=tt.source if "source" in tt else "", effect="+2 trade routes through the Alps")
d0 = dams.sort_values("height_m", ascending=False).iloc[0]
add_w(f"{d0['name']} Dam", "world", d0.E, d0.N, "🧱", f"Tallest dam under federal supervision ({d0.height_m:.0f} m, {d0.year}).", stats={"Height": f"{d0.height_m:.0f} m", "Reservoir": str(d0.reservoir), "Volume": f"{d0.volume_mio_m3:.0f} Mio m³" if pd.notna(d0.volume_mio_m3) else "—"}, source="BFE dams under federal supervision", effect="+4 Production (hydropower)")
h0 = hyd.sort_values("production_gwh", ascending=False).iloc[0]
add_w(f"{h0['name']} Power Station", "world", h0.E, h0.N, "⚡", f"Largest hydropower plant by expected production ({h0.production_gwh:,.0f} GWh/yr, {h0.capacity_mw:,.0f} MW).", source="BFE WASTA 2025")
n0 = nuc.sort_values("net_capacity_mw", ascending=False).iloc[0]
add_w(f"{n0['name']} Reactor", "world", n0.E, n0.N, "☢️", f"Largest nuclear plant ({n0.net_capacity_mw:.0f} MW net).", source="ENSI / BFE")
s0 = stations.sort_values("pax_daily_avg", ascending=False).iloc[0]
add_w(f"{s0['name']} Station", "world", s0.E, s0.N, "🚉", f"Busiest railway station ({s0.pax_daily_avg:,.0f} passengers per day).", source="SBB passenger frequency")
a0 = airports.sort_values("passengers_2025", ascending=False).iloc[0]
add_w(f"{a0['name']} Airport", "world", a0.E, a0.N, "✈️", f"Busiest airport ({a0.passengers_2025/1e6:.1f} M passengers in 2025).", source="BFS civil aviation 2025")
u0 = uni.sort_values("students", ascending=False)
for k, (_, u) in enumerate(u0.head(3).iterrows()):
    add_w(u["name"], "world", u.E, u.N, "🎓", f"#{k+1} higher-education institution by students ({u.students:,.0f}, {u.students_year}).", source="BFS SHIS", effect="+4 Science")
if "expenditure_chf" in uni:
    ue = uni.dropna(subset=["expenditure_chf"]).sort_values("expenditure_chf", ascending=False).iloc[0]
    if not any(w["name"] == ue["name"] for w in WONDERS):
        add_w(ue["name"], "world", ue.E, ue.N, "🔭", f"Highest university spending ({ue.expenditure_chf/1e9:.2f} bn CHF).", source="BFS university finance")
for _, o in io[io.abbr.isin(["UNOG", "UN", "ICRC", "WHO", "WTO"])].iterrows():
    add_w(o["name"], "world", o.E, o.N, "🕊", "International organisation with a Swiss headquarters agreement (Geneva).", source="OCSTAT 2025")
bh = io[io.name.str.contains("Bundeshaus|Federal Palace", case=False, na=False)]
for _, o in bh.iterrows():
    add_w("Federal Palace", "world", o.E, o.N, "🏛", "Seat of the Federal Assembly and Federal Council.", source="admin.ch")
p0 = ports.sort_values(ports.columns[ports.columns.str.contains("total")][-1], ascending=False).iloc[0]
add_w(f"Port of {p0.port}", "world", p0.E, p0.N, "⚓", "Busiest Swiss Rhine port by cargo.", source="Port of Switzerland")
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
            hl.append(f"{one_in(cj[nm]/tot_j)} workers here are {nm.lower()}, against {one_in(cit_nat[nm])} nationally.")
        r["highlights"] = hl
    else:
        r["cit"] = []
        r["highlights"] = []
    if r["districts"]:
        d0_ = r["districts"][0]
        r["highlights"].insert(0, f"Signature district: {d0_['icon']} {d0_['name']} — {d0_['why']}")
    r["gdp_mchf"] = rd(m.gdp_mchf, 1)
    rows.append(r)

# ---------------------------------------------------------------- cantons
can_g = gpd.read_file(P / "cantons.gpkg").set_index("canton")
CIVS = []
for c in CANTONS:
    sub = M[M.canton == c]
    cap = sub[sub.capital.notna()]
    lang_c = sub.groupby("lang")["pop"].sum().sort_values(ascending=False)
    langs = [LANG_LABEL[k].split("-")[0] for k in lang_c.index[:2] if lang_c[k] > 0.1 * lang_c.sum()] if len(lang_c) else []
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
    agenda = (f"Largest city {top_city['name']} ({top_city['pop']:,.0f}). " +
              (f"GDP per head {g.gdp_per_capita_chf:,.0f} CHF " if g is not None else "") +
              f"(CH {gl.loc['CH'].gdp_per_capita_chf:,.0f}). " if 'CH' in gl.index else "") + (f"Agenda: grow its {best}." if best else "")
    CIVS.append(dict(canton=c, name=cg["name"], color=CIV_COL[c][0], color2=CIV_COL[c][1], capital_name=cap.iloc[0]["name"] if len(cap) else CAPITALS[c],
                     lang=" / ".join(langs), pop=int(sub["pop"].sum()), area_km2=rd(cg.area_km2, 0), gdp_mchf=rd(g.gdp_mchf, 0) if g is not None else None,
                     gdp_pc=rd(g.gdp_per_capita_chf, 0) if g is not None else None, top_district=best, n_wonders=nwon, E=rd(rp_.x, 0), N=rd(rp_.y, 0),
                     agenda=agenda, unemployment=rd(unemp.unemployment_rate_pct.get(c), 2), catholic=rd(rel.catholic_pct.get(c), 1), reformed=rd(rel.reformed_pct.get(c), 1)))

# ---------------------------------------------------------------- features (for search & markers)
FEAT = []
for _, p in peaks.head(400).iterrows():
    FEAT.append(dict(n=p["name"], cat=f"Summit · {p.elevation_m:.0f} m", E=rd(p.E, 0), N=rd(p.N, 0), search=True, w=p.elevation_m))
for _, s in stations.dropna(subset=["pax_daily_avg"]).sort_values("pax_daily_avg", ascending=False).head(300).iterrows():
    FEAT.append(dict(n=f"{s['name']} (station)", cat=f"Station · {s.pax_daily_avg:,.0f}/day", E=rd(s.E, 0), N=rd(s.N, 0), search=True, w=s.pax_daily_avg))
for _, u in uni.iterrows():
    FEAT.append(dict(n=u["name"], cat=f"{u.type} · {u.students:,.0f} students" if pd.notna(u.students) else u.type, E=rd(u.E, 0), N=rd(u.N, 0), search=True, w=u.students if pd.notna(u.students) else 0))
for _, g in glaciers.sort_values("area_km2", ascending=False).head(100).iterrows():
    c = g.geometry.representative_point()
    if g["name"]:
        FEAT.append(dict(n=g["name"], cat=f"Glacier · {g.area_km2:.1f} km²", E=rd(c.x, 0), N=rd(c.y, 0), search=True, w=g.area_km2))
for _, k in kgs[kgs.category == "A"].iterrows():
    FEAT.append(dict(n=k["name"], cat=f"Cultural property (A) · {k.game_category} · {k.municipality}", E=rd(k.E, 0), N=rd(k.N, 0), search=True, w=1))
for _, h in hyd.sort_values("capacity_mw", ascending=False).head(80).iterrows():
    FEAT.append(dict(n=f"{h['name']} (hydro)", cat=f"Hydropower · {h.capacity_mw:.0f} MW", E=rd(h.E, 0), N=rd(h.N, 0), search=True, w=h.capacity_mw))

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
ADV.append(dict(id="economic", name="Economic Advisor", icon="💰", color="#f2c94c", lens="gdp", lens_name="Gold",
    quote=f"Our treasury: {nat_gdp/1000:,.0f} bn CHF of GDP in {GDP_YEAR}. Basel-Stadt and Zug mint more gold per citizen than anyone.",
    sections=[
        dict(title="GDP per head by civilization", bars=[dict(label=r.name, v=r.gdp_pc, color=r.color, txt=f"{r.gdp_pc:,.0f}") for _, r in canton_df.sort_values("gdp_pc", ascending=False).iterrows() if r.gdp_pc], source=f"BFS cantonal GDP {GDP_YEAR}"),
        dict(title="Richest municipalities (net income per taxpayer)", table=top_table(Mx[Mx.taxpayers >= 500].sort_values("net_income_per_taxpayer", ascending=False), ["name_c", "net_income_per_taxpayer", "millionaire_share_pct"], ["Municipality", "CHF / taxpayer", "% >1M"], 15), source="ESTV 2023"),
        dict(title="Largest job centres", table=top_table(Mx.sort_values("jobs", ascending=False), ["name_c", "jobs", "jobs_per_resident"], ["Municipality", "Jobs", "Jobs/resident"], 15), source="STATENT 2024"),
        dict(title="Unemployment by canton (2025)", bars=[dict(label=c, v=float(v), txt=f"{v:.1f}%") for c, v in unemp.unemployment_rate_pct.drop("CH", errors="ignore").sort_values(ascending=False).items()], source="SECO"),
    ]))
def lq_table(codes, title, icon, src="STATENT 2024", n=12):
    j = NG.reindex(columns=codes).fillna(0).sum(1)
    tot_ = NG.sum(1)
    nat = nat_noga.reindex(codes).fillna(0).sum() / nat_jobs
    df = pd.DataFrame({"jobs": j, "share": 100 * j / tot_, "lq": (j / tot_) / nat}).join(Mx[["name_c"]])
    df = df[df.jobs >= 200].sort_values("jobs", ascending=False)
    return dict(title=f"{icon} {title}", table=top_table(df, ["name_c", "jobs", "share", "lq"], ["Municipality", "Jobs", "% local jobs", "× Swiss share"], n), source=src)
ADV.append(dict(id="industry", name="Industry Advisor", icon="⚙️", color="#d98c3a", lens="industry", lens_name="Industry share",
    quote="Pharma on the Rhine, watches in the Jura arc, machines everywhere in between.",
    sections=[lq_table([21], "Pharmaceuticals (NOGA 21)", "💊"), lq_table([26], "Watches & electronics (NOGA 26)", "⌚"), lq_table([28, 25, 27, 29, 30], "Machinery & metal", "⚙️"),
              lq_table([10, 11], "Food & chocolate", "🍫"), lq_table([64, 66], "Banking", "🏦"), lq_table([46], "Wholesale & commodity trading", "📦")]))
sci_df = uni.sort_values("students", ascending=False)
ADV.append(dict(id="science", name="Science Advisor", icon="🧪", color="#4fa8e8", lens="science", lens_name="Science",
    quote=f"{uni.students.sum():,.0f} students at {len(uni)} institutions. ETH and EPFL are our Great Libraries.",
    sections=[dict(title="Higher-education institutions by students", table=dict(cols=["Institution", "Type", "Students", "Spending (M CHF)"], rows=[dict(c=[u["name"], u.type, int(u.students) if pd.notna(u.students) else "—", round(u.expenditure_chf / 1e6) if pd.notna(u.expenditure_chf) else "—"], go=str(int(u.bfs_nr)) if pd.notna(u.bfs_nr) else None) for _, u in sci_df.iterrows()]), source="BFS SHIS 2025/26, BFS university finance"),
              lq_table([72], "Research & development (NOGA 72)", "🔬"), lq_table([62, 63], "IT services", "💻"),
              dict(title="Tertiary degrees by district (25+)", table=top_table(edu.set_index("district").sort_values("tertiary_pct", ascending=False).assign(name_c=lambda d: d.index), ["name_c", "tertiary_pct"], ["District", "% tertiary"], 15, go=None), source="BFS structural survey 2022–2024")]))
cult_df = kgs.groupby("bfs_nr").size().rename("objects").to_frame().join(Mx[["name_c", "pop"]]).join(kgs[kgs.category == "A"].groupby("bfs_nr").size().rename("a"))
ADV.append(dict(id="culture", name="Culture Advisor", icon="🎭", color="#c77ddb", lens="culture", lens_name="Culture",
    quote=f"{len(kgs):,} objects of cultural property, {int((kgs.category=='A').sum()):,} of national significance, and {len(unesco)} World Heritage sites.",
    sections=[dict(title="Most national-significance (A) cultural property", table=top_table(cult_df.sort_values("a", ascending=False), ["name_c", "a", "objects"], ["Municipality", "A objects", "All objects"], 15), source="BABS KGS inventory 2026"),
              dict(title="Cultural property by type", bars=[dict(label=k, v=int(v), txt=f"{v:,}") for k, v in kgs.game_category.value_counts().items()], source="BABS KGS inventory 2026"),
              dict(title="UNESCO World Heritage", table=dict(cols=["Site", "Type", "Year"], rows=[dict(c=[u["name"], u.type, int(u.inscription_year)]) for _, u in unesco.sort_values("inscription_year").iterrows()]), source="UNESCO"),
              dict(title="Hotel overnight stays 2025", table=top_table(Mx.sort_values("hotel_overnight_stays", ascending=False), ["name_c", "hotel_overnight_stays", "hotel_bed_occupancy_pct"], ["Municipality", "Nights", "Bed occ. %"], 15), source="BFS HESTA 2025")]))
ADV.append(dict(id="faith", name="Religious Advisor", icon="🙏", color="#e8e3c4", lens="faith_pts", lens_name="Faith",
    quote="A Catholic and a Reformed half, a growing 'none' — and over 2,600 churches, chapels and monasteries in the heritage inventory.",
    sections=[dict(title="Religious affiliation by civilization (15+, 2024)", table=dict(cols=["Canton", "Catholic %", "Reformed %", "Muslim %", "None %"], rows=[dict(c=[c, round(r.catholic_pct, 1), round(r.reformed_pct, 1), round(r.muslim_pct, 1), round(r.none_pct, 1)]) for c, r in rel.sort_values("none_pct", ascending=False).iterrows()]), source="BFS structural survey 2024"),
              dict(title="Most sacred heritage (KGS churches, monasteries, chapels)", table=top_table(kgs[kgs.game_category == "faith"].groupby("bfs_nr").size().rename("n").to_frame().join(Mx[["name_c"]]).sort_values("n", ascending=False), ["name_c", "n"], ["Municipality", "Objects"], 15), source="BABS KGS inventory 2026")]))
gdp_e = pw.copy()
cap_cat = pp.groupby("main_category").capacity_kw.sum().sort_values(ascending=False) / 1000 if "main_category" in pp else pp.groupby("category").capacity_kw.sum() / 1000
ADV.append(dict(id="energy", name="Energy Advisor", icon="⚡", color="#f2c94c", lens="energy", lens_name="Power plants",
    quote="Water is our oil: the dams of the Alps, four reactors on the Aare and Rhine, and a solar roof on every second barn.",
    sections=[dict(title="Installed capacity by technology (plants in list, MW)", bars=[dict(label=str(k), v=float(v), txt=f"{v:,.0f}") for k, v in cap_cat.items()], source="BFE register (plants ≥1 MW + all non-solar)"),
              dict(title="Largest hydropower plants", table=dict(cols=["Plant", "Type", "MW", "GWh/yr"], rows=[dict(c=[h["name"], h.type, round(h.capacity_mw), round(h.production_gwh)]) for _, h in hyd.sort_values("production_gwh", ascending=False).head(15).iterrows()]), source="BFE WASTA 2025"),
              dict(title="Nuclear plants", table=dict(cols=["Plant", "MW net", "GWh 2025"], rows=[dict(c=[n["name"], n.net_capacity_mw, n.net_production_gwh_2025 if pd.notna(n.net_production_gwh_2025) else "—"]) for _, n in nuc.iterrows()]), source="ENSI"),
              dict(title="Solar champions (W per resident)", table=top_table(Mx[Mx["pop"] >= 1000].assign(solar_w=lambda d: d.power_solar_kw / d["pop"] * 1000).sort_values("solar_w", ascending=False), ["name_c", "solar_w", "power_n_solar"], ["Municipality", "W/resident", "Installations"], 15), source="BFE register")]))
ac = pd.read_csv(P / "alpine_crossings.csv")
ADV.append(dict(id="trade", name="Trade & Transport Advisor", icon="🚆", color="#90a4ae", lens="rail", lens_name="Rail passengers",
    quote=f"Zürich HB alone sees {stations.pax_daily_avg.max():,.0f} passengers a day. Freight crosses the Alps by rail through the base tunnels.",
    sections=[dict(title="Busiest stations (per day)", table=dict(cols=["Station", "Passengers/day"], rows=[dict(c=[s["name"], int(s.pax_daily_avg)], go=str(int(s.bfs_nr)) if pd.notna(s.bfs_nr) else None) for _, s in stations.dropna(subset=["pax_daily_avg"]).sort_values("pax_daily_avg", ascending=False).head(15).iterrows()]), source="SBB"),
              dict(title="Airports (passengers 2025)", table=dict(cols=["Airport", "IATA", "Passengers 2025"], rows=[dict(c=[a["name"], a.iata if isinstance(a.iata, str) else "", int(a.passengers_2025) if pd.notna(a.passengers_2025) else "—"]) for _, a in airports.sort_values("passengers_2025", ascending=False).iterrows()]), source="BFS civil aviation 2025"),
              dict(title="Rhine ports (tonnes)", table=dict(cols=list(ports.columns[:1]) + [c for c in ports.columns if c.startswith("total")], rows=[dict(c=[r_[ports.columns[0]]] + [int(r_[c]) if pd.notna(r_[c]) else "—" for c in ports.columns if c.startswith("total")]) for _, r_ in ports.iterrows()]), source="Port of Switzerland"),
              dict(title="Alpine freight crossings", table=dict(cols=[c for c in ac.columns if c not in ("E", "N", "source")][:6], rows=[dict(c=[(v if not isinstance(v, float) else (round(v) if pd.notna(v) else "—")) for v in r_[[c for c in ac.columns if c not in ("E", "N", "source")][:6]].tolist()]) for _, r_ in ac.iterrows()]), source="BAV Alpine crossing report 2025")]))
ADV.append(dict(id="military", name="Military Advisor", icon="🛡", color="#c0392b", lens="military", lens_name="Military sites",
    quote=f"Armed neutrality: {len(mil)} facilities in the military sectoral plan, {int((mil.type=='air_base').sum())} air bases.",
    sections=[dict(title="Facilities by type", bars=[dict(label=k.replace("_", " "), v=int(v), txt=str(v)) for k, v in mil.type.value_counts().items()], source="VBS Sachplan Militär"),
              dict(title="Air bases", table=dict(cols=["Base"], rows=[dict(c=[r_["name"]]) for _, r_ in mil[mil.type == "air_base"].iterrows()]), source="VBS"),
              dict(title="Training areas (Waffenplätze)", table=dict(cols=["Facility"], rows=[dict(c=[r_["name"]]) for _, r_ in mil[mil.type == "training_area"].iterrows()]), source="VBS")]))
ADV.append(dict(id="foreign", name="Foreign Advisor", icon="🕊", color="#4fa8e8", lens="foreign_pct", lens_name="Foreign nationals",
    quote="Geneva hosts the world: about 29,000 people work for international organisations there (OCSTAT 2025).",
    sections=[dict(title="International organisations (Geneva)", table=dict(cols=["Abbr.", "Organisation", "Type"], rows=[dict(c=[o.abbr, o["name"], o.type]) for _, o in io.iterrows()]), source="OCSTAT 2025 (coordinates geocoded from addresses)"),
              dict(title="Highest share of foreign nationals (2025)", table=top_table(Mx[Mx["pop"] >= 2000].sort_values("foreign_pct_2025", ascending=False), ["name_c", "foreign_pct_2025"], ["Municipality", "% foreign"], 15), source="STATPOP 2025"),
              dict(title="Popular votes: national result", bars=[dict(label=f"{r_.title_en} ({str(r_.date)[:4]})", v=float(r_.yes_pct), color="#4caf50" if r_.accepted else "#c0392b", txt=f"{r_.yes_pct:.1f}%") for _, r_ in vidx.iterrows()], source="Federal Chancellery")]))
ADV.append(dict(id="domestic", name="Domestic Advisor", icon="🏠", color="#7cc455", lens="pop_density", lens_name="Population",
    quote=f"{M['pop'].sum():,.0f} citizens in {len(M):,} municipalities, four languages, and almost no empty homes in the cities.",
    sections=[dict(title="Largest cities", table=top_table(Mx.sort_values("pop", ascending=False), ["name_c", "pop", "foreign_pct_2025", "age_65p_pct_2025"], ["City", "Residents", "% foreign", "% 65+"], 20), source="swissBOUNDARIES3D / STATPOP 2025"),
              dict(title="Languages (municipalities' official language)", bars=[dict(label=LANG_LABEL[k], v=float(v), txt=f"{v:,.0f}") for k, v in M.groupby("lang")["pop"].sum().sort_values(ascending=False).items()], source="BFS language regions"),
              dict(title="Tightest housing (lowest vacancy, ≥10k residents)", table=top_table(Mx[Mx["pop"] >= 10000].sort_values("vacancy_rate_pct"), ["name_c", "vacancy_rate_pct", "pop"], ["Municipality", "Vacancy %", "Residents"], 15), source="BFS 2026"),
              dict(title="Oldest municipalities (≥1000 residents)", table=top_table(Mx[Mx["pop"] >= 1000].sort_values("age_65p_pct_2025", ascending=False), ["name_c", "age_65p_pct_2025"], ["Municipality", "% 65+"], 15), source="STATPOP 2025")]))
ADV.append(dict(id="disaster", name="Disaster Advisor", icon="🌋", color="#e8643a", lens="quakes", lens_name="Earthquakes",
    quote=f"Basel 1356 (Mw 6.6) is our worst recorded quake; avalanches have killed {int(av.dead.sum()):,} people since 1970.",
    sections=[dict(title="Strongest earthquakes in the catalogue", table=dict(cols=["Year", "Magnitude", "Place"], rows=[dict(c=[str(e.time)[:10], round(e.magnitude, 1), e.place if isinstance(e.place, str) else ""]) for _, e in eq.sort_values("magnitude", ascending=False).head(15).iterrows()]), source="SED ECOS-09 + instrumental catalogue"),
              dict(title="Avalanche deaths by canton (since 1970/71)", bars=[dict(label=str(k), v=float(v), txt=str(int(v))) for k, v in av.groupby("canton").dead.sum().sort_values(ascending=False).head(12).items()], source="SLF"),
              dict(title="Natural-hazard deaths by decade", bars=[dict(label=f"{int(d)}s", v=float(v), txt=str(int(v))) for d, v in pd.read_csv(P / "natural_hazard_fatalities_by_year.csv").assign(dec=lambda d: d.year // 10 * 10).groupby("dec").total.sum().items()], source="WSL natural hazard fatalities database")]))
ADV.append(dict(id="land", name="Land & Food Advisor", icon="🌾", color="#7cc455", lens="farmland", lens_name="Farmland",
    quote=f"{int(M.farms.sum()):,} farms and {int(M.cattle.sum()):,} cattle. Alpine pastures give us cheese; the Lavaux and Valais give us wine.",
    sections=[dict(title="Land cover of Switzerland", bars=[dict(label=LC_GROUPS[k][0], v=float(cnt[:, k].sum() / cnt.sum() * 100), color=LC_GROUPS[k][1], txt=f"{cnt[:, k].sum() / cnt.sum() * 100:.1f}%") for k in range(len(LC_GROUPS))], source="BFS Arealstatistik"),
              dict(title="Most cattle", table=top_table(Mx.sort_values("cattle", ascending=False), ["name_c", "cattle", "farms"], ["Municipality", "Cattle", "Farms"], 15), source="BFS farm census 2025"),
              dict(title="Most organic (≥ 20 farms)", table=top_table(Mx[Mx.farms >= 20].sort_values("organic_share_pct", ascending=False), ["name_c", "organic_share_pct", "farms"], ["Municipality", "% organic area", "Farms"], 15), source="BFS farm census 2025"),
              dict(title="Resources on the map", bars=[dict(label=RES_NAMES[k], v=int((res == k).sum()), txt=str(int((res == k).sum()))) for k in range(8)], source="SwissCiv rules (see ?)")]))

# ---------------------------------------------------------------- guided tour (all captions from the data above)
def wfind(prefix):
    return next((w for w in WONDERS if w["name"].startswith(prefix)), None)
TOUR = []
def stop(E, N, scale, title, text, lens="terrain", city=None):
    TOUR.append(dict(E=rd(E, 0), N=rd(N, 0), scale=scale, title=title, text=text, lens=lens, city=city))
stop(2660000, 1185000, None, "SwissCiv", f"{NH:,} tiles, {len(M):,} municipalities, 26 civilizations, {M['pop'].sum()/1e6:.2f} M citizens. Every tile is real data.")
z = M.loc[261]
stop(z.E, z.N, 0.02, "Zürich", f"{z.jobs:,.0f} jobs. " + "; ".join(r["highlights"][0] for r in rows if r["bfs_nr"] == 261 and r["highlights"])[:220], "gdp", 261)
b_ = M.loc[2701]
stop(b_.E, b_.N, 0.02, "Basel: Pharma Campus", next((d_["why"] for d_ in districts_for(2701) if "Pharma" in d_["name"]), ""), "pharma", 2701)
jura = M[M.name == "La Chaux-de-Fonds"]
if len(jura):
    j_ = jura.iloc[0]
    stop(j_.E, j_.N, 0.012, "The Watch Valley", next((d_["why"] for d_ in districts_for(int(jura.index[0])) if "Watch" in d_["name"]), ""), "watches", int(jura.index[0]))
gv = M[M.name == "Genève"]
if len(gv):
    g_ = gv.iloc[0]
    stop(g_.E, g_.N, 0.02, "Geneva: Diplomatic Quarter", "Home of the UN Office, ICRC, WHO and WTO; about 29,000 people work for international organisations (OCSTAT 2025).", "foreign_pct", int(gv.index[0]))
for pref, lens_ in [("Dufourspitze", "elev"), ("Grosser Aletschgletscher", "glacier"), ("Grande Dixence", "hydro")]:
    w = wfind(pref)
    if w:
        stop(w["E"], w["N"], 0.012, w["name"], w["rule"], lens_)
w = wfind("Gotthard")
if w:
    stop(w["E"], w["N"], 0.008, w["name"], w["rule"] + f" Rail carries most transalpine freight.", "rail")
stop(2611000, 1267000, 0.008, "Basel 1356", "The strongest earthquake in the catalogue north of the Alps (Mw 6.6). The Disaster lens shows where the ground still moves.", "maxquake")
zg = M[M.name == "Zug"]
if len(zg):
    z_ = zg.iloc[0]
    stop(z_.E, z_.N, 0.014, "Zug: Trading House", next((d_["why"] for d_ in districts_for(int(zg.index[0])) if "Trading" in d_["name"]), "") or "Highest GDP per head of all cantons.", "income", int(zg.index[0]))
stop(2660000, 1185000, None, "Röstigraben", "The 2014 mass-immigration vote split the country along language lines. Open the Popular votes lenses to explore.", "vote_" + str(vidx[vidx.title_en.str.contains("immigration", case=False)].vote_id.iloc[0]) if vidx.title_en.str.contains("immigration", case=False).any() else "lang")

# ---------------------------------------------------------------- sources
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
    SOURCES.append(dict(id=sid, title=mm.get("title", sid), publisher=mm.get("publisher", ""), url=mm.get("url", ""), year=mm.get("year"),
                        unit=mm.get("unit_of_analysis", ""), license=mm.get("license", "")))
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
    dict(title="Map & tiles", text=f"{NH:,} pointy-top hexes of {HEX_KM2:.2f} km² in Swiss LV95 coordinates. Every hectare-level statistic (population, jobs, 4.1 M land-cover sample points, 100 m elevation cells) is summed into the tile that contains it."),
    dict(title="Terrain", text="Lake: ≥50% water points. Glacier: ≥45% glacier/firn. Mountains: mean elevation ≥2350 m, or ≥1700 m with ≥45% rock+ice, or very rugged (σ ≥330 m). Tundra: ≥1600 m (alpine belt). Plains: ≥22% arable land below 1000 m. Otherwise Grassland. Hills: σ elevation ≥75 m or mean ≥1000 m. Woods: ≥45% forest. Marsh: ≥8% wetland."),
    dict(title="Food", text="Grassland 2, Plains/Tundra/Lake 1; +1 if ≥50% farmland, +1 if ≥30% arable, +1 if ≥8% orchards or vineyards."),
    dict(title="Production", text="Plains/Mountains 1, +1 Hills, +1 Woods, +log2(1 + industrial jobs/250) (max 5), +1 for ≥10 MW installed power, +1 more for ≥300 MW."),
    dict(title="Gold", text=f"GDP made on the tile: cantonal GDP {GDP_YEAR} divided among full-time-equivalent jobs, then log2(1 + GDP/25 M CHF). +1 on river tiles (trade)."),
    dict(title="Science", text="log2(1 + (R&D jobs + ¼ education jobs + ⅕ university students)/60)."),
    dict(title="Culture & Faith", text="Culture: log2(1 + 3·national + 0.7·regional cultural property + arts jobs/60). Faith: log2(1 + churches, chapels and monasteries in the cultural property inventory, national ones counting 3×)."),
    dict(title="Resources", text="Wine: ≥6% vineyards. Stone: ≥3% quarries. Fruit: ≥8% orchards. Alpine Cheese: ≥40% alpine pastures at 1200–2300 m. Cattle: top 10% of tiles by estimated cattle (municipal census spread over pasture). Wheat: ≥45% arable. Fish: lake tiles on the shore. Timber: ≥75% forest."),
    dict(title="Districts", text="A city gets a district when the share of its jobs in a branch (NOGA divisions, STATENT 2024) is at least 2× the Swiss share with ≥100 jobs, ≥1.4× with ≥3,000 jobs, or ≥15,000 jobs. Legendary: ≥6× and ≥1,000 jobs, or ≥30,000 jobs."),
    dict(title="Citizens", text="Workers in each municipality grouped into 13 Civ citizen classes by NOGA section; each icon is ~1/30 of the jobs. City size = 3·log10(pop/100)."),
    dict(title="Wonders", text="Natural: 8 highest summits at least 6 km apart, the 4 largest glaciers, the 5 largest lakes, the National Park, Rhine Falls. World: all 13 UNESCO sites, the 3 longest tunnels, tallest dam, biggest hydro and nuclear plant, busiest station, airport and port, 3 largest universities, the Federal Palace and major Geneva organisations."),
    dict(title="Civilizations", text="The 26 cantons. Colours follow the coats of arms where they stay distinguishable. GDP, religion and unemployment are cantonal statistics."),
]
CAVEATS = [
    "Hectare data uses BFS disclosure rounding (cells with 1–2 persons are published as 3), so tile sums are slightly above official totals.",
    "Municipal GDP is not published in Switzerland; tile and city GDP are estimates from cantonal GDP split by FTE jobs.",
    "Religion is only available by canton and education by district; these lenses repeat that value on every tile.",
    "The last BFS Regionalporträt dates from 2021 (indicators 2018–2020); newer sources are used wherever available (STATPOP 2025, STATENT 2024, ESTV 2023).",
    "Climate values are computed from MeteoSwiss station years 1991–2020 (not the official normals, whose dataset is not yet published) and interpolated.",
    "Hospitals are missing: the FOPH hospital key figures server was unavailable when the data was fetched.",
    "International organisation coordinates come from geocoding their addresses with the swisstopo search.",
]
meta = dict(R=R, E0=E0, N0=N0, hex_km2=HEX_KM2, generated=str(date.today()), national=nat, rules=RULES, caveats=CAVEATS,
            citizens=[dict(name=nm, icon=ic, color=col, nat=round(float(cit_nat[nm]), 4)) for nm, ic, col, _ in CITIZENS],
            parties=[dict(key=f"nr23_{p}", name=p, color=pc.get(p, "#999"), nat=round(party_nat[p], 1)) for p in PARTIES],
            votes=[dict(key=f"vote_{r_.vote_id}", title=f"{r_.title_en} ({str(r_.date)[:4]})", nat=float(r_.yes_pct)) for _, r_ in vidx.iterrows()],
            tour=TOUR,
            yield_rule="see Rules in the ? panel", yield_desc={r["title"].lower(): r["text"] for r in RULES})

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
