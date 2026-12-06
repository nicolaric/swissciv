# SwissCiv

Switzerland as a Civilization-style map, built entirely from public Swiss data.

7,059 hexes (5.85 km² each) carry real elevation, land cover, population, jobs, GDP, culture, energy, climate, hazards and votes.
The 26 cantons are the civilizations. Every one of the 2,110 municipalities is a city with a City View:
- **Districts** come from the branches where its jobs are far above the Swiss share. Basel and Visp get a Pharma Campus, Biel and La Chaux-de-Fonds a Watchmaking Atelier, Zug a Trading House, Davos and Zermatt a Holiday Resort.
- **Citizens** are its real workforce, by NOGA section.
- **Buildings** are its real institutions: universities, airports, Rhine ports, reactors, hydro plants, air bases, international organisations and busy stations.

Wonders follow written rules, for example the 8 highest summits, the 4 largest glaciers, all 13 UNESCO sites, the tallest dam and the busiest station.

## The living map

The map is animated. A clock in the top bar drives a day/night cycle (1 day = 3 minutes at 1×; speeds ¼× to 12×, pause, or drag the time).
- **Traffic** follows real networks:
  - trains and trams on the BAV rail network, with more trains on lines whose stations carry more SBB passengers
  - boats between neighbouring lake boat stops
  - gondolas on 650 federally licensed cable cars
  - planes from Zürich, Geneva and Basel, scaled to 2025 passengers (one plane drawn per six flights)
- **Timetables:** no trains 01–05, no flights 23–06, boats 07–21, cable cars 08–17:30.
- **Night:** every inhabited tile glows by its STATPOP population.
- **Weather:** clouds drift west to east and are thicker where precipitation is higher. Steam rises from the Gösgen and Leibstadt cooling towers.
- **Water and motion:** lakes shimmer, rivers flow, wonders pulse. Zoom is smooth and panning has momentum.

The terrain and labels are cached in off-screen layers, so only moving things are redrawn each frame; it runs at 60 fps in headless Chromium. A short trailer is in `web/trailer.mp4`, recorded with `tools/trailer.py`. `prefers-reduced-motion` starts the map paused.

## Run it

```bash
cd web && python3 -m http.server 8765    # then open http://127.0.0.1:8765
```

`web/` is a static site (vanilla JS + Canvas, no build step), so it can be deployed anywhere.
`web/data/*.json` is generated and committed.

## Rebuild the data

```bash
./run_pipeline.sh      # needs uv; downloads ~2.7 GB into data/raw (cached), then rebuilds web/data
```

- `pipeline/fetch_*.py`: one script per source. Each writes `data/processed/<name>.csv|parquet|gpkg` plus a `.meta.json` with publisher, URL, licence and year. The format they follow is in [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md).
- `pipeline/make_grid.py`: the hex grid, pointy-top in LV95 with a 1.5 km circumradius.
- `pipeline/build_anim.py`: animation data (rail routes with traffic weights, boat links, cable cars, flight rates).
- `pipeline/build_web.py`: puts every source onto the grid and the municipalities, and writes the Civ conversions, lenses, wonders, advisors and the tour.
- [docs/sources_status.md](docs/sources_status.md) lists what could not be fetched and why.
- `tools/shoot.py`: a headless smoke test with Playwright and the system Chromium. It takes screenshots and reports console errors.

## What's in it

| | |
|---|---|
| Lenses (60) | terrain, civilizations, language, strongest party, SVP/SP/turnout, 11 popular votes, population, foreigners, seniors, youth, degrees, income, millionaires, GDP, jobs, industry, pharma, watches, banking, vacancy, unemployment, tourism, the six yields, Catholic share, power plants, solar, hydropower, rail passengers, elevation, ruggedness, forest, glaciers, farmland, cattle, temperature, precipitation, sunshine, earthquakes, largest quake, avalanche deaths, military sites, cable cars, castles, national heritage |
| City View | yields, districts with reasons, citizens against the Swiss mix, buildings, wonders, National Council 2023, 11 votes, about 60 statistics |
| Advisors | Economic, Industry, Science, Culture, Religious, Energy, Trade & Transport, Military, Foreign, Domestic, Disaster, Land & Food |
| Explorer | any of 66 municipality fields as a scatter plot (log axes, Pearson r) and a sortable table; map any field as a lens; CSV export |
| Tour | 11 stops whose captions are generated from the data |

## Sources (58 datasets)

The full list, with links, is in the app under “?”. The main ones:
- **swisstopo**: swissBOUNDARIES3D, swissALTIregio, swissTLMRegio, swissNAMES3D
- **BFS**: STATPOP and STATENT hectare and municipality data, Arealstatistik, cantonal GDP, HESTA, farm census, vacancy count, structural survey, SHIS, Regionalporträts, language regions, commune register
- **Federal agencies**: ESTV federal tax statistics; BFE power plant register, WASTA hydropower and dams; BAV stops, rail network, cable cars and Alpine freight; ASTRA national roads; SBB passenger counts; BFS civil aviation; Port of Switzerland
- **Heritage and nature**: BABS cultural property inventory, BAFU parks and BLN, BAK/BAFU UNESCO perimeters, GLAMOS glacier inventory
- **Science, climate and hazards**: SED earthquake catalogue, MeteoSwiss SwissMetNet, SLF avalanche accidents, WSL hazard fatalities
- **Politics and other**: voteinfo (elections and votes), VBS military sectoral plan, OCSTAT international organisations

## Caveats

- Swiss municipal GDP is not published. Tile and city GDP are cantonal GDP split by full-time-equivalent jobs.
- Religion is only published by canton and education by district.
- BFS hectare data rounds small counts up (cells of 1–2 become 3).
- The climate values are computed from station years 1991–2020 and interpolated. They are not the official normals.
- Hospitals are missing: the FOPH key-figures server returned 503 during the build. `pipeline/fetch_health.py` is ready to re-run.
