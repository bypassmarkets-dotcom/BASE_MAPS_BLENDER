import copy
import json
from pathlib import Path

import pytest
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import unary_union

from pipeline.aoi import build_aoi, to_local, to_local_pt, to_wgs84, write_aoi_outputs
from pipeline.boundary import DataIntegrityError
from pipeline.config import load_config

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _load(name):
    with open(FIXTURES / name, encoding="utf-8") as fh:
        return json.load(fh)


DISTRICT = _load("geothai_4110.geojson")
SUBDISTRICTS = _load("geothai_4110_subdistricts.geojson")


def local_centroid(fc):
    c = unary_union([shape(f["geometry"]) for f in fc["features"]]).centroid
    return c.x, c.y


@pytest.fixture
def district_fc():
    return copy.deepcopy(DISTRICT)


@pytest.fixture
def subdistricts_fc():
    return copy.deepcopy(SUBDISTRICTS)


@pytest.fixture
def aoi(district_fc):
    return build_aoi(district_fc)


def test_epsg(aoi): assert aoi.epsg == 32648


def test_origin_is_centroid(aoi, district_fc):
    c = local_centroid(to_local(district_fc, aoi))
    assert abs(c[0]) < 1 and abs(c[1]) < 1


def test_extent_plausible(aoi):
    w, h = aoi.bbox_m[2]-aoi.bbox_m[0], aoi.bbox_m[3]-aoi.bbox_m[1]
    assert 37_000 + 6_000 < w < 40_000 + 6_000   # ราว 0.35° ที่ lat 17 บวก buffer 2 ข้าง
    assert 47_000 + 6_000 < h < 48_000 + 6_000


def test_roundtrip_wgs84(aoi): assert to_wgs84(to_local_pt((103.5, 17.0), aoi), aoi) == pytest.approx((103.5, 17.0), abs=1e-7)


def test_constants_come_from_config(aoi):
    proj = load_config()["projection"]
    assert proj == {"epsg": 32648, "buffer_m": 3000}
    assert aoi.buffer_m == 3000


def test_custom_buffer_widens_bbox(district_fc, aoi):
    wide = build_aoi(district_fc, buffer_m=5000)
    assert wide.buffer_m == 5000
    assert wide.bbox_m[2] - wide.bbox_m[0] == pytest.approx(aoi.bbox_m[2] - aoi.bbox_m[0] + 4000)
    assert (wide.origin_e, wide.origin_n) == (aoi.origin_e, aoi.origin_n)


def test_bbox_is_local_and_holds_district_with_buffer(aoi, district_fc):
    minx, miny, maxx, maxy = unary_union(
        [shape(f["geometry"]) for f in to_local(district_fc, aoi)["features"]]).bounds
    b = aoi.buffer_m
    assert aoi.bbox_m == pytest.approx([minx - b, miny - b, maxx + b, maxy + b])


def test_origin_is_utm_48n(aoi):
    # Wang Sam Mo lies near 103.5 E, 17.0 N, ~1.5 deg west of the zone's 105 E central meridian:
    # easting ~ 500 km - 160 km, northing ~ 1.88e6.
    assert 320_000 < aoi.origin_e < 350_000
    assert 1_850_000 < aoi.origin_n < 1_920_000


def test_bbox_wgs84_buffered_contains_district(aoi):
    lo_lon, lo_lat, hi_lon, hi_lat = aoi.bbox_wgs84_buffered
    assert lo_lon < 103.3165 - 0.02 and hi_lon > 103.6681 + 0.02
    assert lo_lat < 16.8031 - 0.02 and hi_lat > 17.2299 + 0.02
    assert hi_lon - lo_lon < 0.35 + 0.1 and hi_lat - lo_lat < 0.43 + 0.1


def test_to_local_keeps_properties_and_input(subdistricts_fc, aoi):
    before = copy.deepcopy(subdistricts_fc)
    local = to_local(subdistricts_fc, aoi)
    assert subdistricts_fc == before
    assert [f["properties"] for f in local["features"]] == [f["properties"] for f in before["features"]]
    assert local["features"][0]["geometry"]["type"] == before["features"][0]["geometry"]["type"]


def test_subdistricts_inside_bbox(subdistricts_fc, aoi):
    minx, miny, maxx, maxy = unary_union(
        [shape(f["geometry"]) for f in to_local(subdistricts_fc, aoi)["features"]]).bounds
    assert aoi.bbox_m[0] < minx and maxx < aoi.bbox_m[2]
    assert aoi.bbox_m[1] < miny and maxy < aoi.bbox_m[3]


@pytest.mark.parametrize("bad", [None, {}, {"type": "FeatureCollection", "features": []}])
def test_empty_district_rejected(bad):
    with pytest.raises(DataIntegrityError):
        build_aoi(bad)


def test_write_outputs(tmp_path, aoi, district_fc, subdistricts_fc):
    write_aoi_outputs(aoi, district_fc, subdistricts_fc, tmp_path)
    meta = json.loads((tmp_path / "aoi.json").read_text(encoding="utf-8"))
    assert meta == {"epsg": 32648, "origin_e": aoi.origin_e, "origin_n": aoi.origin_n,
                    "bbox_m": list(aoi.bbox_m), "buffer_m": 3000}
    raw = (tmp_path / "boundary_subdistricts.geojson").read_text(encoding="utf-8")
    assert "หนองกุงทับม้า" in raw and "วังสามหมอ" in raw
    district = json.loads((tmp_path / "boundary_district.geojson").read_text(encoding="utf-8"))
    assert district == to_local(district_fc, aoi)
    assert district["features"][0]["properties"]["name_th"] == "วังสามหมอ"


def test_negative_buffer_rejected(district_fc):
    with pytest.raises(ValueError, match="buffer_m"):
        build_aoi(district_fc, buffer_m=-1)


def test_zero_buffer_allowed(district_fc):
    assert build_aoi(district_fc, buffer_m=0).buffer_m == 0


def test_bbox_utm_is_absolute(aoi):
    o = (aoi.origin_e, aoi.origin_n, aoi.origin_e, aoi.origin_n)
    assert aoi.bbox_utm == pytest.approx(tuple(m + oo for m, oo in zip(aoi.bbox_m, o, strict=True)))
    # Independent check: a district-interior point projected straight to EPSG:32648 falls inside bbox_utm.
    e, n = Transformer.from_crs(4326, 32648, always_xy=True).transform(103.5, 17.0)
    assert aoi.bbox_utm[0] < e < aoi.bbox_utm[2] and aoi.bbox_utm[1] < n < aoi.bbox_utm[3]


_BAD_FCS = [None, {}, {"type": "FeatureCollection", "features": []}]


@pytest.mark.parametrize("which", ["district", "subdistricts"])
@pytest.mark.parametrize("bad", _BAD_FCS, ids=["none", "empty_dict", "empty_fc"])
def test_write_outputs_rejects_bad_input_before_writing(tmp_path, aoi, district_fc, subdistricts_fc, which, bad):
    fcs = {"district": district_fc, "subdistricts": subdistricts_fc, which: bad}
    with pytest.raises(DataIntegrityError, match=f"^{which} FeatureCollection"):
        write_aoi_outputs(aoi, fcs["district"], fcs["subdistricts"], tmp_path / "processed")
    assert list(tmp_path.iterdir()) == []
