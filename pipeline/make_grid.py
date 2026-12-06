"""Create the SwissCiv hex grid.

Pointy-top hexes in LV95 with circumradius R metres. A hex belongs to the map when its centre lies in
Switzerland (cantons incl. lakes). Each hex gets the canton, district and municipality at its centre.

Output: data/processed/grid.parquet  (hex_id, q, r, E, N, canton, district_nr, bfs_nr)
"""
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "data/processed"
R = 1500.0  # circumradius (m): flat-to-flat 2.6 km, area 5.85 km2
E0, N0 = 2480000.0, 1070000.0


def axial_to_xy(q, r):
    x = E0 + R * math.sqrt(3) * (q + r / 2)
    y = N0 + R * 1.5 * r
    return x, y


def xy_to_axial(x, y):
    """Fractional axial coordinates rounded to the containing hex (vectorised)."""
    x = (np.asarray(x, float) - E0) / R
    y = (np.asarray(y, float) - N0) / R
    q = (math.sqrt(3) / 3 * x - 1 / 3 * y)
    r = (2 / 3 * y)
    # cube rounding
    cx, cz = q, r
    cy = -cx - cz
    rx, ry, rz = np.round(cx), np.round(cy), np.round(cz)
    dx, dy, dz = np.abs(rx - cx), np.abs(ry - cy), np.abs(rz - cz)
    m1 = (dx > dy) & (dx > dz)
    m2 = ~m1 & (dy > dz)
    rx = np.where(m1, -ry - rz, rx)
    rz = np.where(~m1 & ~m2, -rx - ry, rz)
    return rx.astype(int), rz.astype(int)


def main():
    cantons = gpd.read_file(P / "cantons.gpkg")
    munis = gpd.read_file(P / "municipalities.gpkg")
    districts = gpd.read_file(P / "districts.gpkg")
    minx, miny, maxx, maxy = cantons.total_bounds
    rows = []
    rmax = int((maxy - N0) / (1.5 * R)) + 2
    for r in range(-1, rmax):
        for q in range(-r // 2 - 2, int((maxx - E0) / (R * math.sqrt(3))) + 2 - r // 2 + 2):
            x, y = axial_to_xy(q, r)
            if minx - R <= x <= maxx + R and miny - R <= y <= maxy + R:
                rows.append((q, r, x, y))
    g = pd.DataFrame(rows, columns=["q", "r", "E", "N"])
    pts = gpd.GeoDataFrame(g, geometry=gpd.points_from_xy(g.E, g.N), crs=2056)
    j = gpd.sjoin(pts, cantons[["canton", "geometry"]], how="inner", predicate="within").drop(columns="index_right")
    j = gpd.sjoin(j, districts[["district_nr", "geometry"]], how="left", predicate="within").drop(columns="index_right")
    j = gpd.sjoin(j, munis[["bfs_nr", "geometry"]], how="left", predicate="within").drop(columns="index_right")
    j = j.drop_duplicates(["q", "r"])
    # lake-only hexes have no municipality: take the nearest one for ownership
    miss = j.bfs_nr.isna()
    if miss.any():
        near = gpd.sjoin_nearest(j[miss][["q", "r", "geometry"]], munis[["bfs_nr", "district_nr", "geometry"]], how="left")
        near = near.drop_duplicates(["q", "r"]).set_index(["q", "r"])
        idx = pd.MultiIndex.from_frame(j.loc[miss, ["q", "r"]])
        j.loc[miss, "bfs_nr"] = near.loc[idx, "bfs_nr"].values
        j.loc[miss & j.district_nr.isna(), "district_nr"] = near.loc[pd.MultiIndex.from_frame(j.loc[miss & j.district_nr.isna(), ["q", "r"]]), "district_nr"].values
    j["lake_owner"] = miss
    j = j.sort_values(["r", "q"]).reset_index(drop=True)
    j["hex_id"] = np.arange(len(j))
    out = pd.DataFrame(j.drop(columns="geometry"))
    out["bfs_nr"] = out.bfs_nr.astype(int)
    out["district_nr"] = out.district_nr.astype("Int64")
    out.to_parquet(P / "grid.parquet", index=False)
    print("hexes", len(out), "municipalities covered", out.bfs_nr.nunique(), "of", len(munis))


if __name__ == "__main__":
    main()
