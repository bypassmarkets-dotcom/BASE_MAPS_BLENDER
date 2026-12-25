# Using BASE_MAPS_BLENDER

Blender **4.2.9 LTS** (pinned). Everything is driven from `Makefile`; on Google Colab use
`notebooks/BASE_MAPS_BLENDER_colab.ipynb` (GPU runtime).

| Step | Command | Result |
| --- | --- | --- |
| Data | `make pipeline` | `data/processed/*` + `sources.json` (url, sha256, date, licence) |
| Scene | `make build` | `BASE_MAPS_BLENDER.blend` (editable master, 15 collections) |
| Check | `make validate` | re-opens the .blend, checks heights, controls, 8 cameras, images |
| Flyover | `make render DEVICE=GPU SAMPLES=64` | `renders/flyover_vertical/frame_0001..0300.png` (resumable) |
| Exports | `make export OUT=exports/<name>` | Genspark package (below) |

## Scene controls (object `12_CTRL_MASTER`, N-panel → Item → Custom Properties)

All are driven, so changing a value updates terrain, roads, water, trees and haze together; the source
heightmap is never modified.

- `exaggeration` — vertical exaggeration (1.0 = true Copernicus heights, default 1.5).
- `exaggeration_base_m` — height that stays fixed while exaggerating (DEM minimum, 158.3 m).
- `terrain_lod_step` — 1 = native 30 m DEM grid; 2–4 for faster viewport/exports.
- `sun_elevation_deg`, `sun_azimuth_deg` — sun position (rebuild or run `lighting.calibrate_haze` after big changes so the horizon haze matches the sky).
- `haze_strength` — atmospheric perspective in the compositor.
- `tree_density`, `tree_radius_m`, `viewport_density_factor` — forest scatter inside ESA WorldCover tree cover around `12_TREE_ZONE` (move the empty to move the detailed forest).
- `cloud_coverage` — 0 = off (default); volumetric clouds raise render cost sharply.
- `low_resource` — 1 = fewer final samples and smaller tiles.

## Cameras (`11_CAMERA_RIGS`, presets in `presets/cameras.json`)

| ID | Shot |
| --- | --- |
| CAMERA_01 | Aerial overview orbit of the whole district |
| CAMERA_02 | High-altitude flyover along Highway 227 from Wang Sam Mo town towards the reservoir (the 10 s test) |
| CAMERA_03 | Descent towards the district's highest point (656 m) |
| CAMERA_04 | River tracking |
| CAMERA_05 | Road following |
| CAMERA_06 | Location reveal of Wang Sam Mo town |
| CAMERA_07 | Cinematic orbit |
| CAMERA_08 | Ground to aerial rise |

Each rig is a camera following a path curve and aiming at a target following its own curve; edit the curves
or `presets/cameras.json` and rebuild. Every rig is checked for terrain clearance (`min_clearance_m`).

## 9:16 vs 16:9, fps, quality

```python
from blender.render_presets import apply_render_preset
apply_render_preset(bpy.context.scene, "LANDSCAPE", 24, "final", camera_id="CAMERA_07")  # or "VERTICAL", 30/60
apply_render_preset(bpy.context.scene, "VERTICAL", 30, "final", transparent=True)        # alpha, no sky
```

## Adding a POI

Add an empty in `08_POI_LANDMARKS` with custom props `name_th`, `name_en`, `source_url` (required — e.g. the
OSM node URL) and place it on the terrain. Do not add places that cannot be sourced.

## Genspark AI Design

From an export folder (`asset_manifest.json` lists every file with sha256):

- `preview/CAMERA_02.mp4` — H.264 1080×1920 30 fps: import as the base video layer of a vertical design.
- `frames/CAMERA_02/####.png` — lossless sequence if Genspark or your editor needs frames.
- `stills/` — start / middle / end frames and a contact sheet for thumbnails and backgrounds.
- `geometry/terrain.glb` (true scale) and `geometry/vectors.glb` (roads, water, boundaries with Thai names in extras) for 3D use.
- `camera/CAMERA_NN.json` — per-frame camera position/rotation/focal length to match overlays (labels, pins, titles) to the footage. Cameras are at the render's exaggeration (1.5): scale `terrain.glb` in Z by 1.5 around 158.3 m to line up.
- `data/` — GeoJSON layers and rasters in local metres (EPSG:32648, origin in `aoi.json`).
- `CREDITS.txt` — must accompany published work (OpenStreetMap ODbL, Copernicus, ESA WorldCover, GeoThai).
