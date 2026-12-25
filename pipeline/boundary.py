"""Fetch and verify the GeoThai administrative boundaries of district 4110.

The boundaries come only from the release pinned in config; any failure raises
DataIntegrityError so the pipeline stops instead of continuing with substitute data.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

from pipeline.config import load_config


class DataIntegrityError(Exception):
    """Source data is missing, unpinned or does not match the expected boundaries."""


def bbox(fc: dict) -> tuple[float, float, float, float]:
    """(min_lon, min_lat, max_lon, max_lat) over every coordinate of a FeatureCollection."""
    xs, ys = [], []

    def walk(coords):
        if isinstance(coords[0], (int, float)):
            xs.append(coords[0])
            ys.append(coords[1])
        else:
            for c in coords:
                walk(c)

    for feature in fc["features"]:
        walk(feature["geometry"]["coordinates"])
    if not xs:
        raise DataIntegrityError("FeatureCollection has no coordinates")
    return min(xs), min(ys), max(xs), max(ys)


def fetch_boundaries(cfg: dict) -> tuple[dict, dict]:
    """Download the pinned districts/subdistricts files, keep the raw bytes and provenance,
    and return (district_fc, subdistricts_fc) in WGS 84 filtered to the configured district."""
    b = cfg["boundaries"]
    code = cfg["area"]["district_code"]
    if f"@{b['release']}/" not in b["base_url"]:
        raise DataIntegrityError(f"boundaries base_url {b['base_url']!r} is not pinned to release {b['release']}")

    raw_dir = Path(cfg["paths"]["raw_dir"]) / "geothai"
    raw_dir.mkdir(parents=True, exist_ok=True)
    fcs, sources = [], []
    for filename, key in ((b["districts_file"], "code"), (b["subdistricts_file"], "district_code")):
        url = b["base_url"] + filename
        try:
            resp = requests.get(url, timeout=b["timeout_s"])
            resp.raise_for_status()
            fc = json.loads(resp.content.decode("utf-8"))
        except (requests.RequestException, ValueError) as exc:
            raise DataIntegrityError(f"could not fetch {filename} from {url}: {exc}") from exc
        (raw_dir / filename).write_bytes(resp.content)
        sources.append({
            "url": url,
            "sha256": hashlib.sha256(resp.content).hexdigest(),
            "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "license": b["license"],
            "attribution": b["attribution"],
        })
        fcs.append({
            "type": "FeatureCollection",
            "features": [f for f in fc["features"] if f["properties"].get(key) == code],
        })

    _record_sources(Path(cfg["paths"]["processed_dir"]) / "sources.json", sources)
    return fcs[0], fcs[1]


def _record_sources(path: Path, entries: list[dict]) -> None:
    """Upsert entries by url into sources.json, keeping entries other pipeline steps wrote."""
    existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    urls = {e["url"] for e in entries}
    merged = [e for e in existing if e["url"] not in urls] + entries
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def verify_boundaries(district_fc: dict, subdistricts_fc: dict, cfg: dict | None = None) -> None:
    """Raise DataIntegrityError unless the data is exactly district 4110 and its six subdistricts."""
    area = (cfg or load_config())["area"]
    code = area["district_code"]

    features = district_fc.get("features", [])
    if len(features) != 1:
        raise DataIntegrityError(f"expected 1 district feature, got {len(features)}")
    props = features[0]["properties"]
    if props.get("code") != code or props.get("province_code") != area["province_code"]:
        raise DataIntegrityError(
            f"district is {props.get('code')!r} in province {props.get('province_code')!r}, expected {code}")
    if props.get("name_th") != area["district_name_th"]:
        raise DataIntegrityError(f"district name_th is {props.get('name_th')!r}, expected {area['district_name_th']!r}")

    tol = area["bbox_tolerance_deg"]
    got = bbox(district_fc)
    if any(abs(g - e) > tol for g, e in zip(got, area["expected_bbox"])):
        raise DataIntegrityError(f"district bbox {got} differs from expected {tuple(area['expected_bbox'])}")

    expected = area["subdistricts"]
    got_names = {f["properties"].get("code"): f["properties"].get("name_th") for f in subdistricts_fc.get("features", [])}
    if len(subdistricts_fc.get("features", [])) != len(expected) or got_names != expected:
        missing = sorted(set(expected) - set(got_names))
        extra = sorted(set(got_names) - set(expected))
        raise DataIntegrityError(
            f"subdistricts do not match: missing {missing}, unexpected {extra}, names {got_names}")
    for f in subdistricts_fc["features"]:
        if f["properties"].get("district_code") != code:
            raise DataIntegrityError(f"subdistrict {f['properties'].get('code')} is not in district {code}")
