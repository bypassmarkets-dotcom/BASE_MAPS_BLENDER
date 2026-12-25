# Test fixtures

Cut from GeoThai/boundaries release `v2026.12.7` (CC BY 3.0 IGO; GeoThai, from OCHA COD-AB and the Royal Thai Survey Department). No coordinates were edited.

| Fixture | Source | Filter | Source sha256 |
| --- | --- | --- | --- |
| `geothai_4110.geojson` | https://cdn.jsdelivr.net/gh/GeoThai/boundaries@v2026.12.7/districts.geojson | `properties.code == "4110"` | `6c52e6c12bccdb7abeb67216f0dd28d3a6d4342b9d93e270e37b2f546def6d75` |
| `geothai_4110_subdistricts.geojson` | https://cdn.jsdelivr.net/gh/GeoThai/boundaries@v2026.12.7/subdistricts.geojson | `properties.district_code == "4110"` | `165f0659e4095775617250f6d75982685be4f0ec44ce589ed3e1b7419f0509f5` |

## `dem/`: synthetic terrain, not real data

`synthetic_*.tif` are made-up surfaces written by `dem/make_fixtures.py`, for tests only. They are never used in a build.
