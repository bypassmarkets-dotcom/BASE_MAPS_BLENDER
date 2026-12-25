import copy
import hashlib
import json
from pathlib import Path

import pytest
import requests

from pipeline import boundary
from pipeline.boundary import DataIntegrityError, bbox, fetch_boundaries, verify_boundaries
from pipeline.config import load_config

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _load(name):
    with open(FIXTURES / name, encoding="utf-8") as fh:
        return json.load(fh)


DISTRICT = _load("geothai_4110.geojson")
SIX_SUBDISTRICTS = _load("geothai_4110_subdistricts.geojson")


def fc_with_code(code):
    fc = copy.deepcopy(DISTRICT)
    fc["features"][0]["properties"]["code"] = code
    return fc


@pytest.fixture
def district_fc():
    return copy.deepcopy(DISTRICT)


@pytest.fixture
def subdistricts_fc():
    return copy.deepcopy(SIX_SUBDISTRICTS)


def test_district_identity(district_fc):
    f = district_fc["features"]
    assert len(f) == 1
    assert f[0]["properties"]["code"] == "4110"
    assert f[0]["properties"]["name_th"] == "วังสามหมอ"


def test_district_bbox(district_fc):
    assert bbox(district_fc) == pytest.approx((103.3165, 16.8031, 103.6681, 17.2299), abs=1e-4)


def test_six_subdistricts(subdistricts_fc):
    assert sorted(p["properties"]["code"] for p in subdistricts_fc["features"]) == \
        ["411001", "411002", "411003", "411004", "411005", "411006"]


def test_wrong_release_rejected():
    with pytest.raises(DataIntegrityError):
        verify_boundaries(fc_with_code("4109"), SIX_SUBDISTRICTS)


def test_fixtures_pass_verification(district_fc, subdistricts_fc):
    verify_boundaries(district_fc, subdistricts_fc)


def test_missing_subdistrict_rejected(district_fc, subdistricts_fc):
    subdistricts_fc["features"].pop()
    with pytest.raises(DataIntegrityError, match="411006"):
        verify_boundaries(district_fc, subdistricts_fc)


def test_shifted_geometry_rejected(district_fc, subdistricts_fc):
    ring = district_fc["features"][0]["geometry"]["coordinates"][0]
    district_fc["features"][0]["geometry"]["coordinates"][0] = [[x + 0.01, y] for x, y in ring]
    with pytest.raises(DataIntegrityError, match="bbox"):
        verify_boundaries(district_fc, subdistricts_fc)


def test_config_pins_release():
    cfg = load_config()
    b = cfg["boundaries"]
    assert b["release"] == "v2026.12.7"
    assert b["base_url"] == "https://cdn.jsdelivr.net/gh/GeoThai/boundaries@v2026.12.7/"
    assert cfg["area"]["district_code"] == "4110"


# --- fetch_boundaries with the network replaced by the real-release fixtures ---

def _national(fc, extra_code):
    """A national-style file: the 4110 features plus one feature of another district."""
    other = copy.deepcopy(fc["features"][0])
    other["properties"]["code"] = extra_code
    other["properties"]["district_code"] = extra_code[:4]
    return {"type": "FeatureCollection", "features": fc["features"] + [other]}


class _Resp:
    def __init__(self, body, status=200):
        self.content = body
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


@pytest.fixture
def cfg(tmp_path):
    cfg = load_config()
    cfg["paths"]["raw_dir"] = str(tmp_path / "raw")
    cfg["paths"]["processed_dir"] = str(tmp_path / "processed")
    return cfg


@pytest.fixture
def fake_cdn(monkeypatch):
    bodies = {
        "districts.geojson": json.dumps(_national(DISTRICT, "4109"), ensure_ascii=False).encode("utf-8"),
        "subdistricts.geojson": json.dumps(_national(SIX_SUBDISTRICTS, "410901"), ensure_ascii=False).encode("utf-8"),
    }
    calls = []

    def fake_get(url, timeout):
        calls.append(url)
        return _Resp(bodies[url.rsplit("/", 1)[1]])

    monkeypatch.setattr(boundary.requests, "get", fake_get)
    return bodies, calls


def test_fetch_filters_to_district_and_uses_pinned_url(cfg, fake_cdn):
    _, calls = fake_cdn
    district_fc, subdistricts_fc = fetch_boundaries(cfg)
    assert calls == [
        "https://cdn.jsdelivr.net/gh/GeoThai/boundaries@v2026.12.7/districts.geojson",
        "https://cdn.jsdelivr.net/gh/GeoThai/boundaries@v2026.12.7/subdistricts.geojson",
    ]
    assert [f["properties"]["code"] for f in district_fc["features"]] == ["4110"]
    assert len(subdistricts_fc["features"]) == 6
    verify_boundaries(district_fc, subdistricts_fc)


def test_fetch_writes_raw_and_sources(cfg, fake_cdn):
    bodies, _ = fake_cdn
    fetch_boundaries(cfg)
    raw = Path(cfg["paths"]["raw_dir"]) / "geothai"
    assert (raw / "districts.geojson").read_bytes() == bodies["districts.geojson"]
    sources = json.loads((Path(cfg["paths"]["processed_dir"]) / "sources.json").read_text(encoding="utf-8"))
    by_url = {s["url"]: s for s in sources}
    entry = by_url["https://cdn.jsdelivr.net/gh/GeoThai/boundaries@v2026.12.7/districts.geojson"]
    assert entry["sha256"] == hashlib.sha256(bodies["districts.geojson"]).hexdigest()
    assert entry["license"] == "CC-BY-3.0-IGO"
    assert entry["fetched_at"].endswith("Z")
    assert len(sources) == 2


def test_fetch_keeps_other_sources_and_replaces_its_own(cfg, fake_cdn):
    processed = Path(cfg["paths"]["processed_dir"])
    processed.mkdir(parents=True)
    other = {"url": "s3://copernicus-dem-30m/x.tif", "sha256": "abc", "fetched_at": "2026-01-01T00:00:00Z", "license": "x"}
    (processed / "sources.json").write_text(json.dumps([other]), encoding="utf-8")
    fetch_boundaries(cfg)
    fetch_boundaries(cfg)
    sources = json.loads((processed / "sources.json").read_text(encoding="utf-8"))
    assert len(sources) == 3
    assert other in sources


def test_fetch_keeps_thai_names_intact(cfg, fake_cdn):
    _, subdistricts_fc = fetch_boundaries(cfg)
    names = {f["properties"]["code"]: f["properties"]["name_th"] for f in subdistricts_fc["features"]}
    assert names["411006"] == "วังสามหมอ"
    assert names["411001"] == "หนองกุงทับม้า"


def test_fetch_http_failure_stops(cfg, monkeypatch):
    monkeypatch.setattr(boundary.requests, "get", lambda url, timeout: _Resp(b"", 404))
    with pytest.raises(DataIntegrityError, match="districts.geojson"):
        fetch_boundaries(cfg)
    assert not (Path(cfg["paths"]["processed_dir"]) / "sources.json").exists()


def test_fetch_refuses_unpinned_url(cfg):
    cfg["boundaries"]["base_url"] = "https://cdn.jsdelivr.net/gh/GeoThai/boundaries/"
    with pytest.raises(DataIntegrityError, match="v2026.12.7"):
        fetch_boundaries(cfg)


@pytest.mark.network
def test_pinned_release_from_network(cfg):
    district_fc, subdistricts_fc = fetch_boundaries(cfg)
    verify_boundaries(district_fc, subdistricts_fc)
