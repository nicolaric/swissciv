"""MeteoSwiss SwissMetNet climate means 1991-2020 per station.

The official 'climate normals' STAC collection (ch.meteoschweiz.ogd-climate-normals) exists but has no items
(checked 2026-12-06), so the 1991-2020 means are computed here from MeteoSwiss' own annual values (ogd-smn,
yearly '_y' files). A value is only reported when at least 27 of the 30 years are present.
"""
import io
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import RAW, PROC, download, write_meta  # noqa: E402

BASE = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn"
raw = RAW / "climate"
st_file = download(f"{BASE}/ogd-smn_meta_stations.csv", raw / "ogd-smn_meta_stations.csv")
stations = pd.read_csv(st_file, sep=";", encoding="latin1")

PARAMS = {
    "tre200y0": "temp_mean_c",
    "rre150y0": "precip_mm",
    "sre000y0": "sunshine_h",
    "tnd30xy0": "heat_days",
    "tnd25xy0": "summer_days",
    "tnd20ny0": "tropical_nights",
    "tnd00ny0": "frost_days",
    "tnd00xy0": "ice_days",
}
MIN_YEARS = 27
rows = []
failed = []
for _, s in stations.iterrows():
    abbr = s["station_abbr"].lower()
    try:
        f = download(f"{BASE}/{abbr}/ogd-smn_{abbr}_y.csv", raw / f"ogd-smn_{abbr}_y.csv", timeout=60)
    except Exception as ex:  # noqa: BLE001
        failed.append(abbr)
        continue
    y = pd.read_csv(f, sep=";", encoding="latin1")
    y["year"] = pd.to_datetime(y["reference_timestamp"], format="%d.%m.%Y %H:%M").dt.year
    y = y[(y.year >= 1991) & (y.year <= 2020)]
    rec = {
        "station": s["station_abbr"], "name": s["station_name"], "canton": s["station_canton"],
        "E": int(s["station_coordinates_lv95_east"]), "N": int(s["station_coordinates_lv95_north"]),
        "elevation_m": s["station_height_masl"],
    }
    any_val = False
    for p, col in PARAMS.items():
        if p in y and y[p].notna().sum() >= MIN_YEARS:
            v = y[p].mean()
            if p == "sre000y0":
                v = v / 60.0  # minutes -> hours
            rec[col] = round(v, 1)
            rec[f"n_years_{col}"] = int(y[p].notna().sum()) if col == "temp_mean_c" else None
            any_val = True
        else:
            rec[col] = None
    rec.pop("n_years_temp_mean_c", None)
    rec["n_years_temp"] = int(y["tre200y0"].notna().sum()) if "tre200y0" in y else 0
    for k in [k for k in rec if k.startswith("n_years_") and k != "n_years_temp"]:
        rec.pop(k)
    if any_val:
        rows.append(rec)

out = pd.DataFrame(rows).sort_values("station")
out.to_csv(PROC / "climate_normals.csv", index=False)
write_meta(
    "climate_normals",
    id="climate_normals",
    title="Climate means 1991-2020 per SwissMetNet station (computed from MeteoSwiss annual values)",
    publisher="Federal Office of Meteorology and Climatology MeteoSwiss (open data, ogd-smn)",
    url="https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn",
    license="CC BY 4.0, source: MeteoSwiss",
    year="1991-2020",
    unit_of_analysis="point (weather station)",
    notes="Not the official MeteoSwiss 'Klimanormwerte' (that STAC collection, ch.meteoschweiz.ogd-climate-normals, "
          "was empty on retrieval). Each value is the arithmetic mean of the station's published annual values "
          f"1991-2020, reported only if >= {MIN_YEARS} of 30 years exist. Series are NOT homogenised. "
          "Snow is not included (no annual snow parameter in ogd-smn).",
    columns={"station": "MeteoSwiss station abbreviation", "E": "LV95 easting (m)", "N": "LV95 northing (m)",
             "elevation_m": "station elevation m a.s.l.", "temp_mean_c": "mean annual air temperature 2 m (degC)",
             "precip_mm": "mean annual precipitation total (mm)", "sunshine_h": "mean annual sunshine duration (h)",
             "heat_days": "mean days/yr with Tmax>=30 degC", "summer_days": "mean days/yr with Tmax>=25 degC",
             "tropical_nights": "mean nights/yr with Tmin>=20 degC", "frost_days": "mean days/yr with Tmin<0 degC",
             "ice_days": "mean days/yr with Tmax<0 degC", "n_years_temp": "years 1991-2020 with an annual temperature value"},
)
print(f"climate_normals.csv: {len(out)} stations ({len(failed)} downloads failed: {failed[:10]})")
print(out.describe().T[["count", "min", "max"]].to_string())
