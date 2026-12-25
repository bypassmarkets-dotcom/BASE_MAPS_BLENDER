"""Procedural terrain from heightmap.png via Geometry Nodes (data never modified)."""
import bpy

from blender.io_processed import PROCESSED, load_json
from blender.nodes import NB, add_driver, modifier_input_path, new_gn, set_modifier_input, sock
from blender.scene_master import link


def exag_group():
    ng = new_gn("GN_EXAGGERATE")
    sock(ng, "Geometry", "NodeSocketGeometry")
    sock(ng, "Exaggeration", "NodeSocketFloat", default=1.0, mn=0.01)
    sock(ng, "Base m", "NodeSocketFloat", default=0.0)
    sock(ng, "Geometry", "NodeSocketGeometry", io="OUTPUT")
    b = NB(ng)
    gi = b.node("NodeGroupInput")
    pos = b.node("GeometryNodeInputPosition").outputs[0]
    x, y, z = b.sep(pos)
    nz = b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", z, gi.outputs["Base m"]), gi.outputs["Exaggeration"]),
                gi.outputs["Base m"])
    sp = b.node("GeometryNodeSetPosition")
    b.link(gi.outputs["Geometry"], sp.inputs["Geometry"])
    b.link(b.xyz(x, y, nz), sp.inputs["Position"])
    go = b.node("NodeGroupOutput")
    b.link(sp.outputs[0], go.inputs[0])
    return ng


def add_exag_modifier(obj, ctrl):
    mod = obj.modifiers.new("GN_EXAG", "NODES")
    mod.node_group = bpy.data.node_groups["GN_EXAGGERATE"]
    add_driver(obj, modifier_input_path(mod, "Exaggeration"), ctrl, "exaggeration")
    add_driver(obj, modifier_input_path(mod, "Base m"), ctrl, "exaggeration_base_m")
    return mod


def terrain_group():
    ng = new_gn("GN_TERRAIN")
    for name, kind, d in (("Width px", "NodeSocketInt", 1), ("Height px", "NodeSocketInt", 1),
                          ("Pixel m", "NodeSocketFloat", 30.0), ("Min X", "NodeSocketFloat", 0.0),
                          ("Min Y", "NodeSocketFloat", 0.0), ("Min m", "NodeSocketFloat", 0.0),
                          ("Max m", "NodeSocketFloat", 1.0), ("LOD Step", "NodeSocketInt", 1),
                          ("Exaggeration", "NodeSocketFloat", 1.0), ("Base m", "NodeSocketFloat", 0.0)):
        sock(ng, name, kind, default=d)
    sock(ng, "Heightmap", "NodeSocketImage")
    sock(ng, "Material", "NodeSocketMaterial")
    sock(ng, "Geometry", "NodeSocketGeometry", io="OUTPUT")
    b = NB(ng)
    gi = b.node("NodeGroupInput")
    g = gi.outputs
    step = b.math("MAXIMUM", g["LOD Step"], 1.0)
    nx = b.math("ADD", b.math("FLOOR", b.math("DIVIDE", b.math("SUBTRACT", g["Width px"], 1.0), step)), 1.0)
    ny = b.math("ADD", b.math("FLOOR", b.math("DIVIDE", b.math("SUBTRACT", g["Height px"], 1.0), step)), 1.0)
    sx = b.math("MULTIPLY", b.math("MULTIPLY", b.math("SUBTRACT", nx, 1.0), step), g["Pixel m"])
    sy = b.math("MULTIPLY", b.math("MULTIPLY", b.math("SUBTRACT", ny, 1.0), step), g["Pixel m"])
    grid = b.node("GeometryNodeMeshGrid")
    for s, v in (("Size X", sx), ("Size Y", sy), ("Vertices X", nx), ("Vertices Y", ny)):
        b.link(v, grid.inputs[s])
    half = b.math("MULTIPLY", g["Pixel m"], 0.5)
    cx = b.math("ADD", b.math("ADD", g["Min X"], half), b.math("MULTIPLY", sx, 0.5))
    cy = b.math("ADD", b.math("ADD", g["Min Y"], half), b.math("MULTIPLY", sy, 0.5))
    pos = b.node("GeometryNodeInputPosition").outputs[0]
    px, py, _ = b.sep(pos)
    x = b.math("ADD", px, cx)
    y = b.math("ADD", py, cy)
    wm = b.math("MULTIPLY", g["Width px"], g["Pixel m"])
    hm = b.math("MULTIPLY", g["Height px"], g["Pixel m"])
    u = b.math("DIVIDE", b.math("SUBTRACT", x, g["Min X"]), wm)
    v = b.math("DIVIDE", b.math("SUBTRACT", y, g["Min Y"]), hm)
    uv = b.xyz(u, v, 0.0)
    tex = b.node("GeometryNodeImageTexture", interpolation="Closest", extension="EXTEND")
    b.link(g["Heightmap"], tex.inputs["Image"])
    b.link(uv, tex.inputs["Vector"])
    sepc = b.node("FunctionNodeSeparateColor")
    b.link(tex.outputs["Color"], sepc.inputs[0])
    h = b.math("ADD", g["Min m"], b.math("MULTIPLY", sepc.outputs[0], b.math("SUBTRACT", g["Max m"], g["Min m"])))
    z = b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", h, g["Base m"]), g["Exaggeration"]), g["Base m"])

    st_e = b.node("GeometryNodeStoreNamedAttribute", data_type="FLOAT", domain="POINT")
    b.link(grid.outputs["Mesh"], st_e.inputs["Geometry"])
    st_e.inputs["Name"].default_value = "elev_m"
    b.link(h, st_e.inputs["Value"])
    st_uv = b.node("GeometryNodeStoreNamedAttribute", data_type="FLOAT2", domain="CORNER")
    b.link(st_e.outputs[0], st_uv.inputs["Geometry"])
    st_uv.inputs["Name"].default_value = "UVMap"
    b.link(uv, st_uv.inputs["Value"])
    sp = b.node("GeometryNodeSetPosition")
    b.link(st_uv.outputs[0], sp.inputs["Geometry"])
    b.link(b.xyz(x, y, z), sp.inputs["Position"])
    smooth = b.node("GeometryNodeSetShadeSmooth")
    b.link(sp.outputs[0], smooth.inputs["Geometry"])
    sm = b.node("GeometryNodeSetMaterial")
    b.link(smooth.outputs[0], sm.inputs["Geometry"])
    b.link(g["Material"], sm.inputs["Material"])
    go = b.node("NodeGroupOutput")
    b.link(sm.outputs[0], go.inputs[0])
    return ng


def terrain_material(sat_img):
    mat = bpy.data.materials.new("MAT_TERRAIN")
    mat.use_nodes = True
    t = mat.node_tree
    t.nodes.clear()
    b = NB(t)
    uvn = b.node("ShaderNodeUVMap", uv_map="UVMap")
    tex = b.node("ShaderNodeTexImage", interpolation="Cubic", extension="EXTEND")
    tex.image = sat_img
    tex.name = "SATELLITE"
    b.link(uvn.outputs[0], tex.inputs[0])
    hsv = b.node("ShaderNodeHueSaturation")
    hsv.name = "GRADE_HSV"
    hsv.inputs["Saturation"].default_value = 0.95
    hsv.inputs["Value"].default_value = 1.0
    b.link(tex.outputs[0], hsv.inputs["Color"])
    bc = b.node("ShaderNodeBrightContrast")
    bc.name = "GRADE_BC"
    bc.inputs["Bright"].default_value = 0.0
    bc.inputs["Contrast"].default_value = 0.08
    b.link(hsv.outputs[0], bc.inputs["Color"])
    # Micro relief below DEM resolution, purely visual.
    tc = b.node("ShaderNodeTexCoord")
    noise = b.node("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.08
    noise.inputs["Detail"].default_value = 8.0
    b.link(tc.outputs["Object"], noise.inputs["Vector"])
    bump = b.node("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.inputs["Distance"].default_value = 2.0
    b.link(noise.outputs["Fac"], bump.inputs["Height"])
    bsdf = b.node("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    b.link(bc.outputs[0], bsdf.inputs["Base Color"])
    b.link(bump.outputs[0], bsdf.inputs["Normal"])
    out = b.node("ShaderNodeOutputMaterial")
    b.link(bsdf.outputs[0], out.inputs[0])
    return mat


def build_terrain(cols, ctrl, heights):
    hm = load_json("heightmap.json")
    exag_group()
    ng = terrain_group()
    sat = bpy.data.images.load(str(PROCESSED / "satellite.png"), check_existing=True)
    sat.name = "IMG_SATELLITE_S2"
    heights.image.name = "IMG_HEIGHTMAP_DEM"
    mat = terrain_material(sat)
    mesh = bpy.data.meshes.new("02_TERRAIN_BASE")
    obj = bpy.data.objects.new("02_TERRAIN_DEM", mesh)
    link(obj, cols["02_TERRAIN_MESH"])
    obj.data.materials.append(mat)
    mod = obj.modifiers.new("GN_TERRAIN", "NODES")
    mod.node_group = ng
    vals = {"Width px": hm["width_px"], "Height px": hm["height_px"], "Pixel m": float(hm["pixel_size_m"]),
            "Min X": float(hm["bbox_m"][0]), "Min Y": float(hm["bbox_m"][1]),
            "Min m": float(hm["min_m"]), "Max m": float(hm["max_m"]), "LOD Step": 1,
            "Exaggeration": 1.0, "Base m": 0.0, "Heightmap": heights.image, "Material": mat}
    for k, v in vals.items():
        set_modifier_input(mod, k, v)
    add_driver(obj, modifier_input_path(mod, "Exaggeration"), ctrl, "exaggeration")
    add_driver(obj, modifier_input_path(mod, "Base m"), ctrl, "exaggeration_base_m")
    add_driver(obj, modifier_input_path(mod, "LOD Step"), ctrl, "terrain_lod_step")
    obj["source"] = "Copernicus DEM GLO-30 (heightmap.png, unmodified); texture Sentinel-2 L2A TCI"
    obj["name_th"] = "ภูมิประเทศอำเภอวังสามหมอ"
    return obj
