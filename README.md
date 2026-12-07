<div align="center">

# ✚ SwissCiv

**Die Schweiz als Civilization-Karte, gebaut aus 58 öffentlichen Datensätzen.**

26 Kantone als Zivilisationen · 2’110 Gemeinden als Städte · 7’059 Hexfelder · 49 Weltwunder · eine lebendige Karte mit Zügen, Schiffen, Gondeln und Flugzeugen

### [▶ Live: richli.me/swissciv](https://richli.me/swissciv/)

![SwissCiv: die Schweiz als Civilization-Karte](docs/img/hero.jpg)

*[English below](#english)*

</div>

---

Wie sähe die Schweiz aus, wenn sie ein Level in *Civilization* wäre? Jedes Feld, jeder Ertrag, jede Stadt und jedes Weltwunder auf dieser Karte stammt aus echten Daten von swisstopo, BFS, SBB, BAV, BFE, MeteoSchweiz und weiteren Bundesstellen. Nichts ist erfunden: Die Regeln, mit denen Daten zu Civ-Konzepten werden, sind in der App unter «?» offengelegt.

Inspiriert von Andrej Karpathys USA-Civ-Karte.

## Was drin ist

### 🗺️ Die Karte
7’059 Hexfelder à 5.85 km² in Schweizer Landeskoordinaten (LV95). Gelände, Hügel, Wald, Gletscher und Seen entstehen aus dem Höhenmodell und 4.1 Millionen Stichprobenpunkten der Arealstatistik. Jedes Feld trägt sechs Erträge: 🌾 Nahrung, ⚙️ Produktion, 💰 Gold, 🧪 Wissenschaft, 🎭 Kultur, 🙏 Glaube. Dazu Ressourcen wie Wein, Alpkäse, Stein und Holz.

### 🏙️ Stadtansicht für alle 2’110 Gemeinden
- **Bezirke** entstehen, wo eine Branche weit über dem Schweizer Schnitt liegt. Basel und Visp bekommen einen **Pharma-Campus**, Biel und La Chaux-de-Fonds ein **Uhrmacher-Atelier**, Zug ein **Handelshaus**, Davos und Zermatt ein **Ferienresort**, Zürich ein legendäres **Handelszentrum** (1 von 10 Arbeitsplätzen in Banken).
- **Bürger** sind die echte Belegschaft nach Branche, verglichen mit dem Schweizer Mix.
- **Gebäude** sind echte Institutionen: Hochschulen, Flughäfen, Rheinhäfen, Kernkraftwerke, Staumauern, Waffenplätze, internationale Organisationen.
- Dazu Nationalratswahlen 2023, 11 Volksabstimmungen und rund 60 Kennzahlen.

<img src="docs/img/city.jpg" alt="Stadtansicht Zürich" width="100%">

### 🌗 Die lebendige Karte
Eine Uhr treibt Tag und Nacht an. **855 Züge und Trams** fahren auf dem echten Bahnnetz (mehr Züge, wo die SBB mehr Passagiere zählt), **Kursschiffe** verkehren zwischen den Schiffstationen, **650 Seilbahnen** laufen, und in Zürich, Genf und Basel starten Flugzeuge im Takt der Passagierzahlen 2025. Alles nach Fahrplan: keine Züge zwischen 01 und 05 Uhr, Nachtflugsperre ab 23 Uhr. Nachts leuchtet jedes bewohnte Feld nach seiner echten Bevölkerung, Wolken ziehen, wo es mehr regnet, und über Gösgen und Leibstadt steigt Dampf auf.

<img src="docs/img/night.jpg" alt="Die Schweiz bei Nacht" width="100%">

### 🔍 59 Ansichten
Sprachen, Parteien, der **Röstigraben** in 11 Volksabstimmungen, Einkommen, Millionäre, BIP, Pharma, Uhren, Banken, Tourismus, Kraftwerke, Gletscher, Erdbeben, Lawinen, Sonnenschein, Burgen und vieles mehr.

<img src="docs/img/vote.jpg" alt="Masseneinwanderungsinitiative 2014 nach Gemeinde" width="100%">

### 🏔️ 49 Weltwunder nach festen Regeln
Die 8 höchsten Gipfel, die 4 grössten Gletscher, alle 13 UNESCO-Welterbestätten, die 3 längsten Tunnel, die höchste Staumauer, der meistfrequentierte Bahnhof, der grösste Flughafen, die grössten Hochschulen…

<img src="docs/img/alps.jpg" alt="Berner Oberland und Aletschgletscher" width="100%">

### 🧑‍💼 12 Berater, Explorer und Rundgang
Wirtschafts-, Industrie-, Wissenschafts-, Kultur-, Religions-, Energie-, Handels-, Militär-, Aussen-, Innen-, Katastrophen- und Ernährungsberater fassen das Land in Ranglisten zusammen. Der **Explorer** zeigt jede der 66 Gemeindekennzahlen als Streudiagramm (mit Korrelation) oder sortierbare Tabelle, mit CSV-Export. Der **Rundgang** führt in 12 Stationen von Zürich über das Watch Valley bis zum Röstigraben.

<table><tr>
<td><img src="docs/img/advisors.jpg" alt="Berater"></td>
<td><img src="docs/img/explorer.jpg" alt="Explorer"></td>
</tr></table>

## Lokal starten

```bash
cd web && python3 -m http.server 8765    # dann http://127.0.0.1:8765 öffnen
```

`web/` ist eine statische Seite (Vanilla JS + Canvas, kein Build-Schritt) und läuft auf jedem Webserver.

## Daten neu bauen

```bash
./run_pipeline.sh      # braucht uv; lädt ~2.7 GB nach data/raw (gecacht) und baut web/data neu
```

| Schritt | Was es tut |
|---|---|
| `pipeline/fetch_*.py` | Ein Skript pro Quelle. Schreibt `data/processed/<name>` plus `.meta.json` mit Herausgeber, URL, Lizenz und Jahr ([Datenvertrag](docs/DATA_CONTRACT.md)) |
| `pipeline/make_grid.py` | Das Hexraster: spitze Sechsecke in LV95, 1.5 km Umkreisradius |
| `pipeline/build_web.py` | Legt alle Quellen aufs Raster und die Gemeinden, schreibt Erträge, Ansichten, Weltwunder, Berater und Rundgang |
| `pipeline/build_anim.py` | Daten für die Animation: Bahnlinien mit Verkehrsgewichten, Schiffsverbindungen, Seilbahnen, Flugraten |
| `tools/shoot.py` | Headless-Smoketest mit Playwright: Screenshots und Konsolenfehler |
| `tools/trailer.py` | Nimmt einen kurzen Trailer auf (`web/trailer.mp4`) |

Was nicht geladen werden konnte und warum, steht in [docs/sources_status.md](docs/sources_status.md). Die Begriffe der Übersetzung stehen im [Glossar](docs/GLOSSAR_DE.md).

## Quellen

58 Datensätze, vollständig mit Links in der App unter «?». Die wichtigsten:
- **swisstopo**: swissBOUNDARIES3D, swissALTIregio, swissTLMRegio, swissNAMES3D
- **BFS**: STATPOP und STATENT (Hektar und Gemeinde), Arealstatistik, BIP der Kantone, HESTA, Landwirtschaftszählung, Leerwohnungszählung, Strukturerhebung, SHIS, Regionalporträts, Sprachgebiete, Gemeindeverzeichnis
- **Bundesämter**: ESTV Steuerstatistik; BFE Kraftwerke, WASTA und Talsperren; BAV Haltestellen, Bahnnetz, Seilbahnen und Alpenquerender Güterverkehr; ASTRA Nationalstrassen; SBB Passagierfrequenzen; BFS Zivilluftfahrt; Port of Switzerland
- **Kultur und Natur**: BABS KGS-Inventar, BAFU Pärke und BLN, BAK/BAFU UNESCO-Perimeter, GLAMOS Gletscherinventar
- **Wissenschaft, Klima, Gefahren**: SED Erdbebenkatalog, MeteoSchweiz SwissMetNet, SLF Lawinenunfälle, WSL Unwetterschäden
- **Politik und Weiteres**: voteinfo (Wahlen und Abstimmungen), VBS Sachplan Militär, OCSTAT internationale Organisationen

## Einschränkungen

- Ein BIP pro Gemeinde wird nicht publiziert. Feld- und Gemeinde-BIP sind das kantonale BIP, verteilt nach Vollzeitäquivalenten.
- Religion gibt es nur pro Kanton, Bildung nur pro Bezirk.
- Die Hektardaten des BFS runden kleine Werte auf (Zellen mit 1–2 werden zu 3).
- Klimawerte sind aus Stationsjahren 1991–2020 berechnet und interpoliert, nicht die offiziellen Normwerte.
- Spitäler fehlen: Der Kennzahlen-Server des BAG antwortete beim Bau mit 503. `pipeline/fetch_health.py` ist bereit für einen neuen Versuch.
- Fahrzeuggeschwindigkeiten sind filmisch, nicht echt; ein gezeichnetes Flugzeug steht für sechs Flüge.

---

## English

**SwissCiv** turns Switzerland into a *Civilization*-style map, built entirely from 58 public Swiss datasets. The 26 cantons are the civilizations; each of the 2,110 municipalities is a city with a City View, where districts come from the industries in which its jobs far exceed the Swiss share (Basel gets a Pharma Campus, La Chaux-de-Fonds a Watchmaking Atelier, Zug a Trading House). The map is alive: 855 trains and trams on the real rail network, lake boats, 650 cable cars and planes scaled to 2025 passengers, all on timetables, with a day/night cycle in which every inhabited tile glows by its real population. Also included: 59 lenses, 49 rule-based wonders, 12 advisors, an Explorer and a 12-stop tour. The interface is in German.

**[Open it live →](https://richli.me/swissciv/)** · Inspired by Andrej Karpathy's US Civ map.
