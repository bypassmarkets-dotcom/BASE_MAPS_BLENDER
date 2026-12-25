"""Water, roads, boundaries, forest scatter, settlements, mountains and POI from verified layers."""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.geometry import tessellate_polygon

from blender.io_processed import PROCESSED, densify, lines, load_json, polygons
from blender.nodes import NB, add_driver, modifier_input_path, new_gn, set_modifier_input, sock
from blender.scene_master import link
from blender.terrain import add_exag_modifier


def _mat(name, color, rough=0.6, emission=None, strength=0.0, metallic=0.0, alpha=1.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metallic
    if emission:
        p.inputs["Emission Color"].default_value = (*emission, 1)
        p.inputs["Emission Strength"].default_value = strength
    if alpha < 1:
        p.inputs["Alpha"].default_value = alpha
    return m


def water_material():
    m = bpy.data.materials.new("MAT_WATER")
    m.use_nodes = True
    t = m.node_tree
    p = t.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.006, 0.020, 0.022, 1)
    p.inputs["Roughness"].default_value = 0.22
    p.inputs["Specular IOR Level"].default_value = 0.18
    b = NB(t)
    tc = b.node("ShaderNodeTexCoord")
    wave = b.node("ShaderNodeTexNoise")
    wave.inputs["Scale"].default_value = 0.02
    wave.inputs["Detail"].default_value = 6
    b.link(tc.outputs["Object"], wave.inputs["Vector"])
    bump = b.node("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.08
    b.link(wave.outputs["Fac"], bump.inputs["Height"])
    b.link(bump.outputs[0], p.inputs["Normal"])
    return m


def ribbon_object(name, polylines, heights, width, lift, mat, col, ctrl, props=None, step=20.0):
    """Flat ribbons draped on the DEM: one mesh per layer, z = DEM + lift (real metres)."""
    verts, faces = [], []
    for pts in polylines:
        if len(pts) < 2:
            continue
        p = densify(pts, step)
        if len(p) < 2:
            continue
        d = np.gradient(p, axis=0)
        n = np.linalg.norm(d, axis=1, keepdims=True)
        n[n == 0] = 1
        d /= n
        nrm = np.stack([-d[:, 1], d[:, 0]], axis=1) * (width / 2)
        z = heights.z(p[:, 0], p[:, 1]) + lift
        base = len(verts)
        for (x, y), (nx, ny), zz in zip(p, nrm, z):
            verts.append((x + nx, y + ny, zz))
            verts.append((x - nx, y - ny, zz))
        for i in range(len(p) - 1):
            a = base + 2 * i
            faces.append((a, a + 1, a + 3, a + 2))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    for poly in me.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, me)
    obj.data.materials.append(mat)
    link(obj, col)
    add_exag_modifier(obj, ctrl)
    for k, v in (props or {}).items():
        obj[k] = v
    return obj


def water_bodies(cols, ctrl, heights, mat, fc):
    verts, faces, count = [], [], 0
    for props, rings in polygons(fc):
        outer = rings[0]
        if len(outer) < 4:
            continue
        ring = np.asarray(outer)[:-1, :2]
        zs = heights.z(ring[:, 0], ring[:, 1])
        level = float(np.percentile(zs, 20)) + 0.8
        loops = [[Vector((x, y, level)) for x, y in np.asarray(r)[:-1, :2]] for r in rings if len(r) >= 4]
        tris = tessellate_polygon(loops)
        flat = [v for lp in loops for v in lp]
        base = len(verts)
        verts.extend(tuple(v) for v in flat)
        faces.extend(tuple(base + i for i in t) for t in tris)
        count += 1
    me = bpy.data.meshes.new("05_WATER_BODIES")
    me.from_pydata(verts, [], faces)
    me.validate()
    me.update()
    obj = bpy.data.objects.new("05_WATER_BODIES", me)
    obj.data.materials.append(mat)
    link(obj, cols["05_WATER_SYSTEM"])
    add_exag_modifier(obj, ctrl)
    obj["source"] = "OpenStreetMap natural=water / landuse=reservoir"
    obj["feature_count"] = count
    return obj


def forest_group():
    ng = new_gn("GN_FOREST_SCATTER")
    sock(ng, "Terrain", "NodeSocketObject")
    sock(ng, "Landcover", "NodeSocketImage")
    sock(ng, "Trees", "NodeSocketCollection")
    for n, d in (("Min X", 0.0), ("Min Y", 0.0), ("Width m", 1.0), ("Height m", 1.0), ("Density", 0.004),
                 ("Radius", 9000.0), ("Viewport Density Factor", 0.1)):
        sock(ng, n, "NodeSocketFloat", default=d)
    sock(ng, "Center", "NodeSocketVector")
    sock(ng, "Class Code", "NodeSocketInt", default=10)
    sock(ng, "Seed", "NodeSocketInt", default=7)
    sock(ng, "Geometry", "NodeSocketGeometry", io="OUTPUT")
    b = NB(ng)
    gi = b.node("NodeGroupInput")
    g = gi.outputs
    oi = b.node("GeometryNodeObjectInfo", transform_space="ORIGINAL")
    b.link(g["Terrain"], oi.inputs["Object"])
    pos = b.node("GeometryNodeInputPosition").outputs[0]
    x, y, _ = b.sep(pos)
    cx, cy, _ = b.sep(g["Center"])
    dist = b.vmath("LENGTH", b.xyz(b.math("SUBTRACT", x, cx), b.math("SUBTRACT", y, cy), 0.0))
    far = b.math("GREATER_THAN", dist, b.math("ADD", g["Radius"], 100.0))
    dele = b.node("GeometryNodeDeleteGeometry", domain="FACE")
    b.link(oi.outputs["Geometry"], dele.inputs["Geometry"])
    b.link(far, dele.inputs["Selection"])
    isv = b.node("GeometryNodeIsViewport").outputs[0]
    sw = b.node("GeometryNodeSwitch", input_type="FLOAT")
    b.link(isv, sw.inputs["Switch"])
    sw.inputs["False"].default_value = 1.0
    b.link(g["Viewport Density Factor"], sw.inputs["True"])
    dens = b.math("MULTIPLY", g["Density"], sw.outputs[0])
    dist_n = b.node("GeometryNodeDistributePointsOnFaces", distribute_method="RANDOM")
    b.link(dele.outputs[0], dist_n.inputs["Mesh"])
    b.link(dens, dist_n.inputs["Density"])
    b.link(g["Seed"], dist_n.inputs["Seed"])
    # Keep only points whose ESA WorldCover class is tree cover, inside the radius.
    pos2 = b.node("GeometryNodeInputPosition").outputs[0]
    x2, y2, _ = b.sep(pos2)
    u = b.math("DIVIDE", b.math("SUBTRACT", x2, g["Min X"]), g["Width m"])
    v = b.math("DIVIDE", b.math("SUBTRACT", y2, g["Min Y"]), g["Height m"])
    tex = b.node("GeometryNodeImageTexture", interpolation="Closest", extension="EXTEND")
    b.link(g["Landcover"], tex.inputs["Image"])
    b.link(b.xyz(u, v, 0.0), tex.inputs["Vector"])
    sc = b.node("FunctionNodeSeparateColor")
    b.link(tex.outputs["Color"], sc.inputs[0])
    code = b.math("ROUND", b.math("MULTIPLY", sc.outputs[0], 255.0))
    is_tree = b.math("COMPARE", code, g["Class Code"], 0.5)
    d2 = b.vmath("LENGTH", b.xyz(b.math("SUBTRACT", x2, cx), b.math("SUBTRACT", y2, cy), 0.0))
    inside = b.math("LESS_THAN", d2, g["Radius"])
    keep = b.math("MULTIPLY", is_tree, inside)
    drop = b.math("LESS_THAN", keep, 0.5)
    dp = b.node("GeometryNodeDeleteGeometry", domain="POINT")
    b.link(dist_n.outputs["Points"], dp.inputs["Geometry"])
    b.link(drop, dp.inputs["Selection"])
    ci = b.node("GeometryNodeCollectionInfo", transform_space="RELATIVE")
    b.link(g["Trees"], ci.inputs["Collection"])
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    rot = b.node("FunctionNodeRandomValue", data_type="FLOAT_VECTOR")
    rot.inputs["Max"].default_value = (0, 0, 6.283)
    scl = b.node("FunctionNodeRandomValue", data_type="FLOAT")
    scl.inputs["Min"].default_value = 0.7
    scl.inputs["Max"].default_value = 1.35
    idx = b.node("FunctionNodeRandomValue", data_type="INT")
    idx.inputs["Min"].default_value = 0
    idx.inputs["Max"].default_value = 100
    iop = b.node("GeometryNodeInstanceOnPoints")
    b.link(dp.outputs[0], iop.inputs["Points"])
    b.link(ci.outputs[0], iop.inputs["Instance"])
    iop.inputs["Pick Instance"].default_value = True
    b.link(idx.outputs[2], iop.inputs["Instance Index"])
    b.link(rot.outputs[0], iop.inputs["Rotation"])
    b.link(scl.outputs[1], iop.inputs["Scale"])
    go = b.node("NodeGroupOutput")
    b.link(iop.outputs[0], go.inputs[0])
    return ng


def tree_assets(cols):
    lib = bpy.data.collections.new("14_ASSET_TREES")
    cols["14_ASSET_LIBRARY"].children.link(lib)
    lib.hide_render = False
    leaf_cols = [(0.045, 0.080, 0.030), (0.060, 0.095, 0.035), (0.038, 0.070, 0.028)]
    trunk = _mat("MAT_TREE_TRUNK", (0.06, 0.045, 0.03), 0.9)
    for i, (r, hgt) in enumerate(((4.5, 12.0), (6.0, 16.0), (3.5, 9.0))):
        leaf = _mat(f"MAT_TREE_CANOPY_{i:02d}", leaf_cols[i], 0.85)
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
        rng = np.random.default_rng(i)
        for v in bm.verts:
            k = 1.0 + rng.uniform(-0.18, 0.18)
            v.co.x *= r * k
            v.co.y *= r * k
            v.co.z = v.co.z * (hgt * 0.32) * k + hgt * 0.62
        for f in bm.faces:
            f.material_index = 0
        cone = bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=0.35, radius2=0.25, depth=hgt * 0.45)
        for v in cone["verts"]:
            v.co.z += hgt * 0.22
        for f in bm.faces:
            if all(v in cone["verts"] for v in f.verts):
                f.material_index = 1
        me = bpy.data.meshes.new(f"14_TREE_{i:02d}")
        bm.to_mesh(me)
        bm.free()
        for p in me.polygons:
            p.use_smooth = True
        me.materials.append(leaf)
        me.materials.append(trunk)
        ob = bpy.data.objects.new(f"14_TREE_{i:02d}", me)
        lib.objects.link(ob)
    lib.hide_viewport = True
    return lib


def forest(cols, ctrl, terrain, center):
    lc = load_json("landcover.json")
    img = bpy.data.images.load(str(PROCESSED / "landcover.png"), check_existing=True)
    img.name = "IMG_LANDCOVER_WORLDCOVER"
    img.colorspace_settings.name = "Non-Color"
    lib = tree_assets(cols)
    ng = forest_group()
    me = bpy.data.meshes.new("04_FOREST_SCATTER")
    ob = bpy.data.objects.new("04_FOREST_SCATTER", me)
    link(ob, cols["04_FOREST_SYSTEM"])
    mod = ob.modifiers.new("GN_FOREST", "NODES")
    mod.node_group = ng
    minx, miny, maxx, maxy = lc["bbox_m"]
    for k, v in (("Terrain", terrain), ("Landcover", img), ("Trees", lib), ("Min X", float(minx)),
                 ("Min Y", float(miny)), ("Width m", float(maxx - minx)), ("Height m", float(maxy - miny)),
                 ("Class Code", 10)):
        set_modifier_input(mod, k, v)
    zone = bpy.data.objects.new("12_TREE_ZONE", None)
    zone.empty_display_type = "CIRCLE"
    zone.empty_display_size = 1000
    zone.location = (center[0], center[1], 0)
    link(zone, cols["12_ANIMATION_CONTROLS"])
    for i, axis in enumerate("xy"):
        fc = ob.driver_add(modifier_input_path(mod, "Center"), i)
        d = fc.driver
        d.type = "AVERAGE"
        var = d.variables.new()
        var.type = "TRANSFORMS"
        var.targets[0].id = zone
        var.targets[0].transform_type = f"LOC_{axis.upper()}"
    add_driver(ob, modifier_input_path(mod, "Density"), ctrl, "tree_density")
    add_driver(ob, modifier_input_path(mod, "Radius"), ctrl, "tree_radius_m")
    add_driver(ob, modifier_input_path(mod, "Viewport Density Factor"), ctrl, "viewport_density_factor")
    ob["source"] = "Tree positions are procedural; their extent follows ESA WorldCover 2021 class 10 (tree cover)"
    return ob


def point_in_poly(x, y, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def build_environment(cols, ctrl, heights, terrain, tree_center):
    out = {}
    water = water_material()
    river_mat = water
    major = _mat("MAT_ROAD_MAJOR", (0.11, 0.105, 0.10), 0.7)
    local = _mat("MAT_ROAD_LOCAL", (0.16, 0.12, 0.085), 0.9)
    gold = _mat("MAT_BOUNDARY_DISTRICT", (1.0, 0.62, 0.15), 0.5, emission=(1.0, 0.55, 0.12), strength=2.2)
    white = _mat("MAT_BOUNDARY_SUBDISTRICT", (0.9, 0.9, 0.9), 0.5, emission=(0.9, 0.95, 1.0), strength=1.5)

    roads_major = load_json("osm_roads_major.geojson")
    roads_local = load_json("osm_roads_local.geojson")
    ways = load_json("osm_waterways.geojson")
    out["roads_major"] = ribbon_object("06_ROAD_MAJOR", [c for _, c in lines(roads_major)], heights, 14.0, 1.5,
                                       major, cols["06_ROAD_NETWORK"], ctrl,
                                       {"source": "OpenStreetMap highway=primary/secondary",
                                        "fetched_at": roads_major["fetched_at"]})
    out["roads_local"] = ribbon_object("06_ROAD_LOCAL", [c for _, c in lines(roads_local)], heights, 4.0, 0.8,
                                       local, cols["06_ROAD_NETWORK"], ctrl,
                                       {"source": "OpenStreetMap highway=tertiary/unclassified/residential/track",
                                        "fetched_at": roads_local["fetched_at"]}, step=30.0)
    rivers = [c for p, c in lines(ways) if p.get("waterway") == "river"]
    streams = [c for p, c in lines(ways) if p.get("waterway") != "river"]
    out["rivers"] = ribbon_object("05_WATER_RIVERS", rivers, heights, 22.0, 1.2, river_mat, cols["05_WATER_SYSTEM"],
                                  ctrl, {"source": "OpenStreetMap waterway=river", "fetched_at": ways["fetched_at"]})
    out["streams"] = ribbon_object("05_WATER_STREAMS", streams, heights, 8.0, 1.0, river_mat,
                                   cols["05_WATER_SYSTEM"], ctrl,
                                   {"source": "OpenStreetMap waterway=stream/canal", "fetched_at": ways["fetched_at"]})
    out["water"] = water_bodies(cols, ctrl, heights, water, load_json("osm_water_bodies.geojson"))

    dist = load_json("boundary_district.geojson")
    sub = load_json("boundary_subdistricts.geojson")
    rings = [r[0] for _, r in polygons(dist)]
    out["boundary"] = ribbon_object("01_BOUNDARY_DISTRICT", rings, heights, 36.0, 25.0, gold,
                                    cols["01_GEO_REFERENCE"], ctrl,
                                    {"name_th": "วังสามหมอ", "dopa_code": "4110",
                                     "source": "GeoThai boundaries v2026.12.7"})
    out["sub"] = ribbon_object("01_BOUNDARY_SUBDISTRICTS", [r[0] for _, r in polygons(sub)], heights, 15.0, 20.0,
                               white, cols["01_GEO_REFERENCE"], ctrl,
                               {"names_th": ", ".join(f["properties"].get("name_th", "") for f in sub["features"]),
                                "source": "GeoThai boundaries v2026.12.7"})
    out["sub"].hide_render = True

    # Settlements: OSM residential areas as reference masks (not rendered in this release).
    sett = load_json("osm_settlements.geojson")
    sv, sf = [], []
    for _, rr in polygons(sett):
        ring = np.asarray(rr[0])[:-1, :2]
        if len(ring) < 3:
            continue
        z = heights.z(ring[:, 0], ring[:, 1]) + 3
        b0 = len(sv)
        sv.extend((float(x), float(y), float(zz)) for (x, y), zz in zip(ring, z))
        sf.append(tuple(range(b0, b0 + len(ring))))
    me = bpy.data.meshes.new("07_SETTLEMENT_AREAS")
    me.from_pydata(sv, [], sf)
    me.update()
    so = bpy.data.objects.new("07_SETTLEMENT_AREAS", me)
    link(so, cols["07_URBAN_SETTLEMENT"])
    so.display_type = "WIRE"
    so.hide_render = True
    so["source"] = "OpenStreetMap landuse=residential (reference mask)"

    # Mountains: verified highest point inside the district.
    st = load_json("terrain_stats.json")
    pk = st["district_peak"]
    peak = bpy.data.objects.new("03_PEAK_DISTRICT_MAX", None)
    peak.empty_display_type = "SINGLE_ARROW"
    peak.empty_display_size = 600
    peak.location = (pk["x"], pk["y"], pk["z_m"])
    peak["elevation_m"] = pk["z_m"]
    peak["note"] = "Highest Copernicus GLO-30 pixel inside DOPA 4110 (surface model, includes canopy)"
    link(peak, cols["03_MOUNTAIN_SYSTEM"])

    # POI: OSM places inside the district.
    places = load_json("osm_places.geojson")
    ring = rings[0]
    n = 0
    for f in places["features"]:
        x, y = f["geometry"]["coordinates"]
        p = f["properties"]
        if not point_in_poly(x, y, ring):
            continue
        name = p.get("name:en") or p.get("name") or p["osm_id"]
        safe = "".join(ch if ch.isascii() and ch.isalnum() else "_" for ch in name).upper().strip("_") or "PLACE"
        o = bpy.data.objects.new(f"08_POI_{p['place'].upper()}_{p['osm_id'].split('/')[1]}", None)
        o.empty_display_type = "PLAIN_AXES"
        o.empty_display_size = 150
        o.location = (x, y, float(heights.z([x], [y])[0]))
        o["name_th"] = p.get("name:th") or p.get("name", "")
        o["name_en"] = p.get("name:en", "")
        o["place"] = p["place"]
        o["osm_id"] = p["osm_id"]
        o["ascii"] = safe
        link(o, cols["08_POI_LANDMARKS"])
        n += 1
    out["poi_count"] = n
    out["forest"] = forest(cols, ctrl, terrain, tree_center)
    return out
