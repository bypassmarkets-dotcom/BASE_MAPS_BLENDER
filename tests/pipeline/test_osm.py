import json
from pathlib import Path

import pytest

from pipeline.osm import build_query, classify

PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"


def test_classify_routes_tags_to_layers():
    els = [
        {"type": "way", "tags": {"highway": "primary", "ref": "227"}},
        {"type": "way", "tags": {"highway": "residential"}},
        {"type": "way", "tags": {"waterway": "river", "name": "ลำพันชาด"}},
        {"type": "way", "tags": {"natural": "water"}},
        {"type": "way", "tags": {"landuse": "forest"}},
        {"type": "way", "tags": {"landuse": "residential"}},
        {"type": "node", "tags": {"place": "town", "name": "วังสามหมอ"}},
        {"type": "way", "tags": {"building": "yes"}},
    ]
    out = classify(els)
    assert len(out["roads_major"]) == 1 and len(out["roads_local"]) == 1
    assert len(out["waterways"]) == 1 and len(out["water_bodies"]) == 1
    assert len(out["forest"]) == 1 and len(out["settlements"]) == 1 and len(out["places"]) == 1
    assert sum(map(len, out.values())) == 7  # the building is ignored


def test_query_uses_bbox_in_south_west_north_east_order():
    q = build_query((103.28, 16.77, 103.69, 17.25))
    assert "16.77,103.28,17.25,103.69" in q


@pytest.mark.skipif(not (PROCESSED / "osm_places.geojson").exists(), reason="processed data not present")
def test_processed_osm_contains_wang_sam_mo_town_and_highway_227():
    places = json.loads((PROCESSED / "osm_places.geojson").read_text(encoding="utf-8"))
    names = {f["properties"].get("name:th") or f["properties"].get("name") for f in places["features"]}
    assert any("วังสามหมอ" in (n or "") for n in names)
    roads = json.loads((PROCESSED / "osm_roads_major.geojson").read_text(encoding="utf-8"))
    assert any(str(f["properties"].get("ref", "")).split(";")[0] == "227" for f in roads["features"])
