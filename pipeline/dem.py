"""Copernicus GLO-30 DEM to a 16-bit heightmap on a UTM grid.

Heights are the real DEM values; vertical exaggeration belongs to the Blender side.
The grid is pixel-is-area: bbox_m is the outer edge of the pixels, row 0 is the
northern edge and each value belongs to its pixel centre. GLO-30 is a surface
model, so heights include tree canopy and buildings.
"""
import hashlib
import json
import math
import os
import warnings
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.errors import NotGeoreferencedWarning, RasterioError
from rasterio.fill import fillnodata
from rasterio.merge import merge
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform_bounds
from shapely.geometry import box
from shapely.ops import unary_union

from pipeline.aoi import Aoi
from pipeline.boundary import DataIntegrityError, record_sources
from pipeline.config import load_config

LEVELS = 65535


@dataclass(frozen=True)
class Tile:
    name: str
    url: str


@dataclass(frozen=True)
class HeightmapMeta:
    min_m: float
    max_m: float
    width_px: int
    height_px: int
    pixel_size_m: float
    bbox_m: tuple[float, float, float, float]  # local metres; covers Aoi.bbox_m
    voids_filled: int  # source DEM pixels around the AOI that were interpolated
    source: str


def _grid(aoi: Aoi, pixel_size_m: float):
    """(width, height, transform) of the output grid, anchored at the AOI's south-west corner."""
    minx, miny, maxx, maxy = aoi.bbox_m
    width = math.ceil((maxx - minx) / pixel_size_m)
    height = math.ceil((maxy - miny) / pixel_size_m)
    transform = from_origin(aoi.origin_e + minx, aoi.origin_n + miny + height * pixel_size_m,
                            pixel_size_m, pixel_size_m)
    return width, height, transform


def _footprint_wgs84(aoi: Aoi, pixel_size_m: float):
    width, height, t = _grid(aoi, pixel_size_m)
    return transform_bounds(f"EPSG:{aoi.epsg}", "EPSG:4326", t.c, t.f - height * pixel_size_m,
                            t.c + width * pixel_size_m, t.f, densify_pts=21)


def tile_names(aoi: Aoi, cfg: dict | None = None) -> list[Tile]:
    """The 1x1 degree tiles (named by their south-west corner) under the heightmap grid."""
    d = (cfg or load_config())["dem"]
    west, south, east, north = _footprint_wgs84(aoi, d["pixel_size_m"])
    tiles = []
    for lat in range(math.floor(south), math.floor(north) + 1):
        for lon in range(math.floor(west), math.floor(east) + 1):
            name = d["tile_name"].format(lat=f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}",
                                         lon=f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}")
            tiles.append(Tile(name, f"{d['base_url']}{name}/{name}.tif"))
    return tiles


def _sha256(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _download(url: str, path: Path, timeout: float) -> None:
    part = path.with_suffix(".part")
    try:
        with requests.get(url, stream=True, timeout=timeout) as resp:
            resp.raise_for_status()
            with open(part, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=1 << 20):
                    fh.write(chunk)
            expected = resp.headers.get("Content-Length")
            if expected is not None and part.stat().st_size != int(expected):
                raise DataIntegrityError(
                    f"incomplete download of {url}: {part.stat().st_size} of {expected} bytes")
        os.replace(part, path)
    except (requests.RequestException, OSError) as exc:
        raise DataIntegrityError(f"could not fetch DEM tile {url}: {exc}") from exc
    finally:
        part.unlink(missing_ok=True)


def fetch_dem_tiles(aoi: Aoi, cfg: dict | None = None) -> list[Path]:
    """Download the tiles under the AOI to <raw_dir>/dem and record them in sources.json.

    A cached tile is reused only while its sha256 still matches sources.json.
    """
    cfg = cfg or load_config()
    d = cfg["dem"]
    raw_dir = Path(cfg["paths"]["raw_dir"]) / "dem"
    raw_dir.mkdir(parents=True, exist_ok=True)
    sources_path = Path(cfg["paths"]["processed_dir"]) / "sources.json"
    known = {}
    if sources_path.exists():
        known = {e["url"]: e["sha256"] for e in json.loads(sources_path.read_text(encoding="utf-8"))}

    paths = []
    for tile in tile_names(aoi, cfg):
        path = raw_dir / f"{tile.name}.tif"
        if not (path.exists() and known.get(tile.url) == _sha256(path)):
            _download(tile.url, path, d["timeout_s"])
            record_sources(sources_path, [{
                "url": tile.url,
                "sha256": _sha256(path),
                "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "license": d["license"],
                "attribution": d["attribution"],
                "disclaimer": d["disclaimer"],
            }])
        paths.append(path)
    return paths


def _mosaic(tiles, footprint):
    """Merge the tiles around `footprint` (WGS 84) on their own pixel grid, so nothing is resampled yet."""
    sources = []
    try:
        for tile in tiles:
            try:
                sources.append(rasterio.open(tile))
            except RasterioError as exc:
                raise DataIntegrityError(f"could not read DEM tile {tile}: {exc}") from exc
            if sources[-1].crs is None or sources[-1].crs.to_epsg() != 4326:
                raise DataIntegrityError(f"DEM tile {tile} is not in EPSG:4326: {sources[-1].crs}")

        margin = 2 * sources[0].res[0] if sources else 0  # neighbours for bilinear resampling
        west, south, east, north = (footprint[0] - margin, footprint[1] - margin,
                                    footprint[2] + margin, footprint[3] + margin)
        covered = unary_union([box(*s.bounds) for s in sources]).buffer(1e-9)
        if not covered.covers(box(west, south, east, north)):
            raise DataIntegrityError(
                f"DEM tiles {[Path(t).name for t in tiles]} do not cover the AOI {footprint}")

        t = sources[0].transform
        xres, yres = t.a, -t.e
        snapped = (t.c + math.floor((west - t.c) / xres) * xres, t.f + math.floor((south - t.f) / yres) * yres,
                   t.c + math.ceil((east - t.c) / xres) * xres, t.f + math.ceil((north - t.f) / yres) * yres)
        try:
            data, transform = merge(sources, bounds=snapped, res=(xres, yres), nodata=np.nan, dtype="float32")
        except RasterioError as exc:
            raise DataIntegrityError(f"could not mosaic DEM tiles {[str(x) for x in tiles]}: {exc}") from exc
        return data[0], transform
    finally:
        for source in sources:
            source.close()


def _fill_voids(data: np.ndarray, d: dict) -> tuple[np.ndarray, int]:
    """Interpolate void pixels before any resampling can smear them into their neighbours."""
    void = ~np.isfinite(data) | (data < d["void_below_m"])
    count = int(void.sum())
    if count > d["max_void_fraction"] * data.size:
        raise DataIntegrityError(
            f"DEM has {count} void pixels of {data.size}, more than the {d['max_void_fraction']:.2%} allowed")
    if count:
        placeholder = d["void_below_m"] - 1
        data = fillnodata(np.where(void, placeholder, data).astype("float32"), mask=(~void).astype("uint8"))
        if (data < d["void_below_m"]).any():
            raise DataIntegrityError("DEM has a void too large to interpolate")
    return data, count


def build_heightmap(tiles, aoi: Aoi, pixel_size_m: float | None = None, cfg: dict | None = None) -> HeightmapMeta:
    """Mosaic, fill voids, reproject to the AOI grid and write heightmap.png and heightmap.json.

    The PNG maps min_m..max_m linearly onto 0..65535; see decode().
    """
    cfg = cfg or load_config()
    d = cfg["dem"]
    if pixel_size_m is None:
        pixel_size_m = d["pixel_size_m"]

    data, src_transform = _mosaic(tiles, _footprint_wgs84(aoi, pixel_size_m))
    data, voids_filled = _fill_voids(data, d)

    width, height, dst_transform = _grid(aoi, pixel_size_m)
    elevation = np.full((height, width), np.nan, dtype="float32")
    reproject(data, elevation, src_transform=src_transform, src_crs="EPSG:4326",
              dst_transform=dst_transform, dst_crs=f"EPSG:{aoi.epsg}", dst_nodata=np.nan,
              resampling=Resampling.bilinear,
              tolerance=0)  # GDAL's default approximates the transform: up to ~2 m height error here
    if not np.isfinite(elevation).all():
        raise DataIntegrityError("reprojected DEM has pixels without data inside the AOI")
    min_m, max_m = float(elevation.min()), float(elevation.max())
    if max_m <= min_m:
        raise DataIntegrityError(f"DEM is flat at {min_m} m; this is not real terrain")

    minx, miny = aoi.bbox_m[0], aoi.bbox_m[1]
    meta = HeightmapMeta(
        min_m=min_m, max_m=max_m, width_px=width, height_px=height, pixel_size_m=pixel_size_m,
        bbox_m=(minx, miny, minx + width * pixel_size_m, miny + height * pixel_size_m),
        voids_filled=voids_filled, source=d["source"])
    encoded = np.rint((elevation.astype("float64") - min_m) / (max_m - min_m) * LEVELS).astype("uint16")

    out = Path(cfg["paths"]["processed_dir"])
    out.mkdir(parents=True, exist_ok=True)
    part = out / "heightmap.png.part"
    with rasterio.Env(GDAL_PAM_ENABLED=False), warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)  # georeference lives in heightmap.json
        with rasterio.open(part, "w", driver="PNG", width=width, height=height, count=1, dtype="uint16") as png:
            png.write(encoded, 1)
    os.replace(part, out / "heightmap.png")
    (out / "heightmap.json").write_text(json.dumps(asdict(meta), indent=2) + "\n", encoding="utf-8")
    return meta


def decode(arr: np.ndarray, meta: HeightmapMeta) -> np.ndarray:
    """Heightmap values back to metres above the DEM's vertical datum."""
    return meta.min_m + arr.astype("float64") / LEVELS * (meta.max_m - meta.min_m)
