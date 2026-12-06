"""Transalpine freight crossings (BAV) and a curated table of major alpine passes and tunnels.

Outputs (data/processed/):
  alpine_crossings.csv   heavy goods vehicles per road crossing and rail net-net tonnes per rail axis, 2024+2025
                         (BAV "Alpenquerender Güterverkehr durch die Schweiz - Kennzahlen 2025", Tabelle 1)
  tunnels_passes.csv     major road passes (swisstopo swissNAMES3D points via geo.admin SearchServer, elevation
                         from the geo.admin height service) and major tunnels (BAV NEAT brochure for the base
                         tunnels; Wikidata for coordinates/length/opening of the others -- gap fill), source per row

Needs `pdftotext`. Run: cd ~/Projects/swissciv && uv run python -I pipeline/fetch_alpine.py
"""
import json
import re
import subprocess
from datetime import date
from pathlib import Path

import pandas as pd
import requests
from pyproj import Transformer

ROOT = Path.cwd()
RAW = ROOT / "data" / "raw" / "alpine"
OUT = ROOT / "data" / "processed"
TODAY = date.today().isoformat()
URL_BAV = "https://www.bav.admin.ch/dam/de/sd-web/UUtF2-g4E5q3/2-semesterbericht-2025-aqgv.pdf"
URL_NEAT = ("https://www.bav.admin.ch/dam/bav/de/dokumente/themen/neat/die_neue_eisenbahn-alpentransversaleneat.pdf"
            ".download.pdf/die_neue_eisenbahn-alpentransversaleneat.pdf")
SEARCH = "https://api3.geo.admin.ch/rest/services/api/SearchServer"
HEIGHT = "https://api3.geo.admin.ch/rest/services/height"
WDQS = "https://query.wikidata.org/sparql"
UA = {"User-Agent": "swissciv-data-pipeline/0.1"}
TR = Transformer.from_crs(4326, 2056, always_xy=True)


def num(s):
    return int(s.replace("'", "").replace("’", ""))


def parse_bav(pdf: Path):
    txt = subprocess.run(["pdftotext", "-layout", "-f", "3", "-l", "3", str(pdf), "-"],
                         capture_output=True, text=True, check=True).stdout
    rows = {}
    pat = r"^(%s)\s+([\d']+)\s+[-+][\d.]+%%\s+([\d']+)\s+[-+][\d.]+%%\s+([\d']+)\s+([\d']+)"
    for label in ["Gotthard", "San Bernardino", "Simplon", "Gr. St. Bernhard", "Schiene Gotthard Total",
                  "Schiene Simplon Total", "WLV Gotthard", "WLV Simplon", "UKV Gotthard", "UKV Simplon",
                  "Rola Gotthard", "Rola Simplon"]:
        m = re.search(pat % re.escape(label), txt, re.M)
        if m:
            rows[label] = dict(y2024=num(m.group(4)) * 1000, y2025=num(m.group(5)) * 1000)
    return rows


def wikidata(qids):
    q = "SELECT ?i ?c ?len ?open WHERE { VALUES ?i { %s } OPTIONAL{?i wdt:P625 ?c} OPTIONAL{?i wdt:P2043 ?len} " \
        "OPTIONAL{?i wdt:P1619 ?open} }" % " ".join(f"wd:{q}" for q in qids)
    r = requests.get(WDQS, params={"query": q, "format": "json"}, headers=UA, timeout=60).json()
    out = {}
    for b in r["results"]["bindings"]:
        qid = b["i"]["value"].rsplit("/", 1)[1]
        if qid in out:
            continue
        lon, lat = map(float, re.findall(r"[-\d.]+", b["c"]["value"]))
        ln = float(b["len"]["value"]) if "len" in b else None
        if ln is not None and ln < 100:  # some items store km
            ln *= 1000
        e, n = TR.transform(lon, lat)
        out[qid] = dict(E=round(e), N=round(n), length_m=round(ln) if ln else None,
                        opened=int(b["open"]["value"][:4]) if "open" in b else None)
    return out


def gazetteer(label):
    r = requests.get(SEARCH, params=dict(searchText=label, type="locations", sr=2056, limit=5), timeout=30).json()
    for res in r["results"]:
        a = res["attrs"]
        if a.get("objectclass") == "TLM_NAME_PKT" and ("Strassenpass" in a["label"] or "Pass" in a["label"]):
            return round(a["y"]), round(a["x"])
    a = r["results"][0]["attrs"]
    return round(a["y"]), round(a["x"])


def height(e, n):
    try:
        return round(float(requests.get(HEIGHT, params=dict(easting=e, northing=n, sr=2056), timeout=30).json()["height"]))
    except Exception:
        return None


PASSES = ["Passo del San Gottardo", "Passo del San Bernardino", "Simplonpass", "Col du Grand Saint-Bernard",
          "Furkapass", "Grimselpass", "Sustenpass", "Oberalppass", "Lukmanierpass", "Nufenenpass", "Julierpass",
          "Malojapass", "Berninapass", "Albulapass", "Flüelapass"]
# name, kind, wikidata qid, mode
TUNNELS = [
    ("Gotthard Base Tunnel", "rail base tunnel", "Q193002"), ("Lötschberg Base Tunnel", "rail base tunnel", "Q660310"),
    ("Ceneri Base Tunnel", "rail base tunnel", "Q666767"), ("Gotthard Rail Tunnel (summit)", "rail tunnel", "Q688618"),
    ("Simplon Tunnel", "rail tunnel", "Q599515"), ("Lötschberg Tunnel (summit)", "rail tunnel", "Q672167"),
    ("Furka Base Tunnel", "rail tunnel", "Q665158"), ("Vereina Tunnel", "rail tunnel", "Q668000"),
    ("Albula Tunnel", "rail tunnel", "Q691069"), ("Gotthard Road Tunnel", "road tunnel", "Q684927"),
    ("San Bernardino Tunnel", "road tunnel", "Q2559131"), ("Great St Bernard Tunnel", "road tunnel", "Q644421"),
]
# Values stated in the BAV NEAT brochure (length km, commissioning year) take precedence over Wikidata.
NEAT = {"Gotthard Base Tunnel": (57000, 2016), "Lötschberg Base Tunnel": (34600, 2007), "Ceneri Base Tunnel": (15400, 2020)}


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    pdf = RAW / "sb2_2025.pdf"
    if not pdf.exists():
        pdf.write_bytes(requests.get(URL_BAV, timeout=120).content)
    b = parse_bav(pdf)
    wd = wikidata([t[2] for t in TUNNELS] + ["Q684927"])

    # --- crossings
    pass_pts = {p: gazetteer(p) for p in ["Simplonpass"]}
    cross = [
        # name, mode, bav row prefix, location (E,N), location source
        ("Gotthard (road)", "road", "Gotthard", wd["Q684927"], "Gotthard road tunnel, Wikidata Q684927"),
        ("San Bernardino (road)", "road", "San Bernardino", wd["Q2559131"], "San Bernardino tunnel, Wikidata Q2559131"),
        ("Simplon (road)", "road", "Simplon", dict(zip("EN", pass_pts["Simplonpass"])), "Simplonpass, swissNAMES3D"),
        ("Great St Bernard (road)", "road", "Gr. St. Bernhard", wd["Q644421"], "Great St Bernard tunnel, Wikidata Q644421"),
        ("Gotthard axis (rail)", "rail", "Gotthard", wd["Q193002"], "Gotthard Base Tunnel, Wikidata Q193002"),
        ("Lötschberg-Simplon axis (rail)", "rail", "Simplon", wd["Q660310"], "Lötschberg Base Tunnel, Wikidata Q660310"),
    ]
    rows = []
    for name, mode, key, loc, locsrc in cross:
        r = dict(crossing=name, mode=mode, E=loc["E"], N=loc["N"], location=locsrc)
        if mode == "road":
            for y in (2024, 2025):
                r[f"heavy_goods_vehicles_{y}"] = b.get(key, {}).get(f"y{y}")
        else:
            for y in (2024, 2025):
                r[f"rail_net_tonnes_{y}"] = b.get(f"Schiene {key} Total", {}).get(f"y{y}")
                for sub, lab in [("WLV", "wagonload"), ("UKV", "combined"), ("Rola", "rolling_highway")]:
                    r[f"rail_{lab}_tonnes_{y}"] = b.get(f"{sub} {key}", {}).get(f"y{y}")
        r["source"] = URL_BAV
        rows.append(r)
    cdf = pd.DataFrame(rows)
    for c in cdf.columns:
        if c.endswith(("_2024", "_2025")):
            cdf[c] = cdf[c].astype("Int64")
    cdf.to_csv(OUT / "alpine_crossings.csv", index=False)
    meta = dict(id="alpine_crossings", title="Transalpine freight traffic through Switzerland per crossing, 2024 and 2025",
                publisher="Federal Office of Transport (BAV/FOT), Datenkompetenzzentrum Güterverkehr (Alpinfo / MFM)",
                url=URL_BAV, license="Federal publication, cite source", year=2025, retrieved=TODAY,
                unit_of_analysis="point (crossing)",
                columns={"heavy_goods_vehicles_<y>": "transalpine trips of heavy goods vehicles > 3.5 t (both directions); table gives 1000s, multiplied out",
                         "rail_net_tonnes_<y>": "rail freight, net-net tonnes (thousands in table, multiplied out)",
                         "rail_wagonload_tonnes_<y>": "WLV (conventional wagonload)", "rail_combined_tonnes_<y>": "UKV (unaccompanied combined transport)",
                         "rail_rolling_highway_tonnes_<y>": "Rola (accompanied rolling highway)",
                         "E": "LV95 easting (m) of representative tunnel/pass point", "N": "LV95 northing (m)"},
                notes="BAV figures for 2025 are provisional. Road tonnes per crossing are not published in this report "
                      "(road total CH 2025: 10.854 Mio net-net t); road rows have truck counts only. "
                      "Coordinates are representative points (Wikidata gap fill / swissNAMES3D).")
    (OUT / "alpine_crossings.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))

    # --- passes and tunnels
    tp = []
    for p in PASSES:
        e, n = gazetteer(p)
        tp.append(dict(name=p, kind="road pass", E=e, N=n, elevation_m=height(e, n), length_m=None, opened=None,
                       source=f"{SEARCH}?searchText={p.replace(' ', '%20')}&type=locations (swissNAMES3D); elevation {HEIGHT} (swissALTI3D)"))
    for name, kind, qid in TUNNELS:
        w = wd.get(qid, {})
        length, opened, src = w.get("length_m"), w.get("opened"), f"https://www.wikidata.org/wiki/{qid}"
        if name in NEAT:
            length, opened = NEAT[name]
            src = f"{URL_NEAT} (length, opening) ; {src} (coordinates)"
        e, n = w.get("E"), w.get("N")
        tp.append(dict(name=name, kind=kind, E=e, N=n, elevation_m=height(e, n) if e else None,
                       length_m=length, opened=opened, source=src))
    tdf = pd.DataFrame(tp)
    for c in ["elevation_m", "length_m", "opened"]:
        tdf[c] = tdf[c].astype("Int64")
    tdf.to_csv(OUT / "tunnels_passes.csv", index=False)
    meta = dict(id="tunnels_passes", title="Major alpine road passes and tunnels (curated)",
                publisher="swisstopo (swissNAMES3D, swissALTI3D via geo.admin.ch); BAV (NEAT); Wikidata (gap fill)",
                url=SEARCH, other_urls=[URL_NEAT, HEIGHT, WDQS], license="per-row source; swisstopo OGD, Wikidata CC0",
                year=2026, retrieved=TODAY, unit_of_analysis="point",
                columns={"kind": "road pass / rail base tunnel / rail tunnel / road tunnel",
                         "E": "LV95 easting (m): pass name point, or Wikidata point for tunnels (often mid-tunnel or a portal)",
                         "N": "LV95 northing (m)",
                         "elevation_m": "terrain height at the point (geo.admin height service); for tunnels this is the surface above, NOT the tunnel level",
                         "length_m": "tunnel length (m)", "opened": "opening year", "source": "source per row"},
                notes="Pass elevations are DEM heights at the swissNAMES3D point (may differ slightly from the signed summit height). "
                      "Tunnel length/opening for NEAT base tunnels from the BAV brochure; other tunnels from Wikidata.")
    (OUT / "tunnels_passes.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"alpine_crossings: {len(cdf)} rows; tunnels_passes: {len(tdf)} rows")
    print(cdf.drop(columns=["source", "location"]).to_string())
    print(tdf.drop(columns=["source"]).to_string())


if __name__ == "__main__":
    main()
