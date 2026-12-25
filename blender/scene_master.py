"""Collections, units, master controls and georeference."""
import bpy

from blender.io_processed import load_json

COLLECTIONS = ["00_SCENE_MASTER", "01_GEO_REFERENCE", "02_TERRAIN_MESH", "03_MOUNTAIN_SYSTEM",
               "04_FOREST_SYSTEM", "05_WATER_SYSTEM", "06_ROAD_NETWORK", "07_URBAN_SETTLEMENT",
               "08_POI_LANDMARKS", "09_ATMOSPHERE_CLOUDS", "10_LIGHTING_SYSTEM", "11_CAMERA_RIGS",
               "12_ANIMATION_CONTROLS", "13_VIDEO_OUTPUT", "14_ASSET_LIBRARY"]

CTRL_DEFAULTS = {
    "exaggeration": (1.5, 0.1, 10.0, "Vertical exaggeration; 1.0 = true DEM heights"),
    "exaggeration_base_m": (0.0, -500.0, 2000.0, "Height that stays fixed when exaggerating (set to DEM min)"),
    "terrain_lod_step": (1, 1, 16, "Terrain vertex step in DEM pixels (1 = native 30 m)"),
    "sun_elevation_deg": (35.0, 0.0, 90.0, "Sun elevation"),
    "sun_azimuth_deg": (135.0, 0.0, 360.0, "Sun azimuth, clockwise from north"),
    "haze_strength": (0.42, 0.0, 1.0, "Atmospheric perspective (compositor mist mix)"),
    "tree_density": (0.004, 0.0, 0.05, "Trees per m² inside ESA WorldCover tree cover"),
    "tree_radius_m": (9000.0, 0.0, 40000.0, "Radius of the tree scatter zone around 12_TREE_ZONE"),
    "viewport_density_factor": (0.1, 0.0, 1.0, "Share of trees drawn in the viewport"),
    "cloud_coverage": (0.0, 0.0, 1.0, "Volumetric cloud coverage (0 = off, render cost rises fast)"),
    "low_resource": (0, 0, 1, "1 = lower final samples for small machines"),
}


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def build_collections(scene):
    root = bpy.data.collections.new("BASE_MAPS_BLENDER")
    scene.collection.children.link(root)
    cols = {}
    for name in COLLECTIONS:
        c = bpy.data.collections.new(name)
        root.children.link(c)
        cols[name] = c
    return cols


def link(obj, col):
    for c in obj.users_collection:
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def build_master(scene, cols):
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "METERS"
    aoi = load_json("aoi.json")
    hm = load_json("heightmap.json")
    stats = load_json("terrain_stats.json")

    geo = bpy.data.objects.new("01_GEOREF_ORIGIN", None)
    geo.empty_display_type = "ARROWS"
    geo.empty_display_size = 2000
    link(geo, cols["01_GEO_REFERENCE"])
    for k in ("epsg", "origin_e", "origin_n", "buffer_m"):
        geo[k] = aoi[k]
    geo["bbox_m"] = aoi["bbox_m"]
    geo["crs"] = f"EPSG:{aoi['epsg']} (WGS 84 / UTM zone 48N), 1 BU = 1 m, origin = centroid of DOPA 4110"
    geo["name_th"] = "อำเภอวังสามหมอ จังหวัดอุดรธานี"
    geo["dem_min_m"] = hm["min_m"]
    geo["dem_max_m"] = hm["max_m"]
    geo["district_peak_m"] = stats["district_peak"]["z_m"]
    for k, v in (("epsg", aoi["epsg"]), ("origin_e", aoi["origin_e"]), ("origin_n", aoi["origin_n"])):
        scene[f"georef_{k}"] = v

    ctrl = bpy.data.objects.new("12_CTRL_MASTER", None)
    ctrl.empty_display_type = "CUBE"
    ctrl.empty_display_size = 500
    link(ctrl, cols["12_ANIMATION_CONTROLS"])
    for k, (v, mn, mx, desc) in CTRL_DEFAULTS.items():
        ctrl[k] = v
        ui = ctrl.id_properties_ui(k)
        ui.update(min=mn, max=mx, description=desc)
    ctrl["exaggeration_base_m"] = float(hm["min_m"])
    ctrl["low_resource"] = 0
    return geo, ctrl
