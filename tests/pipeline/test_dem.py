import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
import requests

from pipeline import dem
from pipeline.aoi import build_aoi, to_local_pt, to_wgs84
from pipeline.boundary import DataIntegrityError
from pipeline.config import load_config
from pipeline.dem import build_heightmap, decode, fetch_dem_tiles, tile_names

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SOUTH = FIXTURES / "dem" / "synthetic_south.tif"
NORTH = FIXTURES / "dem" / "synthetic_north.tif"
NORTH_VOIDS = FIXTURES / "dem" / "synthetic_north_voids.tif"

_spec = importlib.util.spec_from_file_location("make_fixtures", FIXTURES / "dem" / "make_fixtures.py")
synth = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(synth)

AOI = build_aoi(json.loads((FIXTURES / "geothai_4110.geojson").read_text(encoding="utf-8")))

pytestmark = pytest.mark.filterwarnings("ignore::rasterio.errors.NotGeoreferencedWarning")


def _cfg(root):
    cfg = load_config()
    cfg["paths"]["raw_dir"] = str(root / "raw")
    cfg["paths"]["processed_dir"] = str(root / "processed")
    return cfg


def _read(cfg):
    with rasterio.open(Path(cfg["paths"]["processed_dir"]) / "heightmap.png") as src:
        return src.read(1)


def _centres(meta):
    """Local x/y of every output pixel centre; row 0 is the northern edge."""
    x = meta.bbox_m[0] + (np.arange(meta.width_px) + 0.5) * meta.pixel_size_m
    y = meta.bbox_m[3] - (np.arange(meta.height_px) + 0.5) * meta.pixel_size_m
    return np.meshgrid(x, y)


def bilinear_reference(tiles_north_to_south, meta, rows, cols):
    """Heights at output pixel centres, sampled straight from the source tiles without GDAL's warper."""
    arrays, transforms = [], []
    for path in tiles_north_to_south:
        with rasterio.open(path) as src:
            arrays.append(src.read(1).astype("float64"))
            transforms.append(src.transform)
    data, t = np.vstack(arrays), transforms[0]
    lon, lat = to_wgs84((meta.bbox_m[0] + (cols + 0.5) * meta.pixel_size_m,
                         meta.bbox_m[3] - (rows + 0.5) * meta.pixel_size_m), AOI)
    fc, fr = (lon - t.c) / t.a - 0.5, (lat - t.f) / t.e - 0.5
    c, r = np.floor(fc).astype(int), np.floor(fr).astype(int)
    dc, dr = fc - c, fr - r
    return (data[r, c] * (1 - dc) * (1 - dr) + data[r, c + 1] * dc * (1 - dr)
            + data[r + 1, c] * (1 - dc) * dr + data[r + 1, c + 1] * dc * dr)


def sample_pixels(meta, count=20000):
    """Random output pixels, plus every column of the rows around the tile edge."""
    rng = np.random.default_rng(1)
    seam_row = int((meta.bbox_m[3] - to_local_pt((103.5, synth.SEAM_LAT), AOI)[1]) / meta.pixel_size_m)
    band_rows, band_cols = np.meshgrid(np.arange(seam_row - 3, seam_row + 4), np.arange(meta.width_px))
    return (np.concatenate([rng.integers(0, meta.height_px, count), band_rows.ravel()]),
            np.concatenate([rng.integers(0, meta.width_px, count), band_cols.ravel()]))


def seam_row_delta(elev, meta, lat=synth.SEAM_LAT):
    """Largest step, in metres, between the two rows straddling a parallel, followed column by column."""
    y0 = to_local_pt((103.5, lat), AOI)[1]
    worst = 0.0
    for col in range(meta.width_px):
        lon = to_wgs84((meta.bbox_m[0] + (col + 0.5) * meta.pixel_size_m, y0), AOI)[0]
        y = to_local_pt((lon, lat), AOI)[1]
        row = int((meta.bbox_m[3] - y) / meta.pixel_size_m - 0.5)
        worst = max(worst, abs(float(elev[row + 1, col] - elev[row, col])))
    return worst


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    cfg = _cfg(tmp_path_factory.mktemp("dem"))
    meta = build_heightmap([SOUTH, NORTH], AOI, cfg=cfg)
    return meta, _read(cfg), cfg


def test_tiles_selected():
    assert {t.name for t in tile_names(AOI)} == {
        "Copernicus_DSM_COG_10_N16_00_E103_00_DEM", "Copernicus_DSM_COG_10_N17_00_E103_00_DEM"}


def test_tile_url():
    assert tile_names(AOI)[0].url == (
        "https://copernicus-dem-30m.s3.amazonaws.com/"
        "Copernicus_DSM_COG_10_N16_00_E103_00_DEM/Copernicus_DSM_COG_10_N16_00_E103_00_DEM.tif")


def test_grid_is_30m_and_covers_aoi(built):
    meta, arr, _ = built
    assert arr.dtype == np.uint16 and arr.shape == (meta.height_px, meta.width_px)
    assert meta.pixel_size_m == 30
    assert meta.bbox_m[0] == AOI.bbox_m[0] and meta.bbox_m[1] == AOI.bbox_m[1]
    assert 0 <= meta.bbox_m[2] - AOI.bbox_m[2] < 30 and 0 <= meta.bbox_m[3] - AOI.bbox_m[3] < 30
    assert meta.bbox_m[2] - meta.bbox_m[0] == pytest.approx(meta.width_px * 30)
    assert meta.bbox_m[3] - meta.bbox_m[1] == pytest.approx(meta.height_px * 30)


def test_json_matches_meta(built):
    meta, _, cfg = built
    data = json.loads((Path(cfg["paths"]["processed_dir"]) / "heightmap.json").read_text(encoding="utf-8"))
    assert set(data) == {"min_m", "max_m", "width_px", "height_px", "pixel_size_m", "bbox_m",
                         "voids_filled", "source"}
    assert data["max_m"] == meta.max_m and data["bbox_m"] == list(meta.bbox_m)
    assert data["voids_filled"] == 0 and data["source"] == "Copernicus DEM GLO-30"


def test_heights_are_georeferenced(built):
    """Every output pixel matches the source surface at its own location (catches shifts and flips)."""
    meta, arr, _ = built
    x, y = _centres(meta)
    lon, lat = to_wgs84((x, y), AOI)
    assert np.abs(decode(arr, meta) - synth.surface(lon, lat)).max() < 1.0


def test_matches_direct_sampling_of_the_tiles(built):
    """The reprojection must use the exact coordinate transform, not an approximation of it."""
    meta, arr, _ = built
    rows, cols = sample_pixels(meta)
    expected = bilinear_reference([NORTH, SOUTH], meta, rows, cols)
    assert np.abs(decode(arr[rows, cols], meta) - expected).max() < 0.02


def test_no_seam_at_17(built):
    meta, arr, _ = built
    assert seam_row_delta(decode(arr, meta), meta) < 5


def test_decode_roundtrip(built):
    meta, arr, _ = built
    assert arr.min() == 0 and arr.max() == 65535
    assert decode(arr, meta).min() == pytest.approx(meta.min_m, abs=0.01)
    assert decode(arr, meta).max() == pytest.approx(meta.max_m, abs=0.01)


def test_voids_filled(tmp_path):
    cfg = _cfg(tmp_path)
    meta = build_heightmap([SOUTH, NORTH_VOIDS], AOI, cfg=cfg)
    assert meta.voids_filled == 12 and meta.min_m > -100
    x, y = _centres(meta)
    assert np.abs(decode(_read(cfg), meta) - synth.surface(*to_wgs84((x, y), AOI))).max() < 5


@pytest.mark.parametrize("tiles", [[SOUTH], [NORTH], []])
def test_uncovered_aoi_is_rejected_not_interpolated(tmp_path, tiles):
    cfg = _cfg(tmp_path)
    with pytest.raises(DataIntegrityError, match="cover"):
        build_heightmap(tiles, AOI, cfg=cfg)
    assert not (Path(cfg["paths"]["processed_dir"]) / "heightmap.png").exists()


def test_too_many_voids_rejected(tmp_path):
    cfg = _cfg(tmp_path)
    cfg["dem"]["max_void_fraction"] = 0.0001
    with pytest.raises(DataIntegrityError, match="void"):
        build_heightmap([SOUTH, NORTH_VOIDS], AOI, cfg=cfg)


def test_unreadable_tile_rejected(tmp_path):
    bad = tmp_path / "bad.tif"
    bad.write_bytes(b"not a tiff")
    with pytest.raises(DataIntegrityError, match="bad.tif"):
        build_heightmap([SOUTH, bad], AOI, cfg=_cfg(tmp_path))


# --- fetch_dem_tiles with the network replaced ---

class _Resp:
    def __init__(self, body, status=200, length=None):
        self.body, self.status_code = body, status
        self.headers = {"Content-Length": str(len(body) if length is None else length)}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")

    def iter_content(self, chunk_size):
        yield self.body


def _serve(monkeypatch, **kwargs):
    calls = []

    def fake_get(url, stream, timeout):
        calls.append(url)
        return _Resp(kwargs.get("body", url.encode()), kwargs.get("status", 200), kwargs.get("length"))

    monkeypatch.setattr(dem.requests, "get", fake_get)
    return calls


def _sources(cfg):
    return json.loads((Path(cfg["paths"]["processed_dir"]) / "sources.json").read_text(encoding="utf-8"))


def test_fetch_writes_tiles_and_provenance(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    calls = _serve(monkeypatch)
    paths = fetch_dem_tiles(AOI, cfg=cfg)
    assert [p.name for p in paths] == [f"{t.name}.tif" for t in tile_names(AOI)]
    assert [p.read_bytes() for p in paths] == [u.encode() for u in calls]
    entry = {e["url"]: e for e in _sources(cfg)}[calls[0]]
    assert entry["sha256"] == hashlib.sha256(calls[0].encode()).hexdigest()
    assert entry["fetched_at"].endswith("Z")
    assert entry["attribution"].startswith("produced using Copernicus WorldDEM-30")
    assert "do not incur any liability" in entry["disclaimer"]


def test_fetch_reuses_verified_cache_only(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    calls = _serve(monkeypatch)
    paths = fetch_dem_tiles(AOI, cfg=cfg)
    first = _sources(cfg)
    fetch_dem_tiles(AOI, cfg=cfg)
    assert len(calls) == 2 and _sources(cfg) == first  # cached: same download date, no new request
    paths[0].write_bytes(b"corrupted")
    fetch_dem_tiles(AOI, cfg=cfg)
    assert len(calls) == 3 and paths[0].read_bytes() == calls[0].encode()


@pytest.mark.parametrize("response", [{"status": 404}, {"length": 10_000}])
def test_fetch_failure_stops_and_leaves_nothing(tmp_path, monkeypatch, response):
    cfg = _cfg(tmp_path)
    _serve(monkeypatch, **response)
    with pytest.raises(DataIntegrityError, match="N16_00_E103_00"):
        fetch_dem_tiles(AOI, cfg=cfg)
    assert list((tmp_path / "raw" / "dem").iterdir()) == []
    assert not (tmp_path / "processed" / "sources.json").exists()


@pytest.mark.network
def test_real_relief_sanity(tmp_path):
    cfg = _cfg(tmp_path)
    south, north = fetch_dem_tiles(AOI, cfg=cfg)
    meta = build_heightmap([south, north], AOI, cfg=cfg)
    # Observed on the first real run, see docs/DATA_SOURCES.md.
    assert meta.min_m == pytest.approx(158.32, abs=0.5)
    assert meta.max_m == pytest.approx(671.64, abs=0.5)
    assert meta.voids_filled == 0
    # Compare against the raw tiles, including every column across the 17 N tile edge.
    rows, cols = sample_pixels(meta)
    expected = bilinear_reference([north, south], meta, rows, cols)
    assert np.abs(decode(_read(cfg)[rows, cols], meta) - expected).max() < 0.02
