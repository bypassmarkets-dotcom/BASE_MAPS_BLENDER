"""Read data/processed inside Blender (stdlib + numpy only)."""
import json
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
PROCESSED = REPO / "data" / "processed"


def load_json(name):
    return json.loads((PROCESSED / name).read_text(encoding="utf-8"))


class Heights:
    """Decoded DEM (metres) with bilinear sampling in local scene metres."""

    def __init__(self, bpy):
        self.meta = load_json("heightmap.json")
        img = bpy.data.images.load(str(PROCESSED / "heightmap.png"), check_existing=True)
        img.colorspace_settings.name = "Non-Color"
        w, h = img.size
        px = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(px)
        # Blender rows start at the bottom (south); flip so row 0 = north like the GeoTIFF grid.
        v = px.reshape(h, w, 4)[::-1, :, 0].astype(np.float64)
        m = self.meta
        self.elev = m["min_m"] + v * (m["max_m"] - m["min_m"])
        self.w, self.h = w, h
        self.px = m["pixel_size_m"]
        self.minx, self.miny, self.maxx, self.maxy = m["bbox_m"]
        self.image = img

    def z(self, x, y):
        """Bilinear height at local (x, y) arrays; pixel centres are the sample points."""
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        c = (x - self.minx) / self.px - 0.5
        r = (self.maxy - y) / self.px - 0.5
        c = np.clip(c, 0, self.w - 1.000001)
        r = np.clip(r, 0, self.h - 1.000001)
        c0 = np.floor(c).astype(int)
        r0 = np.floor(r).astype(int)
        fc, fr = c - c0, r - r0
        e = self.elev
        return ((e[r0, c0] * (1 - fc) + e[r0, c0 + 1] * fc) * (1 - fr)
                + (e[r0 + 1, c0] * (1 - fc) + e[r0 + 1, c0 + 1] * fc) * fr)


def lines(fc):
    """Yield (properties, [ [x,y], ... ]) for every LineString / MultiLineString part."""
    for f in fc["features"]:
        g = f["geometry"]
        if g["type"] == "LineString":
            yield f["properties"], g["coordinates"]
        elif g["type"] == "MultiLineString":
            for part in g["coordinates"]:
                yield f["properties"], part


def polygons(fc):
    """Yield (properties, [outer, *holes]) for every Polygon / MultiPolygon part."""
    for f in fc["features"]:
        g = f["geometry"]
        if g["type"] == "Polygon":
            yield f["properties"], g["coordinates"]
        elif g["type"] == "MultiPolygon":
            for part in g["coordinates"]:
                yield f["properties"], part


def densify(coords, step):
    pts = np.asarray(coords, dtype=np.float64)[:, :2]
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        d = np.linalg.norm(b - a)
        n = max(1, int(np.ceil(d / step)))
        for i in range(1, n + 1):
            out.append(a + (b - a) * i / n)
    return np.array(out)
