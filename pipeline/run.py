"""Fetch and process every dataset for the scene: python -m pipeline.run

Order: GeoThai boundaries -> AOI -> Copernicus DEM heightmap -> OSM -> ESA WorldCover -> Sentinel-2 -> stats.
Every download is recorded in data/processed/sources.json; any integrity problem stops the run.
"""
import sys

from pipeline.aoi import build_aoi, write_aoi_outputs
from pipeline.boundary import fetch_boundaries, verify_boundaries
from pipeline.config import load_config
from pipeline.dem import build_heightmap, fetch_dem_tiles
from pipeline.landcover import build_landcover, build_satellite
from pipeline.osm import fetch_osm
from pipeline.terrain_stats import build_terrain_stats


def main() -> int:
    cfg = load_config()
    out = cfg["paths"]["processed_dir"]
    district, subs = fetch_boundaries(cfg)
    verify_boundaries(district, subs, cfg)
    aoi = build_aoi(district, cfg=cfg)
    write_aoi_outputs(aoi, district, subs, out)
    print("AOI", aoi)
    hm = build_heightmap(fetch_dem_tiles(aoi, cfg), aoi, cfg=cfg)
    print("DEM", hm)
    layers = fetch_osm(aoi, cfg)
    print("OSM", {k: len(v["features"]) for k, v in layers.items()})
    print("WORLDCOVER", build_landcover(aoi, cfg)["share"])
    print("SENTINEL2", build_satellite(aoi, cfg)["coverage"])
    print("STATS", build_terrain_stats(cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
