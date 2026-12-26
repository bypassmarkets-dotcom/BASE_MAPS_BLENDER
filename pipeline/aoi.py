"""Area of interest: project district 4110 to UTM 48N with the scene origin at its centroid.

Local coordinates are metres in the working CRS with the origin subtracted, so
1 Blender unit = 1 m and the district centroid sits at (0, 0). `Aoi.bbox_m` is in
these local metres; `Aoi.bbox_utm` gives the same bounds in absolute EPSG coordinates.
"""
import copy
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import unary_union

from pipeline.boundary import DataIntegrityError, bbox
from pipeline.config import load_config

WGS84 = 4326


@dataclass(frozen=True)
class Aoi:
    epsg: int
    origin_e: float  # easting of the district centroid in `epsg`
    origin_n: float  # northing of the district centroid in `epsg`
    bbox_m: tuple[float, float, float, float]  # buffered extent, local metres (origin subtracted)
    buffer_m: float
    bbox_wgs84_buffered: tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)

    @property
    def bbox_utm(self) -> tuple[float, float, float, float]:
        """bbox_m in absolute `epsg` coordinates (origin added back)."""
        minx, miny, maxx, maxy = self.bbox_m
        return (minx + self.origin_e, miny + self.origin_n, maxx + self.origin_e, maxy + self.origin_n)


@cache
def _transformer(src: int, dst: int) -> Transformer:
    return Transformer.from_crs(src, dst, always_xy=True)


def _map_coords(coords, fn):
    if isinstance(coords[0], (int, float)):
        return list(fn(coords[0], coords[1]))
    return [_map_coords(c, fn) for c in coords]


def _project_fc(fc: dict, fn) -> dict:
    out = copy.deepcopy(fc)
    for feature in out["features"]:
        geom = feature["geometry"]
        geom["coordinates"] = _map_coords(geom["coordinates"], fn)
    return out


def _require_features(fc: dict | None, label: str) -> None:
    if not fc or not fc.get("features"):
        raise DataIntegrityError(f"{label} FeatureCollection is empty or missing; refusing to continue without real boundaries")


def build_aoi(district_fc: dict, buffer_m: float | None = None, cfg: dict | None = None) -> Aoi:
    """Aoi of the district: origin at its projected centroid, bbox grown by buffer_m on every side.

    buffer_m and the EPSG code default to [projection] in config/project.toml.
    """
    _require_features(district_fc, "district")
    proj = (cfg or load_config())["projection"]
    epsg = proj["epsg"]
    if buffer_m is None:
        buffer_m = proj["buffer_m"]
    if buffer_m < 0:
        raise ValueError(f"buffer_m must be >= 0, got {buffer_m}")

    fwd = _transformer(WGS84, epsg)
    projected = _project_fc(district_fc, fwd.transform)
    centroid = unary_union([shape(f["geometry"]) for f in projected["features"]]).centroid
    origin_e, origin_n = centroid.x, centroid.y

    minx, miny, maxx, maxy = bbox(projected)
    abs_buffered = (minx - buffer_m, miny - buffer_m, maxx + buffer_m, maxy + buffer_m)
    bbox_wgs84 = _transformer(epsg, WGS84).transform_bounds(*abs_buffered, densify_pts=21)
    return Aoi(
        epsg=epsg,
        origin_e=origin_e,
        origin_n=origin_n,
        bbox_m=(abs_buffered[0] - origin_e, abs_buffered[1] - origin_n,
                abs_buffered[2] - origin_e, abs_buffered[3] - origin_n),
        buffer_m=buffer_m,
        bbox_wgs84_buffered=tuple(bbox_wgs84),
    )


def to_local_pt(lonlat: tuple[float, float], aoi: Aoi) -> tuple[float, float]:
    """WGS 84 (lon, lat) -> local metres (x, y)."""
    e, n = _transformer(WGS84, aoi.epsg).transform(*lonlat)
    return e - aoi.origin_e, n - aoi.origin_n


def to_wgs84(xy: tuple[float, float], aoi: Aoi) -> tuple[float, float]:
    """Local metres (x, y) -> WGS 84 (lon, lat)."""
    return _transformer(aoi.epsg, WGS84).transform(xy[0] + aoi.origin_e, xy[1] + aoi.origin_n)


def to_local(fc: dict, aoi: Aoi) -> dict:
    """Copy of a WGS 84 FeatureCollection in local metres; properties are left unchanged."""
    return _project_fc(fc, lambda lon, lat: to_local_pt((lon, lat), aoi))


def write_aoi_outputs(aoi: Aoi, district_fc: dict, subdistricts_fc: dict, out_dir) -> None:
    """Write aoi.json, boundary_district.geojson and boundary_subdistricts.geojson to out_dir.

    Both FeatureCollections are validated and all payloads built before anything is written,
    so bad input raises DataIntegrityError and leaves no partial set behind.
    """
    _require_features(district_fc, "district")
    _require_features(subdistricts_fc, "subdistricts")
    meta = {"epsg": aoi.epsg, "origin_e": aoi.origin_e, "origin_n": aoi.origin_n,
            "bbox_m": list(aoi.bbox_m), "buffer_m": aoi.buffer_m}
    payloads = (("aoi.json", meta),
                ("boundary_district.geojson", to_local(district_fc, aoi)),
                ("boundary_subdistricts.geojson", to_local(subdistricts_fc, aoi)))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in payloads:
        (out / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
