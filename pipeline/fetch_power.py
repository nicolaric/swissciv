"""Electricity production: BFE plant register, WASTA hydropower statistics, dams, nuclear plants.

Outputs (data/processed/):
  power_plants.csv            plants >= 1 MW plus every non-photovoltaic plant (one row per plant)
  power_plants_all.parquet    every registered plant (E, N, bfs_nr, category, capacity_kw) for gridding
  power_by_municipality.csv   installed capacity (kW) per bfs_nr and category, all plants
  hydropower.csv              WASTA hydropower plants > 300 kW (latest statistic year)
  dams.csv                    dams under federal supervision
  nuclear.csv                 nuclear plants from the register + curated production figures (cited)

Run: cd ~/Projects/swissciv && uv run python -I pipeline/fetch_power.py
"""
import json
import sys
import zipfile
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests

ROOT = Path.cwd()
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)
TODAY = date.today().isoformat()

URL_PLANTS = ("https://data.geo.admin.ch/ch.bfe.elektrizitaetsproduktionsanlagen/"
              "elektrizitaetsproduktionsanlagen/elektrizitaetsproduktionsanlagen_2056.csv.zip")
URL_WASTA = ("https://data.geo.admin.ch/ch.bfe.statistik-wasserkraftanlagen/"
             "statistik-wasserkraftanlagen/statistik-wasserkraftanlagen_2056.csv.zip")
URL_DAMS = ("https://data.geo.admin.ch/ch.bfe.stauanlagen-bundesaufsicht/"
            "stauanlagen-bundesaufsicht/stauanlagen-bundesaufsicht_2056.csv.zip")
URL_SB3D = ("https://data.geo.admin.ch/ch.swisstopo.swissboundaries3d/swissboundaries3d_2026-01/"
            "swissboundaries3d_2026-01_2056_5728.gpkg.zip")
URL_PLZ = ("https://data.geo.admin.ch/ch.swisstopo-vd.ortschaftenverzeichnis_plz/"
           "ortschaftenverzeichnis_plz/ortschaftenverzeichnis_plz_2056.csv.zip")


def fetch(url: str, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / url.rsplit("/", 1)[1]
    if not dest.exists():
        print(f"downloading {url}")
        r = requests.get(url, timeout=600)
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


def unzip(path: Path) -> Path:
    target = path.parent / "x"
    if not target.exists():
        with zipfile.ZipFile(path) as z:
            z.extractall(target)
    return target


def write_meta(name: str, **meta) -> None:
    meta.setdefault("retrieved", TODAY)
    meta.setdefault("license", "OGD / open use, must cite source (opendata.swiss terms)")
    (OUT / f"{name}.meta.json").write_text(json.dumps({"id": name, **meta}, ensure_ascii=False, indent=2))


def municipalities() -> gpd.GeoDataFrame:
    z = fetch(URL_SB3D, RAW / "admin_lookup")
    x = z.parent / "sb"
    if not x.exists():
        with zipfile.ZipFile(z) as zz:
            zz.extractall(x)
    gpkg = next(x.rglob("*.gpkg"))
    g = gpd.read_file(gpkg, layer="tlm_hoheitsgebiet", columns=["bfs_nummer", "name", "objektart"])
    g = g[g.objektart == "Gemeindegebiet"].rename(columns={"bfs_nummer": "bfs_nr", "name": "municipality"})
    return g[["bfs_nr", "municipality", "geometry"]]


def plz_table() -> pd.DataFrame:
    z = fetch(URL_PLZ, RAW / "admin_lookup")
    x = z.parent / "plz"
    if not x.exists():
        with zipfile.ZipFile(z) as zz:
            zz.extractall(x)
    return pd.read_csv(next(x.rglob("*.csv")), sep=";")


def spatial_bfs(df: pd.DataFrame, muni: gpd.GeoDataFrame) -> pd.Series:
    pts = gpd.GeoDataFrame(df[["E", "N"]], geometry=gpd.points_from_xy(df.E, df.N), crs=2056)
    j = gpd.sjoin(pts, muni[["bfs_nr", "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated()]
    return j["bfs_nr"].reindex(df.index)


SUBCAT = {"subcat_1": "hydro", "subcat_2": "solar", "subcat_3": "wind", "subcat_4": "biomass",
          "subcat_5": "geothermal", "subcat_6": "nuclear", "subcat_7": "oil", "subcat_8": "gas",
          "subcat_9": "coal", "subcat_10": "waste"}
MAINCAT = {"maincat_1": "hydro", "maincat_2": "other_renewable", "maincat_3": "nuclear", "maincat_4": "fossil"}


def power_plants(muni, plz):
    x = unzip(fetch(URL_PLANTS, RAW / "power"))
    p = pd.read_csv(x / "ElectricityProductionPlant.csv", dtype={"PostCode": "string"})
    pcat = pd.read_csv(x / "PlantCategoryCatalogue.csv").set_index("Catalogue_id")["en"]
    df = pd.DataFrame({
        "plant_id": p.xtf_id,
        "E": p._x, "N": p._y,
        "municipality_name_register": p.Municipality, "postcode": p.PostCode, "canton": p.Canton,
        "category": p.SubCategory.map(SUBCAT),
        "main_category": p.MainCategory.map(MAINCAT),
        "plant_type": p.PlantCategory.map(pcat),
        "capacity_kw": p.TotalPower, "initial_capacity_kw": p.InitialPower,
        "commissioning_date": p.BeginningOfOperation,
    })
    df["coord_source"] = "register"
    # plants without coordinates: use the locality point of the Ortschaftenverzeichnis (postcode + name)
    miss = df.E.isna()
    plz["PLZ4"] = plz.PLZ4.astype(str)
    first = plz.drop_duplicates("PLZ4").set_index("PLZ4")
    byname = plz.drop_duplicates(["PLZ4", "Ortschaftsname"]).set_index(["PLZ4", "Ortschaftsname"])
    for i in df.index[miss]:
        key = (df.at[i, "postcode"], df.at[i, "municipality_name_register"])
        row = byname.loc[key] if key in byname.index else (first.loc[key[0]] if key[0] in first.index else None)
        if row is not None:
            df.at[i, "E"], df.at[i, "N"] = row["E"], row["N"]
            df.at[i, "coord_source"] = "postcode_locality"
    df.loc[df.E.isna(), "coord_source"] = "none"
    has = df.E.notna()
    df["bfs_nr"] = pd.Series(pd.NA, index=df.index, dtype="Int64")
    df.loc[has, "bfs_nr"] = spatial_bfs(df[has], muni).astype("Int64")
    # register coords outside CH (e.g. border plants) -> fall back to postcode table municipality
    nob = df.bfs_nr.isna() & df.postcode.notna()
    pl = plz.drop_duplicates("PLZ4").set_index("PLZ4")["BFS-Nr"]
    df.loc[nob, "bfs_nr"] = df.loc[nob, "postcode"].map(pl).astype("Int64")
    names = muni.drop_duplicates("bfs_nr").set_index("bfs_nr")["municipality"]
    df["name"] = df.bfs_nr.map(names)

    df.round({"E": 1, "N": 1}).to_parquet(OUT / "power_plants_all.parquet", index=False)
    big = df[(df.capacity_kw >= 1000) | (df.category != "solar")].copy()
    big.round({"E": 1, "N": 1}).to_csv(OUT / "power_plants.csv", index=False)

    agg = df.pivot_table(index="bfs_nr", columns="category", values="capacity_kw", aggfunc="sum", fill_value=0)
    agg.columns = [f"{c}_kw" for c in agg.columns]
    agg["total_kw"] = agg.sum(axis=1)
    agg["n_plants"] = df.groupby("bfs_nr").size()
    agg["n_solar"] = df[df.category == "solar"].groupby("bfs_nr").size()
    agg = agg.fillna(0).round(1).reset_index()
    agg.insert(1, "name", agg.bfs_nr.map(names))
    agg.to_csv(OUT / "power_by_municipality.csv", index=False)

    src = "https://data.geo.admin.ch/browser/index.html#/collections/ch.bfe.elektrizitaetsproduktionsanlagen"
    common = dict(publisher="Swiss Federal Office of Energy (SFOE/BFE), Pronovo register", url=URL_PLANTS,
                  source_page=src, year=2026,
                  data_state="register export 2026-11-09; municipalities swissBOUNDARIES3D 2026-01 (state 2026-01-01)")
    cols = {"plant_id": "register id (xtf_id)", "E": "LV95 easting (m)", "N": "LV95 northing (m)",
            "municipality_name_register": "locality name as in register", "postcode": "postcode",
            "canton": "canton", "category": "sub-category: hydro, solar, wind, biomass, geothermal, nuclear, oil, gas, coal, waste",
            "main_category": "hydro / other_renewable / nuclear / fossil", "plant_type": "plant category (e.g. Storage power plant, Freestanding)",
            "capacity_kw": "total installed electrical power (kW)", "initial_capacity_kw": "power at commissioning (kW)",
            "commissioning_date": "beginning of operation", "coord_source": "register | postcode_locality (locality point of Amtliches Ortschaftenverzeichnis, approx.) | none",
            "bfs_nr": "BFS municipality number (spatial join to swissBOUNDARIES3D 2026-01; postcode fallback)", "name": "municipality name"}
    write_meta("power_plants", title="Electricity production plants >= 1 MW and all non-PV plants (BFE register)",
               unit_of_analysis="point", columns=cols,
               notes="Filter: capacity_kw >= 1000 OR category != solar. Small PV plants are only in power_plants_all.parquet and power_by_municipality.csv.",
               **common)
    write_meta("power_plants_all", title="All registered electricity production plants (BFE register)",
               unit_of_analysis="point", columns=cols, **common)
    write_meta("power_by_municipality", title="Installed electrical capacity per municipality and technology (BFE register)",
               unit_of_analysis="municipality",
               columns={"bfs_nr": "BFS municipality number", "name": "municipality name",
                        "<cat>_kw": "summed installed power of plants of this sub-category (kW)",
                        "total_kw": "sum of all categories (kW)", "n_plants": "number of plants", "n_solar": "number of PV plants"},
               **common)
    print(f"power: {len(df)} plants, {len(big)} rows in power_plants.csv, {len(agg)} municipalities, "
          f"{(df.coord_source != 'register').sum()} without register coords ({(df.coord_source == 'none').sum()} unlocated)")
    return df


WASTA_TYPE = {"t1": "run-of-river", "t2": "pure pumped storage", "t3": "storage", "t4": "pumped storage (mixed)"}
WASTA_STATUS = {"os1": "normal operation", "os2": "under construction", "os3": "under conversion",
                "os4": "decommissioned", "os5": "out of service / reduced"}


def hydropower(muni):
    x = unzip(fetch(URL_WASTA, RAW / "hydropower"))
    h = pd.read_csv(x / "HydropowerPlant.csv")
    t = pd.read_csv(x / "TechnicalSpecification.csv")
    year = int(t.Year.max())
    t = t.sort_values("Year").drop_duplicates("hydropowerPlantR", keep="last")
    df = h.merge(t, left_on="WASTANumber", right_on="hydropowerPlantR", how="left")
    out = pd.DataFrame({
        "wasta_nr": df.WASTANumber, "name": df.Name, "location": df.Location, "canton": df.Canton,
        "E": df._x, "N": df._y, "type": df.TypeCode.map(WASTA_TYPE),
        "capacity_mw": df.PerformanceGeneratorMaximum, "turbine_capacity_mw": df.PerformanceTurbineMaximum,
        "production_gwh": df.ProductionExpected, "pump_input_mw": df.PumpsPowerInputMaximum,
        "fall_height_m": df.FallHeight_y.fillna(df.FallHeight_x), "start_year": df.BeginningOfOperation,
        "status": df.OperationalStatusCode.map(WASTA_STATUS), "stat_year": df.Year,
    })
    out["bfs_nr"] = spatial_bfs(out, muni).astype("Int64")
    out.to_csv(OUT / "hydropower.csv", index=False)
    write_meta("hydropower", title=f"Statistics of Swiss hydropower plants (WASTA) > 300 kW, state {year}",
               publisher="Swiss Federal Office of Energy (SFOE/BFE)", url=URL_WASTA,
               source_page="https://data.geo.admin.ch/browser/index.html#/collections/ch.bfe.statistik-wasserkraftanlagen",
               year=year, unit_of_analysis="point",
               columns={"wasta_nr": "WASTA plant number", "name": "plant name", "location": "location (power house)",
                        "canton": "canton", "E": "LV95 easting (m)", "N": "LV95 northing (m)",
                        "type": "run-of-river / storage / pumped storage (mixed) / pure pumped storage",
                        "capacity_mw": "max. generator power (MW)", "turbine_capacity_mw": "max. turbine power (MW)",
                        "production_gwh": "expected average annual production (GWh/a)", "pump_input_mw": "max. pump power input (MW)",
                        "fall_height_m": "head (m)", "start_year": "year of beginning of operation",
                        "status": "operational status", "stat_year": "statistic year of the technical spec",
                        "bfs_nr": "BFS municipality number (spatial join, swissBOUNDARIES3D 2026-01)"},
               notes="The geodata release does not include the operator; operator column omitted (gap).")
    print(f"hydropower: {len(out)} plants, {out.capacity_mw.sum():.0f} MW, {out.production_gwh.sum():.0f} GWh/a (stat year {year})")


def dams(muni):
    x = unzip(fetch(URL_DAMS, RAW / "dams"))
    rd = lambda f: pd.read_csv(x / f, encoding="latin-1")
    d, f, r = rd("Dam.csv"), rd("Facility.csv"), rd("Reservoir.csv")
    dt = rd("DamTypeCatalogue.csv").set_index("TID")["EN"]
    fa = rd("FacilityAimCatalogue.csv").set_index("TID")["EN"]
    df = d.merge(f, left_on="facilityR2", right_on="xtf_id", how="left", suffixes=("", "_f"))
    df = df.merge(r, left_on="facilityR2", right_on="facilityR3", how="left", suffixes=("", "_r"))
    out = pd.DataFrame({
        "dam_id": df.xtf_id, "name": df.DamName, "facility": df.FacilityName, "E": df.x, "N": df.y,
        "dam_type": df.DamType.map(dt).replace({"barrage": "weir"}), "height_m": df.DamHeight, "crest_length_m": df.CrestLength,
        "crest_level_m": df.CrestLevel, "year": df.ConstructionYear, "reservoir": df.ReservoirName,
        "volume_mio_m3": df.ImpoundmentVolume, "impoundment_level_m": df.ImpoundmentLevel,
        "purpose": df.FacilityAim.map(fa), "river": df.RiverName, "lake": df.LakeName,
    })
    out["bfs_nr"] = spatial_bfs(out, muni).astype("Int64")
    out.to_csv(OUT / "dams.csv", index=False)
    write_meta("dams", title="Dams under federal supervision", publisher="Swiss Federal Office of Energy (SFOE/BFE)",
               url=URL_DAMS, source_page="https://data.geo.admin.ch/browser/index.html#/collections/ch.bfe.stauanlagen-bundesaufsicht",
               year=2023, unit_of_analysis="point",
               columns={"dam_id": "dam id", "name": "dam name", "facility": "facility name", "E": "LV95 easting (m)",
                        "N": "LV95 northing (m)", "dam_type": "dam type", "height_m": "dam height (m)",
                        "crest_length_m": "crest length (m)", "crest_level_m": "crest elevation (m a.s.l.)",
                        "year": "construction year", "reservoir": "reservoir name",
                        "volume_mio_m3": "impoundment volume (million m3)", "impoundment_level_m": "max. impoundment level (m a.s.l.)",
                        "purpose": "facility aim", "river": "river", "lake": "lake",
                        "bfs_nr": "BFS municipality number (spatial join)"},
               notes="Files in the archive are dated 2023-12-06 (latest published release). Volume unit per BFE model: Mio m3.")
    print(f"dams: {len(out)} dams")


# Curated nuclear table. Net capacity, net production 2024/2025 and commissioning are copied from
# ENSI Aufsichtsbericht 2024 (Tabelle 1/2) and 2025 (Tabelle 1/2). Register capacity comes from the BFE
# register (plant_id). Muehleberg (shut down 2019-12-20) is no longer in the register; its net power is
# from the ENSI 2025 report text, its coordinates from Wikidata Q686931 (gap fill).
ENSI24 = "https://ensi.admin.ch/it/wp-content/uploads/sites/3/2025/06/ENSI_Aufsichtsbericht_2024.pdf"
ENSI25 = "https://ensi.admin.ch/de/wp-content/uploads/sites/2/2026/06/ENSI_Aufsichtsbericht_2025.pdf"
NUCLEAR = [
    # name, code, register plant_id, reactor, operator, commercial start, net_mw, gwh_2024, gwh_2025, status
    ("Beznau 1", "KKB1", 61136, "PWR (Westinghouse)", "Axpo", 1969, 365, 2436.4, 2949, "operating"),
    ("Beznau 2", "KKB2", 61137, "PWR (Westinghouse)", "Axpo", 1972, 365, 3031.4, 2506, "operating"),
    ("Goesgen", "KKG", 61197, "PWR (KWU)", "Kernkraftwerk Goesgen-Daeniken AG", 1979, 1010, 7929.3, 3397, "operating"),
    ("Leibstadt", "KKL", 60663, "BWR (GE)", "Kernkraftwerk Leibstadt AG", 1984, 1233, 9635.5, 9558, "operating"),
    ("Muehleberg", "KKM", None, "BWR (GE)", "BKW", 1972, 373, 0, 0, "decommissioning (shut down 2019-12-20)"),
]


def nuclear(plants: pd.DataFrame, muni):
    from pyproj import Transformer
    reg = plants.set_index("plant_id")
    rows = []
    for name, code, pid, reactor, op, start, net, g24, g25, status in NUCLEAR:
        if pid is not None:
            r = reg.loc[pid]
            e, n, kw, csrc = r.E, r.N, r.capacity_kw, "BFE register"
        else:
            e, n = Transformer.from_crs(4326, 2056, always_xy=True).transform(7.27028, 46.9708)
            kw, csrc = None, "Wikidata Q686931 (gap fill)"
        rows.append(dict(name=name, code=code, E=round(e, 1), N=round(n, 1), reactor=reactor, operator=op,
                         commercial_start=start, net_capacity_mw=net, register_capacity_kw=kw,
                         net_production_gwh_2024=g24, net_production_gwh_2025=g25, status=status,
                         coord_source=csrc, source=f"{ENSI24} ; {ENSI25}"))
    df = pd.DataFrame(rows)
    df["bfs_nr"] = spatial_bfs(df, muni).astype("Int64")
    df.to_csv(OUT / "nuclear.csv", index=False)
    write_meta("nuclear", title="Swiss nuclear power plants: net capacity and net production 2024/2025",
               publisher="Swiss Federal Nuclear Safety Inspectorate (ENSI); SFOE/BFE plant register", url=ENSI25,
               other_urls=[ENSI24, URL_PLANTS, "https://www.wikidata.org/wiki/Q686931"], year=2025,
               unit_of_analysis="point",
               columns={"net_capacity_mw": "electrical net power (MW), ENSI table 1",
                        "register_capacity_kw": "TotalPower in BFE register (kW)",
                        "net_production_gwh_2024": "delivered electrical net energy 2024 (GWh), ENSI Aufsichtsbericht 2024 table 2",
                        "net_production_gwh_2025": "delivered electrical net energy 2025 (GWh), ENSI Aufsichtsbericht 2025 table 2 (Goesgen long outage in 2025)",
                        "E": "LV95 easting (m)", "N": "LV95 northing (m)", "commercial_start": "commercial operation year (ENSI)",
                        "bfs_nr": "BFS municipality number (spatial join)"},
               notes="Hand-curated from cited official reports. Muehleberg production 0 because shut down since 2019.")
    print(f"nuclear: {len(df)} plants")


def main():
    muni = municipalities()
    plz = plz_table()
    plants = power_plants(muni, plz)
    hydropower(muni)
    dams(muni)
    nuclear(plants, muni)


if __name__ == "__main__":
    sys.exit(main())
