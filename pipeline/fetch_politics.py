"""Federal elections (National Council 2023) and selected federal popular votes per municipality.

Source: Federal Statistical Office (BFS) open data published through the voteinfo OGD static server
(https://ogd-static.voteinfo-app.ch/v1/ogd/). Municipality numbers are as of the vote/election date;
a `bfs_nr_current` column maps them to the current state using data/processed/bfs_lookup.csv when present.
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import RAW, PROC, download, write_meta  # noqa: E402

OGD = "https://ogd-static.voteinfo-app.ch/v1/ogd"
raw = RAW / "politics"

lookup = None
lk = PROC / "bfs_lookup.csv"
if lk.exists():
    lookup = pd.read_csv(lk).drop_duplicates("bfs_nr").set_index("bfs_nr")["bfs_nr_current"]


def add_current(df):
    if lookup is not None:
        df["bfs_nr_current"] = df["bfs_nr"].map(lookup).astype("Int64")
    return df


# ---------------------------------------------------------------- National Council 2023
pf = download(f"{OGD}/sd-t-17.02-NRW2023-parteien-appendix.csv", raw / "sd-t-17.02-NRW2023-parteien-appendix.csv")
tf = download(f"{OGD}/sd-t-17.02-NRW2023-wahlbeteiligung-appendix.csv",
              raw / "sd-t-17.02-NRW2023-wahlbeteiligung-appendix.csv")
p = pd.read_csv(pf, sep=";", encoding="utf-8-sig")
p = p[p.ebene_resultat == "Gemeinde"]
PARTY_COLS = {"SVP": "SVP", "SP": "SP", "FDP": "FDP", "Mitte": "Mitte", "GRÜNE": "GPS", "GLP": "GLP",
              "EVP": "EVP", "EDU": "EDU", "Lega": "Lega", "MCR": "MCR"}
p["col"] = p.partei_bezeichnung_de.map(PARTY_COLS).fillna("other")
wide = p.pivot_table(index=["gemeinde_nummer", "gemeinde_bezeichnung", "kanton_nummer"], columns="col",
                     values="partei_staerke", aggfunc="sum").reset_index()
named = [c for c in PARTY_COLS.values()]
wide[named] = wide[named].fillna(0.0)
wide["other"] = (100 - wide[named].sum(axis=1)).clip(lower=0)
t = pd.read_csv(tf, sep=";", encoding="utf-8-sig")
t = t[t.ebene_resultat == "Gemeinde"][["gemeinde_nummer", "wahlberechtigte", "wahlbeteiligung"]]
wide = wide.merge(t, on="gemeinde_nummer", how="left")
CANTONS = ["ZH", "BE", "LU", "UR", "SZ", "OW", "NW", "GL", "ZG", "FR", "SO", "BS", "BL", "SH", "AR", "AI", "SG",
           "GR", "AG", "TG", "TI", "VD", "VS", "NE", "GE", "JU"]
el = pd.DataFrame({
    "bfs_nr": wide.gemeinde_nummer.astype(int), "name": wide.gemeinde_bezeichnung,
    "canton": wide.kanton_nummer.astype(int).map(lambda k: CANTONS[k - 1]),
})
for c in named + ["other"]:
    el[c] = wide[c].round(2)
el["turnout"] = wide.wahlbeteiligung.round(2)
el["electorate"] = wide.wahlberechtigte
el = el[el.bfs_nr < 9000]  # drop Swiss-abroad pseudo-municipalities (19xxx)
el = add_current(el).sort_values("bfs_nr")
el.to_csv(PROC / "elections_nr2023_municipality.csv", index=False)
write_meta(
    "elections_nr2023_municipality",
    id="elections_nr2023_municipality",
    title="National Council election 2023: party strength (%) and turnout per municipality",
    publisher="Federal Statistical Office (BFS/OFS), via voteinfo OGD",
    url=f"{OGD}/sd-t-17.02-NRW2023-parteien-appendix.csv",
    year=2023, unit_of_analysis="municipality",
    notes="Municipality state of 22 Oct 2023. Party strength = share of (fictitious) voters. 'other' = 100 minus "
          "the named parties (PdA/Sol., SD, CSP, FGA, LPS, Übrige...). Single-seat cantons (UR, OW, NW, GL, AI, AR) "
          "use majority voting; BFS still reports party strengths for them.",
    columns={"bfs_nr": "BFS municipality number (state 2023-10-22)", "SVP": "% SVP/UDC", "SP": "% SP/PS",
             "FDP": "% FDP/PLR", "Mitte": "% Die Mitte/Le Centre", "GPS": "% GRÜNE/Les Vert-e-s", "GLP": "% GLP/pvl",
             "EVP": "% EVP/PEV", "EDU": "% EDU/UDF", "Lega": "% Lega dei Ticinesi", "MCR": "% Mouvement Citoyens Romands",
             "other": "% all other lists", "turnout": "turnout %", "electorate": "eligible voters",
             "bfs_nr_current": "current BFS number (via bfs_lookup.csv)"},
)
print(f"elections_nr2023_municipality.csv: {len(el)} municipalities")

# ---------------------------------------------------------------- popular votes
VOTES = [  # (date, keyword in German title, english title)
    ("20091129", "Minarett", "Minaret construction ban initiative"),
    ("20140209", "Masseneinwanderung", "Against mass immigration initiative"),
    ("20160605", "Grundeinkommen", "Unconditional basic income initiative"),
    ("20170521", "Energiegesetz", "Energy Act (Energy Strategy 2050)"),
    ("20200927", "Begrenzungsinitiative", "Limitation initiative (end free movement with EU)"),
    ("20200927", "Kampfflugzeuge", "Procurement of new fighter jets"),
    ("20210613", "CO2-Gesetz", "CO2 Act"),
    ("20211128", "Covid-19-Gesetz", "Covid-19 Act amendment (Covid certificate)"),
    ("20220925", "Bundesgesetzes über die Alters- und Hinterlassenen", "AHV 21 pension reform (AHV Act)"),
    ("20240303", "13. AHV-Rente", "13th AHV pension initiative"),
    ("20201129", "verantwortungsvolle Unternehmen", "Responsible business (corporate responsibility) initiative"),
]
rows, idx = [], []
for date, key, title_en in VOTES:
    f = download(f"{OGD}/sd-t-17-02-{date}-eidgAbstimmung.json", raw / f"sd-t-17-02-{date}-eidgAbstimmung.json")
    d = json.loads(f.read_text())
    match = [v for v in d["schweiz"]["vorlagen"]
             if key.lower() in v["vorlagenTitel"][0]["text"].lower()
             or key.lower() in next(t["text"] for t in v["vorlagenTitel"] if t["langKey"] == "de").lower()]
    if not match:
        print("NOT FOUND", date, key, [v["vorlagenTitel"][0]["text"][:60] for v in d["schweiz"]["vorlagen"]])
        continue
    v = match[0]
    vid = int(v["vorlagenId"])
    title_de = next(t["text"] for t in v["vorlagenTitel"] if t["langKey"] == "de")
    iso = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    idx.append({"vote_id": vid, "date": iso, "title_de": title_de, "title_en": title_en,
                "yes_pct": round(v["resultat"]["jaStimmenInProzent"], 2),
                "turnout_pct": round(v["resultat"]["stimmbeteiligungInProzent"], 2),
                "accepted": v.get("vorlageAngenommen")})
    for k in v["kantone"]:
        for g in k["gemeinden"]:
            r = g["resultat"]
            rows.append({"bfs_nr": int(g["geoLevelnummer"]), "name": g["geoLevelname"],
                         "canton": CANTONS[int(k["geoLevelnummer"]) - 1],
                         "vote_id": vid, "date": iso, "title_en": title_en,
                         "yes_pct": None if r["jaStimmenInProzent"] is None else round(r["jaStimmenInProzent"], 2),
                         "turnout_pct": None if r["stimmbeteiligungInProzent"] is None
                         else round(r["stimmbeteiligungInProzent"], 2),
                         "yes_votes": r["jaStimmenAbsolut"], "no_votes": r["neinStimmenAbsolut"],
                         "electorate": r["anzahlStimmberechtigte"]})
votes = pd.DataFrame(rows)
# drop the 'Auslandschweizer' (Swiss abroad) pseudo-municipalities: real BFS numbers are < 9000
votes = votes[votes.bfs_nr < 9000]
votes = add_current(votes).sort_values(["date", "vote_id", "bfs_nr"])
votes.to_csv(PROC / "votes_municipality.csv", index=False)
pd.DataFrame(idx).to_csv(PROC / "votes_index.csv", index=False)
common = dict(publisher="Federal Statistical Office (BFS/OFS), via voteinfo OGD",
              url=f"{OGD}/sd-t-17-02-<YYYYMMDD>-eidgAbstimmung.json", unit_of_analysis="municipality")
write_meta("votes_municipality", id="votes_municipality",
           title="Results of 11 notable federal popular votes (2009-2024) per municipality",
           year="2009-2024", notes="The voteinfo OGD files are republished on the municipality state of 2026-01-01 (field spatial_reference), "
           "so even the 2009 vote uses current municipalities; bfs_nr_current is a cross-check via bfs_lookup.csv. "
           "Swiss-abroad pseudo-municipalities removed. See votes_index.csv for titles.",
           columns={"bfs_nr": "BFS municipality number (state 2026-01-01 per source spatial_reference)", "vote_id": "BFS Vorlagen-ID", "yes_pct": "yes share of valid votes %",
                    "turnout_pct": "turnout %", "bfs_nr_current": "current BFS number (via bfs_lookup.csv)"}, **common)
write_meta("votes_index", id="votes_index", title="Index of selected federal popular votes with national results",
           year="2009-2024", columns={"vote_id": "BFS Vorlagen-ID", "yes_pct": "national yes %",
                                      "turnout_pct": "national turnout %", "accepted": "accepted by people (and cantons if required)"},
           **{**common, "unit_of_analysis": "vote"})
print(f"votes_municipality.csv: {len(votes)} rows; unmapped to current: "
      f"{votes['bfs_nr_current'].isna().sum() if 'bfs_nr_current' in votes else 'n/a'}")
print(pd.DataFrame(idx)[["vote_id", "date", "title_en", "yes_pct", "turnout_pct"]].to_string(index=False))
