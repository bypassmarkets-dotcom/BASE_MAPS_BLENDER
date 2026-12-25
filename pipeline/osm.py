"""OpenStreetMap layers for the AOI, fetched from the Overpass API.

Every layer is written as a local-metre FeatureCollection carrying `source` and
`fetched_at`. A failed request or an empty required layer raises DataIntegrityError
and nothing is written, so later stages never see substitute data.
"""
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from pipeline.aoi import Aoi, to_local_pt
from pipeline.boundary import DataIntegrityError, record_sources
from pipeline.config import load_config

LAYERS = ("roads_major", "roads_local", "waterways", "water_bodies",
          "forest", "agriculture", "settlements", "places")
MAJOR = {"motorway", "trunk", "primary", "secondary",
         "motorway_link", "trunk_link", "primary_link", "secondary_link"}
LOCAL = {"tertiary", "tertiary_link", "unclassified", "residential", "track"}
WATERWAY = {"river", "stream", "canal"}
AGRI = {"farmland", "orchard", "paddy", "plantation", "meadow"}
PLACES = {"town", "village", "hamlet", "suburb"}
ENDPOINTS = ("https://maps.mail.ru/osm/tools/overpass/api/interpreter",
             "https://overpass-api.de/api/interpreter",
             "https://overpass.kumi.systems/api/interpreter")


def build_query(bbox_wgs84) -> str:
    w, s, e, n = bbox_wgs84
    b = f"{s},{w},{n},{e}"
    return f"""[out:json][timeout:180];
(
  way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|track)(_link)?$"]({b});
  way["waterway"~"^(river|stream|canal)$"]({b});
  way["natural"="water"]({b}); relation["natural"="water"]({b});
  way["landuse"="reservoir"]({b}); way["water"]({b});
  way["landuse"="forest"]({b}); way["natural"="wood"]({b});
  relation["landuse"="forest"]({b}); relation["natural"="wood"]({b});
  way["landuse"~"^(farmland|orchard|paddy|plantation|meadow)$"]({b});
  way["landuse"="residential"]({b});
  node["place"~"^(town|village|hamlet|suburb)$"]({b});
);
out geom tags;"""


def _overpass(query: str, timeout_s: float = 240) -> dict:
    last = None
    for attempt in range(3):
        url = ENDPOINTS[attempt % len(ENDPOINTS)]
        try:
            r = requests.post(url, data={"data": query}, timeout=timeout_s,
                              headers={"User-Agent": "BASE_MAPS_BLENDER/0.1"})
            r.raise_for_status()
            data = r.json()
            data["_endpoint"] = url
            data["_raw"] = r.content
            return data
        except (requests.RequestException, ValueError) as exc:
            last = exc
            time.sleep(5 * (attempt + 1))
    raise requests.Timeout(f"Overpass failed after 3 attempts: {last}")


def _layer_of(tags: dict, kind: str) -> str | None:
    if kind == "node":
        return "places" if tags.get("place") in PLACES else None
    hw = tags.get("highway")
    if hw in MAJOR:
        return "roads_major"
    if hw in LOCAL:
        return "roads_local"
    if tags.get("waterway") in WATERWAY:
        return "waterways"
    if tags.get("natural") == "water" or tags.get("landuse") == "reservoir" or "water" in tags:
        return "water_bodies"
    if tags.get("landuse") == "forest" or tags.get("natural") == "wood":
        return "forest"
    if tags.get("landuse") in AGRI:
        return "agriculture"
    if tags.get("landuse") == "residential":
        return "settlements"
    return None


def classify(elements: list[dict]) -> dict[str, list[dict]]:
    out = {k: [] for k in LAYERS}
    for el in elements:
        layer = _layer_of(el.get("tags", {}), el["type"])
        if layer:
            out[layer].append(el)
    return out


def _ring(geom, aoi):
    return [list(to_local_pt((p["lon"], p["lat"]), aoi)) for p in geom]


def _feature(el: dict, layer: str, aoi: Aoi) -> dict | None:
    tags = el.get("tags", {})
    props = {"osm_id": f"{el['type']}/{el['id']}", **{k: v for k, v in tags.items()
             if k in ("name", "name:th", "name:en", "highway", "waterway", "landuse",
                      "natural", "place", "ref", "surface", "lanes", "width")}}
    if el["type"] == "node":
        return {"type": "Feature", "properties": props,
                "geometry": {"type": "Point", "coordinates": list(to_local_pt((el["lon"], el["lat"]), aoi))}}
    areal = layer in ("water_bodies", "forest", "agriculture", "settlements")
    if el["type"] == "way":
        g = el.get("geometry") or []
        if len(g) < 2:
            return None
        coords = _ring(g, aoi)
        if areal:
            if coords[0] != coords[-1] or len(coords) < 4:
                return None
            return {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [coords]}}
        return {"type": "Feature", "properties": props, "geometry": {"type": "LineString", "coordinates": coords}}
    # relation: keep closed outer member ways as polygons (inner holes ignored for this LOD)
    polys = []
    for m in el.get("members", []):
        if m.get("role") == "outer" and m.get("geometry"):
            c = _ring(m["geometry"], aoi)
            if len(c) >= 4 and c[0] == c[-1]:
                polys.append([c])
    if not polys:
        return None
    return {"type": "Feature", "properties": props, "geometry": {"type": "MultiPolygon", "coordinates": polys}}


def fetch_osm(aoi: Aoi, cfg: dict | None = None, optional_layers=("settlements",)) -> dict[str, dict]:
    cfg = cfg or load_config()
    query = build_query(aoi.bbox_wgs84_buffered)
    try:
        data = _overpass(query)
    except requests.RequestException as exc:
        raise DataIntegrityError(f"Overpass request failed for all OSM layers: {exc}") from exc
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    groups = classify(data.get("elements", []))
    layers = {}
    for name in LAYERS:
        feats = [f for f in (_feature(el, name, aoi) for el in groups[name]) if f]
        if not feats and name not in optional_layers:
            raise DataIntegrityError(f"OSM layer {name} is empty for the AOI; refusing to continue")
        layers[name] = {"type": "FeatureCollection", "source": "OpenStreetMap",
                        "license": "ODbL-1.0", "attribution": "© OpenStreetMap contributors",
                        "fetched_at": fetched_at, "osm_base": data.get("osm3s", {}).get("timestamp_osm_base"),
                        "features": feats}
    raw = data.pop("_raw")
    out = Path(cfg["paths"]["processed_dir"])
    rawdir = Path(cfg["paths"]["raw_dir"]) / "osm"
    rawdir.mkdir(parents=True, exist_ok=True)
    (rawdir / "overpass.json").write_bytes(raw)
    out.mkdir(parents=True, exist_ok=True)
    for name, fc in layers.items():
        tmp = out / f".osm_{name}.geojson.tmp"
        tmp.write_text(json.dumps(fc, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, out / f"osm_{name}.geojson")
    record_sources(out / "sources.json", [{
        "url": data["_endpoint"] + "  (query bbox " + ",".join(f"{v:.5f}" for v in aoi.bbox_wgs84_buffered) + ")",
        "sha256": hashlib.sha256(raw).hexdigest(), "fetched_at": fetched_at,
        "license": "ODbL-1.0", "attribution": "© OpenStreetMap contributors"}])
    return layers
