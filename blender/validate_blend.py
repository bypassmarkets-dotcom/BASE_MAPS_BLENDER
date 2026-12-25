"""Open the master .blend in a fresh process and check it: blender -b --python blender/validate_blend.py -- BASE_MAPS_BLENDER.blend"""
import json
import sys

import bpy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

path = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "BASE_MAPS_BLENDER.blend"
bpy.ops.wm.open_mainfile(filepath=path)
from blender.scene_master import COLLECTIONS  # noqa: E402

errs, info = [], {}
names = {c.name for c in bpy.data.collections}
missing = [c for c in COLLECTIONS if c not in names]
if missing:
    errs.append(f"missing collections {missing}")
geo = bpy.data.objects.get("01_GEOREF_ORIGIN")
if not geo or geo.get("epsg") != 32648:
    errs.append("georeference missing or not EPSG:32648")
ctrl = bpy.data.objects["12_CTRL_MASTER"]
terrain = bpy.data.objects["02_TERRAIN_DEM"]
ex0 = ctrl["exaggeration"]
ctrl["exaggeration"] = 1.0
ctrl.update_tag()
bpy.context.scene.frame_set(1)
dg = bpy.context.evaluated_depsgraph_get()
zs = [v.co.z for v in terrain.evaluated_get(dg).data.vertices]
info["terrain_z_true"] = [round(min(zs), 3), round(max(zs), 3)]
if abs(max(zs) - geo["dem_max_m"]) > 0.05 or abs(min(zs) - geo["dem_min_m"]) > 0.05:
    errs.append(f"terrain z {info['terrain_z_true']} != DEM {geo['dem_min_m']:.3f}..{geo['dem_max_m']:.3f}")
ctrl["exaggeration"] = 1.5
ctrl.update_tag()
bpy.context.scene.frame_set(1)
dg = bpy.context.evaluated_depsgraph_get()
z15 = max(v.co.z for v in terrain.evaluated_get(dg).data.vertices)
info["terrain_zmax_exag1.5"] = round(z15, 3)
want = ctrl["exaggeration_base_m"] + (geo["dem_max_m"] - ctrl["exaggeration_base_m"]) * 1.5
if abs(z15 - want) > 0.5:
    errs.append(f"exaggeration control not applied: {z15:.2f} != {want:.2f}")
ctrl["exaggeration"] = ex0
cams = sorted(o.get("camera_id") for o in bpy.data.objects if o.type == "CAMERA")
info["cameras"] = cams
if cams != [f"CAMERA_0{i}" for i in range(1, 9)]:
    errs.append(f"cameras {cams}")
low = {o["camera_id"]: o.get("min_clearance_m") for o in bpy.data.objects if o.type == "CAMERA"}
info["min_clearance_m"] = low
if any(v is None or v < 20 for v in low.values()):
    errs.append(f"camera too close to terrain: {low}")
bad_img = [i.name for i in bpy.data.images if i.source == "FILE" and not i.has_data and not i.packed_file
           and (i.filepath and not __import__("os").path.exists(bpy.path.abspath(i.filepath)))]
if bad_img:
    errs.append(f"missing images {bad_img}")
info["objects"] = len(bpy.data.objects)
if len(bpy.data.objects) > 300:
    errs.append("more than 300 objects")
print("VALIDATE", json.dumps({"ok": not errs, "errors": errs, **info}, ensure_ascii=False))
sys.exit(1 if errs else 0)
