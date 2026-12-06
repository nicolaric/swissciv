#!/usr/bin/env bash
# Rebuild SwissCiv from scratch: fetch all sources, build the grid, write web/data.
# Downloads are cached in data/raw (about 2.7 GB); re-runs skip what exists.
set -euo pipefail
cd "$(dirname "$0")"
run() { echo "== $1"; uv run python -I "pipeline/$1"; }
run fetch_boundaries.py
run fetch_mutations.py
for s in fetch_dem fetch_arealstatistik fetch_hydro fetch_glaciers fetch_peaks \
         fetch_statpop fetch_statent fetch_portraits fetch_language fetch_religion_education \
         fetch_statent_noga fetch_gdp fetch_tax fetch_tourism fetch_agriculture fetch_labour fetch_vacancy fetch_rents \
         fetch_power fetch_transport fetch_airports fetch_ports fetch_alpine \
         fetch_kgs fetch_unesco fetch_parks fetch_education_science fetch_cableways \
         fetch_earthquakes fetch_climate fetch_avalanches fetch_hazard_damage fetch_politics fetch_military; do
  run "$s.py"
done
run fetch_health.py || echo "hospitals source unavailable (optional)"
run build_wonders.py
run make_grid.py
run build_web.py
run build_anim.py
echo "Done. Serve with: cd web && python3 -m http.server 8765"
