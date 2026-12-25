"""Sun, Nishita sky, atmospheric perspective (mist), optional volumetric clouds, AgX."""
import bpy

from blender.nodes import NB, add_driver
from blender.scene_master import link


def build_lighting(scene, cols, ctrl, extent):
    sun_d = bpy.data.lights.new("10_SUN", "SUN")
    sun_d.energy = 4.0
    sun_d.angle = 0.0093  # real solar disc ≈ 0.53°
    sun_d.color = (1.0, 0.96, 0.9)
    sun = bpy.data.objects.new("10_SUN", sun_d)
    link(sun, cols["10_LIGHTING_SYSTEM"])
    # from-direction (az clockwise from north, el): rot_x = 90° - el, rot_z = 180° - az
    add_driver(sun, "rotation_euler", ctrl, "sun_elevation_deg", "radians(90 - v)", index=0)
    add_driver(sun, "rotation_euler", ctrl, "sun_azimuth_deg", "radians(180 - v)", index=2)

    world = bpy.data.worlds.new("WORLD_NISHITA")
    scene.world = world
    world.use_nodes = True
    t = world.node_tree
    t.nodes.clear()
    b = NB(t)
    sky = b.node("ShaderNodeTexSky", sky_type="NISHITA")
    sky.name = "SKY"
    sky.sun_disc = False
    sky.altitude = 1500.0
    sky.air_density = 1.0
    sky.dust_density = 1.2
    sky.ozone_density = 1.0
    bg = b.node("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.30
    b.link(sky.outputs[0], bg.inputs[0])
    out = b.node("ShaderNodeOutputWorld")
    b.link(bg.outputs[0], out.inputs[0])
    for path, prop, expr in (("sun_elevation", "sun_elevation_deg", "radians(v)"),
                             ("sun_rotation", "sun_azimuth_deg", "radians(v)")):
        fc = t.nodes["SKY"].id_data.driver_add(f'nodes["SKY"].{path}')
        d = fc.driver
        d.type = "SCRIPTED"
        var = d.variables.new()
        var.name = "v"
        var.targets[0].id_type = "OBJECT"
        var.targets[0].id = ctrl
        var.targets[0].data_path = f'["{prop}"]'
        d.expression = expr

    world.mist_settings.start = 800.0
    world.mist_settings.depth = 55000.0
    world.mist_settings.falloff = "LINEAR"

    # Distant land beyond the DEM extent so the horizon is not a hard edge (not data; flat, hazy).
    minx, miny, maxx, maxy, base = extent
    bpy.ops.mesh.primitive_plane_add(size=1.0)
    skirt = bpy.context.active_object
    skirt.name = "02_TERRAIN_SKIRT"
    skirt.scale = (400000, 400000, 1)
    skirt.location = ((minx + maxx) / 2, (miny + maxy) / 2, base - 2.0)
    m = bpy.data.materials.new("MAT_TERRAIN_SKIRT")
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.26, 0.20, 0.15, 1)
    p.inputs["Roughness"].default_value = 1.0
    skirt.data.materials.append(m)
    skirt["note"] = "Visual horizon filler outside the AOI; carries no geographic data"
    link(skirt, cols["02_TERRAIN_MESH"])

    # Volumetric clouds (off by default: cloud_coverage = 0 hides them from render).
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    cl = bpy.context.active_object
    cl.name = "09_CLOUDS"
    cl.scale = (maxx - minx, maxy - miny, 1000)
    cl.location = ((minx + maxx) / 2, (miny + maxy) / 2, 2000)
    link(cl, cols["09_ATMOSPHERE_CLOUDS"])
    cm = bpy.data.materials.new("MAT_CLOUDS")
    cm.use_nodes = True
    ct = cm.node_tree
    ct.nodes.clear()
    b = NB(ct)
    tc = b.node("ShaderNodeTexCoord")
    nz = b.node("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 6.0
    nz.inputs["Detail"].default_value = 10.0
    b.link(tc.outputs["Generated"], nz.inputs["Vector"])
    ramp = b.node("ShaderNodeMapRange")
    ramp.name = "COVERAGE"
    ramp.inputs["From Min"].default_value = 0.62
    ramp.inputs["From Max"].default_value = 0.72
    b.link(nz.outputs["Fac"], ramp.inputs["Value"])
    dens = b.math("MULTIPLY", ramp.outputs[0], 0.02)
    vol = b.node("ShaderNodeVolumePrincipled")
    b.link(dens, vol.inputs["Density"])
    o = b.node("ShaderNodeOutputMaterial")
    b.link(vol.outputs[0], o.inputs["Volume"])
    cl.data.materials.append(cm)
    fc = ct.driver_add('nodes["COVERAGE"].inputs[1].default_value')
    d = fc.driver
    var = d.variables.new()
    var.name = "v"
    var.targets[0].id_type = "OBJECT"
    var.targets[0].id = ctrl
    var.targets[0].data_path = '["cloud_coverage"]'
    d.expression = "0.75 - 0.25 * v"
    add_driver(cl, "hide_render", ctrl, "cloud_coverage", "v <= 0")
    cl.display_type = "BOUNDS"

    vs = scene.view_settings
    vs.view_transform = "AgX"
    looks = [i.identifier for i in vs.bl_rna.properties["look"].enum_items]
    for want in ("AgX - Medium High Contrast", "Medium High Contrast"):
        if want in looks:
            vs.look = want
            break
    vs.exposure = 0.0
    scene.view_layers[0].use_pass_mist = True
    scene.view_layers[0].use_pass_environment = True
    scene.render.film_transparent = True  # sky comes back from the Environment pass in the compositor
    build_compositor(scene, ctrl)
    return sun


def build_compositor(scene, ctrl):
    """Haze terrain by the mist pass, then lay it over the sky from the Environment pass.

    The SKY_SWITCH node drops the sky for transparent renders (render preset sets it)."""
    scene.use_nodes = True
    t = scene.node_tree
    t.nodes.clear()
    b = NB(t)
    rl = b.node("CompositorNodeRLayers")
    mix = b.node("CompositorNodeMixRGB", blend_type="MIX")
    mix.name = "HAZE"
    mix.inputs[2].default_value = (0.66, 0.74, 0.86, 1)
    mul = b.node("CompositorNodeMath", operation="MULTIPLY")
    mul.name = "HAZE_STRENGTH"
    b.link(rl.outputs["Mist"], mul.inputs[0])
    mul.inputs[1].default_value = 0.42
    # far term: haze reaches 100 % at the mist depth so the horizon melts into the sky
    p4 = b.node("CompositorNodeMath", operation="POWER")
    b.link(rl.outputs["Mist"], p4.inputs[0])
    p4.inputs[1].default_value = 4.0
    one_minus = b.node("CompositorNodeMath", operation="SUBTRACT")
    one_minus.inputs[0].default_value = 1.0
    one_minus.name = "HAZE_FAR"
    far = b.node("CompositorNodeMath", operation="MULTIPLY")
    b.link(p4.outputs[0], far.inputs[0])
    b.link(one_minus.outputs[0], far.inputs[1])
    tot = b.node("CompositorNodeMath", operation="ADD", use_clamp=True)
    b.link(mul.outputs[0], tot.inputs[0])
    b.link(far.outputs[0], tot.inputs[1])
    b.link(tot.outputs[0], mix.inputs[0])
    b.link(rl.outputs["Image"], mix.inputs[1])
    # Haze colour = linear sky radiance at the horizon (set by calibrate_haze), so the horizon is seamless.
    sa = b.node("CompositorNodeSetAlpha", mode="REPLACE_ALPHA")
    b.link(mix.outputs[0], sa.inputs["Image"])
    b.link(rl.outputs["Alpha"], sa.inputs["Alpha"])
    over = b.node("CompositorNodeAlphaOver")
    b.link(rl.outputs["Env"], over.inputs[1])
    b.link(sa.outputs[0], over.inputs[2])
    sw = b.node("CompositorNodeSwitch")
    sw.name = "SKY_SWITCH"
    sw.check = True  # True = composite sky; False = transparent background
    b.link(sa.outputs[0], sw.inputs[0])
    b.link(over.outputs[0], sw.inputs[1])
    comp = b.node("CompositorNodeComposite")
    b.link(sw.outputs[0], comp.inputs["Image"])
    fc = t.driver_add('nodes["HAZE_STRENGTH"].inputs[1].default_value')
    d = fc.driver
    var = d.variables.new()
    var.name = "v"
    var.targets[0].id_type = "OBJECT"
    var.targets[0].id = ctrl
    var.targets[0].data_path = '["haze_strength"]'
    d.expression = "v"
    fc = t.driver_add('nodes["HAZE_FAR"].inputs[1].default_value')
    d = fc.driver
    var = d.variables.new()
    var.name = "v"
    var.targets[0].id_type = "OBJECT"
    var.targets[0].id = ctrl
    var.targets[0].data_path = '["haze_strength"]'
    d.expression = "v"


def calibrate_haze(scene, ctrl, pct=20):
    """Set the haze colour to the linear sky radiance at the horizon of the active camera.

    Renders one small frame, writes the Environment pass to EXR and reads it back; geometry
    pixels carry no environment value, so we take the lowest sky pixel in each column."""
    import tempfile
    from pathlib import Path

    import numpy as np
    t = scene.node_tree
    rl = next(n for n in t.nodes if n.bl_idname == "CompositorNodeRLayers")
    tmp = Path(tempfile.mkdtemp())
    fo = t.nodes.new("CompositorNodeOutputFile")
    fo.base_path = str(tmp)
    fo.format.file_format = "OPEN_EXR"
    fo.format.color_depth = "32"
    fo.file_slots[0].path = "env_"
    t.links.new(rl.outputs["Env"], fo.inputs[0])
    old = (scene.render.resolution_percentage, scene.cycles.samples)
    scene.render.resolution_percentage, scene.cycles.samples = pct, 4
    bpy.ops.render.render(write_still=False)
    t.nodes.remove(fo)
    scene.render.resolution_percentage, scene.cycles.samples = old
    files = sorted(tmp.glob("env_*.exr"))
    if not files:
        return None
    img = bpy.data.images.load(str(files[0]))
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    px = px.reshape(h, w, 4)  # row 0 = bottom
    sky = px[..., :3].sum(axis=2) > 1e-6
    samples = []
    for x in range(0, w, max(1, w // 40)):
        rows = np.nonzero(sky[:, x])[0]
        if len(rows):
            samples.append(px[rows.min(), x, :3])
    if not samples:
        return None
    c = np.median(np.array(samples), axis=0)
    t.nodes["HAZE"].inputs[2].default_value = (*map(float, c), 1.0)
    ctrl["haze_color_linear"] = [float(v) for v in c]
    return c
