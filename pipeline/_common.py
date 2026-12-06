"""Small helpers shared by the hazards/climate/politics fetch scripts."""
import json
import datetime as dt
from pathlib import Path

import requests
from pyproj import Transformer

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
PROC.mkdir(parents=True, exist_ok=True)
TODAY = dt.date.today().isoformat()
UA = {"User-Agent": "swissciv-data-pipeline/0.1"}

_wgs2lv95 = Transformer.from_crs("EPSG:4326", "EPSG:2056", always_xy=True)


def to_lv95(lon, lat):
    e, n = _wgs2lv95.transform(lon, lat)
    return e, n


def download(url, dest, timeout=300, **kw):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    r = requests.get(url, headers=UA, timeout=timeout, **kw)
    r.raise_for_status()
    dest.write_bytes(r.content)
    return dest


def write_meta(stem, **meta):
    meta.setdefault("retrieved", TODAY)
    meta.setdefault("license", "OGD / open use, must cite source")
    (PROC / f"{stem}.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")


def log_status(line):
    p = ROOT / "docs" / "sources_status.md"
    if not p.exists():
        p.write_text("# Data source status\n\n")
    with p.open("a") as f:
        f.write(f"- {TODAY} {line}\n")
