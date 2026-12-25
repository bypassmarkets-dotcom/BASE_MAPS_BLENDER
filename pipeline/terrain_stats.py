"""Verified terrain facts the Blender stage needs: highest point inside the district polygon."""
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import from_origin

from pipeline.config import load_config


def build_terrain_stats(cfg=None) -> dict:
    cfg = cfg or load_config()
    out = Path(cfg["paths"]["processed_dir"])
    hm = json.loads((out / "heightmap.json").read_text())
    with rasterio.open(out / "heightmap.png") as src:
        arr = src.read(1).astype("float64")
    elev = hm["min_m"] + arr / 65535.0 * (hm["max_m"] - hm["min_m"])
    px = hm["pixel_size_m"]
    minx, miny, maxx, maxy = hm["bbox_m"]
    t = from_origin(minx, maxy, px, px)  # local metres
    district = json.loads((out / "boundary_district.geojson").read_text(encoding="utf-8"))
    inside = ~geometry_mask([f["geometry"] for f in district["features"]], out_shape=elev.shape, transform=t)
    e_in = np.where(inside, elev, -np.inf)
    r, c = np.unravel_index(np.argmax(e_in), e_in.shape)
    stats = {
        "district_peak": {"x": minx + (c + 0.5) * px, "y": maxy - (r + 0.5) * px, "z_m": float(elev[r, c])},
        "district_min_m": float(elev[inside].min()), "district_mean_m": float(elev[inside].mean()),
        "aoi_peak": dict(zip(("x", "y", "z_m"), (
            minx + (np.unravel_index(np.argmax(elev), elev.shape)[1] + 0.5) * px,
            maxy - (np.unravel_index(np.argmax(elev), elev.shape)[0] + 0.5) * px, float(elev.max())))),
        "district_pixels": int(inside.sum()),
    }
    (out / "terrain_stats.json").write_text(json.dumps(stats, indent=2) + "\n")
    return stats
