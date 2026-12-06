"""SLF/WSL: avalanche accidents in Switzerland since 1970/71 (EnviDat, version 2)."""
import io
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import RAW, PROC, download, to_lv95, write_meta  # noqa: E402

URL = ("https://www.envidat.ch/dataset/aa035efb-630a-4b7f-a406-f7a579a74de9/resource/"
       "944beac1-11d1-4c84-9bd9-683d12a3c581/download/version2_avalanche_accidents_all_switzerland_since_1970.csv")
f = download(URL, RAW / "avalanches" / "version2_avalanche_accidents_all_switzerland_since_1970.csv",
             allow_redirects=True)
lines = f.read_text(encoding="utf-8").splitlines()
update = next((l for l in lines[:5] if l.startswith("Update")), "")
start = next(i for i, l in enumerate(lines) if "avalanche.id" in l)
clean = []
for l in lines[start:]:
    l = l.strip()
    if len(l) > 1 and l.startswith('"') and l.endswith('"'):  # some rows are wrapped in an extra quote layer
        l = l[1:-1].replace('""', '"')
    clean.append(l)
df = pd.read_csv(io.StringIO("\n".join(clean)))
df = df.dropna(subset=["start.zone.coordinates.latitude", "start.zone.coordinates.longitude"])
e, n = to_lv95(df["start.zone.coordinates.longitude"].values, df["start.zone.coordinates.latitude"].values)
out = pd.DataFrame({
    "date": df["date"], "hydro_year": df["hydrological.year"],
    "E": e.round(0).astype(int), "N": n.round(0).astype(int),
    "canton": df["canton"], "municipality": df["municipality"],
    "elevation_m": df["start.zone.elevation"], "aspect": df["start.zone.slope.aspect"],
    "danger_level": df["forecasted.dangerlevel.rating1"],
    "dead": df["number.dead"], "caught": df["number.caught"], "fully_buried": df["number.fully.buried"],
    "activity": df["activity"], "coord_quality": df["coordinates.quality"],
}).sort_values("date")
out.to_csv(PROC / "avalanche_accidents.csv", index=False)
write_meta(
    "avalanche_accidents",
    id="avalanche_accidents",
    title="Avalanche accidents in Switzerland since 1970/71 (accidents with people caught or damage)",
    publisher="WSL Institute for Snow and Avalanche Research SLF (EnviDat)",
    url="https://www.envidat.ch/dataset/avalanche-accidents-in-switzerland-since-1970-71",
    license="CC BY 4.0, cite SLF / EnviDat dataset",
    year=int(str(out["date"].max())[:4]),
    unit_of_analysis="point (avalanche start zone)",
    notes=f"Source file {update}. Coordinates are start-zone points; SLF deliberately degrades location precision "
          "(coord_quality). activity: tour (backcountry), offpiste, transportation.corridor, building, other/unknown.",
    columns={"date": "accident date", "E": "LV95 easting (m) of start zone", "N": "LV95 northing (m)",
             "canton": "canton", "dead": "number of people killed", "caught": "number of people caught",
             "fully_buried": "number fully buried", "activity": "activity of the victims",
             "danger_level": "forecast avalanche danger level (1-5)"},
)
print(f"avalanche_accidents.csv: {len(out)} accidents, {out.date.min()} .. {out.date.max()}, dead total {out.dead.sum()}")
print(out.activity.value_counts().to_string())
