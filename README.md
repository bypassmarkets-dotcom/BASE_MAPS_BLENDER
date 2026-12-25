# BASE_MAPS_BLENDER
Reusable Blender 3D cinematic map system for Wang Sam Mo, Udon Thani (DOPA 4110)

Real data only: GeoThai district boundary, Copernicus GLO-30 DEM, OpenStreetMap roads/rivers/places,
ESA WorldCover 2021 land cover and Sentinel-2 (Jan 2026) imagery — provenance in `data/processed/sources.json`.

- Editable master: `BASE_MAPS_BLENDER.blend` (Blender 4.2.9 LTS), built by `make build`
- Google Colab: `notebooks/BASE_MAPS_BLENDER_colab.ipynb`
- `data/processed/satellite.png` (43 MB) is not in git: `python -m pipeline.satellite_only` recreates it
- How to use, controls, cameras and Genspark hand-off: `docs/USAGE.md`
- Data sources and licences: `docs/DATA_SOURCES.md`, credits in every export's `CREDITS.txt`
