"""Re-create data/processed/satellite.png (43 MB, too large for the repo) from Sentinel-2:
python -m pipeline.satellite_only   (needs aoi.json, already in the repo)"""
import json
from pathlib import Path

from pyproj import Transformer

from pipeline.aoi import Aoi
from pipeline.config import load_config
from pipeline.landcover import build_satellite

cfg = load_config()
a = json.loads((Path(cfg["paths"]["processed_dir"]) / "aoi.json").read_text())
t = Transformer.from_crs(a["epsg"], 4326, always_xy=True)
x0, y0, x1, y1 = a["bbox_m"]
lons, lats = zip(*(t.transform(a["origin_e"] + x, a["origin_n"] + y) for x in (x0, x1) for y in (y0, y1)))
aoi = Aoi(epsg=a["epsg"], origin_e=a["origin_e"], origin_n=a["origin_n"], bbox_m=tuple(a["bbox_m"]),
          buffer_m=a["buffer_m"], bbox_wgs84_buffered=(min(lons), min(lats), max(lons), max(lats)))
print(build_satellite(aoi, cfg))
