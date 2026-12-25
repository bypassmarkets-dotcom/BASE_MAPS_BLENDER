"""blender -b BASE_MAPS_BLENDER.blend --python blender/render_frame.py -- --frame N --out file.png [--pct 25] [--samples 16] [--cam CAMERA_02]"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy  # noqa: E402

a = sys.argv[sys.argv.index("--") + 1:]
opt = {a[i].lstrip("-"): a[i + 1] for i in range(0, len(a), 2)}
sc = bpy.context.scene
if "cam" in opt:
    sc.camera = next(o for o in bpy.data.objects if o.get("camera_id") == opt["cam"])
sc.render.resolution_percentage = int(opt.get("pct", 100))
if "samples" in opt:
    sc.cycles.samples = int(opt["samples"])
for k in ("exaggeration", "haze_strength", "sun_elevation_deg", "tree_density"):
    if k in opt:
        bpy.data.objects["12_CTRL_MASTER"][k] = float(opt[k])
sc.frame_set(int(opt.get("frame", 1)))
sc.render.filepath = str(Path(opt["out"]).resolve())
sc.render.image_settings.color_depth = "8"
t = time.time()
bpy.ops.render.render(write_still=True)
print(f"RENDER_OK {opt['out']} {time.time() - t:.1f}s")
