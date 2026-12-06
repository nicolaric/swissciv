"""Transport networks: public transport stops with SBB passenger frequencies, railway network, national roads.

Outputs (data/processed/):
  stations.csv       all public transport stops (BAV service points) + SBB passenger frequency where known
  rail_lines.gpkg    BAV railway network segments, simplified 50 m (layer rail_lines)
  roads.gpkg         ASTRA national road axes, simplified 50 m (layer national_roads)

Run: cd ~/Projects/swissciv && uv run python -I pipeline/fetch_transport.py
"""
import json
import warnings
import zipfile
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests

warnings.filterwarnings("ignore", message="Measured")
ROOT = Path.cwd()
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)
TODAY = date.today().isoformat()
TOL = 50  # simplification tolerance (m)

URL_STOPS = "https://data.geo.admin.ch/ch.bav.haltestellen-oev/haltestellen-oev/haltestellen-oev_2056_de.csv.zip"
URL_FREQ = "https://data.sbb.ch/api/explore/v2.1/catalog/datasets/passagierfrequenz/exports/csv?delimiter=%3B"
URL_RAIL = "https://data.geo.admin.ch/ch.bav.schienennetz/schienennetz/schienennetz_2056_de.gpkg"
URL_ROADS = ("https://data.geo.admin.ch/ch.astra.nationalstrassenachsen/nationalstrassenachsen/"
             "nationalstrassenachsen_2056.gdb.zip")


def fetch(url: str, folder: Path, name: str | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (name or url.rsplit("/", 1)[1])
    if not dest.exists():
        print(f"downloading {url}")
        r = requests.get(url, timeout=600)
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


def write_meta(name: str, **meta) -> None:
    meta.setdefault("retrieved", TODAY)
    meta.setdefault("license", "OGD / open use, must cite source")
    (OUT / f"{name}.meta.json").write_text(json.dumps({"id": name, **meta}, ensure_ascii=False, indent=2))


MODE = {"A": "bus", "B": "train", "C": "tram", "D": "metro", "E": "rack_railway", "F": "funicular",
        "G": "cable_car", "H": "chairlift", "I": "boat", "J": "elevator"}


def stations():
    z = fetch(URL_STOPS, RAW / "stations")
    x = z.parent / "x"
    if not x.exists():
        with zipfile.ZipFile(z) as zz:
            zz.extractall(x)
    b = pd.read_csv(x / "Betriebspunkt.csv", dtype={"Verkehrsmittel_Code": "string"})
    f = pd.read_csv(fetch(URL_FREQ, RAW / "stations", "passagierfrequenz.csv"), sep=";")
    f = f.sort_values("jahr_annee_anno").drop_duplicates("uic", keep="last")
    f["uic"] = f.uic.astype(int)
    codes = b.Verkehrsmittel_Code.fillna("")
    out = pd.DataFrame({
        "uic": b.Nummer, "name": b.Name, "abbreviation": b.Abkuerzung, "E": b.E, "N": b.N, "elevation_m": b.H,
        "modes": codes.map(lambda c: "|".join(MODE.get(ch, ch) for ch in c)),
        "is_rail": codes.str.contains("B"), "operator": b.Transportunternehmen_Abkuerzung,
        "stop_type": b.Betriebspunkttyp_Bezeichnung, "bfs_nr": b.Gemeinde_Nummer, "municipality": b.Gemeinde_Name,
    })
    out = out.merge(f[["uic", "jahr_annee_anno", "dtv_tjm_tgm", "dwv_tmjo_tfm", "dnwv_tmjno_tmgnl", "isb_gi"]]
                    .rename(columns={"jahr_annee_anno": "freq_year", "dtv_tjm_tgm": "pax_daily_avg",
                                     "dwv_tmjo_tfm": "pax_weekday_avg", "dnwv_tmjno_tmgnl": "pax_nonworkday_avg",
                                     "isb_gi": "infrastructure_mgr"}), on="uic", how="left")
    unmatched = set(f.uic) - set(out.uic)
    out.to_csv(OUT / "stations.csv", index=False)
    write_meta("stations", title="Public transport stops (BAV/DiDok) with SBB passenger frequencies",
               publisher="Federal Office of Transport (BAV/FOT); SBB AG (passenger frequencies)", url=URL_STOPS,
               other_urls=[URL_FREQ, "https://data.sbb.ch/explore/dataset/passagierfrequenz/"],
               year=int(f.freq_year.max()) if "freq_year" in f else int(f.jahr_annee_anno.max()),
               data_state="BAV service points release 2026-11-29; municipality numbers as in that release",
               unit_of_analysis="point",
               columns={"uic": "service point number (UIC/DiDok)", "name": "stop name", "E": "LV95 easting (m)",
                        "N": "LV95 northing (m)", "elevation_m": "elevation (m)",
                        "modes": "means of transport served (bus, train, tram, metro, rack_railway, funicular, cable_car, chairlift, boat, elevator)",
                        "is_rail": "served by train (Zug)", "operator": "responsible transport company",
                        "bfs_nr": "BFS municipality number (from BAV)", "municipality": "municipality name",
                        "freq_year": "year of SBB passenger count (latest available per station)",
                        "pax_daily_avg": "average daily boarding+alighting passengers (DTV), all days",
                        "pax_weekday_avg": "average Mon-Fri (DWV)", "pax_nonworkday_avg": "average Sat/Sun/holidays (DNWV)",
                        "infrastructure_mgr": "infrastructure manager in SBB dataset"},
               notes="SBB frequency covers ~1150 stations on SBB-reported networks (mostly SBB, some BLS/SOB/others). "
                     "Bus/tram stops have no frequency.")
    print(f"stations: {len(out)} stops, {out.is_rail.sum()} rail, {out.pax_daily_avg.notna().sum()} with frequency "
          f"({len(unmatched)} SBB stations unmatched)")


def rail():
    p = fetch(URL_RAIL, RAW / "rail")
    seg = gpd.read_file(p, layer="Netzsegment")
    km = gpd.read_file(p, layer="KmLinie", ignore_geometry=True)[["interlis_oid", "Betriebspunkt_Nummer", "Betriebspunkt_Name"]]
    km = km.rename(columns={"interlis_oid": "rKmLinie", "Betriebspunkt_Nummer": "line_nr", "Betriebspunkt_Name": "line_name"})
    seg = seg.merge(km, on="rKmLinie", how="left")
    g = gpd.GeoDataFrame({
        "operator": seg.Infrastrukturbetr_TUAbkuerzung, "line_nr": seg.line_nr, "line_name": seg.line_name,
        "tracks": seg.AnzahlStreckengleise, "gauge": seg.Spurweite, "electrification": seg.Elektrifizierung,
        "km_start": seg.KmAnfang, "km_end": seg.KmEnde,
    }, geometry=seg.geometry.force_2d().simplify(TOL), crs=2056)
    g["length_m"] = seg.geometry.length.round(0)
    g.to_file(OUT / "rail_lines.gpkg", layer="rail_lines", driver="GPKG")
    write_meta("rail_lines", title="Swiss railway network (BAV Schienennetz), simplified 50 m",
               publisher="Federal Office of Transport (BAV/FOT)", url=URL_RAIL, year=2026,
               data_state="state 2026-10-25", unit_of_analysis="line segment",
               columns={"operator": "infrastructure manager", "line_nr": "km-line number", "line_name": "km-line name",
                        "tracks": "number of line tracks", "gauge": "track gauge (mm1435 standard, mm1000 metre)",
                        "electrification": "electrification system", "length_m": "unsimplified length (m)"},
               notes=f"Geometry: Netzsegment layer, Z dropped, Douglas-Peucker {TOL} m.")
    print(f"rail: {len(g)} segments, {g.length_m.sum()/1000:.0f} km")


def roads():
    p = fetch(URL_ROADS, RAW / "roads")
    parts = []
    for layer, kind in [("Stammachsen", "main"), ("Zubringerachsen", "feeder")]:
        r = gpd.read_file(f"/vsizip/{p}", layer=layer)
        r["axis_type"] = kind
        parts.append(r)
    r = pd.concat(parts, ignore_index=True)
    g = gpd.GeoDataFrame({
        "road_nr": r.Strassennummer, "segment": r.Segmentname, "designation": r.Bezeichnung,
        "owner": r.Eigentuemer, "position": r.Positionscode, "axis_type": r.axis_type,
    }, geometry=r.geometry.force_2d().simplify(TOL), crs=2056)
    g["length_m"] = r.geometry.length.round(0)
    g.to_file(OUT / "roads.gpkg", layer="national_roads", driver="GPKG")
    write_meta("roads", title="Swiss national roads (Nationalstrassen) axes, simplified 50 m",
               publisher="Federal Roads Office (ASTRA/FEDRO)", url=URL_ROADS, year=2026, unit_of_analysis="line segment",
               columns={"road_nr": "national road number (N1, N2 ... ; suffix P = pass road)",
                        "segment": "segment name", "designation": "route designation",
                        "position": "'=' both directions on one axis, '+'/'-' separate carriageway axes",
                        "axis_type": "main (Stammachse) or feeder (Zubringer)", "length_m": "unsimplified length (m)"},
               notes=f"Ramps and junction axes omitted. Douglas-Peucker {TOL} m, Z dropped.")
    print(f"roads: {len(g)} axes, routes {sorted(g.road_nr.dropna().unique())}")


if __name__ == "__main__":
    stations()
    rail()
    roads()
