"""Export geometry and camera data from the master .blend for Genspark AI Design / other DCCs.

blender -b BASE_MAPS_BLENDER.blend --python blender/export.py -- --out exports/<dir> --cams CAMERA_02

Writes (relative to --out):
  BASE_MAPS_BLENDER.blend            copy of the editable master (unchanged)
  geometry/terrain.glb|fbx|obj       DEM terrain at true scale (exaggeration 1.0), decimated LOD (< 500k tris)
  geometry/vectors.glb               roads, water and boundaries with their custom props (export_extras)
  camera/CAMERA_NN.json              per-frame camera transforms in scene metres + georeference
The master file on disk is never saved by this script.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--cams", default="CAMERA_02")
ap.add_argument("--lod", type=int, default=4)
a = ap.parse_args(argv)

out = Path(a.out).resolve()
(out / "geometry").mkdir(parents=True, exist_ok=True)
(out / "camera").mkdir(parents=True, exist_ok=True)
scene = bpy.context.scene
ctrl = bpy.data.objects["12_CTRL_MASTER"]
geo = bpy.data.objects["01_GEOREF_ORIGIN"]
src = Path(bpy.data.filepath)
shutil.copy2(src, out / src.name)

georef = {k: geo[k] for k in geo.keys() if not k.startswith("_")}
georef = json.loads(json.dumps(georef, default=lambda v: list(v) if hasattr(v, "__len__") else str(v)))

# true-scale, lighter terrain for interchange
exag0, lod0 = ctrl["exaggeration"], ctrl["terrain_lod_step"]
ctrl["exaggeration"], ctrl["terrain_lod_step"] = 1.0, a.lod
ctrl.update_tag()
scene.frame_set(scene.frame_current)
bpy.context.view_layer.update()


def select_only(objs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


terrain = bpy.data.objects["02_TERRAIN_DEM"]
deps = bpy.context.evaluated_depsgraph_get()
tri = sum(len(p.vertices) - 2 for p in terrain.evaluated_get(deps).data.polygons)
zmax = max(v.co.z for v in terrain.evaluated_get(deps).data.vertices)
print(f"TERRAIN_EXPORT lod={a.lod} tris={tri} zmax={zmax:.2f}")
assert tri <= 500_000, tri

select_only([terrain])
bpy.ops.export_scene.gltf(filepath=str(out / "geometry/terrain.glb"), use_selection=True, export_apply=True,
                          export_extras=True, export_image_format="JPEG", export_yup=True)
bpy.ops.export_scene.fbx(filepath=str(out / "geometry/terrain.fbx"), use_selection=True,
                         use_mesh_modifiers=True, path_mode="COPY", embed_textures=True)
bpy.ops.wm.obj_export(filepath=str(out / "geometry/terrain.obj"), export_selected_objects=True,
                      apply_modifiers=True, export_materials=True, path_mode="COPY")

vec = [o for o in bpy.data.objects if o.type == "MESH" and o.name.split("_")[0] in ("01", "05", "06")
       and not o.name.startswith("05_WATER_BODIES_")]
select_only(vec)
bpy.ops.export_scene.gltf(filepath=str(out / "geometry/vectors.glb"), use_selection=True, export_apply=True,
                          export_extras=True, export_materials="EXPORT", export_yup=True)
print("VECTORS", [o.name for o in vec])

ctrl["exaggeration"], ctrl["terrain_lod_step"] = exag0, lod0
ctrl.update_tag()

for cid in a.cams.split(","):
    cam = next(o for o in bpy.data.objects if o.type == "CAMERA" and o.get("camera_id") == cid)
    scene.camera = cam
    f0 = 1
    f1 = int(round(float(cam.get("duration_s", 10)) * scene.render.fps))
    frames = []
    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        m = cam.matrix_world
        loc, rot = m.to_translation(), m.to_quaternion()
        frames.append({"frame": f, "loc": [round(v, 3) for v in loc], "rot_quat_wxyz": [round(v, 6) for v in rot],
                       "focal_mm": round(cam.data.lens, 3), "fstop": cam.data.dof.aperture_fstop,
                       "dof": cam.data.dof.use_dof})
    data = {"camera": cam.name, "fps": scene.render.fps, "frame_start": f0, "frame_end": f1,
            "sensor_width_mm": cam.data.sensor_width, "units": "metres, Blender Z-up, X=east, Y=north",
            "vertical_exaggeration": exag0, "georeference": georef, "frames": frames}
    (out / f"camera/{cid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print("CAMERA_JSON", cid, len(frames))
print("EXPORT_OK", out)
