"""Write the SYNTHETIC DEM tiles used by tests/pipeline/test_dem.py. Never used in a build.

    python tests/fixtures/dem/make_fixtures.py

Two coarse tiles meet at the same latitude as the real GLO-30 N16/N17 tiles. Like
the real ones they are float32 WGS 84 rasters with no nodata value declared.
"""
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

HERE = Path(__file__).resolve().parent
SEAM_LAT = 17 + 1 / 7200  # top edge of the real N16 tile
RES = 0.004
WEST, WIDTH, HEIGHT = 103.2, 150, 75
VOID = -32767.0
VOID_ROWS, VOID_COLS = slice(50, 53), slice(75, 79)  # 12 pixels inside the AOI, north tile


def surface(lon, lat):
    """Smooth made-up relief with a hill straddling the seam, in metres."""
    hill = 250 * np.exp(-(((lon - 103.55) / 0.08) ** 2 + ((lat - 17.0) / 0.08) ** 2))
    return 200 + 60 * (lon - 103.5) + 40 * (lat - 17.0) + hill


def write(name, top, voids=False):
    lon = WEST + (np.arange(WIDTH) + 0.5) * RES
    lat = top - (np.arange(HEIGHT) + 0.5) * RES
    data = surface(*np.meshgrid(lon, lat)).astype("float32")
    if voids:
        data[VOID_ROWS, VOID_COLS] = VOID
    with rasterio.open(HERE / name, "w", driver="GTiff", width=WIDTH, height=HEIGHT, count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(WEST, top, RES, RES),
                       compress="deflate", predictor=3) as dst:
        dst.write(data, 1)


if __name__ == "__main__":
    write("synthetic_south.tif", SEAM_LAT)
    write("synthetic_north.tif", SEAM_LAT + HEIGHT * RES)
    write("synthetic_north_voids.tif", SEAM_LAT + HEIGHT * RES, voids=True)
