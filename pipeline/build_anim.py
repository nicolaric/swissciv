"""SwissCiv: data for the animated map layer (web/data/anim.json).

- routes:  rail lines merged per operator + line number; trains per route scale with length and with the
           SBB passenger counts of the stations along it (BAV rail network + SBB passenger frequency)
- boats:   links between neighbouring boat stops on the same lake (BAV public-transport stops, mode 'boat')
- cables:  federally licensed cable cars, valley -> mountain station (BAV register)
- airports: airports with 2025 passengers (BFS civil aviation); flights per hour scale with passengers
- steam:   nuclear plants with natural-draught cooling towers (Gösgen, Leibstadt)
- lights:  inhabited tiles for the night view (STATPOP 2025, from web/data/hexes.json)

Run after build_web.py:  uv run python -I pipeline/build_anim.py
"""
import json
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely.geometry import LineString
from shapely.ops import linemerge

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "data/processed"
OUT = ROOT / "web/data"

TRAM_OPS = {"VBZ", "BVB", "BLT", "TPG", "SVB"}


def flat(coords, step=10):
    a = np.asarray(coords)[:, :2]
    return (np.round(a / step).astype(int) * step).ravel().tolist()


def main():
    # ---------------- trains
    rail = gpd.read_file(P / "rail_lines.gpkg")
    rail["geometry"] = rail.geometry.force_2d()
    st = pd.read_csv(P / "stations.csv")
    st = st[st.pax_daily_avg.notna()]
    stree = cKDTree(np.c_[st.E, st.N])
    routes = []
    for (op, ln), g in rail.groupby(["operator", "line_nr"]):
        merged = linemerge(list(g.geometry))
        parts = list(merged.geoms) if merged.geom_type == "MultiLineString" else [merged]
        for part in parts:
            if part.length < 800:
                continue
            simp = part.simplify(40)
            # passengers at stations within 400 m of the line
            pts = [part.interpolate(d) for d in np.arange(0, part.length, 500)]
            hits = set()
            for p in pts:
                hits.update(stree.query_ball_point((p.x, p.y), 400))
            pax = float(st.pax_daily_avg.values[list(hits)].sum()) if hits else 0.0
            kind = "tram" if op in TRAM_OPS else ("narrow" if str(g.gauge.iloc[0]).startswith(("mm1000", "mm800", "mm600")) and op != "SBB CFF FFS" else "train")
            km = part.length / 1000
            if kind == "tram":
                n = int(np.clip(round(km / 2.5), 1, 6))
            else:
                n = int(np.clip(round(km / 18 * (1 + math.log10(1 + pax / 2000))), 1, 14))
            routes.append(dict(p=flat(simp.coords), k=kind, n=n, op=op, pax=round(pax)))
    print("routes", len(routes), "vehicles", sum(r["n"] for r in routes))

    # ---------------- boats
    lakes = gpd.read_file(P / "lakes.gpkg")
    stops = pd.read_csv(P / "stations.csv")
    boats = stops[stops.modes.astype(str).str.contains("boat")].copy()
    bg = gpd.GeoDataFrame(boats, geometry=gpd.points_from_xy(boats.E, boats.N), crs=2056)
    lk = lakes[lakes.area_km2 >= 1].copy()
    lk["geometry"] = lk.geometry.buffer(350)
    j = gpd.sjoin(bg, lk[["name", "geometry"]], how="inner", predicate="within")
    links = set()
    for lake, g in j.groupby("index_right"):
        if len(g) < 2:
            continue
        poly = lakes.loc[lake].geometry.buffer(150)
        xy = np.c_[g.E.values, g.N.values]
        t = cKDTree(xy)
        k = min(3, len(g))
        d, ii = t.query(xy, k=k)
        for a in range(len(g)):
            for b in ii[a][1:]:
                if b >= len(g):
                    continue
                key = tuple(sorted((a, b)))
                line = LineString([xy[a], xy[b]])
                if line.length < 600 or line.length > 20000:
                    continue
                if line.difference(poly).length > 0.15 * line.length:  # mostly over water
                    continue
                links.add((lake, key[0], key[1]))
        boats_xy = {lake: xy}
    boat_routes = []
    for lake, a, b in links:
        g = j[j.index_right == lake]
        boat_routes.append([int(g.E.values[a]), int(g.N.values[a]), int(g.E.values[b]), int(g.N.values[b])])
    print("boat links", len(boat_routes), "boat stops", len(boats))

    # ---------------- cable cars
    cab = pd.read_csv(P / "cableways.csv").dropna(subset=["valley_E", "valley_N", "mountain_E", "mountain_N"])
    cab = cab[np.hypot(cab.mountain_E - cab.valley_E, cab.mountain_N - cab.valley_N) > 150]
    cables = [dict(p=[int(r.valley_E), int(r.valley_N), int(r.mountain_E), int(r.mountain_N)],
                   f=1 if str(r.type).startswith("Stand") else 0, n=str(r["name"])) for _, r in cab.iterrows()]
    print("cable cars", len(cables))

    # ---------------- airports
    ap = pd.read_csv(P / "airports.csv")
    airports = []
    for _, a in ap.iterrows():
        pax = a.passengers_2025 if pd.notna(a.passengers_2025) else 0
        if pax <= 0:
            continue
        # departures per hour ~ passengers / (365 days * 17 h * ~120 pax/flight * 2 directions)
        per_h = pax / (365 * 17 * 120 * 2)
        airports.append(dict(name=a["name"], E=int(a.E), N=int(a.N), pax=int(pax), per_h=round(per_h, 2),
                             curfew=[23, 6]))
    print("airports", [(a["name"], a["per_h"]) for a in airports])

    # ---------------- steam
    nuc = pd.read_csv(P / "nuclear.csv")
    steam = [dict(E=int(r.E), N=int(r.N), name=r["name"]) for _, r in nuc.iterrows()
             if any(k in str(r["name"]) for k in ("Gösgen", "Goesgen", "Leibstadt")) and pd.notna(r.E)]
    print("steam", [s["name"] for s in steam])

    out = dict(routes=routes, boats=boat_routes, cables=cables, airports=airports, steam=steam,
               notes={"trains": "Keine Züge 01:00–05:00 (Nachtpause im Fahrplan).",
                      "planes": "Zürich, Genf und Basel: keine Linienflüge 23:00–06:00.",
                      "boats": "Schiffe verkehren 07:00–21:00.", "cables": "Seilbahnen fahren 08:00–17:30."})
    s = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    (OUT / "anim.json").write_text(s)
    print(f"anim.json {len(s)/1e6:.2f} MB")


if __name__ == "__main__":
    main()
