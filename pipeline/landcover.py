"""Land cover and true-colour imagery on the AOI grid.

- ESA WorldCover 10 m 2021 v200 (CC BY 4.0) -> landcover.png (uint8 class codes) at 10 m.
- Sentinel-2 L2A true-colour (Copernicus, free and open) -> satellite.png (RGB) at 10 m,
  a least-cloud dry-season mosaic picked from the Earth Search STAC catalogue.
Both grids share the heightmap's south-west anchor so 3 px here = 1 heightmap px.
"""
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
import requests
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds

from pipeline.aoi import Aoi
from pipeline.boundary import DataIntegrityError, record_sources
from pipeline.config import load_config

WC_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
WC_CLASSES = {10: "tree_cover", 20: "shrubland", 30: "grassland", 40: "cropland", 50: "built_up",
              60: "bare_sparse", 70: "snow_ice", 80: "water", 90: "herbaceous_wetland", 95: "mangroves", 100: "moss_lichen"}
STAC = "https://earth-search.aws.element84.com/v1/search"
PX = 10.0


def grid(aoi: Aoi, hm: dict, px: float = PX):
    minx, miny, maxx, maxy = hm["bbox_m"]
    w = round((maxx - minx) / px)
    h = round((maxy - miny) / px)
    return w, h, from_origin(aoi.origin_e + minx, aoi.origin_n + maxy, px, px)


def _wc_tiles(bounds):
    w, s, e, n = bounds
    tiles = set()
    for lat in range(math.floor(s / 3) * 3, math.floor(n / 3) * 3 + 1, 3):
        for lon in range(math.floor(w / 3) * 3, math.floor(e / 3) * 3 + 1, 3):
            tiles.add(f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}")
    return sorted(tiles)


def build_landcover(aoi: Aoi, cfg=None) -> dict:
    cfg = cfg or load_config()
    out = Path(cfg["paths"]["processed_dir"])
    hm = json.loads((out / "heightmap.json").read_text())
    w, h, t = grid(aoi, hm)
    dst_crs = f"EPSG:{aoi.epsg}"
    bounds = transform_bounds(dst_crs, "EPSG:4326", t.c, t.f - h * PX, t.c + w * PX, t.f, densify_pts=21)
    lc = np.zeros((h, w), dtype="uint8")
    sources = []
    for tile in _wc_tiles(bounds):
        url = WC_URL.format(tile=tile)
        with rasterio.open("/vsicurl/" + url) as src:
            win = src.window(*bounds).round_offsets().round_lengths()
            data = src.read(1, window=win, boundless=True, fill_value=0)
            tmp = np.zeros_like(lc)
            reproject(data, tmp, src_transform=src.window_transform(win), src_crs=src.crs,
                      dst_transform=t, dst_crs=dst_crs, resampling=Resampling.mode, src_nodata=0, dst_nodata=0)
            lc = np.where(lc == 0, tmp, lc)
        sources.append({"url": url, "sha256": "streamed-window (COG)",
                        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "license": "CC-BY-4.0",
                        "attribution": "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium"})
    missing = float((lc == 0).mean())
    if missing > 0.001:
        raise DataIntegrityError(f"WorldCover left {missing:.2%} of the AOI without a class")
    with rasterio.open(out / "landcover.png", "w", driver="PNG", width=w, height=h, count=1, dtype="uint8") as png:
        png.write(lc, 1)
    vals, counts = np.unique(lc, return_counts=True)
    meta = {"source": "ESA WorldCover 10m 2021 v200", "pixel_size_m": PX, "width_px": w, "height_px": h,
            "bbox_m": hm["bbox_m"], "classes": {str(k): v for k, v in WC_CLASSES.items()},
            "share": {WC_CLASSES.get(int(v), str(v)): round(int(c) / lc.size, 4) for v, c in zip(vals, counts)}}
    (out / "landcover.json").write_text(json.dumps(meta, indent=2) + "\n")
    record_sources(out / "sources.json", sources)
    return meta


def _stac_items(bounds, dates, max_cloud):
    body = {"collections": ["sentinel-2-l2a"], "bbox": list(bounds), "datetime": dates, "limit": 100,
            "query": {"eo:cloud_cover": {"lt": max_cloud}}}
    r = requests.post(STAC, json=body, timeout=60)
    r.raise_for_status()
    return r.json()["features"]


def build_satellite(aoi: Aoi, cfg=None, dates="2025-12-01T00:00:00Z/2026-03-15T00:00:00Z", max_cloud=3) -> dict:
    cfg = cfg or load_config()
    out = Path(cfg["paths"]["processed_dir"])
    hm = json.loads((out / "heightmap.json").read_text())
    w, h, t = grid(aoi, hm)
    dst_crs = f"EPSG:{aoi.epsg}"
    bounds = transform_bounds(dst_crs, "EPSG:4326", t.c, t.f - h * PX, t.c + w * PX, t.f, densify_pts=21)
    items = _stac_items(bounds, dates, max_cloud)
    if not items:
        raise DataIntegrityError("no Sentinel-2 scenes under the cloud limit for the AOI")
    items.sort(key=lambda i: i["properties"]["eo:cloud_cover"])
    rgb = np.zeros((3, h, w), dtype="uint8")
    filled = np.zeros((h, w), dtype=bool)
    used = []
    for it in items:
        if filled.all():
            break
        url = it["assets"]["visual"]["href"]
        tmp = np.zeros((3, h, w), dtype="uint8")
        with rasterio.open("/vsicurl/" + url) as src:
            reproject(rasterio.band(src, [1, 2, 3]), tmp, dst_transform=t, dst_crs=dst_crs,
                      resampling=Resampling.bilinear, src_nodata=0, dst_nodata=0)
        valid = (tmp.max(axis=0) > 0) & ~filled
        if valid.sum() == 0:
            continue
        rgb[:, valid] = tmp[:, valid]
        filled |= valid
        used.append({"id": it["id"], "datetime": it["properties"]["datetime"],
                     "cloud_cover": it["properties"]["eo:cloud_cover"], "url": url})
    cover = float(filled.mean())
    if cover < 0.999:
        raise DataIntegrityError(f"Sentinel-2 mosaic covers only {cover:.2%} of the AOI")
    with rasterio.open(out / "satellite.png", "w", driver="PNG", width=w, height=h, count=3, dtype="uint8") as png:
        png.write(rgb)
    meta = {"source": "Sentinel-2 L2A true colour (TCI) via Earth Search", "pixel_size_m": PX,
            "width_px": w, "height_px": h, "bbox_m": hm["bbox_m"], "scenes": used, "coverage": cover}
    (out / "satellite.json").write_text(json.dumps(meta, indent=2) + "\n")
    record_sources(out / "sources.json", [{
        "url": s["url"], "sha256": "streamed (COG)", "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "license": "Copernicus Sentinel data terms (free, full and open)",
        "attribution": f"Contains modified Copernicus Sentinel data {s['datetime'][:4]}"} for s in used])
    return meta
