"""BFS municipal mutations since 2000 (covers the requested 2015+) -> data/processed/municipality_mutations.csv

Source: BFS "Amtliches Gemeindeverzeichnis" API (https://www.agvchapp.bfs.admin.ch/).
Output: one row per municipality code that existed at any time since 2000-01-01, mapped to the
municipality code valid on the reference date (today). Unchanged municipalities map to themselves,
so any table keyed on an older bfs_nr can be joined through this file.
Also writes municipality_mutations_events.csv (raw mutation events).
"""
import datetime as dt
import io
import json
import pathlib
from collections import defaultdict

import pandas as pd
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/mutations"
OUT = ROOT / "data/processed"
API = "https://www.agvchapp.bfs.admin.ch/api/communes"
START = "01-01-2000"


def get_csv(name, url, params):
    p = RAW / name
    if not p.exists():
        r = requests.get(url, params=params, timeout=120)
        r.raise_for_status()
        p.write_bytes(r.content)
    return pd.read_csv(p, dtype=str)


def snapshot(date_ddmmyyyy):
    """municipalities valid on a date with their canton abbreviation"""
    s = get_csv(f"snapshot_{date_ddmmyyyy}.csv", f"{API}/snapshot", {"date": date_ddmmyyyy})
    by_hist = s[s["Level"].isin(["1", "2"])].set_index("HistoricalCode")  # hist ids are unique per level only
    def canton(h):
        h = s.loc[(s["HistoricalCode"] == h) & (s["Level"] == "3"), "Parent"].iloc[0]
        while by_hist.loc[h, "Level"] != "1":
            h = by_hist.loc[h, "Parent"]
        return by_hist.loc[h, "ShortName"]
    c = s[s["Level"] == "3"].copy()
    c["canton"] = [canton(h) for h in c["HistoricalCode"]]
    return c


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    ref = today.strftime("%d-%m-%Y")
    mut = get_csv(f"mutations_{START}_{ref}.csv", f"{API}/mutations", {"startPeriod": START, "endPeriod": ref})
    old = snapshot(START)
    new = snapshot(ref)
    mut.to_csv(OUT / "municipality_mutations_events.csv", index=False)

    # chain historical codes
    edges = defaultdict(set)
    hist2code, hist2name = {}, {}
    for _, r in mut.iterrows():
        hist2code[r.InitialHistoricalCode] = int(r.InitialCode)
        hist2code[r.TerminalHistoricalCode] = int(r.TerminalCode)
        hist2name[r.InitialHistoricalCode] = r.InitialName
        hist2name[r.TerminalHistoricalCode] = r.TerminalName
        if r.InitialHistoricalCode != r.TerminalHistoricalCode and pd.notna(r.TerminalHistoricalCode):
            edges[r.InitialHistoricalCode].add(r.TerminalHistoricalCode)
    for _, r in old.iterrows():
        hist2code[r.HistoricalCode] = int(r.BfsCode)
        hist2name[r.HistoricalCode] = r.Name
    current = set(new["HistoricalCode"])
    cur = new.set_index("HistoricalCode")

    def finals(h, seen=()):
        if h in current:
            return {h}
        res = set()
        for n in edges.get(h, ()):
            if n not in seen:
                res |= finals(n, seen + (h,))
        return res

    # Only commune-level codes (level 3): those in old snapshot or appearing as communes in mutations
    hists = set(old["HistoricalCode"]) | set(mut["InitialHistoricalCode"]) | set(mut["TerminalHistoricalCode"].dropna())
    rows = []
    for h in sorted(hists, key=lambda x: (hist2code.get(x, 0), int(x))):
        f = finals(h)
        if not f:
            continue
        code = hist2code[h]
        same = [x for x in f if int(cur.loc[x, "BfsCode"]) == code]
        tgt = same[0] if same else sorted(f, key=int)[0]
        rows.append({
            "old_bfs_nr": code, "old_name": hist2name[h], "old_hist_id": int(h),
            "bfs_nr": int(cur.loc[tgt, "BfsCode"]), "name": cur.loc[tgt, "Name"], "canton": cur.loc[tgt, "canton"],
            "changed": int(code != int(cur.loc[tgt, "BfsCode"])),
            "n_targets": len(f),
            "all_targets": ";".join(sorted({cur.loc[x, "BfsCode"] for x in f}, key=int)),
        })
    out = pd.DataFrame(rows)
    # one row per (old_bfs_nr -> bfs_nr) pair, keep names of the latest version
    # one row per old_bfs_nr; if a number had several versions, keep the unambiguous one
    out = out.sort_values(["old_bfs_nr", "n_targets", "old_hist_id"], ascending=[True, True, False])
    out = out.drop_duplicates("old_bfs_nr", keep="first").sort_values("old_bfs_nr")
    out.to_csv(OUT / "municipality_mutations.csv", index=False)

    meta = {
        "id": "municipality_mutations",
        "title": f"Crosswalk of municipality numbers 2000-01-01 -> {today.isoformat()} (BFS official commune register)",
        "publisher": "Federal Statistical Office (BFS/OFS), Amtliches Gemeindeverzeichnis der Schweiz",
        "url": f"{API}/mutations?startPeriod={START}&endPeriod={ref}",
        "license": "OGD / open use, must cite source (BFS)",
        "year": today.year,
        "municipality_state": today.isoformat(),
        "retrieved": today.isoformat(),
        "unit_of_analysis": "municipality",
        "rows": int(len(out)),
        "n_current_municipalities": int(len(new)),
        "notes": ("One row per municipality number valid at any time since 2000-01-01 (unique old_bfs_nr), mapped to the number valid on the "
                  "reference date. Mergers: several old_bfs_nr -> one bfs_nr. If a commune was split or lost "
                  "territory, n_targets>1; bfs_nr then prefers the successor with the same number. Rows with "
                  "changed=0 are unchanged numbers. Raw mutation events are in municipality_mutations_events.csv."),
        "columns": {
            "old_bfs_nr": "BFS municipality number valid at some time since 2000-01-01",
            "old_name": "name under that number", "old_hist_id": "BFS historicised municipality id",
            "bfs_nr": "successor municipality number on the reference date",
            "name": "successor name", "canton": "canton abbreviation",
            "changed": "1 if the number changed", "n_targets": "number of successor municipalities",
            "all_targets": "all successor numbers (;-separated)",
        },
    }
    (OUT / "municipality_mutations.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    ev = dict(meta, id="municipality_mutations_events", title="BFS municipal mutation events since 2000",
              rows=int(len(mut)), unit_of_analysis="mutation event",
              columns={c: "as delivered by the BFS API" for c in mut.columns})
    (OUT / "municipality_mutations_events.meta.json").write_text(json.dumps(ev, indent=2, ensure_ascii=False))
    print(f"mutations: {len(mut)} events; crosswalk {len(out)} rows, {out['changed'].sum()} changed; "
          f"{len(new)} municipalities on {today}")


if __name__ == "__main__":
    main()
