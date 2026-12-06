"""SED (ETH Zurich) earthquake catalogue via FDSN event service.

Instrumental events since 1975 with M>=2.0, plus historical ECOS-09 events (before 1975) with M>=4.0,
in a box around Switzerland (lat 45.4-48.2, lon 5.6-11.0).
"""
import io
import sys

import pandas as pd

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from _common import RAW, PROC, download, to_lv95, write_meta  # noqa: E402

BASE = "http://arclink.ethz.ch/fdsnws/event/1/query"
BOX = "minlatitude=45.4&maxlatitude=48.2&minlongitude=5.6&maxlongitude=11.0"
raw = RAW / "earthquakes"
parts = []
chunks = [("1000-01-01", "1975-01-01", 4.0)] + [
    (f"{y}-01-01", f"{y + 5}-01-01", 2.0) for y in range(1975, 2030, 5)
]
for start, end, mmin in chunks:
    url = f"{BASE}?starttime={start}&endtime={end}&minmagnitude={mmin}&{BOX}&format=text"
    f = download(url, raw / f"sed_{start[:4]}_{end[:4]}_m{mmin}.txt")
    txt = f.read_text()
    if txt.strip():
        parts.append(pd.read_csv(io.StringIO(txt), sep="|"))

df = pd.concat(parts, ignore_index=True)
df.columns = [c.lstrip("#") for c in df.columns]
df = df.drop_duplicates("EventID")
e, n = to_lv95(df["Longitude"].values, df["Latitude"].values)
out = pd.DataFrame({
    "time": df["Time"].str[:19],
    "E": e.round(0).astype(int), "N": n.round(0).astype(int),
    "lat": df["Latitude"].round(5), "lon": df["Longitude"].round(5),
    "depth_km": df["Depth/km"].round(1),
    "magnitude": df["Magnitude"].round(2), "mag_type": df["MagType"],
    "place": df["EventLocationName"], "event_type": df["EventType"],
    "catalog": df["Catalog"].astype("string").fillna("SED"),
    "event_id": df["EventID"],
}).sort_values("time")
out.to_csv(PROC / "earthquakes.csv", index=False)
write_meta(
    "earthquakes",
    id="earthquakes",
    title="Earthquakes in and around Switzerland: SED catalogue (M>=2.0 since 1975) + ECOS-09 historical (M>=4.0)",
    publisher="Swiss Seismological Service (SED) at ETH Zurich",
    url=BASE + "?" + BOX + "&format=text",
    license="SED open data, cite 'Swiss Seismological Service (SED) at ETH Zurich'",
    year=int(out["time"].str[:4].max()),
    unit_of_analysis="point",
    notes="Box lat 45.4-48.2, lon 5.6-11.0 (includes border regions of FR/DE/IT/AT). Pre-1975 rows come from the "
          "ECOS-09 macroseismic catalogue (Mw, often no depth). Includes induced events (event_type).",
    columns={"time": "origin time UTC", "E": "LV95 easting (m)", "N": "LV95 northing (m)",
             "depth_km": "hypocentre depth km (may be empty)", "magnitude": "magnitude (see mag_type: ML/MLhc/Mw)",
             "place": "SED location name", "catalog": "source catalogue (SED_ECOS-09 for historical)"},
)
print(f"earthquakes.csv: {len(out)} events, {out.time.min()} .. {out.time.max()}")
print(out.nlargest(8, "magnitude")[["time", "magnitude", "place"]].to_string(index=False))
