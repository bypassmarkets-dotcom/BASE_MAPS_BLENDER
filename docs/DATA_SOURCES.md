# Data sources

Every download is recorded in `data/processed/sources.json` (url, sha256, date, licence).

## Administrative boundaries

- GeoThai/boundaries, release `v2026.12.7`: `districts.geojson`, `subdistricts.geojson`
- Licence: CC BY 3.0 IGO
- Credit: GeoThai, from OCHA COD-AB and the Royal Thai Survey Department
- sha256: districts `6c52e6c12bccdb7abeb67216f0dd28d3a6d4342b9d93e270e37b2f546def6d75`,
  subdistricts `165f0659e4095775617250f6d75982685be4f0ec44ce589ed3e1b7419f0509f5`

## Elevation: Copernicus DEM GLO-30

AWS Open Data, `https://copernicus-dem-30m.s3.amazonaws.com/<tile>/<tile>.tif`

| Tile | sha256 (downloaded 2026-12-25) |
| --- | --- |
| `Copernicus_DSM_COG_10_N16_00_E103_00_DEM` | `8e325cbc2c0439445a21d68650726de20d5832865dc328a1ddb44a3d2098599e` |
| `Copernicus_DSM_COG_10_N17_00_E103_00_DEM` | `f8a32a2c2017db1fb360f85a48446b105a5e9eb6812b89e5d35c49413268335f` |

Licence: [COP-DEM-GLO-30-F](https://docs.sentinel-hub.com/api/latest/static/files/data/dem/resources/license/License-COPDEM-30.pdf), Article 6.
The heightmap is adapted data, so anything published from it needs both of these:

> produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved

> The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30

This wording replaces the shorter DEM credit in the implementation plan's Global Constraints.

### Processing

Mosaic on the source grid, fill voids, bilinear reprojection to EPSG:32648 at 30 m (exact
transform, `tolerance=0`), linear `min_m..max_m` to `0..65535` (about 8 mm per step).

### Observed values (first real build, 2026-12-25)

| Extent | Min (m) | Max (m) |
| --- | --- | --- |
| Heightmap (district bbox + 3 km buffer) | 158.32 | 671.64 (103.5928 E, 17.1727 N, **outside** the district) |
| Inside the district polygon (mean 235.79) | 159.44 | 656.09 (103.6590 E, 17.0291 N) |

Grid 1451 x 1773 px. Void pixels filled: 0.

### Things later stages must allow for

- GLO-30 is a surface model: heights include tree canopy and buildings. Vertical datum: EGM2008.
- Values sit at pixel centres. `bbox_m` is the outer pixel edge and extends up to 30 m past
  `aoi.bbox_m` on the east and north sides.
- Downsampling lowers the highest peak: a 1024 x 1024 vertex grid tops out 1.68 m below `max_m`,
  a 2048 x 2048 grid 1.05 m below. Task 7's ±1 m check needs the native grid or a
  peak-preserving LOD.

## Rebuild

Until `pipeline.run_pipeline` exists (Task 5):

```bash
python - <<'PY'
from pipeline.config import load_config
from pipeline.boundary import fetch_boundaries, verify_boundaries
from pipeline.aoi import build_aoi, write_aoi_outputs
from pipeline.dem import fetch_dem_tiles, build_heightmap

cfg = load_config()
district, subdistricts = fetch_boundaries(cfg)
verify_boundaries(district, subdistricts, cfg)
aoi = build_aoi(district, cfg=cfg)
write_aoi_outputs(aoi, district, subdistricts, cfg["paths"]["processed_dir"])
build_heightmap(fetch_dem_tiles(aoi, cfg), aoi, cfg=cfg)
PY
```

## OpenStreetMap (roads, waterways, water bodies, forest, settlements, places)

- Fetched through Overpass (mirror `maps.mail.ru`) for the AOI bbox; raw response kept in `data/raw/osm/`.
- Licence: ODbL 1.0 — credit "© OpenStreetMap contributors".
- 2026-12-25 fetch: 43 major roads, 3,922 local roads, 26 waterways, 343 water bodies, 12 forest and 2 agriculture polygons, 23 settlement areas, 115 places (incl. town วังสามหมอ, streams ห้วยหนองลิม, ลำพันชาด, ห้วยสังกะ).

## ESA WorldCover 2021 v200 (land cover, 10 m)

- Licence: CC BY 4.0 — "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium".
- AOI shares: cropland 54.3 %, tree cover 36.7 %, grassland 5.7 %, water 1.9 %, built-up 1.3 %. Drives the forest scatter.

## Sentinel-2 L2A true colour (terrain texture, 10 m)

- Scenes S2C_48QUE_20260117 and S2C_48QUD_20260107 (cloud cover ≈ 0 %) via Earth Search STAC; 100 % AOI coverage.
- Credit: "Contains modified Copernicus Sentinel data 2026".
